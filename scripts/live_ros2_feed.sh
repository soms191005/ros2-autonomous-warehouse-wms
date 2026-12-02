#!/bin/bash
set -e
source /opt/ros/humble/setup.bash
source /ws/install/setup.bash

echo -e "\033[1;36m=== Live ROS 2 Humble DDS Feed (Fast-DDS · Background Swarm Active) ===\033[0m"
NODES=$(ros2 node list 2>/dev/null | wc -l | tr -d ' ')
ACTIONS=$(ros2 action list 2>/dev/null | wc -l | tr -d ' ')
echo -e "\033[0;32mConnected to ROS 2 graph:\033[0m ${NODES} active nodes · ${ACTIONS} Nav2 NavigateToPose action servers"
echo -e "\033[0;90mStreaming /rosout, /task_assignment, /task_released, /task_completed, /robot_1/odom, /cmd_vel, /battery_state, /tf (Ctrl+C to stop)...\033[0m\n"

python3 - <<'PY'
import sys
import time
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rcl_interfaces.msg import Log
from nav_msgs.msg import Odometry
from geometry_msgs.msg import Twist
from sensor_msgs.msg import BatteryState
from tf2_msgs.msg import TFMessage
from swarm_interfaces.msg import TaskAssignment, TaskReleased, TaskCompleted

C_RESET = '\033[0m'
C_TS = '\033[90m'
C_INFO = '\033[36m'
C_WARN = '\033[33m'
C_ERR = '\033[31m'
C_NODE = '\033[94m'
C_TOPIC = '\033[35m'


class LiveMonitor(Node):
    def __init__(self):
        super().__init__('live_ros2_monitor')
        self.last = {}
        self.create_subscription(Log, '/rosout', self.on_rosout, 50)
        self.create_subscription(TaskAssignment, '/task_assignment', self.on_assign, 30)
        self.create_subscription(TaskReleased, '/task_released', self.on_release, 30)
        self.create_subscription(TaskCompleted, '/task_completed', self.on_complete, 30)
        self.create_subscription(Odometry, '/robot_1/odom', self.on_odom, 10)
        self.create_subscription(Twist, '/robot_1/cmd_vel', self.on_cmd, 10)
        self.create_subscription(BatteryState, '/robot_1/battery_state', self.on_batt, 10)
        self.create_subscription(TFMessage, '/tf', self.on_tf, 10)

    def emit(self, lvl, node, topic, msg, key='', interval=0.0):
        now = time.monotonic()
        if key and interval > 0.0:
            if now - self.last.get(key, 0.0) < interval:
                return
            self.last[key] = now
        col = C_WARN if lvl == 'WARN' else C_ERR if lvl in ('ERROR', 'FATAL') else C_INFO
        ts = time.strftime('%H:%M:%S')
        print(f"{C_TS}{ts}{C_RESET} {col}[{lvl:4s}]{C_RESET} {C_NODE}[{node}]{C_RESET} {C_TOPIC}{topic}{C_RESET} {msg}", flush=True)

    def on_rosout(self, m):
        lvl = {20: 'INFO', 30: 'WARN', 40: 'ERROR', 50: 'FATAL'}.get(m.level)
        if not lvl or not m.msg or m.name == 'live_ros2_monitor':
            return
        self.emit(lvl, '/' + m.name.lstrip('/'), '/rosout', m.msg)

    def on_assign(self, m):
        self.emit('INFO', '/allocator', '/task_assignment',
                  f'assign T{m.task_id} -> /robot_{m.robot_id} ({m.part_type or m.kind}, prio={m.priority})',
                  '/task_assignment', 0.6)

    def on_release(self, m):
        self.emit('WARN', f'/robot_{m.robot_id}', '/task_released',
                  f'release T{m.task_id} reason={m.reason} batt={m.battery:.1f}% pos=({m.x:.0f},{m.y:.0f}) -> HANDOFF_WAIT')

    def on_complete(self, m):
        self.emit('INFO', f'/robot_{m.robot_id}', '/task_completed',
                  f'completed T{m.task_id}', '/task_completed', 0.8)

    def on_odom(self, m):
        p = m.pose.pose.position
        self.emit('INFO', '/robot_1', '/robot_1/odom',
                  f'frame={m.header.frame_id} pos=({p.x:.2f}m, {p.y:.2f}m) v={m.twist.twist.linear.x:.2f}m/s',
                  '/robot_1/odom', 1.2)

    def on_cmd(self, m):
        self.emit('INFO', '/robot_1', '/robot_1/cmd_vel',
                  f'linear.x={m.linear.x:.2f} m/s angular.z={m.angular.z:.2f} rad/s',
                  '/robot_1/cmd_vel', 1.8)

    def on_batt(self, m):
        self.emit('INFO', '/robot_1', '/robot_1/battery_state',
                  f'{m.voltage:.2f}V {m.current:+.1f}A {m.percentage*100:.0f}% {m.temperature:.1f}°C',
                  '/robot_1/battery_state', 1.5)

    def on_tf(self, m):
        if m.transforms:
            t0 = m.transforms[0]
            self.emit('INFO', '/allocator', '/tf',
                      f'{len(m.transforms)} frames (map -> {t0.child_frame_id} @ {t0.transform.translation.x:.1f}m, {t0.transform.translation.y:.1f}m)',
                      '/tf', 3.0)


rclpy.init()
node = LiveMonitor()
try:
    rclpy.spin(node)
except (KeyboardInterrupt, ExternalShutdownException):
    pass
finally:
    try:
        node.destroy_node()
    except Exception:
        pass
    if rclpy.ok():
        rclpy.shutdown()
PY
