#!/bin/bash
set -e
source /opt/ros/humble/setup.bash
source /ws/install/setup.bash
if [ "$1" = "ros2" ] && [ "$2" = "launch" ]; then
  exec "$@" robots:=${ROBOTS:-30} port:=${PORT:-8080} sim_speed:=${SIM_SPEED:-1}
fi
exec "$@"
