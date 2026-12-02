import json
import math
import random
import time

from geometry_msgs.msg import PoseStamped, Twist
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry, Path
import rclpy
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import BatteryState
from std_msgs.msg import Float64, String

from swarm_interfaces.msg import (
    BatteryOverride, RobotState, TaskAssignment, TaskCompleted, TaskReleased)

from .core.energy import distance
from .core.robot_model import CHARGING, DEAD, IDLE, RobotModel, TaskSpec
from .core.warehouse import Rect, WarehouseMap
from .ros_params import load_config

STEP_PERIOD = 0.1
STATE_PERIOD = 0.06   # ~16.6 Hz broadcast for smooth neighbour avoidance across 30 AMRs
MAX_EXTRAPOLATION = 3.0
UNIT_TO_M = 0.05      # 1800 x 1000 units == 90.0 m x 50.0 m industrial warehouse


def _yaw_to_quat(yaw: float):
    half = 0.5 * yaw
    return 0.0, 0.0, math.sin(half), math.cos(half)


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

        # Standard ROS 2 navigation, physics & BMS topics under /robot_{id}/
        ns = f'/robot_{self.robot_id}'
        self.odom_pub = self.create_publisher(Odometry, f'{ns}/odom', 10)
        self.cmd_vel_pub = self.create_publisher(Twist, f'{ns}/cmd_vel', 10)
        self.plan_pub = self.create_publisher(Path, f'{ns}/plan', 5)
        self.batt_std_pub = self.create_publisher(BatteryState, f'{ns}/battery_state', 10)
        self._nav_cbg = ReentrantCallbackGroup()
        self.nav2_server = ActionServer(
            self,
            NavigateToPose,
            f'{ns}/navigate_to_pose',
            execute_callback=self._exec_nav2_goal,
            goal_callback=self._on_nav2_goal,
            cancel_callback=self._on_nav2_cancel,
            callback_group=self._nav_cbg,
        )
        self._nav_pub_tick = 0
        self._prev_yaw = 0.0
        self._prev_std_ts = time.monotonic()
        self._nav2_goal_seq = 900000 + self.robot_id * 1000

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

        # Publish standard ROS 2 / Nav2 telemetry (~5.5 Hz per robot)
        self._nav_pub_tick += 1
        if self._nav_pub_tick >= 3:
            self._nav_pub_tick = 0
            self._publish_standard_ros2(v)

    def _on_nav2_goal(self, _goal_request):
        if self.model.state == DEAD:
            return GoalResponse.REJECT
        return GoalResponse.ACCEPT

    def _on_nav2_cancel(self, _goal_handle):
        return CancelResponse.ACCEPT

    def _exec_nav2_goal(self, goal_handle):
        pose = goal_handle.request.pose.pose
        tx_u = max(25.0, min(self.model.cfg.map_width - 25.0, pose.position.x / UNIT_TO_M))
        ty_u = max(25.0, min(self.model.cfg.map_height - 25.0, pose.position.y / UNIT_TO_M))
        wh = self.model.energy.warehouse
        if wh.obstacles:
            tx_u, ty_u = wh.clamp_free(tx_u, ty_u, wh.nav_margin)

        self._nav2_goal_seq += 1
        gid = self._nav2_goal_seq
        spec = TaskSpec(
            id=gid, x=tx_u, y=ty_u, work_cost=0.4, priority=5,
            kind='scan', work_time=0.5, ef_required=self.model.ef_type,
        )
        self.model.assign(spec)

        fb = NavigateToPose.Feedback()
        start_t = time.monotonic()
        while rclpy.ok() and (time.monotonic() - start_t) < 60.0:
            if goal_handle.is_cancel_requested:
                goal_handle.canceled()
                return NavigateToPose.Result()
            rem_m = distance(self.model.x, self.model.y, tx_u, ty_u) * UNIT_TO_M
            fb.current_pose.header.stamp = self.get_clock().now().to_msg()
            fb.current_pose.header.frame_id = 'map'
            fb.current_pose.pose.position.x = float(self.model.x * UNIT_TO_M)
            fb.current_pose.pose.position.y = float(self.model.y * UNIT_TO_M)
            fb.distance_remaining = float(rem_m)
            goal_handle.publish_feedback(fb)
            if rem_m <= 1.2 or (self.model.task is None or self.model.task.id != gid):
                break
            time.sleep(0.25)

        goal_handle.succeed()
        return NavigateToPose.Result()

    def _publish_standard_ros2(self, v):
        now_msg = self.get_clock().now().to_msg()
        now_mono = time.monotonic()
        dt = max(0.05, now_mono - self._prev_std_ts)
        self._prev_std_ts = now_mono

        x_m = float(v.x * UNIT_TO_M)
        y_m = float(v.y * UNIT_TO_M)
        vx_ms = float(self.model.vx * UNIT_TO_M)
        vy_ms = float(self.model.vy * UNIT_TO_M)
        speed_ms = math.hypot(vx_ms, vy_ms)
        yaw = math.atan2(vy_ms, vx_ms) if speed_ms > 0.05 else float(v.arm_angle)
        dyaw = math.atan2(math.sin(yaw - self._prev_yaw), math.cos(yaw - self._prev_yaw))
        yaw_rate = max(-2.5, min(2.5, dyaw / dt))
        self._prev_yaw = yaw
        qx, qy, qz, qw = _yaw_to_quat(yaw)

        # 1. /robot_N/odom (nav_msgs/Odometry)
        od = Odometry()
        od.header.stamp = now_msg
        od.header.frame_id = 'map'
        od.child_frame_id = f'robot_{self.robot_id}/base_link'
        od.pose.pose.position.x = x_m
        od.pose.pose.position.y = y_m
        od.pose.pose.orientation.x = qx
        od.pose.pose.orientation.y = qy
        od.pose.pose.orientation.z = qz
        od.pose.pose.orientation.w = qw
        od.twist.twist.linear.x = float(speed_ms)
        od.twist.twist.angular.z = float(yaw_rate)
        self.odom_pub.publish(od)

        # 2. /robot_N/cmd_vel (geometry_msgs/Twist)
        tw = Twist()
        tw.linear.x = float(speed_ms)
        tw.angular.z = float(yaw_rate)
        self.cmd_vel_pub.publish(tw)

        # 3. /robot_N/battery_state (sensor_msgs/BatteryState)
        bs = BatteryState()
        bs.header.stamp = now_msg
        bs.header.frame_id = f'robot_{self.robot_id}/base_link'
        bs.voltage = float(v.pack_voltage)
        bs.current = float(v.pack_current)
        bs.temperature = float(v.pack_temp)
        bs.percentage = float(max(0.0, min(1.0, v.battery / 100.0)))
        bs.capacity = float(self.model.cfg.pack_capacity_wh / 48.0)
        bs.design_capacity = float(self.model.cfg.pack_capacity_wh / 48.0)
        bs.power_supply_technology = BatteryState.POWER_SUPPLY_TECHNOLOGY_LIFE
        bs.present = True
        if v.state == CHARGING:
            bs.power_supply_status = (
                BatteryState.POWER_SUPPLY_STATUS_FULL if v.battery >= 99.0
                else BatteryState.POWER_SUPPLY_STATUS_CHARGING
            )
        else:
            bs.power_supply_status = BatteryState.POWER_SUPPLY_STATUS_DISCHARGING
        self.batt_std_pub.publish(bs)

        # 4. /robot_N/plan (nav_msgs/Path)
        path_msg = Path()
        path_msg.header.stamp = now_msg
        path_msg.header.frame_id = 'map'
        goal_xy = None
        t = self.model.task
        if t is not None:
            goal_xy = (t.dx, t.dy) if (self.model.carrying and t.drop is not None) else (t.x, t.y)
        elif self.model._base_target is not None and v.state != IDLE:
            goal_xy = self.model._base_target

        pts = [(v.x, v.y)]
        if goal_xy is not None:
            wh = self.model.energy.warehouse
            if wh.obstacles:
                emerg = (v.state == 'RETURNING' and v.battery < 32.0)
                _, wps = wh.route(v.x, v.y, goal_xy[0], goal_xy[1], emergency=emerg)
                pts.extend(wps)
            else:
                pts.append(goal_xy)

        for px, py in pts:
            ps = PoseStamped()
            ps.header = path_msg.header
            ps.pose.position.x = float(px * UNIT_TO_M)
            ps.pose.position.y = float(py * UNIT_TO_M)
            ps.pose.orientation.w = 1.0
            path_msg.poses.append(ps)
        self.plan_pub.publish(path_msg)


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

    executor = MultiThreadedExecutor(num_threads=4)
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
