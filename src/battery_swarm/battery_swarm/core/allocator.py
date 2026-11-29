"""Capability (End-Effector) + Battery-aware auction with Kanban Factory integration
and comprehensive edge-case hardening. Pure logic, no ROS.
"""
from dataclasses import dataclass, field
import math
from typing import Dict, List, Optional, Sequence, Tuple

from .config import SwarmConfig
from .energy import EnergyModel, Point, distance
from .factory import FactoryPlant, PARTS
from .robot_model import IDLE, EXECUTING, WORKING, CARRYING, DEAD, RobotView
from .tasks import HUB_CLEAR, PAD_CLEAR, kind_of
from .warehouse import Rect, WarehouseMap

PENDING = 'Pending'
QUEUED = 'Queued'
BLOCKED = 'Blocked'
ASSIGNED = 'Assigned'
COMPLETED = 'Completed'
INFEASIBLE = 'Infeasible'

MAX_COMPLETED_HISTORY = 1500

AllocEvent = Tuple[str, int, int, str]


@dataclass
class TaskRecord:
    id: int
    x: float
    y: float
    priority: int
    work_cost: float
    status: str = PENDING
    assigned_to: int = -1
    est_energy: float = 0.0
    deferred: bool = False
    handoffs: int = 0
    refused: Dict[int, float] = field(default_factory=dict)
    refusal_counts: Dict[int, int] = field(default_factory=dict)
    kind: str = 'pick'
    dx: Optional[float] = None
    dy: Optional[float] = None
    work_time: float = 2.0
    relocated: int = 0
    root: int = 0
    leg: int = 1
    legs: int = 1
    next_leg: Optional[int] = None
    from_label: str = ''
    to_label: str = ''
    ef_required: str = ''
    part_type: str = ''
    shelf_tier: int = 1
    rack_x: Optional[float] = None
    rack_y: Optional[float] = None
    stale_ticks: int = 0

    @property
    def drop(self) -> Optional[Point]:
        return (self.dx, self.dy) if self.dx is not None else None


@dataclass
class DrainBelief:
    mean: float
    var: float
    n: int = 0
    fixed: bool = False

    def observe(self, ratio: float, noise_var: float) -> None:
        if self.fixed:
            return
        prec = 1.0 / self.var + 1.0 / noise_var
        self.mean = (self.mean / self.var + ratio / noise_var) / prec
        self.var = 1.0 / prec
        self.n += 1


@dataclass
class Assignment:
    robot_id: int
    task: TaskRecord


class Allocator:
    def __init__(self, cfg: SwarmConfig, bases: Sequence[Point],
                 warehouse: Optional[WarehouseMap] = None):
        self.cfg = cfg
        self.energy = EnergyModel(cfg, bases, warehouse=warehouse)
        self.robots: Dict[int, RobotView] = {}
        self.tasks: Dict[int, TaskRecord] = {}
        self._next_id = 0
        self.handoff_count = 0
        self.jobs_completed = 0
        self.beliefs: Dict[int, DrainBelief] = {}
        self._mission_start: Dict[int, Tuple[int, float, float, float]] = {}
        self.relay_count = 0
        self.backhaul_count = 0
        self.loaded_dist = 0.0
        self.empty_dist = 0.0
        self.decision_snapshots: Dict[int, dict] = {}
        self.energy_ledger = {'work': 0.0, 'carry': 0.0, 'drive': 0.0}
        self.factory: Optional[FactoryPlant] = (
            FactoryPlant(self.warehouse.racks, self.warehouse.stations)
            if self.warehouse.factory_mode else None
        )

    @property
    def warehouse(self) -> WarehouseMap:
        return self.energy.warehouse

    # -- runtime policy / chaos updates & blockade relocation -----------

    def update_config(self, **changes) -> None:
        for k, v in changes.items():
            if hasattr(self.cfg, k):
                setattr(self.cfg, k, float(v))
        self.energy.refresh_config(self.cfg)
        for t in self.tasks.values():
            if t.status == INFEASIBLE:
                t.status = PENDING
                t.deferred = False

    def set_base_disabled(self, base_id: int, disabled: bool) -> None:
        if disabled:
            if len(self.energy.disabled_bases - {int(base_id)}) < max(0, len(self.energy.bases) - 1):
                self.energy.disabled_bases.add(int(base_id))
        else:
            self.energy.disabled_bases.discard(int(base_id))

    def set_blockades(self, rects: Sequence[Rect]) -> None:
        self.warehouse.set_blockades(rects)
        self._nudge_tasks_out_of_obstacles()

    def _nudge_tasks_out_of_obstacles(self) -> None:
        """Edge Case Guard: if a hazard blockade is dropped onto a pending/blocked task
        pickup or drop-off point, push that point out to the nearest clear aisle edge."""
        if not self.warehouse.obstacles:
            return
        m = self.warehouse.wall_margin + 1.0
        for t in self.tasks.values():
            if t.status in (PENDING, BLOCKED, QUEUED):
                if not self.warehouse.is_free(t.x, t.y, m):
                    t.x, t.y = self.warehouse.clamp_free(t.x, t.y, m)
                if t.dx is not None and t.dy is not None and not self.warehouse.is_free(t.dx, t.dy, m):
                    t.dx, t.dy = self.warehouse.clamp_free(t.dx, t.dy, m)

    def step_factory(self, dt: float, allow_spawn: bool = True, max_open: int = 28) -> List[TaskRecord]:
        if self.factory is None:
            return []
        open_n = sum(1 for t in self.tasks.values() if t.status != COMPLETED)
        r_pos = [(r.x, r.y) for r in self.robots.values() if r.state != DEAD]
        specs = self.factory.step(
            dt, allow_spawn=allow_spawn, max_open_tasks=max_open,
            current_open=open_n, robot_positions=r_pos,
        )
        created = []
        for kw in specs:
            link = kw.pop('_factory_link', None)
            t = self.add_task(**kw)
            self.factory.register_task(t.id, link)
            created.append(t)
        return created

    # -- inputs ---------------------------------------------------------

    def add_task(self, x: float, y: float, priority: int, work_cost: float,
                 kind: str = 'pick', drop: Optional[Point] = None,
                 work_time: Optional[float] = None,
                 ef_required: str = '', part_type: str = '',
                 shelf_tier: int = 1, rack_x: Optional[float] = None,
                 rack_y: Optional[float] = None,
                 from_label: str = '', to_label: str = '') -> TaskRecord:
        k = kind_of(kind)
        if not k.two_point:
            drop = None
        elif drop is None:
            raise ValueError('a transport task needs a drop-off point')
        if self.warehouse.obstacles:
            x, y = self.warehouse.clamp_free(x, y, self.warehouse.wall_margin + 1.0)
            if drop is not None:
                drop = self.warehouse.clamp_free(drop[0], drop[1], self.warehouse.wall_margin + 1.0)
        if not ef_required and part_type in PARTS:
            ef_required = PARTS[part_type]['ef']
        self._next_id += 1
        flbl = from_label or (self.warehouse.station_label_near(x, y) if self.warehouse.structured else '')
        tlbl = to_label or (self.warehouse.station_label_near(drop[0], drop[1]) if (drop and self.warehouse.structured) else '')
        wtime = work_time if work_time is not None else (
            (PARTS[part_type]['load_s'] + PARTS[part_type]['unload_s']) if (part_type in PARTS and k.two_point)
            else (11.0 if (self.warehouse.factory_mode and k.name == 'scan')
                  else (10.0 if self.warehouse.factory_mode else k.work_time))
        )
        t = TaskRecord(
            self._next_id, x, y, priority, work_cost, kind=k.name,
            dx=drop[0] if drop else None, dy=drop[1] if drop else None,
            work_time=wtime, from_label=flbl, to_label=tlbl,
            ef_required=ef_required, part_type=part_type,
            shelf_tier=max(1, min(3, int(shelf_tier))),
            rack_x=rack_x, rack_y=rack_y,
        )
        t.est_energy = self.energy.best_case_energy(x, y, work_cost, t.drop, part_type)
        t.root = t.id
        self.tasks[t.id] = t
        return t

    def update_robot(self, view: RobotView) -> None:
        prev = self.robots.get(view.id)
        if (self.factory is not None and prev is not None
                and not prev.carrying and view.carrying and view.current_task_id > 0):
            self.factory.on_pickup_loaded(view.current_task_id)

        start = self._mission_start.get(view.id)
        if view.current_task_id != -1 and (start is None or start[0] != view.current_task_id):
            self._mission_start[view.id] = (view.current_task_id, view.battery, view.x, view.y)
        self.robots[view.id] = view
        t = self.tasks.get(view.current_task_id)
        if t is not None and t.status == QUEUED and t.assigned_to == view.id:
            t.status = ASSIGNED
            t.stale_ticks = 0

    def on_completed(self, robot_id: int, task_id: int) -> None:
        t = self.tasks.get(task_id)
        mstart = self._mission_start.get(robot_id)
        self._learn(robot_id, t)
        if t and t.status != COMPLETED:
            t.status = COMPLETED
            if mstart is not None and mstart[0] == t.id:
                _, _, x0, y0 = mstart
                self.empty_dist += self.energy.travel_dist(x0, y0, t.x, t.y)
            if t.drop is not None:
                self.loaded_dist += self.energy.travel_dist(t.x, t.y, t.drop[0], t.drop[1])
            self.energy_ledger['work'] += t.work_cost
            carry_e = self.energy.carry_energy(t.x, t.y, t.drop, t.part_type)
            self.energy_ledger['carry'] += carry_e
            self.energy_ledger['drive'] += max(0.0, t.est_energy - t.work_cost - carry_e)
            nxt = self.tasks.get(t.next_leg) if t.next_leg else None
            if nxt is not None:
                nxt.status = PENDING
            else:
                self.jobs_completed += 1
                if self.factory is not None:
                    self.factory.on_task_completed(t.root or task_id)
            self._prune_completed()

    def _prune_completed(self) -> None:
        done_ids = [tid for tid, tr in self.tasks.items() if tr.status == COMPLETED]
        if len(done_ids) > MAX_COMPLETED_HISTORY:
            for tid in sorted(done_ids)[:len(done_ids) - MAX_COMPLETED_HISTORY]:
                del self.tasks[tid]

    # -- online drain learning ---------------------------------------------

    def belief(self, robot_id: int) -> DrainBelief:
        if robot_id not in self.beliefs:
            e = self.energy
            self.beliefs[robot_id] = DrainBelief(e.drain_mean, e.cfg.drain_variance ** 2 / 12.0)
        return self.beliefs[robot_id]

    def drain_estimate(self, robot_id: int) -> Tuple[Optional[float], Optional[float]]:
        if self.cfg.learn_drain <= 0 and not self.belief(robot_id).fixed:
            return None, None
        b, eta = self.belief(robot_id), self.cfg.drain_noise
        return b.mean, math.sqrt(b.var + eta * eta * (b.var + b.mean * b.mean))

    def _learn(self, robot_id: int, t: Optional[TaskRecord]) -> None:
        start = self._mission_start.pop(robot_id, None)
        r = self.robots.get(robot_id)
        if t is None or r is None or start is None or start[0] != t.id or t.relocated:
            return
        _, b0, x0, y0 = start
        e = self.energy
        nominal = (e.travel(e.travel_dist(x0, y0, t.x, t.y)) + t.work_cost
                   + e.carry_energy(t.x, t.y, t.drop, t.part_type))
        used = b0 - r.battery
        if nominal < 2.0 or used <= 0:
            return
        b = self.belief(robot_id)
        noise = (self.cfg.drain_noise * b.mean) ** 2 + 1e-4
        b.observe(used / nominal, noise)

    # -- planned & dynamic fallback relays -------------------------------

    def _relay_points(self, task: TaskRecord, min_legs: int = 2) -> Optional[List[Point]]:
        if self.cfg.relay_split <= 0 or task.drop is None:
            return None
        (x0, y0), (x1, y1) = (task.x, task.y), task.drop
        pad_clear = HUB_CLEAR if self.warehouse.structured else PAD_CLEAR
        for n in range(max(2, min_legs), 5):
            pts = [(x0, y0)]
            for i in range(1, n):
                f = i / n
                if self.warehouse.obstacles:
                    px_, py_ = self.warehouse.point_along_route(x0, y0, x1, y1, f)
                else:
                    px_, py_ = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
                for _bi, (bx, by) in self.energy.active_bases():
                    d = distance(px_, py_, bx, by)
                    if d < pad_clear:
                        if d < 1e-6:
                            L = distance(x0, y0, x1, y1) or 1.0
                            ux, uy = -(y1 - y0) / L, (x1 - x0) / L
                        else:
                            ux, uy = (px_ - bx) / d, (py_ - by) / d
                        px_, py_ = bx + ux * pad_clear, by + uy * pad_clear
                if self.warehouse.obstacles:
                    px_, py_ = self.warehouse.clamp_free(px_, py_, self.warehouse.nav_margin)
                pts.append((px_, py_))
            pts.append((x1, y1))
            if all(self.energy.is_serviceable(a[0], a[1], task.work_cost, b, task.part_type)
                   for a, b in zip(pts, pts[1:])):
                return pts[1:-1]
        return None

    def _split(self, task: TaskRecord, relays: List[Point]) -> None:
        final_drop = task.drop
        final_lbl = task.to_label
        stops = relays + [final_drop]
        legs = len(stops)
        task.dx, task.dy = stops[0]
        task.to_label = f'Relay 1/{legs - 1}'
        task.leg, task.legs = 1, legs
        task.refused.clear()
        task.refusal_counts.clear()
        task.est_energy = self.energy.best_case_energy(task.x, task.y, task.work_cost, task.drop, task.part_type)
        prev = task
        for i in range(1, legs):
            self._next_id += 1
            (sx, sy), (ex, ey) = stops[i - 1], stops[i]
            leg = TaskRecord(
                self._next_id, sx, sy, task.priority, task.work_cost, status=BLOCKED,
                kind=task.kind, dx=ex, dy=ey, work_time=task.work_time,
                root=task.root, leg=i + 1, legs=legs,
                from_label=f'Relay {i}/{legs - 1}',
                to_label=final_lbl if i == legs - 1 else f'Relay {i + 1}/{legs - 1}',
                ef_required=task.ef_required, part_type=task.part_type, shelf_tier=1)
            leg.est_energy = self.energy.best_case_energy(sx, sy, task.work_cost, (ex, ey), task.part_type)
            self.tasks[leg.id] = leg
            prev.next_leg = leg.id
            prev = leg
        self.relay_count += 1

    def _mark_infeasible_chain(self, task: TaskRecord) -> None:
        """Edge Case Guard: cascade Infeasible to any downstream BLOCKED relay legs."""
        cur: Optional[TaskRecord] = task
        while cur is not None:
            cur.status = INFEASIBLE
            cur = self.tasks.get(cur.next_leg) if cur.next_leg else None

    def on_released(self, robot_id: int, task_id: int, battery: Optional[float] = None,
                    at: Optional[Point] = None) -> Optional[TaskRecord]:
        t = self.tasks.get(task_id)
        r = self.robots.get(robot_id)
        was_queued = bool(r and r.queued_task_id == task_id)
        if t is not None and at is not None and t.status != COMPLETED:
            if self.warehouse.obstacles:
                at = self.warehouse.clamp_free(at[0], at[1], self.warehouse.wall_margin + 1.0)
            t.x, t.y = at
            t.relocated += 1
            t.shelf_tier = 1
            t.rack_x, t.rack_y = None, None
            # Boost dropped part to urgent P5 rescue!
            if self.warehouse.structured:
                t.priority = max(t.priority, 5)
            t.from_label = f'🆘 Handoff ({at[0]:.0f},{at[1]:.0f})'
            t.est_energy = self.energy.best_case_energy(t.x, t.y, t.work_cost, t.drop, t.part_type)

        if t is not None and not was_queued:
            if battery is None and r is not None:
                battery = r.battery
            t.refused[robot_id] = battery if battery is not None else 0.0
            t.refusal_counts[robot_id] = t.refusal_counts.get(robot_id, 0) + 1

        if was_queued:
            r.queued_task_id = -1
        elif r and r.state in (IDLE, EXECUTING):
            r.state = 'RETURNING'
            r.current_task_id = -1

        if t and t.status != COMPLETED:
            t.status = PENDING
            t.assigned_to = -1
            t.deferred = False
            t.stale_ticks = 0
            t.handoffs += 1
            self.handoff_count += 1
        return t

    # -- the auction & explainability -----------------------------------

    @staticmethod
    def _ef_ok(r: RobotView, task: TaskRecord) -> bool:
        if not task.ef_required or r.ef_type == 'any':
            return True
        return r.ef_type == task.ef_required

    def _has_any_capable_active_robot(self, task: TaskRecord) -> bool:
        if not task.ef_required or not self.robots:
            return True
        return any(r.state != DEAD and self._ef_ok(r, task) for r in self.robots.values())

    def _is_retry_blocked(self, r: RobotView, task: TaskRecord) -> bool:
        # Edge Case Guard: if a high-drain robot already refused this exact task >=2 times
        # even at high SoC, skip it permanently for this task so another robot or relay takes it!
        if task.refusal_counts.get(r.id, 0) >= 2 and len(self.robots) > 1:
            return True
        gave_back_at = task.refused.get(r.id)
        if gave_back_at is not None and r.battery < min(99.5, gave_back_at + self.cfg.retry_gain):
            return True
        return False

    def _backhaul_bonus(self, sx: float, sy: float, task: TaskRecord, is_chained: bool) -> float:
        """Dual-Command Backhaul Chaining: strongly reward pairing a Put-Wall/Rack drop-off
        with an immediate return haul (`empty_tote`, `ship_cage`, or adjacent pick) < 185u away
        to slash empty deadhead travel."""
        if not self.warehouse.structured:
            return 0.0
        raw_d = math.hypot(task.x - sx, task.y - sy)
        if raw_d > 185.0:
            return 0.0
        if is_chained or task.part_type in ('empty_tote', 'ship_cage') or raw_d <= 95.0:
            scale = 58.0 if is_chained else 36.0
            return (1.0 - raw_d / 185.0) * scale
        return 0.0

    def _evaluate_robot(self, r: RobotView, task: TaskRecord) -> dict:
        mu, sd = self.drain_estimate(r.id)
        eff_mu = self.energy.drain_mean if mu is None else mu
        eff_sd = self.energy.drain_sd if sd is None else sd
        b_info = self.belief(r.id)

        base = dict(
            robot_id=r.id, ef_type=r.ef_type, state=r.state, battery=round(r.battery, 1),
            strategy=r.strategy,
            mu=round(eff_mu, 3), sd=round(eff_sd, 3), drain_n=b_info.n,
            eligible=False, reason='', bid=None,
            lead_cost=0.0, dist_cost=0.0, energy_cost=0.0, workload_cost=0.0,
            backhaul_bonus=0.0,
            nominal_need=0.0, planned_need=0.0, margin_after=0.0,
        )

        if r.state == DEAD:
            base['reason'] = 'dead'
            return base

        if not self._ef_ok(r, task):
            base['reason'] = 'ef_mismatch'
            return base

        if self._is_retry_blocked(r, task):
            base['reason'] = 'retry_guard'
            return base

        is_idle = (r.state == IDLE and r.current_task_id == -1)
        is_queueable = (self.cfg.queue_ahead > 0
                        and r.state in (EXECUTING, WORKING, CARRYING)
                        and r.current_task_id != -1
                        and r.queued_task_id == -1)

        if not is_idle and not is_queueable:
            base['reason'] = 'charging' if r.state in ('RETURNING', 'CHARGING') else 'busy_full'
            return base

        if is_idle:
            sx, sy, lead, ahead = r.x, r.y, 0.0, 0.0
        else:
            cur = self.tasks.get(r.current_task_id)
            if cur is None:
                base['reason'] = 'busy_full'
                return base
            sx, sy = cur.drop or (cur.x, cur.y)
            lead = r.eta * self.cfg.speed
            ahead = max(0.0, (cur.est_energy - self.energy.return_energy(sx, sy, r.id))
                        * (1.0 - r.progress))

        need = self.energy.mission_energy(sx, sy, task.x, task.y, task.work_cost,
                                          r.id, task.drop, task.part_type)
        total_nom = ahead + need
        planned = self.energy.planned_need(total_nom, mu, sd)
        margin = r.battery - (planned if self.energy.chance_constrained else total_nom)

        base['nominal_need'] = round(total_nom, 1)
        base['planned_need'] = round(planned, 1)
        base['margin_after'] = round(margin, 1)

        # In structured WMS mode, an ECO_CONSERVE robot (~0.82x total mission energy) can still
        # safely qualify when slightly below nominal Cruise budget, with a speed-penalty in its bid!
        eco_qualifies = False
        if not self.energy.affordable(r.battery, total_nom, mu, sd):
            if self.warehouse.structured and self.energy.affordable(r.battery, total_nom * 0.90, mu, sd):
                eco_qualifies = True
            else:
                base['reason'] = 'risk_gate' if self.energy.chance_constrained else 'reserve_gate'
                return base

        d_cost = self.energy.travel_dist(sx, sy, task.x, task.y) * (1.22 if eco_qualifies else 1.0)
        e_cost = need * self.cfg.energy_weight
        w_cost = r.workload * self.cfg.workload_weight
        bh_bonus = self._backhaul_bonus(sx, sy, task, not is_idle)
        total_bid = max(1.0, lead + d_cost + e_cost + w_cost - bh_bonus)

        base.update(
            eligible=True,
            reason='eco_eligible' if eco_qualifies else ('eligible_next' if not is_idle else 'eligible'),
            bid=round(total_bid, 1),
            lead_cost=round(lead, 1),
            dist_cost=round(d_cost, 1),
            energy_cost=round(e_cost, 1),
            workload_cost=round(w_cost, 1),
            backhaul_bonus=round(bh_bonus, 1),
        )
        return base

    def _bid(self, r: RobotView, task: TaskRecord):
        if not self._ef_ok(r, task) or self._is_retry_blocked(r, task):
            return None
        is_chained = (r.current_task_id != -1)
        if not is_chained:
            sx, sy, lead, ahead = r.x, r.y, 0.0, 0.0
        else:
            cur = self.tasks.get(r.current_task_id)
            if cur is None:
                return None
            sx, sy = cur.drop or (cur.x, cur.y)
            lead = r.eta * self.cfg.speed
            ahead = max(0.0, (cur.est_energy - self.energy.return_energy(sx, sy, r.id))
                        * (1.0 - r.progress))
        need = self.energy.mission_energy(sx, sy, task.x, task.y, task.work_cost,
                                          r.id, task.drop, task.part_type)
        mu, sd = self.drain_estimate(r.id)
        eco_pen = 1.0
        if not self.energy.affordable(r.battery, ahead + need, mu, sd):
            if self.warehouse.structured and self.energy.affordable(r.battery, (ahead + need) * 0.90, mu, sd):
                eco_pen = 1.22
            else:
                return None
        bh_bonus = self._backhaul_bonus(sx, sy, task, is_chained)
        raw_cost = (lead + self.energy.travel_dist(sx, sy, task.x, task.y) * eco_pen
                    + need * self.cfg.energy_weight + r.workload * self.cfg.workload_weight)
        cost = max(1.0, raw_cost - bh_bonus) if bh_bonus > 0.0 else raw_cost
        return cost, need, bh_bonus

    def explain_task(self, task_id: int) -> Optional[dict]:
        t = self.tasks.get(task_id)
        if t is None:
            return self.decision_snapshots.get(task_id)
        if t.status in (ASSIGNED, QUEUED, COMPLETED) and task_id in self.decision_snapshots:
            snap = dict(self.decision_snapshots[task_id])
            snap['status'] = t.status
            snap['assigned_to'] = t.assigned_to
            return snap
        return self._build_explanation(t, winner_id=t.assigned_to)

    def _build_explanation(self, task: TaskRecord, winner_id: int = -1) -> dict:
        evals = [self._evaluate_robot(r, task) for r in sorted(self.robots.values(), key=lambda x: x.id)]
        for ev in evals:
            if ev['robot_id'] == winner_id:
                ev['reason'] = 'queued_winner' if ev['lead_cost'] > 0 else 'winner'
        evals.sort(key=lambda e: (
            0 if e['robot_id'] == winner_id else (1 if e['eligible'] else (3 if e['reason'] == 'ef_mismatch' else 2)),
            e['bid'] if e['bid'] is not None else 1e9,
            -e['battery'],
        ))
        mode = ('unaware' if self.cfg.battery_aware <= 0
                else ('chance_constrained' if self.energy.chance_constrained else 'fixed_reserve'))
        return {
            'task_id': task.id,
            'kind': task.kind,
            'status': task.status,
            'priority': task.priority,
            'assigned_to': winner_id,
            'ef_required': task.ef_required,
            'part_type': task.part_type,
            'shelf_tier': task.shelf_tier,
            'handoffs': task.handoffs,
            'relocated': task.relocated,
            'from_label': task.from_label,
            'to_label': task.to_label,
            'gate_mode': mode,
            'risk_epsilon': self.cfg.risk_epsilon,
            'z_value': round(self.energy.z, 2) if self.energy.z is not None else 0.0,
            'safety_floor': self.cfg.safety_floor,
            'reserve': self.cfg.reserve,
            'candidates': evals,
        }

    def _recover_stale_tasks(self) -> None:
        """Edge Case Guard: recover any QUEUED or ASSIGNED task whose robot died or dropped sync."""
        for t in self.tasks.values():
            if t.status in (QUEUED, ASSIGNED) and t.assigned_to > 0:
                r = self.robots.get(t.assigned_to)
                if r is None or r.state == DEAD:
                    t.status = PENDING
                    t.assigned_to = -1
                    t.stale_ticks = 0
                elif t.status == QUEUED and r.queued_task_id != t.id and r.current_task_id != t.id:
                    t.stale_ticks += 1
                    if t.stale_ticks > 25:  # >5s desync
                        t.status = PENDING
                        t.assigned_to = -1
                        t.stale_ticks = 0
                else:
                    t.stale_ticks = 0

    def plan(self) -> Tuple[List[Assignment], List[AllocEvent]]:
        assignments: List[Assignment] = []
        events: List[AllocEvent] = []
        self._recover_stale_tasks()

        idle = [r for r in self.robots.values() if r.state == IDLE and r.current_task_id == -1]
        busy = [] if self.cfg.queue_ahead <= 0 else [
            r for r in self.robots.values()
            if r.state in (EXECUTING, WORKING, CARRYING) and r.current_task_id != -1
            and r.queued_task_id == -1]
        pending = sorted((t for t in self.tasks.values() if t.status == PENDING),
                         key=lambda t: (-t.priority, -t.relocated, t.id))

        for task in pending:
            # Edge Case Guard: EF fleet starvation check
            if not self._has_any_capable_active_robot(task):
                self._mark_infeasible_chain(task)
                events.append(('infeasible', -1, task.id,
                               f'T{task.id} infeasible: no active {task.ef_required.upper()} manipulator online'))
                continue

            # Dynamic Relay Fallback if >=3 robots already self-awarely refused a long unsplit transport!
            force_split = (len(task.refused) >= 3 and task.legs == 1
                           and task.drop is not None and self.cfg.relay_split > 0)
            if force_split or not self.energy.is_serviceable(task.x, task.y, task.work_cost, task.drop, task.part_type):
                relays = self._relay_points(task)
                if relays:
                    self._split(task, relays)
                    events.append(('relay', -1, task.id,
                                   f'{kind_of(task.kind).label} T{task.id} split into '
                                   f'{len(relays) + 1} safe relay legs'))
                elif not force_split:
                    self._mark_infeasible_chain(task)
                    events.append(('infeasible', -1, task.id,
                                   f'{kind_of(task.kind).label} T{task.id} exceeds max single-AMR battery'))
                    continue

            best: Optional[RobotView] = None
            best_cost = float('inf')
            best_need = 0.0
            best_bh = 0.0
            for r in idle + busy:
                b = self._bid(r, task)
                if b is not None and b[0] < best_cost:
                    best, (best_cost, best_need, best_bh) = r, b

            label = PARTS[task.part_type]['label'] if task.part_type in PARTS else kind_of(task.kind).label
            ef_tag = f' [{task.ef_required.upper()}]' if task.ef_required else ''
            if best is None:
                if idle and not task.deferred:
                    task.deferred = True
                    events.append(('deferred', -1, task.id,
                                   f'{label} T{task.id}{ef_tag} waiting: no {task.ef_required or "AMR"} has safe return budget'))
                continue

            self.decision_snapshots[task.id] = self._build_explanation(task, winner_id=best.id)
            if len(self.decision_snapshots) > 250:
                oldest = next(iter(self.decision_snapshots))
                del self.decision_snapshots[oldest]

            task.assigned_to = best.id
            task.est_energy = best_need
            task.deferred = False
            if best_bh >= 15.0:
                self.backhaul_count += 1
            assignments.append(Assignment(best.id, task))
            rescue_tag = ' [RESCUE]' if task.relocated > 0 else ''
            if best in idle:
                idle.remove(best)
                best.state = EXECUTING
                best.current_task_id = task.id
                task.status = ASSIGNED
                events.append(('assigned', best.id, task.id,
                               f'{label} T{task.id}{ef_tag}{rescue_tag} -> R{best.id}: '
                               f'needs {best_need:.1f}%, SoC {best.battery:.0f}% (bid {best_cost:.0f})'))
            else:
                busy.remove(best)
                best.queued_task_id = task.id
                task.status = QUEUED
                events.append(('assigned', best.id, task.id,
                               f'{label} T{task.id}{ef_tag}{rescue_tag} -> R{best.id} next, after T{best.current_task_id} '
                               f'(~{best.eta:.0f}s; needs {best_need:.1f}%)'))
        return assignments, events
