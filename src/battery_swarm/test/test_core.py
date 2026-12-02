import math
import random

from battery_swarm.core.allocator import Allocator, PENDING, ASSIGNED, COMPLETED, INFEASIBLE
from battery_swarm.core.config import SwarmConfig, DEFAULT_BASES
from battery_swarm.core.energy import EnergyModel, bay_point
from battery_swarm.core.robot_model import (
    RobotModel, TaskSpec, IDLE, EXECUTING, WORKING, CARRYING, RETURNING, CHARGING, DEAD)
from battery_swarm.core.tasks import KINDS, PICK, TRANSPORT, SCAN, RESTOCK, random_task


def spec_of(t):
    """What the allocator sends a robot (mirrors the TaskAssignment message)."""
    return TaskSpec(t.id, t.x, t.y, t.work_cost, t.priority, t.kind, t.dx, t.dy, t.work_time)

CFG = SwarmConfig()
BASES = DEFAULT_BASES


def run(robot, seconds, dt=0.1):
    events = []
    for _ in range(int(seconds / dt)):
        events += robot.step(dt)
    return events


# --- energy --------------------------------------------------------------

def test_mission_energy_includes_return_trip():
    em = EnergyModel(CFG, BASES)
    # robot sits on base (100,300); task 200 units away; nearest base to task is (100,300)? no -> (500,300) is 300 away
    need = em.mission_energy(100, 300, 300, 300, work_cost=4.0)
    assert abs(need - (200 * 0.03 + 4.0 + 200 * 0.03)) < 1e-9


def test_unserviceable_task_detected():
    em = EnergyModel(CFG, BASES)
    assert em.is_serviceable(300, 300, 5.0)
    assert not em.is_serviceable(300, 300, 90.0)  # work alone blows the budget


# --- single robot --------------------------------------------------------

def test_robot_completes_affordable_task():
    r = RobotModel(1, 100, 300, CFG, BASES)
    assert r.assign(TaskSpec(1, 200, 300, 4.0)) == []
    ev = run(r, 20)
    assert ('completed', 1, '', None) in ev
    assert r.workload == 1 and r.state in (IDLE, RETURNING)


def test_robot_refuses_task_it_cannot_afford():
    r = RobotModel(1, 100, 300, CFG, BASES)
    r.set_battery(8.0)
    ev = r.assign(TaskSpec(1, 400, 300, 4.0))
    assert ev == [('released', 1, 'insufficient_battery', None)]
    assert r.state == IDLE and r.task is None


def test_robot_aborts_midway_and_returns_to_charge():
    r = RobotModel(1, 100, 300, CFG, BASES)
    r.assign(TaskSpec(7, 400, 100, 4.0))
    run(r, 2)
    r.set_battery(6.0)               # battery suddenly low mid-task
    ev = r.step(0.1)
    assert ev == [('released', 7, 'low_battery', None)]
    assert r.state == RETURNING
    run(r, 30)
    assert r.state in (CHARGING, IDLE)
    assert r.battery > 6.0


def test_robot_recharges_and_rejoins_pool():
    r = RobotModel(1, 100, 300, CFG, BASES)
    r.set_battery(10.0)
    r.state = CHARGING
    run(r, 20)
    assert r.state == IDLE and r.battery >= CFG.resume_charge


def test_idle_low_battery_robot_heads_home():
    r = RobotModel(1, 300, 200, CFG, BASES)
    r.set_battery(30.0)
    r.step(0.1)
    assert r.state == RETURNING


def test_stranded_robot_dies():
    r = RobotModel(1, 300, 200, CFG, BASES)
    r.set_battery(0.2)
    r.state = RETURNING
    r._base_target = (500, 300)
    run(r, 5)
    assert r.state == DEAD


# --- allocator -----------------------------------------------------------

def _alloc_with(robots):
    a = Allocator(CFG, BASES)
    for rv in robots:
        a.update_robot(rv)
    return a


def test_low_battery_robot_is_skipped_for_farther_charged_one():
    near = RobotModel(1, 110, 300, CFG, BASES); near.set_battery(25.0)
    far = RobotModel(2, 500, 300, CFG, BASES)
    a = _alloc_with([near.view(), far.view()])
    a.add_task(300, 300, 1, 4.0)
    assignments, _ = a.plan()
    assert [x.robot_id for x in assignments] == [2]


def test_task_deferred_when_nobody_has_battery():
    a = _alloc_with([RobotModel(1, 100, 300, CFG, BASES).view()])
    a.robots[1].battery = 22.0
    t = a.add_task(300, 300, 1, 4.0)
    assignments, events = a.plan()
    assert assignments == [] and t.status == PENDING and t.deferred
    assert events[0][0] == 'deferred'


def test_unserviceable_task_marked_infeasible():
    a = _alloc_with([RobotModel(1, 100, 300, CFG, BASES).view()])
    t = a.add_task(300, 300, 1, 95.0)
    a.plan()
    assert t.status == INFEASIBLE


def test_released_task_is_reassigned_to_other_robot():
    r1 = RobotModel(1, 100, 300, CFG, BASES)
    r2 = RobotModel(2, 500, 300, CFG, BASES)
    a = _alloc_with([r1.view(), r2.view()])
    t = a.add_task(150, 300, 1, 4.0)
    first, _ = a.plan()
    assert first[0].robot_id == 1
    a.on_released(1, t.id)
    assert t.status == PENDING and a.handoff_count == 1
    second, _ = a.plan()
    assert second[0].robot_id == 2 and t.status == ASSIGNED


def test_robot_that_refused_is_not_offered_same_task_again():
    r1 = RobotModel(1, 100, 300, CFG, BASES, drain_factor=4.0)
    r1.set_battery(60.0)
    a = _alloc_with([r1.view()])
    t = a.add_task(400, 300, 1, 4.0)
    for _ in range(5):
        for asg in a.plan()[0]:
            for _k, tid, _r, _at in r1.assign(TaskSpec(t.id, t.x, t.y, t.work_cost)):
                a.on_released(1, tid, r1.battery)
        a.update_robot(r1.view())
    assert a.handoff_count == 1          # not a refuse/re-offer loop
    r1.set_battery(100.0)                # fully charged: eligible again
    a.update_robot(r1.view())
    assert a.plan()[0][0].robot_id == 1


# --- headless swarm ------------------------------------------------------

def simulate(n_robots=18, seconds=400, seed=3, dt=0.1, cfg=None):
    CFG = cfg or globals()['CFG']
    rng = random.Random(seed)
    robots = {}
    for i in range(1, n_robots + 1):
        bx, by = bay_point(BASES[(i - 1) % len(BASES)], i)
        robots[i] = RobotModel(i, bx, by, CFG, BASES,
                               drain_factor=1 + rng.uniform(0, CFG.drain_variance))
    alloc = Allocator(CFG, BASES)
    stats = {'released': 0, 'completed': 0, 'dead': 0, 'min_gap': float('inf')}
    for step in range(int(seconds / dt)):
        if step % 5 == 0 and rng.random() < 0.6:
            alloc.add_task(**random_task(rng))
        for r in robots.values():
            alloc.update_robot(r.view())
        for a in alloc.plan()[0]:
            for kind, tid, _, at in robots[a.robot_id].assign(spec_of(a.task)):
                alloc.on_released(a.robot_id, tid, robots[a.robot_id].battery, at); stats['released'] += 1
        for r in robots.values():
            others = [(o.x, o.y) for o in robots.values() if o is not r]
            for kind, tid, reason, at in r.step(dt, others):
                if kind == 'completed':
                    alloc.on_completed(r.id, tid); stats['completed'] += 1
                else:
                    alloc.on_released(r.id, tid, r.battery, at); stats['released'] += 1
        if step % 5 == 0:
            rs = list(robots.values())
            for i in range(len(rs)):
                for j in range(i + 1, len(rs)):
                    stats['min_gap'] = min(stats['min_gap'], math.hypot(rs[i].x - rs[j].x, rs[i].y - rs[j].y))
    stats['dead'] = sum(r.state == DEAD for r in robots.values())
    return stats, alloc


def test_swarm_of_18_completes_work_without_losing_robots():
    stats, alloc = simulate()
    assert stats['completed'] > 50
    assert stats['dead'] == 0
    done = [t for t in alloc.tasks.values() if t.status == COMPLETED]
    assert len(done) == stats['completed']


def test_low_battery_handoff_happens_and_task_still_gets_done():
    # Handoff mechanism under the original conditions: legacy fixed-reserve gate (optimistic
    # enough that robots really do give tasks back), no mission noise, no idle top-up.
    harsh = SwarmConfig(energy_per_unit=0.06, charge_rate=2.0, drain_variance=0.5,
                        risk_epsilon=0.0, drain_noise=0.0, idle_charge_after=1e9)
    stats, alloc = simulate(seed=1, seconds=300, cfg=harsh)
    handed_off_and_done = [t for t in alloc.tasks.values()
                           if t.handoffs > 0 and t.status == COMPLETED]
    assert alloc.handoff_count > 0
    assert handed_off_and_done, 'a task given back by one robot was finished by another'
    assert stats['dead'] == 0


# --- collision avoidance ---------------------------------------------------

def test_bays_are_far_enough_apart_for_every_robot_id():
    pts = [bay_point((500, 300), i) for i in range(1, 41)]
    gap = min(math.dist(pts[i], pts[j]) for i in range(len(pts)) for j in range(i + 1, len(pts)))
    assert gap >= 2 * CFG.robot_radius + 8


def _two_robot_crossing(start_a, goal_a, start_b, goal_b, seconds=40):
    a = RobotModel(1, *start_a, CFG, BASES); b = RobotModel(2, *start_b, CFG, BASES)
    a.task = TaskSpec(1, *goal_a, 1.0); a.state = EXECUTING
    b.task = TaskSpec(2, *goal_b, 1.0); b.state = EXECUTING
    gap = float('inf')
    for _ in range(int(seconds / 0.1)):
        a.step(0.1, [(b.x, b.y)]); b.step(0.1, [(a.x, a.y)])
        gap = min(gap, math.hypot(a.x - b.x, a.y - b.y))
    return a, b, gap


def test_head_on_robots_pass_each_other_without_overlap():
    a, b, gap = _two_robot_crossing((100, 300), (700, 300), (700, 300), (100, 300))
    assert gap >= 2 * CFG.robot_radius - 1e-6
    assert a.workload == 1 and b.workload == 1      # both still finished

def test_crossing_paths_do_not_overlap():
    _, _, gap = _two_robot_crossing((100, 100), (700, 500), (100, 500), (700, 100))
    assert gap >= 2 * CFG.robot_radius - 1e-6


def test_task_on_top_of_parked_robot_is_still_reachable():
    parked = RobotModel(2, 400, 300, CFG, BASES)
    r = RobotModel(1, 100, 300, CFG, BASES)
    r.assign(TaskSpec(1, 400, 300, 3.0))
    for _ in range(600):
        r.step(0.1, [(parked.x, parked.y)])
    assert r.workload == 1


def test_swarm_never_overlaps():
    stats, _ = simulate(seconds=300, seed=2)
    assert stats['min_gap'] >= 2 * CFG.robot_radius - 1e-6


# --- exact positions ---------------------------------------------------------

def test_robot_works_exactly_on_the_task_point_when_unobstructed():
    r = RobotModel(1, *bay_point(BASES[0], 1), CFG, BASES, drain_factor=1.0)
    r.assign(TaskSpec(1, 400.0, 100.0, 5.0, 3))
    for _ in range(3000):
        r.step(0.1, [])
        if r.state == WORKING:
            break
    assert r.state == WORKING
    assert math.hypot(r.x - 400.0, r.y - 100.0) <= 2.0


def test_charging_robot_sits_exactly_in_a_bay():
    r = RobotModel(7, 500.0, 120.0, CFG, BASES, drain_factor=1.0)
    r.battery = 20.0
    for _ in range(4000):
        r.step(0.1, [])
        if r.state == CHARGING:
            break
    bays = [bay_point(BASES[1], i) for i in range(1, 21)]
    assert r.state == CHARGING
    assert min(math.hypot(r.x - bx, r.y - by) for bx, by in bays) <= 2.0


def test_robot_whose_inner_bay_is_walled_in_docks_at_a_free_bay():
    """Regression: inner spiral bays are enclosed by robots charging in the outer ones
    (bays are 34 apart; passing between two parked robots needs 52). A returning robot
    used to circle the pad until its battery ran out."""
    parked = [bay_point(BASES[1], i) for i in range(4, 16)]          # outer ring occupied
    r = RobotModel(3, 600.0, 160.0, SwarmConfig(drain_noise=0.0), BASES, drain_factor=1.0)
    r.battery = 25.0
    r._start_return()
    for _ in range(600):
        r.step(0.1, parked)
        if r.state == CHARGING:
            break
    assert r.state == CHARGING and r.battery > 15.0                   # got in, without a long detour
    assert all(math.hypot(r.x - px, r.y - py) >= 2 * CFG.robot_radius - 1e-6 for px, py in parked)


# --- chance-constrained eligibility ------------------------------------------

def test_chance_margin_grows_with_the_mission():
    em = EnergyModel(CFG, BASES)                 # risk_epsilon = 0.01 by default
    legacy = EnergyModel(SwarmConfig(risk_epsilon=0.0), BASES)
    # short mission: fixed 20 % reserve refuses a 26 % robot, the risk rule accepts it
    assert not legacy.affordable(26.0, 10.0)
    assert em.affordable(26.0, 10.0)
    # long mission: fixed reserve accepts a 75 % robot, the risk rule wants more margin
    assert legacy.affordable(75.0, 50.0)
    assert not em.affordable(75.0, 50.0)


def test_smaller_risk_means_bigger_margin():
    needs = [EnergyModel(SwarmConfig(risk_epsilon=e), BASES).planned_need(20.0)
             for e in (0.2, 0.05, 0.01, 0.001)]
    assert needs == sorted(needs) and needs[0] > 20.0


def test_zero_risk_epsilon_is_the_legacy_fixed_reserve():
    em = EnergyModel(SwarmConfig(risk_epsilon=0.0), BASES)
    assert not em.chance_constrained
    assert em.affordable(40.0, 20.0) and not em.affordable(39.9, 20.0)


def test_robot_on_charger_with_empty_battery_charges_instead_of_dying():
    r = RobotModel(1, *bay_point(BASES[0], 1), CFG, BASES)
    r.state, r.battery = CHARGING, 0.0
    r.step(0.1)
    assert r.state == CHARGING and r.battery > 0


def test_idle_robot_away_from_base_tops_up_when_nobody_uses_it():
    r = RobotModel(1, 300, 120, CFG, BASES)
    r.set_battery(60.0)                          # above low_battery_return, below resume_charge
    run(r, CFG.idle_charge_after - 1)
    assert r.state == IDLE
    run(r, 2)
    assert r.state == RETURNING


def test_mission_noise_changes_real_drain_but_not_the_plan():
    r = RobotModel(1, 100, 300, SwarmConfig(drain_noise=0.2), BASES, rng=random.Random(5))
    assert r.assign(TaskSpec(1, 200, 300, 4.0)) == []
    assert r.mission_drain != 1.0
    quiet = RobotModel(1, 100, 300, SwarmConfig(drain_noise=0.0), BASES)
    quiet.assign(TaskSpec(1, 200, 300, 4.0))
    assert quiet.mission_drain == 1.0


def test_risk_rule_cuts_handoffs_without_losing_throughput_under_harsh_drain():
    harsh = dict(energy_per_unit=0.06, charge_rate=2.0, drain_variance=0.5)
    fixed = [simulate(seed=s, seconds=300, cfg=SwarmConfig(**harsh, risk_epsilon=0.0)) for s in (1, 2)]
    risky = [simulate(seed=s, seconds=300, cfg=SwarmConfig(**harsh)) for s in (1, 2)]
    ho = lambda runs: sum(a.handoff_count for _, a in runs)
    done = lambda runs: sum(st['completed'] for st, _ in runs)
    assert ho(risky) < ho(fixed) / 3
    assert done(risky) >= done(fixed)


# --- task kinds and transport ------------------------------------------------

def _transport(tid=1, pickup=(300.0, 300.0), drop=(600.0, 300.0), work=4.0):
    return TaskSpec(tid, *pickup, work, 3, TRANSPORT, *drop, KINDS[TRANSPORT].work_time)


def test_transport_mission_energy_includes_loaded_leg_and_return_from_dropoff():
    em = EnergyModel(SwarmConfig(loaded_drain=1.3), BASES)
    need = em.mission_energy(100, 300, 300, 300, 4.0, drop=(600, 300))
    # 200 to pickup + 4 work + 300 loaded (x1.3) + 100 from drop-off to base (500,300)
    assert abs(need - (200 * 0.03 + 4.0 + 300 * 0.03 * 1.3 + 100 * 0.03)) < 1e-9


def test_transport_goes_load_carry_unload_and_ends_at_dropoff():
    r = RobotModel(1, 100, 300, SwarmConfig(drain_noise=0.0), BASES)
    assert r.assign(_transport()) == []
    seen, ev = [], []
    for _ in range(600):
        ev += r.step(0.1)
        if not seen or seen[-1] != (r.state, r.phase):
            seen.append((r.state, r.phase))
        if ev:
            break
    assert ev == [('completed', 1, '', None)]
    assert seen[:4] == [(EXECUTING, ''), (WORKING, 'load'), (CARRYING, ''), (WORKING, 'unload')]
    assert math.hypot(r.x - 600, r.y - 300) <= 2.0


def test_carrying_a_load_drains_more_than_driving_empty():
    cfg = SwarmConfig(drain_noise=0.0, loaded_drain=1.5)
    empty, loaded = RobotModel(1, 100, 100, cfg, BASES), RobotModel(2, 100, 100, cfg, BASES)
    empty.task = TaskSpec(1, 500, 100, 1.0); empty.state = EXECUTING
    loaded.task = _transport(2, (100, 100), (500, 100)); loaded.state = CARRYING
    for _ in range(50):                         # 5 s at 40 units/s: both still driving
        empty.step(0.1); loaded.step(0.1)
    used_e, used_l = 100 - empty.battery, 100 - loaded.battery
    assert abs(used_l / used_e - 1.5) < 1e-6


def test_abort_while_carrying_sets_the_load_down_and_next_robot_carries_on():
    cfg = SwarmConfig(drain_noise=0.0)
    r1 = RobotModel(1, 300, 300, cfg, BASES)
    r1.task = _transport(5); r1.state = CARRYING
    for _ in range(30):
        r1.step(0.1)
    r1.set_battery(6.0)
    ev = r1.step(0.1)
    assert len(ev) == 1 and ev[0][:3] == ('released', 5, 'low_battery')
    x, y = ev[0][3]
    assert 300 < x < 600 and abs(y - 300) < 30         # dropped part-way along the route
    a = Allocator(cfg, BASES)
    t = a.add_task(300, 300, 3, 4.0, kind=TRANSPORT, drop=(600, 300))
    t.status, t.assigned_to = ASSIGNED, 1
    a.on_released(1, t.id, 6.0, at=(x, y))
    assert (t.x, t.y) == (x, y) and t.relocated == 1 and t.status == PENDING
    r2 = RobotModel(2, 500, 300, cfg, BASES)
    a.update_robot(r2.view())
    (asg,), _ = a.plan()
    assert asg.robot_id == 2 and r2.assign(spec_of(t)) == []
    ev = []
    for _ in range(600):
        ev += r2.step(0.1)
        if ev:
            break
    assert ev == [('completed', t.id, '', None)]


def test_task_kinds_tie_robots_up_for_different_times():
    etas = {}
    for k in (PICK, SCAN, RESTOCK):
        r = RobotModel(1, 100, 300, SwarmConfig(drain_noise=0.0), BASES)
        r.assign(TaskSpec(1, 300, 300, 2.0, 1, k, work_time=KINDS[k].work_time))
        etas[k] = r.eta()
    assert etas[PICK] < etas[SCAN] < etas[RESTOCK]
    assert abs(etas[RESTOCK] - (200 / CFG.speed + KINDS[RESTOCK].work_time)) < 1e-9


def test_eta_counts_down_and_progress_reaches_one():
    r = RobotModel(1, 100, 300, SwarmConfig(drain_noise=0.0), BASES)
    r.assign(_transport())
    first = r.view()
    assert first.progress == 0.0 and first.eta > 0 and first.task_kind == TRANSPORT
    last = first
    for _ in range(80):
        r.step(0.1)
        v = r.view()
        assert v.eta <= last.eta + 1e-6
        last = v
    assert 0 < last.progress < 1 and last.carrying in (True, False)


def test_random_tasks_follow_the_kind_rules():
    rng = random.Random(4)
    seen = set()
    for _ in range(300):
        kw = random_task(rng)
        seen.add(kw['kind'])
        lo, hi = KINDS[kw['kind']].work_energy
        assert lo <= kw['work_cost'] <= hi
        pts = [(kw['x'], kw['y'])] + ([kw['drop']] if kw['drop'] else [])
        assert all(math.dist(p, b) >= 130 for p in pts for b in BASES)   # never inside a charging pad
        if kw['kind'] == TRANSPORT:
            assert math.hypot(kw['drop'][0] - kw['x'], kw['drop'][1] - kw['y']) >= 150
        else:
            assert kw['drop'] is None
    assert seen == set(KINDS)


def test_transport_without_dropoff_is_rejected_and_single_point_ignores_one():
    a = Allocator(CFG, BASES)
    try:
        a.add_task(100, 100, 1, 3.0, kind=TRANSPORT)
        assert False, 'expected ValueError'
    except ValueError:
        pass
    t = a.add_task(100, 100, 1, 3.0, kind=SCAN, drop=(500, 500))
    assert t.drop is None and t.work_time == KINDS[SCAN].work_time


# --- busy robots claim their next task (finish-time bidding) -------------------

def _busy_robot(cfg, rid=1):
    """Robot rid, nearly done with a pick at (600, 120)."""
    r = RobotModel(rid, 590, 120, cfg, BASES)
    assert r.assign(TaskSpec(90, 600, 120, 2.0, 1, PICK, work_time=3.0)) == []
    while r.state != WORKING:
        r.step(0.1)
    return r


def test_nearly_free_robot_next_door_beats_a_far_idle_robot():
    cfg = SwarmConfig(drain_noise=0.0)
    near = _busy_robot(cfg, 1)
    far = RobotModel(2, *bay_point(BASES[0], 2), cfg, BASES)        # idle at base 1, ~520 away
    a = Allocator(cfg, BASES)
    cur = a.add_task(600, 120, 1, 2.0, kind=PICK); cur.id = 90; a.tasks = {90: cur}
    cur.status, cur.assigned_to = ASSIGNED, 1
    a.update_robot(near.view()); a.update_robot(far.view())
    t = a.add_task(640, 160, 3, 2.0, kind=PICK)
    (asg,), events = a.plan()
    assert asg.robot_id == 1 and t.status == 'Queued' and 'next, after T90' in events[0][3]
    assert near.assign(spec_of(t)) == [] and near.queued.id == t.id
    ev = []
    for _ in range(100):                        # finishes T90, then starts T(t) straight away
        ev += near.step(0.1)
        if near.task and near.task.id == t.id:
            break
    assert ('completed', 90, '', None) in ev and near.state in (EXECUTING, WORKING)
    a.update_robot(near.view())
    assert t.status == ASSIGNED


def test_queue_ahead_off_only_uses_idle_robots():
    cfg = SwarmConfig(drain_noise=0.0, queue_ahead=0.0)
    near = _busy_robot(cfg, 1)
    far = RobotModel(2, *bay_point(BASES[0], 2), cfg, BASES)
    a = Allocator(cfg, BASES)
    cur = a.add_task(600, 120, 1, 2.0); cur.id = 90; a.tasks = {90: cur}; cur.status = ASSIGNED
    a.update_robot(near.view()); a.update_robot(far.view())
    a.add_task(640, 160, 3, 2.0)
    (asg,), _ = a.plan()
    assert asg.robot_id == 2


def test_queued_task_needs_battery_for_both_missions():
    cfg = SwarmConfig(drain_noise=0.0)
    r = _busy_robot(cfg, 1)
    r.set_battery(22.0)                       # enough to finish the current pick, not two more trips
    far_task = TaskSpec(7, 950, 560, 3.0, 2, PICK, work_time=3.0)
    assert r.assign(far_task) == [('released', 7, 'insufficient_battery', None)]
    assert r.queued is None


def test_aborting_current_task_also_releases_the_queued_one():
    cfg = SwarmConfig(drain_noise=0.0)
    r = _busy_robot(cfg, 1)
    assert r.assign(TaskSpec(8, 650, 150, 2.0, 2, PICK, work_time=3.0)) == []
    r.set_battery(5.5)
    ev = r.step(0.1)
    assert [e[:2] for e in ev] == [('released', 90), ('released', 8)]
    assert r.queued is None and r.state == RETURNING


# --- planned relays for transports too long for one robot ---------------------

DEMANDING = dict(energy_per_unit=0.06, charge_rate=2.0, drain_variance=0.5)


def test_overlong_transport_is_split_into_serviceable_relay_legs():
    cfg = SwarmConfig(**DEMANDING)
    a = Allocator(cfg, BASES)
    t = a.add_task(300, 120, 3, 3.0, kind=TRANSPORT, drop=(900, 480))
    assert not a.energy.is_serviceable(300, 120, 3.0, (900, 480))    # too long for one robot
    _, events = a.plan()
    assert events[0][0] == 'relay' and a.relay_count == 1
    legs = sorted((x for x in a.tasks.values() if x.root == t.id), key=lambda x: x.leg)
    assert len(legs) == t.legs >= 2 and legs[-1].drop == (900, 480)
    for prev, nxt in zip(legs, legs[1:]):
        assert prev.next_leg == nxt.id and prev.drop == (nxt.x, nxt.y)   # load handed on at each relay
        assert nxt.status == 'Blocked'
    for leg in legs:
        assert a.energy.is_serviceable(leg.x, leg.y, leg.work_cost, leg.drop)
        assert all(math.dist(leg.drop, b) >= 130 - 1e-6 for b in BASES)   # relay points off the pads


def test_relay_legs_unblock_in_order_and_the_job_counts_once():
    a = Allocator(SwarmConfig(**DEMANDING), BASES)
    t = a.add_task(300, 120, 3, 3.0, kind=TRANSPORT, drop=(900, 480))
    a.plan()
    legs = sorted((x for x in a.tasks.values() if x.root == t.id), key=lambda x: x.leg)
    for i, leg in enumerate(legs):
        a.on_completed(1, leg.id)
        if i + 1 < len(legs):
            assert legs[i + 1].status == PENDING and a.jobs_completed == 0
    assert a.jobs_completed == 1


def test_relay_point_on_a_base_centre_is_pushed_off_the_pad():
    a = Allocator(SwarmConfig(**DEMANDING), BASES)
    t = a.add_task(100, 120, 3, 3.0, kind=TRANSPORT, drop=(900, 480))   # midpoint = base 2 centre
    for p in a._relay_points(t):
        assert all(math.dist(p, b) >= 130 - 1e-6 for b in BASES)


def test_relay_split_off_leaves_overlong_transport_infeasible():
    a = Allocator(SwarmConfig(**DEMANDING, relay_split=0.0), BASES)
    t = a.add_task(300, 120, 3, 3.0, kind=TRANSPORT, drop=(900, 480))
    _, events = a.plan()
    assert t.status == INFEASIBLE and events[0][0] == 'infeasible'


# --- online drain learning ---------------------------------------------------

def _learning_run(drain, missions=8, seed=0):
    """Run one robot with a known real drain through several missions, letting the
    allocator watch its broadcasts and completions. Returns the allocator."""
    cfg = SwarmConfig(drain_noise=0.0)
    r = RobotModel(1, *bay_point(BASES[1], 1), cfg, BASES, drain_factor=drain)
    a = Allocator(cfg, BASES)
    rng = random.Random(seed)
    for _ in range(missions):
        t = a.add_task(rng.uniform(560, 900), rng.uniform(60, 160), 3, 3.0, kind=PICK)
        r.set_battery(100.0)
        a.update_robot(r.view())
        for asg in a.plan()[0]:
            assert r.assign(spec_of(asg.task)) == []
        for _ in range(800):
            a.update_robot(r.view())
            ev = r.step(0.1)
            for kind, tid, *_ in ev:
                if kind == 'completed':
                    a.on_completed(1, tid)
            if ev:
                break
        a.update_robot(r.view())
    return a


def test_allocator_learns_a_hungry_robot_and_an_efficient_one():
    hungry, efficient = _learning_run(1.30).belief(1), _learning_run(1.0).belief(1)
    assert hungry.n == efficient.n == 8
    assert hungry.mean > 1.25 and efficient.mean < 1.10       # moved from the 1.15 prior
    assert hungry.var < 0.3 ** 2 / 12                          # and became more certain


def test_learned_drain_changes_the_gate_per_robot():
    a = _learning_run(1.0)
    mu, sd = a.drain_estimate(1)
    prior = a.energy.planned_need(30.0)
    assert a.energy.planned_need(30.0, mu, sd) < prior         # a known-efficient robot needs less margin


def test_learning_off_uses_the_fleet_prior():
    a = Allocator(SwarmConfig(learn_drain=0.0), BASES)
    assert a.drain_estimate(3) == (None, None)


# --- structured warehouse, A* aisle routing, explainable auctions & chaos ------

from battery_swarm.core.warehouse import PRESET_BLOCKADES, Rect, WAREHOUSE_BASES, WarehouseMap


def test_structured_warehouse_racks_and_stations_are_clear():
    wh = WarehouseMap(structured=True)
    assert len(wh.racks) == 12
    assert len(wh.stations) >= 80
    for st in wh.stations:
        assert wh.is_free(st.x, st.y, wh.wall_margin), f'station {st.id} overlaps rack'


def test_astar_routes_around_storage_racks_and_blockades():
    wh = WarehouseMap(structured=True)
    # Direct line from (153, 50) to (153, 225) passes straight through Rack A1 (130..176, 72..204)
    assert not wh.line_of_sight(153, 50, 153, 225)
    dist, wps = wh.route(153, 50, 153, 225)
    assert dist > math.hypot(0, 175) + 15.0
    prev = (153.0, 50.0)
    for wp in wps:
        assert wh.line_of_sight(prev[0], prev[1], wp[0], wp[1], wh.wall_margin - 2.0)
        prev = wp
    # Adding a blockade changes route length cleanly
    d_before = wh.path_distance(500, 50, 500, 225)
    wh.add_blockade(Rect('test_blk', 456, 114, 88, 44, 'blockade', 'Spill'))
    d_after = wh.path_distance(500, 50, 500, 225)
    assert d_after > d_before + 30.0
    wh.clear_blockades()
    assert abs(wh.path_distance(500, 50, 500, 225) - d_before) < 1e-6


def test_robot_navigates_around_rack_without_entering_it():
    cfg = SwarmConfig(warehouse_layout=1.0, drain_noise=0.0)
    r = RobotModel(1, 153.0, 50.0, cfg, WAREHOUSE_BASES)
    assert r.assign(TaskSpec(1, 153.0, 235.0, 2.0)) == []
    wh = r.energy.warehouse
    for _ in range(400):
        r.step(0.1)
        assert not any(rk.contains(r.x, r.y, wh.wall_margin - 1.5) for rk in wh.racks)
        if r.workload == 1:
            break
    assert r.workload == 1


def test_explain_task_reports_winner_and_risk_gate_rejections():
    cfg = SwarmConfig(warehouse_layout=1.0)
    r_low = RobotModel(1, 190.0, 279.0, cfg, WAREHOUSE_BASES); r_low.set_battery(18.0)
    r_good = RobotModel(2, 500.0, 279.0, cfg, WAREHOUSE_BASES); r_good.set_battery(95.0)
    a = Allocator(cfg, WAREHOUSE_BASES)
    a.update_robot(r_low.view()); a.update_robot(r_good.view())
    t = a.add_task(526.0, 138.0, 4, 3.0, kind=PICK)
    (asg,), _ = a.plan()
    assert asg.robot_id == 2
    exp = a.explain_task(t.id)
    assert exp is not None and exp['assigned_to'] == 2
    by_id = {c['robot_id']: c for c in exp['candidates']}
    assert by_id[2]['reason'] == 'winner' and by_id[2]['bid'] > 0
    assert by_id[1]['reason'] == 'risk_gate' and not by_id[1]['eligible']


def test_hub_blackout_reroutes_charging_robot_to_online_hub():
    cfg = SwarmConfig(warehouse_layout=1.0, drain_noise=0.0)
    r = RobotModel(1, 500.0, 279.0, cfg, WAREHOUSE_BASES)
    r.bay = (500.0, 279.0)
    r.state = CHARGING
    r.set_battery(45.0)
    r.energy.disabled_bases.add(1)   # Cut power to Central Hub 2
    r.step(0.1)
    assert r.state == RETURNING      # Evacuates offline hub
    run(r, 30)
    assert r.state in (CHARGING, IDLE)
    assert min(math.hypot(r.x - WAREHOUSE_BASES[i][0], r.y - WAREHOUSE_BASES[i][1]) for i in (0, 2)) < 120.0


def test_structured_warehouse_swarm_of_18_runs_cleanly():
    cfg = SwarmConfig(warehouse_layout=1.0, chargers_per_base=8.0, cc_cv_charge=1.0)
    rng = random.Random(7)
    wh = WarehouseMap(structured=True)
    robots = {}
    for i in range(1, 19):
        hub = WAREHOUSE_BASES[(i - 1) % len(WAREHOUSE_BASES)]
        slot = ((i - 1) // len(WAREHOUSE_BASES)) + 1
        bx, by = bay_point(hub, slot, structured=True)
        robots[i] = RobotModel(i, bx, by, cfg, WAREHOUSE_BASES,
                               drain_factor=1 + rng.uniform(0, cfg.drain_variance),
                               warehouse=wh)
    alloc = Allocator(cfg, WAREHOUSE_BASES, warehouse=wh)
    completed = 0
    for step in range(2500):   # 250 simulated seconds
        if step % 5 == 0 and rng.random() < 0.55:
            alloc.add_task(**random_task(rng, bases=WAREHOUSE_BASES, warehouse=wh))
        for r in robots.values():
            alloc.update_robot(r.view())
        for a in alloc.plan()[0]:
            for kind, tid, _, at in robots[a.robot_id].assign(spec_of(a.task)):
                alloc.on_released(a.robot_id, tid, robots[a.robot_id].battery, at)
        for r in robots.values():
            others = [(o.x, o.y) for o in robots.values() if o is not r]
            for kind, tid, _, at in r.step(0.1, others):
                if kind == 'completed':
                    alloc.on_completed(r.id, tid); completed += 1
                else:
                    alloc.on_released(r.id, tid, r.battery, at)
    assert completed >= 35
    assert sum(r.state == DEAD for r in robots.values()) == 0


# --- v2 Smart Factory, End-Effectors (EF), Robotic Arms & 30-AMR Kanban ------

from battery_swarm.core.factory import EF_FORK, EF_GRIPPER, EF_VISION, FACTORY_BASES, ef_for_robot


def spec_of_v2(t):
    return TaskSpec(t.id, t.x, t.y, t.work_cost, t.priority, t.kind, t.dx, t.dy,
                    t.work_time, t.ef_required, t.part_type, t.shelf_tier, t.rack_x, t.rack_y)


def test_ef_capability_matching_in_allocator_and_robot():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0, energy_per_unit=0.018)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    r_grip = RobotModel(1, 310.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_GRIPPER)
    r_fork = RobotModel(2, 710.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_FORK)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    a.update_robot(r_grip.view()); a.update_robot(r_fork.view())

    # Bulk Pallet requires `fork` — closer `gripper` robot must be skipped!
    t = a.add_task(248.0, 202.0, 5, 4.5, kind=TRANSPORT, drop=(1315.0, 165.0),
                   ef_required=EF_FORK, part_type='bulk_pallet', shelf_tier=2)
    (asg,), _ = a.plan()
    assert asg.robot_id == 2
    exp = a.explain_task(t.id)
    by_id = {c['robot_id']: c for c in exp['candidates']}
    assert by_id[1]['reason'] == 'ef_mismatch'
    assert by_id[2]['reason'] == 'winner'
    # Robot-side guard also rejects mismatched EF
    assert r_grip.assign(spec_of_v2(t)) == [('released', t.id, 'ef_mismatch', None)]


def test_robotic_arm_extends_during_shelf_pick_and_retracts():
    cfg = SwarmConfig(drain_noise=0.0)
    r = RobotModel(1, 138.0, 150.0, cfg, BASES, ef_type=EF_FORK)
    t = TaskSpec(1, 139.0, 150.0, 3.0, 4, PICK, work_time=6.0,
                 ef_required=EF_FORK, part_type='chassis', shelf_tier=3,
                 rack_x=165.0, rack_y=150.0)
    assert r.assign(t) == []
    peak_ext = 0.0
    for _ in range(100):
        r.step(0.1)
        peak_ext = max(peak_ext, r.arm_ext)
        if r.workload == 1:
            break
    assert peak_ext >= 0.95
    assert r.arm_ext == 0.0 and r.workload == 1


def test_smart_factory_30_manipulators_assemble_and_ship_rovers():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, speed=52.0, chargers_per_base=8.0, cc_cv_charge=1.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    rng = random.Random(11)
    robots = {}
    for i in range(1, 31):
        hub = FACTORY_BASES[(i - 1) % len(FACTORY_BASES)]
        slot = ((i - 1) // len(FACTORY_BASES)) + 1
        bx, by = bay_point(hub, slot, structured=True, factory_mode=True)
        robots[i] = RobotModel(i, bx, by, cfg, FACTORY_BASES,
                               drain_factor=1 + rng.uniform(0, cfg.drain_variance),
                               warehouse=wh, ef_type=ef_for_robot(i, 30))
    alloc = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    for step in range(1800):   # 180 simulated seconds
        if step % 2 == 0:
            alloc.step_factory(0.2, allow_spawn=True, max_open=24)
        for r in robots.values():
            alloc.update_robot(r.view())
        for a in alloc.plan()[0]:
            for kind, tid, _, at in robots[a.robot_id].assign(spec_of_v2(a.task)):
                alloc.on_released(a.robot_id, tid, robots[a.robot_id].battery, at)
        for r in robots.values():
            others = [(o.x, o.y) for o in robots.values() if o is not r]
            for kind, tid, _, at in r.step(0.1, others):
                if kind == 'completed':
                    alloc.on_completed(r.id, tid)
                else:
                    alloc.on_released(r.id, tid, r.battery, at)
    assert alloc.jobs_completed >= 20
    assert alloc.factory.units_assembled >= 3
    assert sum(r.state == DEAD for r in robots.values()) == 0


# --- Self-Awareness, Multi-Strategy Adaptation & Comprehensive Edge Cases ----

from battery_swarm.core.robot_model import STRAT_CRUISE, STRAT_ECO, STRAT_HANDOFF, STRAT_SPRINT


def test_self_aware_multi_strategy_sprint_cruise_eco_and_decline():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, drain_noise=0.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    r = RobotModel(1, 310.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_FORK)
    urgent = TaskSpec(10, 248.0, 202.0, 4.5, priority=5, kind=TRANSPORT,
                      dx=1315.0, dy=165.0, work_time=14.0, ef_required=EF_FORK, part_type='bulk_pallet')

    # 1. Full battery + urgent P5 -> chooses DIRECT_SPRINT
    r.set_battery(100.0)
    strat, cb = r.choose_strategy_for_task(r.x, r.y, urgent)
    assert strat == STRAT_SPRINT and cb.surplus > 15.0

    # 2. Moderate battery -> chooses NOMINAL_CRUISE
    cb_cruise = r.evaluate_task_cost(r.x, r.y, urgent, STRAT_CRUISE)
    r.set_battery(cb_cruise.total_required + 6.0)
    strat2, _ = r.choose_strategy_for_task(r.x, r.y, urgent)
    assert strat2 == STRAT_CRUISE

    # 3. Tight battery (below CRUISE budget, above ECO budget) -> downshifts to ECO_CONSERVE!
    cb_eco = r.evaluate_task_cost(r.x, r.y, urgent, STRAT_ECO)
    r.set_battery(cb_eco.total_required + 0.8)
    strat3, _ = r.choose_strategy_for_task(r.x, r.y, urgent)
    assert strat3 == STRAT_ECO

    # 4. Unsafe even in ECO_CONSERVE -> self-awarely declines!
    r.set_battery(cb_eco.total_required - 3.0)
    strat4, _ = r.choose_strategy_for_task(r.x, r.y, urgent)
    assert strat4 is None


def test_mid_mission_surprise_triggers_eco_then_safe_handoff_and_robot_reaches_charger():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, speed=52.0, drain_noise=0.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    r1 = RobotModel(1, 310.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_FORK)
    t = TaskSpec(25, 248.0, 202.0, 4.5, priority=5, kind=TRANSPORT,
                 dx=1315.0, dy=835.0, work_time=10.0, ef_required=EF_FORK, part_type='bulk_pallet')
    assert r1.assign(t) == []
    assert r1.strategy == STRAT_SPRINT

    # Let r1 pick up the pallet and carry it into the central express superhighway
    for _ in range(450):
        r1.step(0.1)
        if r1.state == CARRYING and r1.x > 460.0:
            break
    assert r1.state == CARRYING

    # Simulate moderate drain spike -> robot self-adapts SPRINT -> ECO_CONSERVE first!
    r1.observed_mission_drain = r1.mission_drain = 1.35
    _, eco_drv = (0.78, 0.75)
    rem_eco = r1._remaining(with_return=True, drive_mult=eco_drv) * r1._expected_drain
    r1.set_battery(rem_eco + cfg.safety_floor + 2.5)
    ev_eco = r1.step(0.1)
    assert ev_eco == [] and r1.strategy == STRAT_ECO

    # Now simulate sudden severe battery sag right down near escape threshold + 1%
    esc = r1.escape_energy_from(r1.x, r1.y, 0.78)
    r1.set_battery(esc + 1.0)
    ev = r1.step(0.1)
    assert len(ev) == 1 and ev[0][:3] == ('released', 25, 'low_battery')
    drop_pt = ev[0][3]
    assert drop_pt is not None and wh.is_free(drop_pt[0], drop_pt[1], wh.wall_margin)
    assert r1.state == RETURNING and r1.strategy == STRAT_HANDOFF

    # Verify r1 has enough battery left to reach an online charger and recharge (NEVER dies!)
    for _ in range(600):
        r1.step(0.1)
        if r1.state == CHARGING:
            break
    assert r1.state == CHARGING and r1.battery > 0.0


def test_edge_case_ef_starvation_marks_task_infeasible():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0, energy_per_unit=0.018)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    # Only FORK robots exist, no VISION robot online
    r_fork = RobotModel(1, 290.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_FORK)
    a.update_robot(r_fork.view())
    t = a.add_task(550.0, 720.0, 4, 3.0, kind=SCAN, ef_required=EF_VISION, part_type='laser_qa')
    _, events = a.plan()
    assert t.status == INFEASIBLE
    assert any(ev[0] == 'infeasible' for ev in events)


def test_edge_case_dynamic_relay_fallback_on_repeated_robot_refusals():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, relay_split=1.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    for rid in (1, 2, 3):
        rv = RobotModel(rid, 290.0 + rid * 20, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_FORK).view()
        a.update_robot(rv)
    t = a.add_task(115.0, 155.0, 5, 5.0, kind=TRANSPORT, drop=(1705.0, 820.0),
                   ef_required=EF_FORK, part_type='chassis')
    # Simulate 3 robots having refused this long unsplit transport
    for rid in (1, 2, 3):
        a.on_released(rid, t.id, battery=85.0)
    _, events = a.plan()
    assert a.relay_count >= 1 and t.legs >= 2
    assert any(ev[0] == 'relay' for ev in events)


def test_edge_case_blockade_relocates_task_and_last_hub_stays_online():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0, energy_per_unit=0.018)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    t = a.add_task(600.0, 395.0, 3, 3.0, kind=PICK)
    a.set_blockades([Rect('blk_on_task', 570.0, 370.0, 70.0, 55.0, 'blockade', 'Spill')])
    assert wh.is_free(t.x, t.y, wh.wall_margin)

    # Attempt to disable all 4 hubs -> at least 1 hub must remain online!
    for idx in range(len(FACTORY_BASES)):
        a.set_base_disabled(idx, True)
    assert len(a.energy.disabled_bases) <= len(FACTORY_BASES) - 1
    assert len(a.energy.active_bases()) >= 1


def test_edge_case_high_surprise_anomalies_in_factory_cause_zero_deaths():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, speed=52.0, chargers_per_base=8.0,
                      cc_cv_charge=1.0, surprise_rate=0.85)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    rng = random.Random(21)
    robots = {}
    for i in range(1, 31):
        hub = FACTORY_BASES[(i - 1) % len(FACTORY_BASES)]
        slot = ((i - 1) // len(FACTORY_BASES)) + 1
        bx, by = bay_point(hub, slot, structured=True, factory_mode=True)
        robots[i] = RobotModel(i, bx, by, cfg, FACTORY_BASES,
                               drain_factor=1 + rng.uniform(0, cfg.drain_variance),
                               rng=random.Random(100 + i),
                               warehouse=wh, ef_type=ef_for_robot(i, 30))
    alloc = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    for step in range(1600):
        if step % 2 == 0:
            alloc.step_factory(0.2, allow_spawn=True, max_open=26)
        for r in robots.values():
            alloc.update_robot(r.view())
        for asg in alloc.plan()[0]:
            for kind, tid, _, at in robots[asg.robot_id].assign(spec_of_v2(asg.task)):
                alloc.on_released(asg.robot_id, tid, robots[asg.robot_id].battery, at)
        for r in robots.values():
            others = [(o.x, o.y) for o in robots.values() if o is not r]
            for kind, tid, _, at in r.step(0.1, others):
                if kind == 'completed':
                    alloc.on_completed(r.id, tid)
                else:
                    alloc.on_released(r.id, tid, r.battery, at)
    assert sum(r.state == DEAD for r in robots.values()) == 0
    assert alloc.jobs_completed >= 15


def test_wms_12_abc_racks_putwalls_and_congestion_aware_slotting():
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    assert len(wh.racks) == 12
    assert len(wh.cells_rects) == 4
    for st in wh.stations:
        assert wh.is_free(st.x, st.y, wh.wall_margin), f'WMS station {st.id} overlaps structure'
    for hub in FACTORY_BASES:
        for slot in range(1, 11):
            bx, by = bay_point(hub, slot, structured=True, factory_mode=True)
            assert wh.is_free(bx, by, wh.wall_margin), f'Charging stall {hub}#{slot} blocked'

    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0, energy_per_unit=0.018)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    fac = a.factory
    assert fac is not None and len(fac.slots) == 120   # 12 racks * 5 bays * 2 faces

    # Crowd Golden Rack A3's East pick face (x=1138, y~200) -> congestion-aware slotting shifts pick away!
    crowded = [(1138.0, 175.0), (1138.0, 195.0), (1138.0, 215.0), (1138.0, 235.0)]
    chosen = fac._pick_optimal_slot('fast_tote', 1315.0, 165.0, robot_positions=crowded)
    assert chosen is not None and chosen.abc_zone == 'A'
    assert not (abs(chosen.pick_x - 1138.0) < 20.0 and abs(chosen.pick_y - 202.0) < 45.0)


def test_wms_dual_command_backhaul_chaining_bonus():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, queue_ahead=1.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)

    # R1 is nearly done delivering a tote to Put-Wall P2 (1315, 355); R2 is idle ~260u away at Hub 3
    t_inbound = a.add_task(1034.0, 315.0, 4, 2.8, kind=TRANSPORT, drop=(1315.0, 355.0),
                           ef_required=EF_GRIPPER, part_type='fast_tote')
    t_inbound.status = ASSIGNED
    t_inbound.assigned_to = 1

    r1_busy = RobotModel(1, 1295.0, 355.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_GRIPPER)
    v1 = r1_busy.view()
    v1.state = CARRYING
    v1.current_task_id = t_inbound.id
    v1.eta = 0.8
    v1.progress = 0.92

    r2_idle = RobotModel(2, 1110.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_GRIPPER)
    a.update_robot(v1)
    a.update_robot(r2_idle.view())

    # Empty tote backhaul starting right at Put-Wall P2 (1315, 355) -> back to Golden Rack A3
    t_backhaul = a.add_task(1315.0, 355.0, 3, 2.0, kind=TRANSPORT, drop=(1138.0, 260.0),
                            ef_required=EF_GRIPPER, part_type='empty_tote')
    (asg,), _ = a.plan()
    assert asg.robot_id == 1
    assert a.backhaul_count >= 1
    exp = a.explain_task(t_backhaul.id)
    by_id = {c['robot_id']: c for c in exp['candidates']}
    assert by_id[1]['backhaul_bonus'] >= 40.0


def test_extreme_handoff_from_far_corner_with_congested_hub_always_docks_and_charges():
    """Regression test: a high-drain (1.30x) robot with a 1.75x payload anomaly in the far
    corner (Recv Dock W4 Cold: 82, 835) and heavy hub occupancy MUST clear its payload anomaly
    upon handoff, lock onto the nearest online hub without bouncing, and dock & recharge safely!"""
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, speed=52.0, chargers_per_base=10.0, drain_noise=0.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    r = RobotModel(22, 82.0, 835.0, cfg, FACTORY_BASES, drain_factor=1.30, warehouse=wh, ef_type=EF_VISION)
    t = TaskSpec(99, 82.0, 835.0, 3.0, priority=5, kind=TRANSPORT,
                 dx=1315.0, dy=645.0, work_time=10.0, ef_required=EF_VISION, part_type='fragile_bin')
    r.set_battery(100.0)
    assert r.assign(t) == []
    r.state = CARRYING
    r.mission_drain = r.observed_mission_drain = 1.75

    # Drop battery to PoNR trigger (`esc + 1.0%`) while 10 stalls on Hub 1 are occupied (2 stalls free)
    occupied_neighbors = [bay_point(FACTORY_BASES[0], i, structured=True, factory_mode=True) for i in range(1, 11)]
    esc = r.escape_energy_from(r.x, r.y, 0.78)
    r.set_battery(esc + 1.0)

    ev = r.step(0.1, occupied_neighbors)
    assert len(ev) == 1 and ev[0][:3] == ('released', 99, 'low_battery')
    assert r.mission_drain == 1.0 and r.observed_mission_drain == 1.0
    assert r.state == RETURNING

    for _ in range(600):
        r.step(0.1, occupied_neighbors)
        assert r.state != DEAD
        if r.state == CHARGING:
            break
    assert r.state == CHARGING and r.battery > 4.0


# --- 48V LiFePO4 BMS, Regen Recovery, Microgrid Demand-Response & Anti-Herd ---

from battery_swarm.core.robot_model import lifepo4_ocv


def test_bms_lifepo4_voltage_sag_regen_recovery_and_thermal_derate():
    assert 44.5 <= lifepo4_ocv(0.0) <= 45.2
    assert 51.2 <= lifepo4_ocv(50.0) <= 53.0
    assert lifepo4_ocv(100.0) > 56.0

    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, speed=52.0, regen_eff=0.30,
                      thermal_limit=42.0, drain_noise=0.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    r = RobotModel(1, 900.0, 478.0, cfg, FACTORY_BASES, drain_factor=1.20, warehouse=wh, ef_type=EF_GRIPPER)
    r.set_battery(88.0)

    t = TaskSpec(201, 968.0, 202.0, 2.5, priority=5, kind=TRANSPORT,
                 dx=1315.0, dy=165.0, work_time=6.0, ef_required=EF_GRIPPER,
                 part_type='fast_tote', shelf_tier=3)
    assert r.assign(t) == []
    assert r.strategy == STRAT_SPRINT

    # Run until pickup load + Tier-3 mast-lowering regen fires
    for _ in range(350):
        r.step(0.1)
        if r.state == CARRYING:
            break
    assert r.regen_wh > 0.0 and r.wh_used > 0.0
    assert r.pack_current > 0.0                                                # Positive regen pulse!
    for _ in range(16):
        r.step(0.1)
    assert r.pack_current < 0.0 and r.pack_voltage < lifepo4_ocv(r.battery)   # Ohmic discharge sag!

    # Inject cell heat >= thermal_limit -> BMS must automatically throttle SPRINT -> ECO_CONSERVE!
    r.pack_temp = 43.2
    r.step(0.1)
    assert r.strategy == STRAT_ECO

    # Dock & charge while hot -> BMS enters THERMAL_TAPER
    r.state = CHARGING
    r.bay = bay_point(FACTORY_BASES[2], 1, structured=True, factory_mode=True)
    r.x, r.y = r.bay
    r.set_battery(50.0)
    r.step(0.1)
    assert r.charge_phase == 'THERMAL_TAPER' and r.pack_current > 0.0


def test_microgrid_power_balancer_prioritizes_low_soc_robots_under_kw_cap():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      grid_power_kw=22.0, cc_cv_charge=1.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)

    # Dock 8 robots on Hub 1 (each wants ~5.2 kW = 41.6 kW > 22 kW cap!):
    # R1..R3 are critically low (24% SoC), R4..R8 are top-ups (62% SoC)
    for rid in range(1, 9):
        bx, by = bay_point(FACTORY_BASES[0], rid, structured=True, factory_mode=True)
        rm = RobotModel(rid, bx, by, cfg, FACTORY_BASES, warehouse=wh)
        v = rm.view()
        v.state = CHARGING
        v.battery = 24.0 if rid <= 3 else 62.0
        a.update_robot(v)

    throttles, hubs = a.compute_grid_throttles()
    h0 = hubs[0]
    assert h0['kw'] <= 22.1 and h0['throttled'] >= 5
    # Urgent low-SoC robots (<42%) get full 1.0x priority while >42% top-ups are throttled!
    assert throttles[1] == 1.0 and throttles[2] == 1.0 and throttles[3] == 1.0
    assert throttles[4] < 0.45 and throttles[8] < 0.45


def test_anti_herd_stagger_and_peak_wave_early_undock():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      stagger_charge=1.0, peak_wave_discharge=1.0, resume_charge=82.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    low_thresholds = {
        RobotModel(i, 310.0, 478.0, cfg, FACTORY_BASES, warehouse=wh)._eff_low_return()
        for i in range(1, 15)
    }
    assert len(low_thresholds) >= 8   # Desynchronized across fleet IDs

    # Charging robot at 66% SoC undocks early when urgent_wave_demand is active
    bx, by = bay_point(FACTORY_BASES[0], 1, structured=True, factory_mode=True)
    r = RobotModel(1, bx, by, cfg, FACTORY_BASES, warehouse=wh)
    r.bay = (bx, by)
    r.state = CHARGING
    r.set_battery(66.0)
    r.urgent_wave_demand = True
    r.step(0.1)
    assert r.state == IDLE


def test_physics_regen_mast_gravity_dominates_low_speed_wheel_braking():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, speed=52.0, regen_eff=0.30, drain_noise=0.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    r = RobotModel(1, 281.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_FORK)
    r.set_battery(80.0)

    # 1. Flat unloaded stop at ~2.0 m/s: 0.5 * 220kg * 4 * 0.525 / 3600 ~= 0.064 Wh
    r._recover_wheel_regen(1.0)
    assert 0.02 <= r.wheel_regen_wh <= 0.16
    assert r.mast_regen_wh == 0.0

    # 2. Tier-3 (3.20m) heavy pallet (250kg + 82kg carriage) descent: ~1.87 Wh (>10x wheel stop!)
    r.task = TaskSpec(301, 248.0, 202.0, 3.5, priority=4, kind=TRANSPORT,
                      dx=1315.0, dy=835.0, ef_required=EF_FORK, part_type='bulk_pallet', shelf_tier=3)
    r._recover_mast_regen(3, include_payload=True)
    assert 1.50 <= r.mast_regen_wh <= 2.30
    assert r.mast_regen_wh > 10.0 * r.wheel_regen_wh
    assert abs(r.regen_wh - (r.wheel_regen_wh + r.mast_regen_wh)) < 1e-6


def test_conformal_risk_gate_censored_residuals_and_strict_admission():
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, risk_epsilon=0.05, risk_method=1.0, drain_noise=0.05)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)

    r1 = RobotModel(1, 310.0, 478.0, cfg, FACTORY_BASES, drain_factor=1.15, warehouse=wh, ef_type=EF_GRIPPER)
    a.update_robot(r1.view())

    # Feed 22 heavy-tailed completed missions so Split Conformal (>=20 samples) activates
    for idx in range(22):
        t = a.add_task(435.0, 260.0, 3, 4.0, kind=PICK, ef_required=EF_GRIPPER, part_type='std_tote')
        v_start = r1.view(); v_start.current_task_id = t.id; v_start.battery = 90.0
        a.update_robot(v_start)
        # Simulate spiky heavy drain on 4 missions
        mult = 1.65 if idx in (4, 9, 13, 19) else 1.18
        nom = a.energy.travel(a.energy.travel_dist(310.0, 478.0, t.x, t.y)) + t.work_cost
        v_end = r1.view(); v_end.current_task_id = t.id; v_end.battery = 90.0 - nom * mult
        a.update_robot(v_end)
        a.on_completed(1, t.id)

    q = a.conformal_quantile()
    assert q is not None and q > 0.15

    # Simulate a realistic mid-mission low-battery abort (spent 1.55x full nominal before finishing!)
    t_abort = a.add_task(968.0, 202.0, 4, 3.0, kind=TRANSPORT, drop=(1315.0, 355.0),
                         ef_required=EF_GRIPPER, part_type='fast_tote')
    full_nom_ab = (a.energy.travel(a.energy.travel_dist(310.0, 478.0, t_abort.x, t_abort.y))
                   + t_abort.work_cost + a.energy.carry_energy(t_abort.x, t_abort.y, t_abort.drop, 'fast_tote'))
    v_s = r1.view(); v_s.current_task_id = t_abort.id; v_s.battery = 85.0; v_s.x, v_s.y = 310.0, 478.0
    a.update_robot(v_s)
    end_b = round(85.0 - full_nom_ab * 1.55, 2)
    v_mid = r1.view(); v_mid.current_task_id = t_abort.id; v_mid.battery = end_b
    a.update_robot(v_mid)
    a.on_released(1, t_abort.id, battery=end_b, at=(1050.0, 260.0))
    assert a.conformal_censored_n >= 1

    # Strict admission check: battery just below full 1.0x conformal planned_need + safety_floor is rejected!
    t_chk = a.add_task(968.0, 202.0, 3, 3.0, kind=PICK, ef_required=EF_GRIPPER, part_type='fast_tote')
    r2 = RobotModel(2, 821.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_GRIPPER)
    mu2, sd2 = a.drain_estimate(2)
    need2 = a.energy.mission_energy(821.0, 478.0, t_chk.x, t_chk.y, t_chk.work_cost, 2, None, 'fast_tote')
    req_soc = a.planned_need_for(need2, mu2, sd2) + cfg.safety_floor
    r2.set_battery(req_soc - 0.8)  # Would have passed a 0.90x pre-discount, MUST fail strict gate!
    a.update_robot(r2.view())
    assert a._bid(a.robots[2], t_chk) is None


def test_atomic_state_persistence_and_lost_assignment_reconciliation(tmp_path):
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.018, risk_method=1.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    r1 = RobotModel(1, 310.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_GRIPPER)
    a.update_robot(r1.view())

    t = a.add_task(556.0, 202.0, 4, 2.5, kind=PICK, ef_required=EF_GRIPPER, part_type='std_tote')
    (asg,), _ = a.plan()
    assert asg.robot_id == 1 and t.status == ASSIGNED

    # Simulate dropped ROS 2 assignment packet: robot stays IDLE (current_task_id=-1) for 15 ticks (3.0s)
    for _ in range(15):
        a.update_robot(r1.view())
        a._recover_stale_tasks()
    assert t.status == PENDING and a.reconciled_count == 1

    # Populate beliefs & conformal residuals, save atomically, and restore into a fresh Allocator
    a.belief(1).observe(1.24, 0.01)
    for rv in [0.05, 0.12, 0.21] * 5:
        a.residuals.append(rv)
    ckpt = str(tmp_path / 'alloc_ckpt.json')
    assert a.save_state(ckpt)

    a2 = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    assert a2.load_state(ckpt, restore_tasks=True)
    assert t.id in a2.tasks and a2.tasks[t.id].status == PENDING
    assert len(a2.residuals) == 15
    assert abs(a2.belief(1).mean - a.belief(1).mean) < 1e-6


def test_kiva_one_way_aisles_and_emergency_limp_home_bypass():
    wh_ow = WarehouseMap(1800.0, 1000.0, structured=True, mode=2, one_way=True)
    # Aisle x=281 is Southbound (+y). Driving North from (281, 360) -> (281, 110) must circulate around!
    d_ow, wps_ow = wh_ow.route(281.0, 360.0, 281.0, 110.0, emergency=False)
    assert d_ow > 290.0 and len(wps_ow) >= 2

    # Emergency limp-home (<32% SoC) bypasses one-way bias to take the direct 250u escape!
    d_em, wps_em = wh_ow.route(281.0, 360.0, 281.0, 110.0, emergency=True)
    assert abs(d_em - 250.0) < 1.0 and len(wps_em) == 1


def test_natural_peer_to_peer_rendezvous_handoff():
    """Verify live robot-to-robot handoff: donor holds cargo in HANDOFF_WAIT while relief AMR
    drives alongside, both extend arms to transfer cargo, donor departs to charge, and relief
    AMR finishes the delivery with 0 dead robots."""
    from battery_swarm.core.robot_model import HANDOFF_WAIT
    cfg = SwarmConfig(warehouse_layout=2.0, map_width=1800.0, map_height=1000.0,
                      energy_per_unit=0.016, speed=58.0, drain_noise=0.0)
    wh = WarehouseMap(1800.0, 1000.0, structured=True, mode=2)
    donor = RobotModel(1, 821.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_GRIPPER)
    relief = RobotModel(2, 910.0, 478.0, cfg, FACTORY_BASES, warehouse=wh, ef_type=EF_GRIPPER)
    donor.peer_rendezvous = True
    relief.peer_rendezvous = True

    a = Allocator(cfg, FACTORY_BASES, warehouse=wh)
    t = a.add_task(821.0, 478.0, 4, 2.5, kind=TRANSPORT, drop=(1315.0, 355.0),
                   ef_required=EF_GRIPPER, part_type='fast_tote')
    donor.set_battery(90.0)
    relief.set_battery(92.0)
    assert donor.assign(spec_of(t)) == []
    donor.state = CARRYING
    a.update_robot(donor.view())
    a.update_robot(relief.view())

    # Trigger PoNR battery sag on donor while carrying -> donor MUST hold cargo in HANDOFF_WAIT!
    esc = donor.escape_energy_from(donor.x, donor.y, 0.78)
    donor.set_battery(esc + 1.5)
    ev = donor.step(0.1, [(relief.x, relief.y)])
    assert len(ev) == 1 and ev[0][:3] == ('released', t.id, 'low_battery')
    assert donor.state == HANDOFF_WAIT and donor.carrying is True

    _, _, _, at = ev[0]
    a.on_released(donor.id, t.id, donor.battery, at)
    assert t.donor_id == donor.id and t.priority == 5
    a.update_robot(donor.view())
    a.update_robot(relief.view())

    asgs, _ = a.plan()
    assert len(asgs) == 1 and asgs[0].robot_id == relief.id
    assert relief.assign(spec_of(t)) == []

    saw_arm_handshake = False
    donor_departed = False
    for _ in range(450):
        donor.relief_peer = (relief.id, relief.x, relief.y, relief.state, relief.carrying)
        for kind, tid, _, _ in donor.step(0.1, [(relief.x, relief.y)]):
            if kind == 'completed':
                a.on_completed(donor.id, tid)
        for kind, tid, _, _ in relief.step(0.1, [(donor.x, donor.y)]):
            if kind == 'completed':
                a.on_completed(relief.id, tid)
        if donor.state == HANDOFF_WAIT and donor.arm_ext > 0.35 and relief.arm_ext > 0.35:
            saw_arm_handshake = True
        if donor.state in (RETURNING, CHARGING) and not donor.carrying and relief.carrying:
            donor_departed = True
        if a.jobs_completed >= 1 and donor.state in (RETURNING, CHARGING):
            break

    assert saw_arm_handshake, 'Expected synchronized arm-to-arm cargo transfer!'
    assert donor_departed, 'Expected donor to drop carrying flag & depart to charger as soon as relief loaded!'
    assert a.jobs_completed == 1
    assert donor.state != DEAD and relief.state != DEAD





