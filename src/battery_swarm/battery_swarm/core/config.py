"""Tunable constants shared by the allocator and every robot.

All energy values are battery percent; distances are map units.
"""
from dataclasses import dataclass

DEFAULT_BASES = ((100.0, 300.0), (500.0, 300.0), (900.0, 300.0))


@dataclass
class SwarmConfig:
    battery_max: float = 100.0
    energy_per_unit: float = 0.03     # battery % per map unit travelled
    reserve: float = 20.0             # allocator: battery that must remain after a mission
    safety_floor: float = 5.0         # robot: abort a task if it would end below this
    low_battery_return: float = 35.0  # idle robot below this goes to charge
    resume_charge: float = 80.0       # charging robot rejoins the pool above this
    idle_charge_after: float = 10.0   # idle away from base this long (s) and below resume_charge -> go charge
    speed: float = 40.0               # map units / second
    charge_rate: float = 5.0          # battery % / second at a base
    work_duration: float = 2.0        # seconds of work for a task that doesn't state its own
    loaded_drain: float = 1.35        # travel while loaded costs this x the empty rate
    drain_variance: float = 0.3       # a robot's real drain is 1.0..1+variance x the estimate
    drain_noise: float = 0.1          # per-mission random drain change (std-dev, x1.0): payload/terrain
    surprise_rate: float = 0.0        # >0 in factory mode: chance of mid-mission payload/voltage anomaly
    risk_epsilon: float = 0.01        # allocator: accepted chance a mission ends below safety_floor;
                                      # 0 = legacy fixed `reserve` rule instead
    risk_method: float = 0.0          # 0: Bayesian Gaussian quantile; 1: Split Conformal + censored residuals
    dock_allowance: float = 100.0     # map units of manoeuvring budgeted to dock at a busy base
    learn_drain: float = 1.0          # 1: learn each robot's drain online and use it in the risk gate
    relay_split: float = 1.0          # 1: a transport too long for one robot is split into relay legs
    queue_ahead: float = 1.0          # 1: a busy robot may claim one next task (bids by finish time)
    battery_aware: float = 1.0        # 1: enforce battery eligibility gate; 0: greedy battery-unaware mode
    warehouse_layout: float = 0.0     # 0: open field, 1: 1000x600 warehouse, 2: 1800x1000 smart factory
    one_way_aisles: float = 0.0       # 1: Kiva-style alternating one-way vertical rack aisles
    chargers_per_base: float = 12.0   # active fast-charging stalls per hub
    cc_cv_charge: float = 0.0         # 1: CC-CV taper above 80% SoC
    pack_capacity_wh: float = 1500.0  # nominal 48V LiFePO4 pack energy (Wh) at 100% SoH
    regen_eff: float = 0.0            # >0 (e.g. 0.28): regenerative braking & mast-lowering recovery
    thermal_limit: float = 42.0       # pack °C above which BMS triggers active thermal derating
    ambient_temp: float = 24.0        # warehouse ambient temperature (°C)
    grid_power_kw: float = 72.0       # max shared kW transformer cap per charging hub
    stagger_charge: float = 0.0       # 1: anti-herd staggered charging thresholds across fleet
    peak_wave_discharge: float = 0.0  # 1: allow early opportunity undocking (>=64% SoC) during surges
    energy_weight: float = 5.0        # bid cost per battery % a mission consumes
    workload_weight: float = 10.0     # bid cost per task a robot already completed
    retry_gain: float = 10.0          # a robot that gave a task back needs this much more battery to retry it
    detour_factor: float = 1.25       # robot-side margin for detours around other robots
    robot_radius: float = 13.0        # physical footprint; two robots keep >= 2x this apart
    clearance_margin: float = 1.3     # keep this x (2 x radius) from others; absorbs comms latency
    avoid_radius: float = 70.0        # neighbours closer than this steer a robot away
    map_width: float = 1000.0
    map_height: float = 600.0
