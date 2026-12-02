"""Capability (End-Effector) + Battery-aware auction with Kanban Factory integration
and comprehensive edge-case hardening. Pure logic, no ROS.
"""
from collections import deque
from dataclasses import asdict, dataclass, field
import json
import math
import os
from typing import Deque, Dict, List, Optional, Sequence, Tuple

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
    donor_id: int = -1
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
        self.residuals: Deque[float] = deque(maxlen=500)
        self.conformal_exact_n = 0
        self.conformal_censored_n = 0
        self.reconciled_count = 0
        self.checkpoint_saves = 0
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
        ratio = used / nominal
        # Ignore artificial instantaneous cell-sag / BatteryOverride step-drops (>2.2x nominal)
        # so discrete fault injections never poison continuous motor-drain calibration!
        if ratio > 2.25:
            return
        # Out-of-sample conformal residual recorded BEFORE posterior update!
        self.residuals.append(round(min(0.45, ratio - b.mean), 4))
        self.conformal_exact_n += 1
        noise = (self.cfg.drain_noise * b.mean) ** 2 + 1e-4
        b.observe(ratio, noise)

    def _learn_censored(self, robot_id: int, t: Optional[TaskRecord],
                        battery: Optional[float], at: Optional[Point]) -> None:
        """Right-censored drain bound when a robot aborts mid-mission for low battery:
        uses full mission nominal as a strict lower-bound denominator (preventing survivorship
        bias while ignoring instantaneous external BatteryOverride fault injections)."""
        start = self._mission_start.pop(robot_id, None)
        r = self.robots.get(robot_id)
        if t is None or start is None or start[0] != t.id:
            return
        _, b0, x0, y0 = start
        cur_b = battery if battery is not None else (r.battery if r is not None else b0)
        used = b0 - cur_b
        if used <= 1.0:
            return
        e = self.energy
        full_nom = max(3.0, (e.travel(e.travel_dist(x0, y0, t.x, t.y)) + t.work_cost
                             + e.carry_energy(t.x, t.y, t.drop, t.part_type)))
        # Ignore artificial instantaneous BatteryOverride step-drops (>2.3x full mission drain)
        if used > full_nom * 2.3:
            return
        ratio_lb = used / full_nom
        b = self.belief(robot_id)
        if ratio_lb > b.mean:
            s_cens = min(0.55, ratio_lb - b.mean)
            self.residuals.append(round(s_cens, 4))
            self.conformal_censored_n += 1
            noise = (self.cfg.drain_noise * b.mean) ** 2 + 1e-4
            b.observe(ratio_lb, noise * 2.0)

    def conformal_quantile(self) -> Optional[float]:
        """Distribution-free Split Conformal empirical quantile q_{1-eps} over sliding residuals."""
        if self.cfg.risk_epsilon <= 0 or len(self.residuals) < 20:
            return None
        vals = sorted(self.residuals)
        n = len(vals)
        eps = min(max(self.cfg.risk_epsilon, 1e-6), 0.5)
        k = min(n, max(1, math.ceil((n + 1) * (1.0 - eps))))
        return min(0.42, max(0.0, vals[k - 1]))

    def is_serviceable_for(self, task_x: float, task_y: float, work_cost: float,
                           drop: Optional[Point] = None, part_type: str = '') -> bool:
        if self.cfg.battery_aware <= 0:
            return True
        need = self.energy.best_case_energy(task_x, task_y, work_cost, drop, part_type)
        return self.affordable_for(self.cfg.battery_max, need)

    def planned_need_for(self, nominal: float, mu: Optional[float] = None,
                         sd: Optional[float] = None) -> float:
        if not self.energy.chance_constrained:
            return self.energy.planned_need(nominal, mu, sd)
        if self.cfg.risk_method >= 0.5:
            q = self.conformal_quantile()
            if q is not None:
                eff_mu = self.energy.drain_mean if mu is None else mu
                return (nominal + self.energy.travel(self.cfg.dock_allowance)) * (eff_mu + q)
        return self.energy.planned_need(nominal, mu, sd)

    def affordable_for(self, battery: float, nominal: float,
                       mu: Optional[float] = None, sd: Optional[float] = None) -> bool:
        if self.cfg.battery_aware <= 0:
            return True
        if not self.energy.chance_constrained:
            return battery - nominal >= self.cfg.reserve
        return battery - self.planned_need_for(nominal, mu, sd) >= self.cfg.safety_floor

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
            if all(self.is_serviceable_for(a[0], a[1], task.work_cost, b, task.part_type)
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
            t.donor_id = robot_id
            t.rack_x = round(r.x, 1) if r is not None else at[0]
            t.rack_y = round(r.y, 1) if r is not None else at[1]
            t.work_time = min(t.work_time or 4.0, 2.8)
            # Boost handed-off part to urgent P5 peer rendezvous!
            if self.warehouse.structured:
                t.priority = max(t.priority, 5)
            t.from_label = f'🤝 R{robot_id} Handoff'
            t.est_energy = self.energy.best_case_energy(t.x, t.y, t.work_cost, t.drop, t.part_type)

        if t is not None and not was_queued:
            if battery is None and r is not None:
                battery = r.battery
            self._learn_censored(robot_id, t, battery, at)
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
            if self.warehouse.structured and not was_queued:
                t.priority = max(t.priority, 5)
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
        if gave_back_at is not None:
            req_soc = min(99.5, gave_back_at + self.cfg.retry_gain)
            if self.warehouse.structured:
                req_soc = max(req_soc, min(95.0, self.cfg.resume_charge - 1.0))
            if r.battery < req_soc:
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

    def _bms_health_penalty(self, r: RobotView, need: float, task: Optional[TaskRecord] = None) -> float:
        """Thermal, SoH & Peer-Rescue Scoring: steer marathon heavy tasks away from hot (>38.5°C)
        or lower-SoH packs, and prefer a fresh peer AMR over the robot that just handed off `task`."""
        if not self.warehouse.structured:
            return 0.0
        pen = 0.0
        warm_thresh = self.cfg.thermal_limit - 3.5
        if r.pack_temp > warm_thresh:
            pen += (r.pack_temp - warm_thresh) * 14.0
        if need > 16.0 and r.soh < 94.0:
            pen += (94.0 - r.soh) * 1.8
        if task is not None and r.id in task.refused and len(self.robots) > 1:
            pen += 220.0
        return pen

    def compute_grid_throttles(self) -> Tuple[Dict[int, float], List[dict]]:
        """Smart Hub Microgrid Demand-Response Balancer:
        Keeps each hub's instantaneous kW draw <= `cfg.grid_power_kw` while prioritizing
        depleted (<42% SoC) AMRs for full fast-CC current over high-SoC top-ups."""
        throttles: Dict[int, float] = {}
        hub_stats: List[dict] = []
        cap_kw = max(8.0, self.cfg.grid_power_kw)
        full_stall_kw = 5.2 * (self.cfg.charge_rate / 5.0)

        for idx, (bx, by) in enumerate(self.energy.bases):
            off = idx in self.energy.disabled_bases
            if off:
                hub_stats.append({'id': idx, 'kw': 0.0, 'cap_kw': 0.0, 'cc': 0, 'cv': 0, 'throttled': 0})
                continue
            docked = [
                r for r in self.robots.values()
                if r.state in ('CHARGING', IDLE) and r.battery < 99.4
                and math.hypot(r.x - bx, r.y - by) <= 135.0
            ]
            reqs = []
            cc_n, cv_n = 0, 0
            for r in docked:
                if self.cfg.cc_cv_charge > 0 and r.battery > 80.0:
                    taper = max(0.22, 1.0 - 0.78 * ((r.battery - 80.0) / 20.0))
                    cv_n += 1
                else:
                    taper = 1.0
                    if r.state == 'CHARGING':
                        cc_n += 1
                reqs.append((r, full_stall_kw * taper))

            tot_req = sum(kw for _, kw in reqs)
            throttled_n = 0
            actual_kw = 0.0
            if tot_req <= cap_kw or tot_req <= 1e-6:
                for r, kw in reqs:
                    throttles[r.id] = 1.0
                    actual_kw += kw
            else:
                # Priority Tier 1: Urgent low-SoC (<42%) get priority allocation
                urgent = [(r, kw) for r, kw in reqs if r.battery < 42.0]
                high = [(r, kw) for r, kw in reqs if r.battery >= 42.0]
                urg_req = sum(kw for _, kw in urgent)
                if urg_req >= cap_kw:
                    scale_u = max(0.25, cap_kw / urg_req)
                    for r, kw in urgent:
                        throttles[r.id] = round(scale_u, 3)
                        actual_kw += kw * scale_u
                        if scale_u < 0.85:
                            throttled_n += 1
                    for r, kw in high:
                        throttles[r.id] = 0.25
                        actual_kw += kw * 0.25
                        throttled_n += 1
                else:
                    for r, kw in urgent:
                        throttles[r.id] = 1.0
                        actual_kw += kw
                    rem_cap = max(0.0, cap_kw - urg_req)
                    high_req = sum(kw for _, kw in high) or 1.0
                    scale_h = max(0.25, min(1.0, rem_cap / high_req))
                    for r, kw in high:
                        throttles[r.id] = round(scale_h, 3)
                        actual_kw += kw * scale_h
                        if scale_h < 0.85:
                            throttled_n += 1

            hub_stats.append({
                'id': idx,
                'kw': round(actual_kw, 1),
                'cap_kw': round(cap_kw, 1),
                'cc': cc_n,
                'cv': cv_n,
                'throttled': throttled_n,
            })
        return throttles, hub_stats

    def bms_summary(self, hub_stats: Optional[List[dict]] = None) -> dict:
        """Aggregate fleet-wide electro-thermal BMS, energy efficiency, and grid metrics."""
        rs = list(self.robots.values())
        if hub_stats is None:
            _, hub_stats = self.compute_grid_throttles()
        if not rs:
            return {'stored_kwh': 0.0, 'capacity_kwh': 0.0, 'mean_soh': 100.0, 'min_soh': 100.0,
                    'mean_temp': 24.0, 'max_temp': 24.0, 'hot_packs': 0,
                    'wh_used': 0.0, 'regen_wh': 0.0, 'wheel_regen_wh': 0.0, 'mast_regen_wh': 0.0,
                    'regen_pct': 0.0, 'wh_per_order': 0.0, 'orders_per_kwh': 0.0,
                    'grid_kw': 0.0, 'grid_cap_kw': 0.0, 'hubs': hub_stats,
                    'soc_bands': [0, 0, 0, 0], 'sweet_spot_pct': 100, 'eco_active': 0,
                    'conformal_q': None, 'conformal_n': len(self.residuals),
                    'conformal_censored_n': self.conformal_censored_n}

        cap_wh_each = [self.cfg.pack_capacity_wh * (r.soh / 100.0) for r in rs]
        tot_cap_kwh = sum(cap_wh_each) / 1000.0
        stored_kwh = sum(c * (r.battery / 100.0) for c, r in zip(cap_wh_each, rs)) / 1000.0
        wh_used = sum(r.wh_used for r in rs)
        wheel_reg = sum(getattr(r, 'wheel_regen_wh', 0.0) for r in rs)
        mast_reg = sum(getattr(r, 'mast_regen_wh', 0.0) for r in rs)
        regen_wh = sum(r.regen_wh for r in rs)
        net_wh = max(0.0, wh_used - regen_wh)
        done = max(1, self.jobs_completed)
        wh_per_ord = round(net_wh / done, 1) if self.jobs_completed > 0 else 0.0
        ord_per_kwh = round((self.jobs_completed / (net_wh / 1000.0)), 1) if net_wh > 25.0 else 0.0

        bands = [0, 0, 0, 0]   # <20%, 20-40%, 40-80% (optimal), 80-100%
        for r in rs:
            if r.battery < 20.0:
                bands[0] += 1
            elif r.battery < 40.0:
                bands[1] += 1
            elif r.battery <= 82.0:
                bands[2] += 1
            else:
                bands[3] += 1

        sweet = round(100.0 * (bands[1] + bands[2]) / len(rs))
        conf_q = self.conformal_quantile()
        return {
            'stored_kwh': round(stored_kwh, 2),
            'capacity_kwh': round(tot_cap_kwh, 2),
            'mean_soh': round(sum(r.soh for r in rs) / len(rs), 1),
            'min_soh': round(min(r.soh for r in rs), 1),
            'mean_temp': round(sum(r.pack_temp for r in rs) / len(rs), 1),
            'max_temp': round(max(r.pack_temp for r in rs), 1),
            'hot_packs': sum(1 for r in rs if r.pack_temp >= self.cfg.thermal_limit - 1.5),
            'wh_used': round(wh_used, 1),
            'regen_wh': round(regen_wh, 2),
            'wheel_regen_wh': round(wheel_reg, 2),
            'mast_regen_wh': round(mast_reg, 2),
            'regen_pct': round(100.0 * regen_wh / max(1.0, wh_used), 1),
            'wh_per_order': wh_per_ord,
            'orders_per_kwh': ord_per_kwh,
            'grid_kw': round(sum(h['kw'] for h in hub_stats), 1),
            'grid_cap_kw': round(sum(h['cap_kw'] for h in hub_stats), 1),
            'hubs': hub_stats,
            'soc_bands': bands,
            'sweet_spot_pct': sweet,
            'eco_active': sum(1 for r in rs if r.strategy == 'ECO_CONSERVE'),
            'sprint_active': sum(1 for r in rs if r.strategy == 'DIRECT_SPRINT'),
            'conformal_q': round(conf_q, 3) if conf_q is not None else None,
            'conformal_n': len(self.residuals),
            'conformal_censored_n': self.conformal_censored_n,
            'reconciled_count': self.reconciled_count,
            'checkpoint_saves': self.checkpoint_saves,
        }

    def _evaluate_robot(self, r: RobotView, task: TaskRecord) -> dict:
        mu, sd = self.drain_estimate(r.id)
        eff_mu = self.energy.drain_mean if mu is None else mu
        eff_sd = self.energy.drain_sd if sd is None else sd
        b_info = self.belief(r.id)

        base = dict(
            robot_id=r.id, ef_type=r.ef_type, state=r.state, battery=round(r.battery, 1),
            strategy=r.strategy, soh=round(r.soh, 1), pack_temp=round(r.pack_temp, 1),
            mu=round(eff_mu, 3), sd=round(eff_sd, 3), drain_n=b_info.n,
            eligible=False, reason='', bid=None,
            lead_cost=0.0, dist_cost=0.0, energy_cost=0.0, workload_cost=0.0,
            bms_cost=0.0, backhaul_bonus=0.0,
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
        planned = self.planned_need_for(total_nom, mu, sd)
        margin = r.battery - (planned if self.energy.chance_constrained else total_nom)

        base['nominal_need'] = round(total_nom, 1)
        base['planned_need'] = round(planned, 1)
        base['margin_after'] = round(margin, 1)

        # Strict formal admission guarantee: central auctioneer evaluates full 1.0x nominal +
        # Conformal/Bayesian margin; ECO_CONSERVE stays strictly on-board as robot survival reserve!
        if not self.affordable_for(r.battery, total_nom, mu, sd):
            base['reason'] = 'risk_gate' if self.energy.chance_constrained else 'reserve_gate'
            return base

        d_cost = self.energy.travel_dist(sx, sy, task.x, task.y)
        e_cost = need * self.cfg.energy_weight
        w_cost = r.workload * self.cfg.workload_weight
        bms_cost = self._bms_health_penalty(r, need, task)
        bh_bonus = self._backhaul_bonus(sx, sy, task, not is_idle)
        if task.relocated > 0 and is_idle and self.warehouse.structured:
            bh_bonus += max(0.0, (1.0 - d_cost / 520.0) * 95.0)
        total_bid = max(1.0, lead + d_cost + e_cost + w_cost + bms_cost - bh_bonus)

        base.update(
            eligible=True,
            reason='eligible_next' if not is_idle else 'eligible',
            bid=round(total_bid, 1),
            lead_cost=round(lead, 1),
            dist_cost=round(d_cost, 1),
            energy_cost=round(e_cost, 1),
            workload_cost=round(w_cost, 1),
            bms_cost=round(bms_cost, 1),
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
        if not self.affordable_for(r.battery, ahead + need, mu, sd):
            return None
        d_cost = self.energy.travel_dist(sx, sy, task.x, task.y)
        bms_cost = self._bms_health_penalty(r, need, task)
        bh_bonus = self._backhaul_bonus(sx, sy, task, is_chained)
        if task.relocated > 0 and not is_chained and self.warehouse.structured:
            bh_bonus += max(0.0, (1.0 - d_cost / 520.0) * 95.0)
        raw_cost = (lead + d_cost
                    + need * self.cfg.energy_weight + r.workload * self.cfg.workload_weight + bms_cost)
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
        conf_q = self.conformal_quantile()
        mode = ('unaware' if self.cfg.battery_aware <= 0
                else (('conformal' if (self.cfg.risk_method >= 0.5 and conf_q is not None) else 'chance_constrained')
                      if self.energy.chance_constrained else 'fixed_reserve'))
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
            'risk_method': int(round(self.cfg.risk_method)),
            'conformal_q': round(conf_q, 3) if conf_q is not None else None,
            'conformal_n': len(self.residuals),
            'z_value': round(self.energy.z, 2) if self.energy.z is not None else 0.0,
            'safety_floor': self.cfg.safety_floor,
            'reserve': self.cfg.reserve,
            'candidates': evals,
        }

    def _recover_stale_tasks(self) -> None:
        """3.0s Lost-Assignment ACK Reconciliation & Dead-Robot Task Recovery:
        If a DDS assignment packet drops or a robot fails to acknowledge an ASSIGNED or
        QUEUED task within 15 ticks (3.0s at 5 Hz), reconcile it back to PENDING."""
        for t in self.tasks.values():
            if t.status in (QUEUED, ASSIGNED) and t.assigned_to > 0:
                r = self.robots.get(t.assigned_to)
                if r is None or r.state == DEAD:
                    t.status = PENDING
                    t.assigned_to = -1
                    t.stale_ticks = 0
                elif r.current_task_id != t.id and r.queued_task_id != t.id:
                    t.stale_ticks += 1
                    if t.stale_ticks >= 15:  # 3.0s lost-assignment ACK timeout
                        t.status = PENDING
                        t.assigned_to = -1
                        t.stale_ticks = 0
                        self.reconciled_count += 1
                else:
                    t.stale_ticks = 0

    def save_state(self, path: str) -> bool:
        """Crash-safe atomic persistence via `.tmp` + `os.replace`."""
        if not path:
            return False
        payload = {
            'next_id': self._next_id,
            'jobs_completed': self.jobs_completed,
            'handoff_count': self.handoff_count,
            'relay_count': self.relay_count,
            'backhaul_count': self.backhaul_count,
            'reconciled_count': self.reconciled_count,
            'conformal_exact_n': self.conformal_exact_n,
            'conformal_censored_n': self.conformal_censored_n,
            'residuals': list(self.residuals),
            'energy_ledger': dict(self.energy_ledger),
            'beliefs': {str(rid): asdict(b) for rid, b in self.beliefs.items()},
            'tasks': [
                {
                    **{k: v for k, v in asdict(t).items() if k not in ('refused', 'refusal_counts')},
                    'refused': {str(k): v for k, v in t.refused.items()},
                    'refusal_counts': {str(k): v for k, v in t.refusal_counts.items()},
                }
                for t in self.tasks.values() if t.status != COMPLETED
            ],
        }
        tmp = f'{path}.tmp'
        try:
            d = os.path.dirname(path)
            if d:
                os.makedirs(d, exist_ok=True)
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(payload, f)
            os.replace(tmp, path)
            self.checkpoint_saves += 1
            return True
        except OSError:
            return False

    def load_state(self, path: str, restore_tasks: bool = True) -> bool:
        """Restore learned drain beliefs, Conformal residuals, and active tasks from checkpoint."""
        if not path or not os.path.exists(path):
            return False
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            return False

        self.conformal_exact_n = int(data.get('conformal_exact_n', 0))
        self.conformal_censored_n = int(data.get('conformal_censored_n', 0))
        self.residuals.clear()
        for rv in (data.get('residuals') or [])[-500:]:
            self.residuals.append(float(rv))
        for rid_s, bd in (data.get('beliefs') or {}).items():
            self.beliefs[int(rid_s)] = DrainBelief(
                float(bd['mean']), float(bd['var']), int(bd.get('n', 0)), bool(bd.get('fixed', False))
            )
        if restore_tasks:
            self._next_id = max(self._next_id, int(data.get('next_id', 0)))
            self.jobs_completed = int(data.get('jobs_completed', 0))
            self.handoff_count = int(data.get('handoff_count', 0))
            self.relay_count = int(data.get('relay_count', 0))
            self.backhaul_count = int(data.get('backhaul_count', 0))
            for td in (data.get('tasks') or []):
                ref = {int(k): float(v) for k, v in (td.pop('refused', None) or {}).items()}
                rcnt = {int(k): int(v) for k, v in (td.pop('refusal_counts', None) or {}).items()}
                tr = TaskRecord(**td)
                tr.refused = ref
                tr.refusal_counts = rcnt
                if tr.status in (ASSIGNED, QUEUED):
                    tr.status = PENDING
                    tr.assigned_to = -1
                self.tasks[tr.id] = tr
        return True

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

            # Dynamic Relay Fallback if >=3 robots refused OR task exceeds Conformal single-AMR budget!
            force_split = (len(task.refused) >= 3 and task.legs == 1
                           and task.drop is not None and self.cfg.relay_split > 0)
            if force_split or not self.is_serviceable_for(task.x, task.y, task.work_cost, task.drop, task.part_type):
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

            # Cross-plant deadhead guard: if >=90% SoC capable idle AMRs exist on the opposite side
            # of the warehouse yet approach + haul exceeds single-trip budget, split into relay legs!
            if (best is None and task.legs == 1 and task.drop is not None and self.cfg.relay_split > 0
                    and any(self._ef_ok(r, task) and r.battery >= 90.0 for r in idle)):
                relays = self._relay_points(task)
                if relays:
                    self._split(task, relays)
                    events.append(('relay', -1, task.id,
                                   f'{kind_of(task.kind).label} T{task.id} split into '
                                   f'{len(relays) + 1} cross-warehouse relay legs'))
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
