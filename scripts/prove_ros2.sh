#!/bin/bash
set -e
source /opt/ros/humble/setup.bash
source /ws/install/setup.bash

echo "=== 1. Active ROS 2 Nodes ==="
ros2 node list | wc -l
ros2 node list | head -n 8

echo "=== 2. Standard ROS 2 / Nav2 Action Servers ==="
ros2 action list | head -n 6

echo "=== 3. Live ROS 2 Standard Topics & Interfaces ==="
ros2 topic list -t | grep -E "map|tf|odom|cmd_vel|plan|battery_state" | head -n 12

echo "=== 4. Live Sample Messages ==="
echo "--- /map (OccupancyGrid info) ---"
timeout 4 ros2 topic echo --once /map --field info || true
echo "--- /robot_1/odom (nav_msgs/Odometry) ---"
timeout 4 ros2 topic echo --once /robot_1/odom --field pose.pose.position || true
echo "--- /robot_1/cmd_vel (geometry_msgs/Twist) ---"
timeout 4 ros2 topic echo --once /robot_1/cmd_vel || true
echo "--- /robot_1/battery_state (sensor_msgs/BatteryState) ---"
timeout 4 ros2 topic echo --once /robot_1/battery_state || true
echo "--- /robot_1/plan (nav_msgs/Path frame_id) ---"
timeout 4 ros2 topic echo --once /robot_1/plan --field header || true
