import json
import math
import random
import time

import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import Float64, String

from swarm_interfaces.msg import (
    BatteryOverride, RobotState, TaskAssignment, TaskCompleted, TaskReleased)

from .core.robot_model import RobotModel, TaskSpec
from .core.warehouse import Rect, WarehouseMap
from .ros_params import load_config

STEP_PERIOD = 0.1
STATE_PERIOD = 0.06   # ~16.6 Hz broadcast for smooth neighbour avoidance across 30 AMRs
MAX_EXTRAPOLATION = 3.0


class RobotNode(Node):
    """One mobile manipulator ROS 2 node: navigates aisles, articulates arm + EF,
    spends battery, and validates assignments with its private drain factor."""

    def __init__(self, node_name: str = 'robot_node', parameter_overrides=None,
                 shared_warehouse: WarehouseMap = None,
                 use_global_arguments: bool = True):
        super().__init__(
            node_name,
            parameter_overrides=parameter_overrides or [],
            use_global_arguments=use_global_arguments)
        self.declare_parameter('robot_id', 1)
        self.declare_parameter('start_x', 100.0)
        self.declare_parameter('start_y', 300.0)
        self.declare_parameter('ef_type', 'any')
        self.declare_parameter('initial_soc', 100.0)
        cfg, bases = load_config(self)

        self.robot_id = int(self.get_parameter('robot_id').value)
        ef_type = str(self.get_parameter('ef_type').value or 'any')
        drain = 1.0 + random.Random(self.robot_id).uniform(0.0, cfg.drain_variance)
        self.model = RobotModel(
            self.robot_id,
            float(self.get_parameter('start_x').value),
            float(self.get_parameter('start_y').value),
            cfg, bases, drain_factor=drain,
            warehouse=shared_warehouse, ef_type=ef_type)
        self.model.peer_rendezvous = True
        init_soc = float(self.get_parameter('initial_soc').value)
        if init_soc < 99.9:
            self.model.set_battery(init_soc)

        self.state_pub = self.create_publisher(RobotState, '/robot_states', 10)
        self.done_pub = self.create_publisher(TaskCompleted, '/task_completed', 10)
        self.released_pub = self.create_publisher(TaskReleased, '/task_released', 10)
        self.neighbors = {}
        self.peer_states = {}
        self.create_subscription(RobotState, '/robot_states', self._on_neighbor, 60)
        self.create_subscription(TaskAssignment, '/task_assignment', self._on_assignment, 20)
        self.create_subscription(BatteryOverride, '/set_battery', self._on_battery, 20)

        self.time_scale = 1.0
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(Float64, '/sim_speed', self._on_speed, latched)
        self.create_subscription(String, '/swarm_control', self._on_control, latched)

        self.create_timer(STEP_PERIOD, self._step)
        self.create_timer(STATE_PERIOD, self._publish_state)
        self.get_logger().info(
            f'robot {self.robot_id} [{ef_type}] online (drain x{drain:.2f}) at '
            f'({self.model.x:.0f}, {self.model.y:.0f})')

    def _on_control(self, msg: String):
        try:
            data = json.loads(msg.data or '{}')
        except json.JSONDecodeError:
            return
        cfg_patch = data.get('cfg') or {}
        for k, v in cfg_patch.items():
            if hasattr(self.model.cfg, k):
                setattr(self.model.cfg, k, float(v))
        self.model.energy.refresh_config(self.model.cfg)
        self.model.energy.warehouse.set_one_way(self.model.cfg.one_way_aisles > 0)
        self.model.energy.disabled_bases = set(int(i) for i in (data.get('disabled_bases') or []))
        throttles = data.get('grid_throttles') or {}
        self.model.grid_throttle = float(throttles.get(str(self.robot_id), 1.0))
        self.model.urgent_wave_demand = bool(data.get('urgent_wave', False))
        raw_blk = data.get('blockades') or []
        cur_ids = [(b.id, b.x, b.y, b.w, b.h) for b in self.model.energy.warehouse.blockades]
        new_ids = [(str(b['id']), float(b['x']), float(b['y']), float(b['w']), float(b['h'])) for b in raw_blk]
        if cur_ids != new_ids:
            self.model.energy.warehouse.set_blockades([
                Rect(str(b['id']), float(b['x']), float(b['y']), float(b['w']), float(b['h']),
                     'blockade', str(b.get('label') or 'Blockade'))
                for b in raw_blk
            ])

    def _on_neighbor(self, m: RobotState):
        if m.id != self.robot_id:
            now = time.monotonic()
            self.neighbors[m.id] = (m.x, m.y, m.vx, m.vy, now)
            self.peer_states[m.id] = (m.x, m.y, m.state, m.current_task_id, m.carrying, now)

    def _neighbor_positions(self, extra_sim: float):
        now = time.monotonic()
        out = []
        for x, y, vx, vy, t in self.neighbors.values():
            age = min(MAX_EXTRAPOLATION, (now - t) * self.time_scale + extra_sim)
            out.append((x + vx * age, y + vy * age))
        return out

    def _on_assignment(self, msg: TaskAssignment):
        if msg.robot_id != self.robot_id:
            return
        spec = TaskSpec(
            msg.task_id, msg.x, msg.y, msg.work_cost, msg.priority,
            msg.kind or 'pick',
            msg.dx if msg.has_drop else None, msg.dy if msg.has_drop else None,
            msg.work_time if msg.work_time > 0 else None,
            ef_required=msg.ef_required or '',
            part_type=msg.part_type or '',
            shelf_tier=msg.shelf_tier if msg.shelf_tier > 0 else 1,
            rack_x=msg.rack_x if msg.has_rack else None,
            rack_y=msg.rack_y if msg.has_rack else None,
        )
        self._emit(self.model.assign(spec))

    def _on_battery(self, msg: BatteryOverride):
        if msg.robot_id == self.robot_id or msg.robot_id == 0:
            val = float(msg.battery)
            # When battery safety is enabled (`battery_aware > 0`), any brownout/low-battery
            # injection (>0%) still preserves the robot's sacred docking-return reserve (`esc + 0.6%`),
            # which immediately triggers SAFE_HANDOFF (`<= esc + 3.2%`) while guaranteeing it docks safely!
            if val > 0.0 and self.model.cfg.battery_aware > 0 and self.model.energy.structured:
                esc = self.model.escape_energy_from(self.model.x, self.model.y, 0.78)
                if val <= esc + 2.5:
                    val = max(val, min(95.0, esc + 1.2))
            self.model.set_battery(val)

    def _on_speed(self, msg: Float64):
        self.time_scale = max(0.1, min(20.0, msg.data))

    def _sync_relief_peer(self):
        if self.model.state != 'HANDOFF_WAIT' or self.model._handoff_tid <= 0:
            self.model.relief_peer = None
            return
        htid = self.model._handoff_tid
        now = time.monotonic()
        found = None
        for pid, (px, py, pstate, ptid, pcarry, ts) in self.peer_states.items():
            if now - ts > 3.0:
                continue
            if ptid == htid:
                found = (pid, px, py, pstate, bool(pcarry))
                break
        self.model.relief_peer = found

    def _step(self):
        self._sync_relief_peer()
        sim_dt = STEP_PERIOD * self.time_scale
        slices = max(1, math.ceil(sim_dt / 0.1))
        sub = sim_dt / slices
        for k in range(slices):
            self._emit(self.model.step(sub, self._neighbor_positions(k * sub)))

    def _emit(self, events):
        for kind, task_id, reason, at in events:
            if kind == 'completed':
                self.done_pub.publish(TaskCompleted(robot_id=self.robot_id, task_id=task_id))
            else:
                self.released_pub.publish(TaskReleased(
                    robot_id=self.robot_id, task_id=task_id,
                    reason=reason, battery=float(self.model.battery),
                    set_down=at is not None,
                    x=float(at[0]) if at else 0.0, y=float(at[1]) if at else 0.0))

    def _publish_state(self):
        v = self.model.view()
        self.state_pub.publish(RobotState(
            id=v.id, x=float(v.x), y=float(v.y), battery=float(v.battery), state=v.state,
            workload=v.workload, current_task_id=v.current_task_id, is_active=v.is_active,
            vx=float(self.model.vx), vy=float(self.model.vy), carrying=v.carrying,
            eta=float(v.eta), progress=float(v.progress), task_kind=v.task_kind,
            queued_task_id=v.queued_task_id, true_drain=float(self.model.drain_factor),
            ef_type=v.ef_type, part_type=v.part_type,
            arm_ext=float(v.arm_ext), arm_angle=float(v.arm_angle),
            shelf_tier=int(v.shelf_tier),
            strategy=v.strategy, thought=v.thought,
            return_reserve=float(v.return_reserve),
            handoffs_triggered=int(v.handoffs_triggered),
            pack_voltage=float(v.pack_voltage),
            pack_current=float(v.pack_current),
            pack_temp=float(v.pack_temp),
            soh=float(v.soh),
            wh_used=float(v.wh_used),
            regen_wh=float(v.regen_wh),
            wheel_regen_wh=float(v.wheel_regen_wh),
            mast_regen_wh=float(v.mast_regen_wh),
            charge_phase=v.charge_phase))


def main(args=None):
    rclpy.init(args=args)
    node = RobotNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


def main_worker(args=None):
    """Multi-node ROS 2 executor hosting a batch of independent RobotNode instances
    in one Python process (keeps `/robot_1..N` as real DDS nodes with tiny RAM/CPU)."""
    rclpy.init(args=args)
    loader = Node('fleet_loader')
    loader.declare_parameter('robots_json', '[]')
    cfg, bases = load_config(loader)
    specs = json.loads(str(loader.get_parameter('robots_json').value) or '[]')
    base_xy = [c for b in bases for c in b]
    loader.destroy_node()

    mode = int(round(cfg.warehouse_layout))
    shared_wh = WarehouseMap(
        cfg.map_width, cfg.map_height, cfg.robot_radius,
        structured=(mode > 0), mode=mode,
        one_way=(cfg.one_way_aisles > 0))

    executor = SingleThreadedExecutor()
    nodes = []
    from dataclasses import asdict
    cfg_dict = asdict(cfg)
    for sp in specs:
        rid = int(sp['id'])
        overrides = [
            Parameter('robot_id', Parameter.Type.INTEGER, rid),
            Parameter('start_x', Parameter.Type.DOUBLE, float(sp['x'])),
            Parameter('start_y', Parameter.Type.DOUBLE, float(sp['y'])),
            Parameter('ef_type', Parameter.Type.STRING, str(sp.get('ef', 'any'))),
            Parameter('initial_soc', Parameter.Type.DOUBLE, float(sp.get('soc', 100.0))),
            Parameter('base_xy', Parameter.Type.DOUBLE_ARRAY, base_xy),
        ] + [Parameter(k, Parameter.Type.DOUBLE, float(v)) for k, v in cfg_dict.items()]
        rn = RobotNode(
            node_name=f'robot_{rid}',
            parameter_overrides=overrides,
            shared_warehouse=shared_wh,
            use_global_arguments=False)
        nodes.append(rn)
        executor.add_node(rn)

    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        for rn in nodes:
            rn.destroy_node()
        rclpy.shutdown()
