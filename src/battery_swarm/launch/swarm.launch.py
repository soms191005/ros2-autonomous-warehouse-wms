import json
import math
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from battery_swarm.core.config import DEFAULT_BASES
from battery_swarm.core.energy import bay_point
from battery_swarm.core.factory import FACTORY_BASES, ef_for_robot
from battery_swarm.core.warehouse import WAREHOUSE_BASES


def _build(context, *_):
    n = int(LaunchConfiguration('robots').perform(context))
    port = int(LaunchConfiguration('port').perform(context))
    auto = LaunchConfiguration('auto_gen').perform(context).lower() == 'true'
    rate = float(LaunchConfiguration('auto_gen_rate').perform(context))
    speed = float(LaunchConfiguration('sim_speed').perform(context))
    wh_layout = float(LaunchConfiguration('warehouse_layout').perform(context))
    mode = int(round(wh_layout))

    if mode >= 2:
        bases = FACTORY_BASES
        map_w, map_h = 1800.0, 1000.0
        # Scaled energy_per_unit so 1800x1000 plant distances match realistic AMR range (~1500-2200u per charge)
        energy_u = 0.018
        speed_u = 52.0
    elif mode == 1:
        bases = WAREHOUSE_BASES
        map_w, map_h = 1000.0, 600.0
        energy_u = 0.03
        speed_u = 40.0
    else:
        bases = DEFAULT_BASES
        map_w, map_h = 1000.0, 600.0
        energy_u = 0.03
        speed_u = 40.0

    base_xy = [c for b in bases for c in b]
    common = {
        'base_xy': base_xy,
        'warehouse_layout': float(mode),
        'map_width': map_w,
        'map_height': map_h,
        'energy_per_unit': energy_u,
        'speed': speed_u,
        'chargers_per_base': 10.0 if mode >= 2 else (8.0 if mode > 0 else 12.0),
        'cc_cv_charge': 1.0 if mode > 0 else 0.0,
        'risk_method': 1.0 if mode >= 2 else 0.0,
        'one_way_aisles': 1.0 if mode >= 2 else 0.0,
        'surprise_rate': 0.22 if mode >= 2 else 0.0,
        'regen_eff': 0.30 if mode >= 2 else 0.0,
        'stagger_charge': 1.0 if mode >= 2 else 0.0,
        'peak_wave_discharge': 1.0 if mode >= 2 else 0.0,
        'grid_power_kw': 52.0 if mode >= 2 else 72.0,
    }

    nodes = [
        Node(package='battery_swarm', executable='allocator_node', name='allocator',
             output='screen',
             parameters=[common, {'auto_gen': auto, 'auto_gen_rate': rate}]),
        Node(package='battery_swarm', executable='dashboard_node', name='dashboard',
             output='screen',
             parameters=[common, {'port': port, 'sim_speed': speed}]),
    ]

    # Build robot specs & group into multi-node ROS 2 executor workers (10 AMRs per worker)
    all_specs = []
    for i in range(n):
        hub = bases[i % len(bases)]
        slot = (i // len(bases)) + 1
        bx, by = bay_point(
            hub, slot if mode > 0 else (i + 1),
            structured=(mode > 0), factory_mode=(mode >= 2))
        ef = ef_for_robot(i + 1, n) if mode >= 2 else 'any'
        init_soc = round(100.0 - ((i * 7) % 24), 1) if mode >= 2 else 100.0
        all_specs.append({'id': i + 1, 'x': round(bx, 2), 'y': round(by, 2), 'ef': ef, 'soc': init_soc})

    batch_size = 10
    num_workers = math.ceil(len(all_specs) / batch_size)
    for w_idx in range(num_workers):
        chunk = all_specs[w_idx * batch_size : (w_idx + 1) * batch_size]
        nodes.append(Node(
            package='battery_swarm', executable='fleet_worker',
            name=f'fleet_worker_{w_idx + 1}',
            output='log',
            parameters=[common, {'robots_json': json.dumps(chunk)}]))

    return nodes


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('robots', default_value='30'),
        DeclareLaunchArgument('port', default_value='8080'),
        DeclareLaunchArgument('auto_gen', default_value='true'),
        DeclareLaunchArgument('auto_gen_rate', default_value='0.95'),
        DeclareLaunchArgument('sim_speed', default_value='1.0'),
        DeclareLaunchArgument('warehouse_layout', default_value='2.0'),
        OpaqueFunction(function=_build),
    ])
