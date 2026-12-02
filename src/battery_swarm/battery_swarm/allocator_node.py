from dataclasses import asdict
import json
import math
import random
from typing import Optional

from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import OccupancyGrid
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import Float64, String
from std_srvs.srv import SetBool
from tf2_msgs.msg import TFMessage

from swarm_interfaces.msg import (
    Base, BatteryOverride, RobotState, SwarmEvent, SwarmState, Task,
    TaskAssignment, TaskCompleted, TaskReleased)
from swarm_interfaces.srv import AddTask, ExplainTask

from .core.allocator import Allocator, COMPLETED
from .core.factory import EF_FORK, EF_GRIPPER, EF_VISION, PARTS
from .core.robot_model import RobotView
from .core.tasks import TRANSPORT, kind_of, random_task
from .core.warehouse import PRESET_BLOCKADES, Rect
from .ros_params import load_config

TICK = 0.2
STATE_PERIOD = 0.1

TUNABLE_KEYS = (
    'risk_epsilon', 'risk_method', 'reserve', 'safety_floor', 'learn_drain', 'queue_ahead',
    'relay_split', 'battery_aware', 'one_way_aisles', 'chargers_per_base', 'cc_cv_charge',
    'energy_per_unit', 'charge_rate', 'loaded_drain', 'drain_variance', 'drain_noise',
    'surprise_rate', 'regen_eff', 'thermal_limit', 'ambient_temp',
    'grid_power_kw', 'stagger_charge', 'peak_wave_discharge',
    'resume_charge', 'low_battery_return',
)


class AllocatorNode(Node):
    def __init__(self):
        super().__init__('allocator_node')
        self.declare_parameter('auto_gen', True)
        self.declare_parameter('auto_gen_rate', 0.55)
        self.declare_parameter('default_work_cost', 4.0)
        self.declare_parameter('state_file', '/tmp/swarm_allocator_checkpoint.json')
        self.declare_parameter('restore_on_start', False)
        cfg, bases = load_config(self)
        self.cfg = cfg
        self.default_cfg_dict = asdict(cfg)
        self.bases = bases
        self.alloc = Allocator(cfg, bases)
        self.state_file = str(self.get_parameter('state_file').value or '')
        if bool(self.get_parameter('restore_on_start').value) and self.state_file:
            self.alloc.load_state(self.state_file, restore_tasks=True)
        self.auto_gen = bool(self.get_parameter('auto_gen').value)
        self.auto_rate = float(self.get_parameter('auto_gen_rate').value)
        self.default_auto_rate = self.auto_rate
        self.default_work = float(self.get_parameter('default_work_cost').value)
        self.completed = 0
        self.time_scale = 1.0
        self.rng = random.Random()
        self.true_drain = {}
        self._grid_sync_counter = 0
        self._save_counter = 0
        self._tf_tick = 0

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.assign_pub = self.create_publisher(TaskAssignment, '/task_assignment', 30)
        self.state_pub = self.create_publisher(SwarmState, '/swarm_state', 10)
        self.event_pub = self.create_publisher(SwarmEvent, '/swarm_events', 50)
        self.ctrl_pub = self.create_publisher(String, '/swarm_control', latched)
        self.battery_pub = self.create_publisher(BatteryOverride, '/set_battery', 30)
        self.map_pub = self.create_publisher(OccupancyGrid, '/map', latched)
        self.tf_pub = self.create_publisher(TFMessage, '/tf', 10)

        self.create_subscription(RobotState, '/robot_states', self._on_robot, 80)
        self.create_subscription(TaskCompleted, '/task_completed', self._on_done, 20)
        self.create_subscription(TaskReleased, '/task_released', self._on_released, 20)
        self.create_subscription(Float64, '/sim_speed', self._on_speed, latched)
        self.create_subscription(String, '/swarm_cmd', self._on_cmd, 20)

        self.create_service(AddTask, 'add_task', self._srv_add_task)
        self.create_service(SetBool, 'set_auto_gen', self._srv_auto_gen)
        self.create_service(ExplainTask, 'explain_task', self._srv_explain_task)

        # Seed initial Kanban tasks immediately so factory starts bustling at t=0
        if self.alloc.factory is not None and self.auto_gen:
            self.alloc.step_factory(0.5, allow_spawn=True, max_open=26)
            for _ in range(10):
                self._spawn_supplemental_factory_order()

        self._broadcast_control()
        self._publish_map()
        self.create_timer(TICK, self._tick)
        self.create_timer(STATE_PERIOD, self._publish_state)
        self.get_logger().info(
            f'allocator online, {len(bases)} hubs, mode={self.alloc.warehouse.mode}, '
            f'auto_gen={self.auto_gen}')

    # -- events & control sync --------------------------------------------

    def _event(self, kind, robot_id=-1, task_id=-1, text=''):
        self.event_pub.publish(SwarmEvent(
            stamp=self.get_clock().now().to_msg(), kind=kind,
            robot_id=int(robot_id), task_id=int(task_id), text=text))

    def _control_payload(self) -> dict:
        throttles, _ = self.alloc.compute_grid_throttles()
        pending_n = sum(1 for t in self.alloc.tasks.values() if t.status == 'Pending')
        return {
            'cfg': {k: getattr(self.cfg, k) for k in TUNABLE_KEYS},
            'auto_rate': round(self.auto_rate, 2),
            'disabled_bases': sorted(self.alloc.energy.disabled_bases),
            'grid_throttles': {str(k): v for k, v in throttles.items() if v < 0.999},
            'urgent_wave': pending_n >= 4,
            'blockades': [
                dict(id=b.id, x=b.x, y=b.y, w=b.w, h=b.h, kind=b.kind, label=b.label)
                for b in self.alloc.warehouse.blockades
            ],
        }

    def _broadcast_control(self):
        self.ctrl_pub.publish(String(data=json.dumps(self._control_payload())))

    def _publish_map(self):
        """Publish standard ROS 2 /map OccupancyGrid (0.5 m/cell, 1 unit = 0.05 m)."""
        wh = self.alloc.warehouse
        res_m = 0.5
        unit_per_cell = res_m / 0.05  # 10 units per 0.5 m grid cell
        w = max(1, int(round(wh.width / unit_per_cell)))
        h = max(1, int(round(wh.height / unit_per_cell)))
        data = [0] * (w * h)
        for obs in wh.obstacles:
            x0 = max(0, int(math.floor(obs.x / unit_per_cell)))
            x1 = min(w - 1, int(math.ceil((obs.x + obs.w) / unit_per_cell)))
            y0 = max(0, int(math.floor(obs.y / unit_per_cell)))
            y1 = min(h - 1, int(math.ceil((obs.y + obs.h) / unit_per_cell)))
            for gy in range(y0, y1 + 1):
                row_off = gy * w
                for gx in range(x0, x1 + 1):
                    data[row_off + gx] = 100
        grid = OccupancyGrid()
        grid.header.stamp = self.get_clock().now().to_msg()
        grid.header.frame_id = 'map'
        grid.info.resolution = res_m
        grid.info.width = w
        grid.info.height = h
        grid.info.origin.orientation.w = 1.0
        grid.data = data
        self.map_pub.publish(grid)

    # -- subscriptions ----------------------------------------------------

    def _on_robot(self, m: RobotState):
        self.true_drain[m.id] = m.true_drain
        prev = self.alloc.robots.get(m.id)
        if prev is not None and prev.strategy != m.strategy and m.strategy == 'ECO_CONSERVE':
            self._event('eco', m.id, m.current_task_id,
                        f'R{m.id} self-adapted -> ECO_CONSERVE (-25% drive power) on T{m.current_task_id} '
                        f'(SoC {m.battery:.0f}%, return reserve {m.return_reserve:.1f}%)')
        self.alloc.update_robot(RobotView(
            m.id, m.x, m.y, m.battery, m.state, m.workload, m.current_task_id,
            m.carrying, m.eta, m.progress, m.task_kind, m.queued_task_id,
            ef_type=m.ef_type or 'any', part_type=m.part_type or '',
            arm_ext=m.arm_ext, arm_angle=m.arm_angle,
            shelf_tier=m.shelf_tier if m.shelf_tier > 0 else 1,
            strategy=m.strategy or 'STANDBY',
            thought=m.thought or '',
            return_reserve=m.return_reserve,
            handoffs_triggered=m.handoffs_triggered,
            pack_voltage=m.pack_voltage if m.pack_voltage > 0 else 52.4,
            pack_current=m.pack_current,
            pack_temp=m.pack_temp if m.pack_temp > 0 else 24.0,
            soh=m.soh if m.soh > 0 else 100.0,
            wh_used=m.wh_used,
            regen_wh=m.regen_wh,
            wheel_regen_wh=m.wheel_regen_wh,
            mast_regen_wh=m.mast_regen_wh,
            charge_phase=m.charge_phase or ''))

    def _on_done(self, m: TaskCompleted):
        self.alloc.on_completed(m.robot_id, m.task_id)
        self.completed += 1
        self._event('completed', m.robot_id, m.task_id, f'AMR R{m.robot_id} finished task T{m.task_id}')

    def _on_released(self, m: TaskReleased):
        at = (m.x, m.y) if m.set_down else None
        t = self.alloc.on_released(m.robot_id, m.task_id, m.battery, at)
        label = PARTS[t.part_type]['label'] if (t and t.part_type in PARTS) else (kind_of(t.kind).label if t else 'Order')
        if at is not None:
            self._event('handoff', m.robot_id, m.task_id,
                        f'🤝 R{m.robot_id} holding {label} T{m.task_id} ({m.battery:.0f}% SoC) -> '
                        f'summoning nearest relief AMR for live handoff & charger return')
        else:
            self._event('handoff', m.robot_id, m.task_id,
                        f'R{m.robot_id} released {label} T{m.task_id} '
                        f'({m.reason.replace("_", " ")}, {m.battery:.0f}% SoC) -> re-auction & charger return')

    def _on_speed(self, m: Float64):
        self.time_scale = max(0.1, min(20.0, m.data))

    def _on_cmd(self, m: String):
        try:
            cmd = json.loads(m.data or '{}')
        except json.JSONDecodeError:
            return
        op = cmd.get('op')
        if op == 'config':
            patch = {k: float(v) for k, v in (cmd.get('patch') or {}).items() if k in TUNABLE_KEYS}
            if patch:
                self.alloc.update_config(**patch)
            if 'auto_rate' in cmd:
                self.auto_rate = max(0.05, min(3.0, float(cmd['auto_rate'])))
            label = cmd.get('label') or 'Runtime policy updated'
            self._broadcast_control()
            self._event('policy', -1, -1, label)

        elif op == 'base':
            bid = int(cmd.get('base_id', 0))
            dis = bool(cmd.get('disabled', False))
            if 0 <= bid < len(self.bases):
                if dis and len(self.alloc.energy.disabled_bases - {bid}) >= len(self.bases) - 1:
                    self._event('chaos', -1, -1, f'Hub {bid + 1} kept online (at least 1 hub required)')
                    return
                self.alloc.set_base_disabled(bid, dis)
                self._broadcast_control()
                status_txt = 'OFFLINE (evacuating stalls)' if dis else 'ONLINE'
                self._event('chaos', -1, -1, f'Charging Hub {bid + 1} switched {status_txt}')

        elif op == 'blockade_add':
            b = cmd.get('rect') or {}
            bid = str(b.get('id') or f'blk_{int(self.get_clock().now().nanoseconds // 1000000) % 100000}')
            rect = Rect(bid, float(b['x']), float(b['y']),
                        max(30.0, float(b.get('w', 88.0))),
                        max(30.0, float(b.get('h', 56.0))),
                        'blockade', str(b.get('label') or 'Hazard Zone'))
            self.alloc.set_blockades(
                [x for x in self.alloc.warehouse.blockades if x.id != bid] + [rect])
            self._broadcast_control()
            self._publish_map()
            self._event('chaos', -1, -1, f'Added aisle blockade "{rect.label}" at ({rect.x:.0f}, {rect.y:.0f})')

        elif op == 'blockade_remove':
            bid = str(cmd.get('id') or '')
            kept = [b for b in self.alloc.warehouse.blockades if b.id != bid]
            self.alloc.set_blockades(kept)
            self._broadcast_control()
            self._publish_map()
            self._event('policy', -1, -1, f'Cleared blockade {bid}')

        elif op == 'blockades_clear':
            self.alloc.warehouse.clear_blockades()
            self._broadcast_control()
            self._publish_map()
            self._event('policy', -1, -1, 'Cleared all aisle blockades')

        elif op == 'chaos':
            self._run_chaos_preset(str(cmd.get('preset') or ''))

    def _spawn_supplemental_factory_order(self, prio: Optional[int] = None) -> None:
        fac = self.alloc.factory
        if fac is None:
            kw = random_task(self.rng, self.cfg.map_width, self.cfg.map_height, self.bases, self.alloc.warehouse)
            if prio is not None:
                kw['priority'] = prio
            self.alloc.add_task(**kw)
            return
        # Balance supplemental WMS waves across whichever robotic hand class (FORK/GRIP/VISN) has idle AMRs!
        efs = (EF_FORK, EF_GRIPPER, EF_VISION)
        idle_by_ef = {
            ef: sum(1 for r in self.alloc.robots.values() if r.state == 'IDLE' and r.ef_type == ef and r.battery >= 45.0)
                - sum(1 for t in self.alloc.tasks.values() if t.status == 'Pending' and t.ef_required == ef)
            for ef in efs
        }
        best_ef = max(efs, key=lambda ef: (idle_by_ef[ef], self.rng.random()))
        if best_ef == EF_FORK and self.rng.random() < 0.42 and fac.ship_bays:
            # Direct Palletizer / Put-Wall -> Outbound Carrier Cage dispatch (short high-value FORK haul!)
            ps = self.rng.choice(fac.cells)
            sx, sy, slbl = fac.ship_bays[min(len(fac.ship_bays) - 1, ps.stage - 1)]
            pinfo = PARTS['ship_cage']
            self.alloc.add_task(
                ps.out_x, ps.out_y, priority=prio or 4,
                work_cost=round(self.rng.uniform(*pinfo['work_energy']), 2),
                kind=TRANSPORT, drop=(sx, sy),
                work_time=pinfo['load_s'] + pinfo['unload_s'],
                ef_required=EF_FORK, part_type='ship_cage', shelf_tier=1,
                rack_x=ps.x + 30.0, rack_y=ps.y,
                from_label=f'{ps.id} Outbound', to_label=slbl,
            )
            return

        cand_slots = [s for s in fac.slots.values() if PARTS.get(s.part_type, {}).get('ef') == best_ef]
        golden_ef = [s for s in cand_slots if s.abc_zone == 'A']
        pool = golden_ef if (golden_ef and self.rng.random() < 0.68) else (cand_slots or list(fac.slots.values()))
        slot = self.rng.choice(pool)
        pinfo = PARTS.get(slot.part_type, PARTS['std_tote'])
        if slot.part_type == 'replen_case':
            dst_gold = self.rng.choice([s for s in fac.slots.values() if s.abc_zone == 'A'])
            drop_pt, to_lbl = (dst_gold.pick_x, dst_gold.pick_y), f'Golden {dst_gold.slot_id}'
        else:
            ps = next((c for c in fac.cells if slot.part_type in c.inputs), fac.cells[-1 if best_ef == EF_FORK else 0])
            drop_pt, to_lbl = (ps.drop_x, ps.drop_y), f'{ps.id} Put-Wall'
        fac.total_picks += 1
        if slot.abc_zone == 'A':
            fac.zone_a_picks += 1
        self.alloc.add_task(
            slot.pick_x, slot.pick_y, priority=prio or self.rng.randint(3, 5),
            work_cost=round(self.rng.uniform(*pinfo['work_energy']), 2),
            kind=TRANSPORT, drop=drop_pt,
            work_time=pinfo['load_s'] + pinfo['unload_s'],
            ef_required=pinfo['ef'], part_type=slot.part_type, shelf_tier=slot.tier,
            rack_x=slot.shelf_x, rack_y=slot.shelf_y,
            from_label=f'Zone-{slot.abc_zone} {slot.slot_id}', to_label=to_lbl,
        )

    def _run_chaos_preset(self, preset: str):
        wh = self.alloc.warehouse
        if preset == 'surge':
            count = 12
            for _ in range(count):
                self._spawn_supplemental_factory_order(prio=5)
            self.auto_rate = min(2.2, max(self.auto_rate, 1.35))
            self.auto_gen = True
            self._broadcast_control()
            self._event('chaos', -1, -1, f'PRIME WAVE ORDER SURGE: injected {count} urgent picks across Fork/Gripper/Vision AMRs')

        elif preset == 'blackout':
            target = 1 if len(self.bases) > 1 else 0
            now_off = target not in self.alloc.energy.disabled_bases
            self.alloc.set_base_disabled(target, now_off)
            self._broadcast_control()
            self._event('chaos', -1, -1,
                        f'HUB {target + 1} BLACKOUT: chargers offline — fleet evacuating to online hubs'
                        if now_off else f'Hub {target + 1} power restored')

        elif preset == 'spill':
            has_spill = any(b.id.startswith('blk_') for b in wh.blockades)
            if has_spill:
                wh.clear_blockades()
                self._broadcast_control()
                self._publish_map()
                self._event('policy', -1, -1, 'Hazmat spill cleared — all warehouse aisles & express lanes reopened')
            else:
                key = 'factory_spill' if wh.factory_mode else 'aisle_spill'
                wh.set_blockades(PRESET_BLOCKADES[key])
                self._broadcast_control()
                self._publish_map()
                self._event('chaos', -1, -1, f'AISLE SPILL: {len(PRESET_BLOCKADES[key])} hazard barriers deployed — A* detours active')

        elif preset == 'brownout':
            carrying_r = [r for r in self.alloc.robots.values()
                          if r.state == 'CARRYING' and r.current_task_id > 0]
            other_r = [r for r in self.alloc.robots.values()
                       if r.state in ('EXECUTING', 'WORKING') and r.current_task_id > 0]
            active_r = carrying_r + other_r
            if not active_r:
                active_r = [r for r in self.alloc.robots.values() if r.state != 'DEAD']
            victims = active_r[:4]
            for r in victims:
                # Drop right to each robot's safe return reserve so it stages for live peer handoff & docks safely!
                safe_ret = max(10.0, round(r.return_reserve + 1.4, 1))
                self.battery_pub.publish(BatteryOverride(robot_id=r.id, battery=safe_ret))
            ids = ', '.join(f'R{r.id}' for r in victims) or 'none'
            self._event('chaos', -1, -1, f'BROWNOUT SHOCK: dropped {ids} to PoNR reserve -> live peer-to-peer handoffs & dock return')

        elif preset == 'heatwave':
            hot_on = self.cfg.ambient_temp < 32.0
            new_amb = 39.5 if hot_on else 24.0
            self.alloc.update_config(ambient_temp=new_amb)
            self._broadcast_control()
            self._event('chaos' if hot_on else 'policy', -1, -1,
                        f'THERMAL HEATWAVE ({new_amb:.0f}°C ambient): BMS active thermal derating & charge taper armed'
                        if hot_on else 'HVAC restored to 24°C — normal pack cooling resumed')

        elif preset == 'grid_cap':
            capped = self.cfg.grid_power_kw > 30.0
            new_kw = 20.0 if capped else 52.0
            self.alloc.update_config(grid_power_kw=new_kw)
            self._broadcast_control()
            self._event('chaos' if capped else 'policy', -1, -1,
                        f'MICROGRID PEAK CAP ({new_kw:.0f} kW/hub): smart demand-response prioritizing <42% SoC AMRs'
                        if capped else f'Microgrid transformer restored to {new_kw:.0f} kW/hub')

        elif preset == 'long_relay':
            if wh.factory_mode:
                t = self.alloc.add_task(
                    82.0, 165.0, 5, 42.0, kind=TRANSPORT, drop=(1715.0, 835.0),
                    work_time=16.0, ef_required=EF_FORK, part_type='bulk_pallet',
                    shelf_tier=2, from_label='Recv Dock W1', to_label='Carrier Dock E4')
            else:
                t = self.alloc.add_task(68.0, 102.0, 5, 36.0, kind=TRANSPORT, drop=(932.0, 498.0))
            self._event('chaos', -1, t.id, f'Dispatched Cross-Dock Freight Relay T{t.id} (Recv Dock W1 -> Carrier Dock E4)')

        elif preset == 'reset':
            restore = {k: self.default_cfg_dict[k] for k in TUNABLE_KEYS}
            self.alloc.update_config(**restore)
            self.alloc.energy.disabled_bases.clear()
            wh.clear_blockades()
            self.auto_rate = self.default_auto_rate
            self.auto_gen = True
            for r in self.alloc.robots.values():
                if r.state == 'DEAD' or r.battery < 25.0:
                    self.battery_pub.publish(BatteryOverride(robot_id=r.id, battery=92.0))
            self._broadcast_control()
            self._publish_map()
            self._event('policy', -1, -1, 'Clean state restored: Flagship policy ON, all hubs online, corridors clear')

    # -- services ---------------------------------------------------------

    def _srv_add_task(self, req, res):
        k = kind_of(req.kind)
        ptype = req.part_type or ''
        ef_req = req.ef_required or (PARTS[ptype]['ef'] if ptype in PARTS else '')
        work = req.work_cost if req.work_cost > 0 else (
            sum(PARTS[ptype]['work_energy']) / 2 if ptype in PARTS else sum(k.work_energy) / 2
        )
        drop = (req.dx, req.dy) if req.has_drop else None
        try:
            t = self.alloc.add_task(
                req.x, req.y, max(1, req.priority), work, k.name, drop,
                ef_required=ef_req, part_type=ptype,
                shelf_tier=req.shelf_tier if req.shelf_tier > 0 else 1)
        except ValueError as e:
            res.task_id, res.success, res.message = -1, False, str(e)
            return res
        res.task_id, res.success, res.message = t.id, True, 'queued'
        return res

    def _srv_auto_gen(self, req, res):
        self.auto_gen = req.data
        res.success, res.message = True, f'auto_gen={self.auto_gen}'
        return res

    def _srv_explain_task(self, req, res):
        exp = self.alloc.explain_task(int(req.task_id))
        if exp is None:
            res.success, res.json = False, '{}'
        else:
            res.success, res.json = True, json.dumps(exp)
        return res

    # -- loop -------------------------------------------------------------

    def _tick(self):
        sim_dt = TICK * self.time_scale
        if self.alloc.factory is not None:
            max_open = max(32, int(round(self.auto_rate * 46)))
            self.alloc.step_factory(sim_dt, allow_spawn=self.auto_gen, max_open=max_open)
            # Keep all 30 AMRs across Fork / Gripper / Vision hands briskly utilized!
            open_now = sum(1 for t in self.alloc.tasks.values() if t.status != COMPLETED)
            if self.auto_gen and open_now < max_open and random.random() < max(0.25, self.auto_rate * 1.15) * sim_dt:
                self._spawn_supplemental_factory_order()
        elif self.auto_gen and random.random() < self.auto_rate * sim_dt:
            self.alloc.add_task(**random_task(
                self.rng, self.cfg.map_width, self.cfg.map_height,
                self.bases, self.alloc.warehouse))

        assignments, events = self.alloc.plan()
        for a in assignments:
            t = a.task
            self.assign_pub.publish(TaskAssignment(
                robot_id=a.robot_id, task_id=t.id, x=t.x, y=t.y,
                priority=t.priority, work_cost=t.work_cost, kind=t.kind,
                has_drop=t.drop is not None, dx=float(t.dx or 0.0),
                dy=float(t.dy or 0.0), work_time=float(t.work_time),
                ef_required=t.ef_required, part_type=t.part_type,
                shelf_tier=int(t.shelf_tier),
                has_rack=(t.rack_x is not None and t.rack_y is not None),
                rack_x=float(t.rack_x or 0.0), rack_y=float(t.rack_y or 0.0)))
        for kind, rid, tid, text in events:
            self._event(kind, rid, tid, text)
        self._grid_sync_counter += 1
        if self._grid_sync_counter >= 5:
            self._grid_sync_counter = 0
            self._broadcast_control()
        self._save_counter += 1
        if self._save_counter >= 25 and self.state_file:
            self._save_counter = 0
            self.alloc.save_state(self.state_file)

    def _publish_state(self):
        robots = list(self.alloc.robots.values())
        tasks = [t for t in self.alloc.tasks.values() if t.status != COMPLETED]
        msg = SwarmState()
        msg.stamp = self.get_clock().now().to_msg()
        out_robots = []
        for r in sorted(robots, key=lambda r: r.id):
            b = self.alloc.belief(r.id)
            out_robots.append(RobotState(
                id=r.id, x=float(r.x), y=float(r.y), battery=float(r.battery),
                state=r.state, workload=r.workload,
                current_task_id=r.current_task_id, is_active=r.is_active,
                carrying=r.carrying, eta=float(r.eta),
                progress=float(r.progress), task_kind=r.task_kind,
                queued_task_id=r.queued_task_id,
                true_drain=float(self.true_drain.get(r.id, 0.0)),
                drain_est=float(b.mean if b.n else 0.0),
                drain_sd=float(math.sqrt(b.var)),
                drain_n=b.n,
                ef_type=r.ef_type, part_type=r.part_type,
                arm_ext=float(r.arm_ext), arm_angle=float(r.arm_angle),
                shelf_tier=int(r.shelf_tier),
                strategy=r.strategy, thought=r.thought,
                return_reserve=float(r.return_reserve),
                handoffs_triggered=int(r.handoffs_triggered),
                pack_voltage=float(r.pack_voltage),
                pack_current=float(r.pack_current),
                pack_temp=float(r.pack_temp),
                soh=float(r.soh),
                wh_used=float(r.wh_used),
                regen_wh=float(r.regen_wh),
                wheel_regen_wh=float(r.wheel_regen_wh),
                mast_regen_wh=float(r.mast_regen_wh),
                charge_phase=r.charge_phase))
        msg.robots = out_robots
        msg.tasks = [Task(
            id=t.id, x=t.x, y=t.y, priority=t.priority, work_cost=t.work_cost,
            est_energy=t.est_energy, status=t.status, assigned_to=t.assigned_to,
            kind=t.kind, has_drop=t.drop is not None, dx=float(t.dx or 0.0),
            dy=float(t.dy or 0.0), work_time=float(t.work_time),
            handoffs=t.handoffs, relocated=t.relocated, root=t.root,
            leg=t.leg, legs=t.legs,
            from_label=t.from_label, to_label=t.to_label,
            ef_required=t.ef_required, part_type=t.part_type,
            shelf_tier=int(t.shelf_tier),
            rack_x=float(t.rack_x or 0.0), rack_y=float(t.rack_y or 0.0))
            for t in tasks]
        cap = max(1, int(round(self.cfg.chargers_per_base)))
        msg.bases = [
            Base(id=i, x=b[0], y=b[1],
                 disabled=(i in self.alloc.energy.disabled_bases),
                 active_chargers=cap)
            for i, b in enumerate(self.bases)
        ]
        msg.fleet_size = len(robots)
        msg.active_tasks = len(tasks)
        msg.completed_count = self.alloc.jobs_completed
        msg.relay_count = self.alloc.relay_count
        msg.handoff_count = self.alloc.handoff_count
        msg.avg_battery = (sum(r.battery for r in robots) / len(robots)) if robots else 0.0
        msg.auto_gen = self.auto_gen
        msg.sim_speed = self.time_scale
        _, hub_stats = self.alloc.compute_grid_throttles()
        rt = self._control_payload()
        rt['ledger'] = {k: round(v, 1) for k, v in self.alloc.energy_ledger.items()}
        rt['bms'] = self.alloc.bms_summary(hub_stats)
        rt['handoff_donors'] = {
            str(t.id): t.donor_id for t in tasks if t.donor_id > 0 and t.relocated > 0
        }
        if self.alloc.factory is not None:
            f_dict = self.alloc.factory.to_state_dict()
            tot_d = self.alloc.loaded_dist + self.alloc.empty_dist
            f_dict['backhaul_count'] = self.alloc.backhaul_count
            f_dict['loaded_util_pct'] = round(100 * self.alloc.loaded_dist / tot_d) if tot_d > 1.0 else 68
            rt['factory'] = f_dict
        msg.runtime_json = json.dumps(rt)
        self.state_pub.publish(msg)

        # Broadcast /tf (map -> robot_N/base_link) at 5 Hz across all AMRs
        self._tf_tick += 1
        if self._tf_tick >= 2 and robots:
            self._tf_tick = 0
            tfs = []
            for r in sorted(robots, key=lambda r: r.id):
                ts = TransformStamped()
                ts.header.stamp = msg.stamp
                ts.header.frame_id = 'map'
                ts.child_frame_id = f'robot_{r.id}/base_link'
                ts.transform.translation.x = float(r.x * 0.05)
                ts.transform.translation.y = float(r.y * 0.05)
                ts.transform.translation.z = 0.0
                half = 0.5 * float(r.arm_angle)
                ts.transform.rotation.z = math.sin(half)
                ts.transform.rotation.w = math.cos(half)
                tfs.append(ts)
            self.tf_pub.publish(TFMessage(transforms=tfs))


def main(args=None):
    rclpy.init(args=args)
    node = AllocatorNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
