#!/usr/bin/env python3
"""Reproducible multi-seed empirical evaluation for the IEEE conference paper.

Evaluates 4 swarm allocation & BMS policies on the 1800x1000 30-AMR heterogeneous
warehouse (`FORK`, `GRIP`, `VISN`) across N=5 random seeds (360s simulated time each):
  1. Battery-Blind Greedy (Unsafe baseline)
  2. Fixed 20% Reserve (Static threshold baseline)
  3. Parametric Bayesian Gaussian (Normal-Normal chance constraint, no BMS/grid/Kiva)
  4. Proposed Full System (Split Conformal + Censored Residuals + 16S LiFePO4 BMS +
     First-Principles Regen + 52kW Hub Microgrid Cap + Anti-Herd + Kiva One-Way)
"""
import math
import os
import random
import statistics
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src', 'battery_swarm'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from battery_swarm.core.allocator import Allocator, COMPLETED
from battery_swarm.core.config import SwarmConfig
from battery_swarm.core.energy import bay_point
from battery_swarm.core.factory import EF_FORK, EF_GRIPPER, EF_VISION, FACTORY_BASES, PARTS, ef_for_robot
from battery_swarm.core.robot_model import DEAD, RobotModel, TaskSpec
from battery_swarm.core.warehouse import WarehouseMap


def to_spec(t) -> TaskSpec:
    return TaskSpec(
        t.id, t.x, t.y, t.work_cost, t.priority, t.kind, t.dx, t.dy, t.work_time,
        ef_required=t.ef_required, part_type=t.part_type,
        shelf_tier=t.shelf_tier, rack_x=t.rack_x, rack_y=t.rack_y,
    )


def run_trial(policy: str, seed: int, duration_s: float = 360.0, dt: float = 0.2) -> dict:
    rng = random.Random(seed)
    base_kw = dict(
        warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
        energy_per_unit=0.018, speed=52.0, chargers_per_base=10.0,
        drain_variance=0.30, drain_noise=0.10, surprise_rate=0.22,
    )
    if policy == 'unaware':
        cfg = SwarmConfig(**base_kw, battery_aware=0.0, risk_epsilon=0.0, risk_method=0.0,
                          learn_drain=0.0, queue_ahead=0.0, relay_split=0.0, cc_cv_charge=1.0,
                          regen_eff=0.0, stagger_charge=0.0, peak_wave_discharge=0.0,
                          one_way_aisles=0.0, grid_power_kw=120.0)
    elif policy == 'fixed20':
        cfg = SwarmConfig(**base_kw, battery_aware=1.0, risk_epsilon=0.0, reserve=20.0,
                          risk_method=0.0, learn_drain=0.0, queue_ahead=1.0, relay_split=1.0,
                          cc_cv_charge=1.0, regen_eff=0.0, stagger_charge=0.0,
                          peak_wave_discharge=0.0, one_way_aisles=0.0, grid_power_kw=120.0)
    elif policy == 'gaussian':
        cfg = SwarmConfig(**base_kw, battery_aware=1.0, risk_epsilon=0.01, risk_method=0.0,
                          learn_drain=1.0, queue_ahead=1.0, relay_split=1.0, cc_cv_charge=1.0,
                          regen_eff=0.0, stagger_charge=0.0, peak_wave_discharge=0.0,
                          one_way_aisles=0.0, grid_power_kw=120.0)
    else:  # 'proposed'
        cfg = SwarmConfig(**base_kw, battery_aware=1.0, risk_epsilon=0.01, risk_method=1.0,
                          learn_drain=1.0, queue_ahead=1.0, relay_split=1.0, cc_cv_charge=1.0,
                          regen_eff=0.30, stagger_charge=1.0, peak_wave_discharge=1.0,
                          one_way_aisles=1.0, grid_power_kw=32.0)

    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2, one_way=(cfg.one_way_aisles > 0))
    alloc = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    robots = {}
    for i in range(1, 31):
        hub = FACTORY_BASES[(i - 1) % len(FACTORY_BASES)]
        slot = ((i - 1) // len(FACTORY_BASES)) + 1
        bx, by = bay_point(hub, slot, structured=True, factory_mode=True)
        init_soc = round(88.0 - ((i * 11) % 44), 1)
        rm = RobotModel(
            i, bx, by, cfg, FACTORY_BASES,
            drain_factor=1.0 + rng.uniform(0.0, cfg.drain_variance),
            rng=random.Random(seed * 100 + i),
            warehouse=wh, ef_type=ef_for_robot(i, 30),
        )
        rm.set_battery(init_soc)
        robots[i] = rm

    steps = int(duration_s / dt)
    peak_hub_kw = 0.0
    floor_violations = 0
    missions_finished_or_aborted = 0

    for step in range(steps):
        if step % 2 == 0:
            alloc.step_factory(dt * 2.0, allow_spawn=True, max_open=38)
            open_now = sum(1 for t in alloc.tasks.values() if t.status != COMPLETED)
            if open_now < 38 and rng.random() < 0.85 * dt * 2.0:
                fac = alloc.factory
                efs = (EF_FORK, EF_GRIPPER, EF_VISION)
                best_ef = rng.choice(efs)
                cands = [s for s in fac.slots.values() if PARTS.get(s.part_type, {}).get('ef') == best_ef]
                gold = [s for s in cands if s.abc_zone == 'A']
                sl = rng.choice(gold if (gold and rng.random() < 0.65) else cands)
                pi = PARTS[sl.part_type]
                ps = next((c for c in fac.cells if sl.part_type in c.inputs), fac.cells[0])
                alloc.add_task(
                    sl.pick_x, sl.pick_y, rng.randint(3, 5),
                    round(rng.uniform(*pi['work_energy']), 2),
                    kind='transport', drop=(ps.drop_x, ps.drop_y),
                    work_time=pi['load_s'] + pi['unload_s'],
                    ef_required=pi['ef'], part_type=sl.part_type,
                    shelf_tier=sl.tier, rack_x=sl.shelf_x, rack_y=sl.shelf_y,
                )

        for r in robots.values():
            alloc.update_robot(r.view())

        throttles, hub_stats = alloc.compute_grid_throttles()
        for h in hub_stats:
            peak_hub_kw = max(peak_hub_kw, h['kw'])
        pend_n = sum(1 for t in alloc.tasks.values() if t.status == 'Pending')
        for rid, rm in robots.items():
            rm.grid_throttle = throttles.get(rid, 1.0) if policy == 'proposed' else 1.0
            rm.urgent_wave_demand = (pend_n >= 4)

        assignments, _ = alloc.plan()
        for asg in assignments:
            for kind, tid, _, at in robots[asg.robot_id].assign(to_spec(asg.task)):
                alloc.on_released(asg.robot_id, tid, robots[asg.robot_id].battery, at)

        pos_map = {rid: (rm.x, rm.y) for rid, rm in robots.items()}
        for rid, rm in robots.items():
            others = [p for oid, p in pos_map.items() if oid != rid]
            for kind, tid, reason, at in rm.step(dt, others):
                missions_finished_or_aborted += 1
                if rm.battery < cfg.safety_floor:
                    floor_violations += 1
                if kind == 'completed':
                    alloc.on_completed(rid, tid)
                else:
                    alloc.on_released(rid, tid, rm.battery, at)

    bms = alloc.bms_summary()
    dead = sum(1 for r in robots.values() if r.state == DEAD)
    viol_pct = 100.0 * floor_violations / max(1, missions_finished_or_aborted)
    return {
        'completed': alloc.jobs_completed,
        'packed': alloc.factory.units_assembled if alloc.factory else 0,
        'dead': dead,
        'handoffs': alloc.handoff_count,
        'relays': alloc.relay_count,
        'backhauls': alloc.backhaul_count,
        'wh_per_order': bms['wh_per_order'],
        'regen_wh': bms['regen_wh'],
        'mast_wh': bms['mast_regen_wh'],
        'wheel_wh': bms['wheel_regen_wh'],
        'sweet_pct': bms['sweet_spot_pct'],
        'peak_hub_kw': peak_hub_kw,
        'viol_pct': viol_pct,
        'max_temp': bms['max_temp'],
    }


def main():
    seeds = (7, 13, 21, 34, 55)
    for pol in ('unaware', 'fixed20', 'gaussian', 'proposed'):
        runs = [run_trial(pol, s) for s in seeds]
        mean = lambda k: statistics.mean(x[k] for x in runs)
        sd = lambda k: statistics.stdev(x[k] for x in runs)
        print(
            f'{pol:10s} | done={mean("completed"):6.1f}±{sd("completed"):4.1f} '
            f'| dead={mean("dead"):4.2f} | viol={mean("viol_pct"):5.2f}% '
            f'| wh/ord={mean("wh_per_order"):6.1f} '
            f'| regen={mean("regen_wh"):5.1f}Wh (mast={mean("mast_wh"):4.1f}, whl={mean("wheel_wh"):4.1f}) '
            f'| peak_hub={mean("peak_hub_kw"):4.1f}kW | sweet={mean("sweet_pct"):4.1f}% '
            f'| bh={mean("backhauls"):4.1f} | rel={mean("relays"):4.1f}'
        )


if __name__ == '__main__':
    main()
