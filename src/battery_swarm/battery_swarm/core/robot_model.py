"""Self-Aware Mobile Manipulator: multi-strategy planner, itemized cost reasoning,
Point-of-No-Return (PoNR) survival guardian, safe aisle handoff, and arm kinematics.

No ROS imports so it is 100% pure-Python unit-testable.
"""
from dataclasses import dataclass
import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

from .config import SwarmConfig
from .energy import EnergyModel, Point, distance, part_carry_drain
from .warehouse import WarehouseMap

IDLE = 'IDLE'
EXECUTING = 'EXECUTING'
WORKING = 'WORKING'
CARRYING = 'CARRYING'
HANDOFF_WAIT = 'HANDOFF_WAIT'
RETURNING = 'RETURNING'
CHARGING = 'CHARGING'
DEAD = 'DEAD'

# Execution strategies chosen autonomously by each self-aware robot
STRAT_IDLE = 'STANDBY'
STRAT_SPRINT = 'DIRECT_SPRINT'       # High-priority fast mode (1.16x speed, 1.15x drive power) when SoC surplus is high
STRAT_CRUISE = 'NOMINAL_CRUISE'      # Standard balanced speed & power (1.00x speed, 1.00x power)
STRAT_ECO = 'ECO_CONSERVE'           # Self-preservation downshift (0.78x speed, 0.75x drive power) when margin tightens
STRAT_HANDOFF = 'SAFE_HANDOFF'       # Triggered PoNR guard: set part down safely & return to charger
STRAT_RECHARGE = 'HUB_RECHARGE'      # Returning / charging at an active hub

STRATEGY_PROFILES: Dict[str, Tuple[float, float]] = {
    STRAT_SPRINT: (1.16, 1.15),      # (speed_mult, drive_energy_mult)
    STRAT_CRUISE: (1.00, 1.00),
    STRAT_ECO:    (0.78, 0.75),
    STRAT_IDLE:   (1.00, 1.00),
    STRAT_HANDOFF:(0.86, 0.64),      # Unloaded Limp-Home survival mode (-36% drive power!)
    STRAT_RECHARGE:(0.94, 0.85),
}

RobotEvent = Tuple[str, int, str, Optional[Tuple[float, float]]]

STALL_WINDOW = 12
STALL_HOLD = 3.2

GRAVITY_MS2 = 9.81
NOMINAL_SPEED_MS = 2.0        # Physical AMR cruise velocity (m/s) corresponding to 1.0x speed
CHASSIS_MASS_KG: Dict[str, float] = {'fork': 220.0, 'gripper': 165.0, 'vision': 145.0, 'any': 175.0}
CARRIAGE_MASS_KG: Dict[str, float] = {'fork': 82.0, 'gripper': 38.0, 'vision': 22.0, 'any': 40.0}
PART_MASS_KG: Dict[str, float] = {
    'bulk_pallet': 250.0, 'chassis': 250.0, 'battery_pack': 230.0,
    'ship_cage': 195.0, 'finished_unit': 195.0,
    'replen_case': 140.0,
    'std_tote': 34.0, 'motor': 34.0,
    'fast_tote': 24.0,
    'fragile_bin': 18.0, 'pcb': 18.0,
    'empty_tote': 6.0,
    'cycle_audit': 0.0, 'laser_qa': 0.0,
}
TIER_DROP_HEIGHT_M: Dict[int, float] = {1: 0.08, 2: 1.55, 3: 3.20}


def lifepo4_ocv(soc: float) -> float:
    """Realistic 16S LiFePO4 (48V nominal) Open-Circuit Voltage curve vs SoC %."""
    s = max(0.0, min(100.0, soc))
    if s < 10.0:
        return 44.8 + 0.48 * s                       # Steep knee 44.8V -> 49.6V
    if s < 20.0:
        return 49.6 + 0.16 * (s - 10.0)              # 49.6V -> 51.2V
    if s <= 85.0:
        return 51.2 + 0.028 * (s - 20.0)             # Flat LiFePO4 plateau 51.2V -> 53.02V
    return 53.02 + 0.252 * (s - 85.0)                # Top charge knee 53.02V -> 56.8V


@dataclass
class CostBreakdown:
    """Itemized self-evaluated energy budget (%) for a robot's mission."""
    approach: float = 0.0        # Travel from current pos -> pickup
    lift_work: float = 0.0       # Arm reach, vertical tier lift & on-station work
    loaded_carry: float = 0.0    # Payload-weighted travel from pickup -> drop-off
    hub_return: float = 0.0      # Escape trip from mission end -> nearest online charger stall
    safety_margin: float = 0.0   # Detour + docking queue buffer + safety_floor
    total_required: float = 0.0  # Sum of everything needed to accept/continue safely
    surplus: float = 0.0         # battery - total_required


@dataclass
class TaskSpec:
    id: int
    x: float
    y: float
    work_cost: float
    priority: int = 1
    kind: str = 'pick'
    dx: Optional[float] = None
    dy: Optional[float] = None
    work_time: Optional[float] = None
    ef_required: str = ''
    part_type: str = ''
    shelf_tier: int = 1
    rack_x: Optional[float] = None
    rack_y: Optional[float] = None

    @property
    def drop(self) -> Optional[Tuple[float, float]]:
        return (self.dx, self.dy) if self.dx is not None else None


@dataclass
class RobotView:
    """What the allocator & Mission Control UI observe from each robot."""
    id: int
    x: float
    y: float
    battery: float
    state: str
    workload: int = 0
    current_task_id: int = -1
    carrying: bool = False
    eta: float = 0.0
    progress: float = 0.0
    task_kind: str = ''
    queued_task_id: int = -1
    ef_type: str = 'any'
    part_type: str = ''
    arm_ext: float = 0.0
    arm_angle: float = 0.0
    shelf_tier: int = 1
    strategy: str = STRAT_IDLE
    thought: str = ''
    return_reserve: float = 0.0      # Exact SoC % currently reserved just to reach charger safely
    handoffs_triggered: int = 0
    pack_voltage: float = 52.8       # 16S LiFePO4 terminal voltage (V)
    pack_current: float = 0.0        # +A charging/regen, -A discharging
    pack_temp: float = 24.0          # Cell temperature (°C)
    soh: float = 100.0               # State of Health (%)
    wh_used: float = 0.0             # Cumulative Wh discharged
    regen_wh: float = 0.0            # Cumulative Wh recovered via regen braking & mast lowering
    wheel_regen_wh: float = 0.0      # Kinetic wheel braking recovery (0.5 * m * v^2)
    mast_regen_wh: float = 0.0       # Vertical mast gravity lowering recovery (m * g * dh)
    charge_phase: str = ''           # FAST_CC | CV_TAPER | GRID_LIMIT | THERMAL_TAPER | REGEN

    @property
    def is_active(self) -> bool:
        return self.state != DEAD


class RobotModel:
    def __init__(self, robot_id: int, x: float, y: float, cfg: SwarmConfig,
                 bases: Sequence[Point], drain_factor: float = 1.0,
                 rng: Optional[random.Random] = None,
                 warehouse: Optional[WarehouseMap] = None,
                 ef_type: str = 'any'):
        self.id = robot_id
        self.x = x
        self.y = y
        self.cfg = cfg
        self.ef_type = ef_type
        self.energy = EnergyModel(cfg, bases, warehouse=warehouse)
        self.drain_factor = drain_factor
        self._rng = rng or random.Random(robot_id)
        self.mission_drain = 1.0
        self.observed_mission_drain = 1.0  # Robot's own live sensor reading of current mission drain!
        self._surprise_triggered = False
        self.battery = cfg.battery_max
        self.state = IDLE
        self.strategy = STRAT_IDLE
        self.thought = 'Ready on standby — monitoring fleet auction.'
        self.last_cost = CostBreakdown()
        self.handoffs_triggered = 0
        # 48V / 16S LiFePO4 Electro-Thermal BMS State
        self.soh = round(max(84.0, min(100.0, 100.0 - max(0.0, drain_factor - 1.0) * 38.0)), 1)
        self.pack_voltage = round(lifepo4_ocv(self.battery), 2)
        self.pack_current = -1.5
        self.pack_temp = round(cfg.ambient_temp + (robot_id % 5) * 0.4, 1)
        self.wh_used = 0.0
        self.regen_wh = 0.0
        self.wheel_regen_wh = 0.0
        self.mast_regen_wh = 0.0
        self.charge_phase = ''
        self.grid_throttle = 1.0          # 0.25..1.0 set by hub microgrid demand-response balancer
        self.urgent_wave_demand = False   # True when WMS queue surges -> enables early opportunity undock
        self._regen_timer = 0.0
        self._yield_regen_cd = 0.0
        self.task: Optional[TaskSpec] = None
        self.workload = 0
        self.work_left = 0.0
        self._last_heading: Optional[float] = None
        self._trail: List[Point] = []
        self._hold = 0.0
        self._stall_count = 0
        self.vx = 0.0
        self.vy = 0.0
        self._base_target: Optional[Point] = None
        own, d_own = self.energy.nearest_base(x, y, robot_id)
        self.bay: Optional[Point] = own if d_own <= self.arrive_tol else None
        self._retarget = 0.0
        self._blocked: dict = {}
        self._idle_time = 0.0
        self.phase = ''
        self.queued: Optional[TaskSpec] = None
        self._eta0 = 0.0
        self.arm_ext = 0.0
        self.arm_angle = 0.0
        # Peer-to-peer natural rendezvous handoff state (enabled in live multi-robot fleet)
        self.peer_rendezvous: bool = False
        self._handoff_tid: int = -1
        self._handoff_part: str = ''
        self._handoff_pt: Optional[Point] = None
        self._handoff_wait_s: float = 0.0
        self._handoff_xfer_s: float = 0.0
        self.relief_peer: Optional[Tuple[int, float, float, str, bool]] = None

    @property
    def _expected_drain(self) -> float:
        # Uses the higher of baseline drain_factor and live sensed mission anomaly
        live = max(1.0, self.observed_mission_drain)
        return self.drain_factor * live * self.cfg.detour_factor

    @property
    def min_separation(self) -> float:
        return 2.0 * self.cfg.robot_radius

    @property
    def arrive_tol(self) -> float:
        return self.min_separation + 1.0

    @property
    def dock_tol(self) -> float:
        return 2.0

    def _arrived(self, tx: float, ty: float, neighbors: Sequence[Point]) -> bool:
        d = distance(self.x, self.y, tx, ty)
        if d <= self.dock_tol:
            return True
        if d <= self.arrive_tol:
            return any(distance(ox, oy, tx, ty) <= self.arrive_tol for ox, oy in neighbors)
        return False

    def can_handle_ef(self, ef_required: str) -> bool:
        if not ef_required or self.ef_type == 'any':
            return True
        return self.ef_type == ef_required

    # -- Self-Awareness: Itemized Cost & Strategy Planner -------------------

    def escape_energy_from(self, px: float, py: float, drive_mult: float = 0.78) -> float:
        """Sacred survival reserve (%) needed from `(px, py)` to reach the nearest
        ONLINE charging hub + manoeuvre into a free bay + keep `safety_floor`."""
        _, d_hub = self.energy.nearest_base(px, py, self.id)
        dock_pad = self.energy.travel(max(65.0, self.cfg.dock_allowance * 0.45)) if self.energy.structured else 0.0
        raw_ret = self.energy.travel(d_hub) * drive_mult + dock_pad
        return raw_ret * self.drain_factor * self.cfg.detour_factor + self.cfg.safety_floor

    def evaluate_task_cost(self, from_x: float, from_y: float, task: TaskSpec,
                           strategy: str = STRAT_CRUISE) -> CostBreakdown:
        """Compute full itemized energy cost for `task` under `strategy`."""
        _spd_m, drv_m = STRATEGY_PROFILES.get(strategy, (1.0, 1.0))
        e = self.energy
        d_app = e.travel_dist(from_x, from_y, task.x, task.y)
        tier_lift = (max(1, task.shelf_tier) - 1) * 0.35 if e.factory_mode else 0.0
        app_e = e.travel(d_app) * drv_m * self._expected_drain
        work_e = (task.work_cost + tier_lift) * self.drain_factor * max(1.0, self.observed_mission_drain)

        if task.drop is not None:
            mult = part_carry_drain(task.part_type, self.cfg.loaded_drain) if task.part_type else self.cfg.loaded_drain
            d_car = e.travel_dist(task.x, task.y, task.drop[0], task.drop[1])
            carry_e = e.travel(d_car) * mult * drv_m * self._expected_drain
            end_x, end_y = task.drop
        else:
            carry_e = 0.0
            end_x, end_y = task.x, task.y

        _, d_ret = e.nearest_base(end_x, end_y, self.id)
        ret_e = e.travel(d_ret) * drv_m * self._expected_drain
        dock_buf = e.travel(min(40.0, self.cfg.dock_allowance * 0.3)) * self.drain_factor if e.factory_mode else 0.0
        margin_e = self.cfg.safety_floor + dock_buf
        total = app_e + work_e + carry_e + ret_e + margin_e
        return CostBreakdown(
            approach=round(app_e, 2),
            lift_work=round(work_e, 2),
            loaded_carry=round(carry_e, 2),
            hub_return=round(ret_e, 2),
            safety_margin=round(margin_e, 2),
            total_required=round(total, 2),
            surplus=round(self.battery - total, 2),
        )

    def choose_strategy_for_task(self, from_x: float, from_y: float, task: TaskSpec,
                                 extra_ahead: float = 0.0) -> Tuple[Optional[str], CostBreakdown]:
        """Self-aware multi-strategy selection:
          1. High-priority (P4-P5) + ample battery -> DIRECT_SPRINT
          2. Normal surplus -> NOMINAL_CRUISE
          3. Tight battery -> ECO_CONSERVE (saves ~25% drive energy to still succeed safely!)
          4. Unsafe even in ECO_CONSERVE -> None (refuse so we never strand!)"""
        if self.cfg.battery_aware <= 0:
            cb = self.evaluate_task_cost(from_x, from_y, task, STRAT_CRUISE)
            return STRAT_CRUISE, cb

        # Only use SPRINT/ECO in structured warehouse/factory modes so legacy open-field tests
        # see exact 1.0x speed & drain invariants!
        if not self.energy.structured:
            cb = self.evaluate_task_cost(from_x, from_y, task, STRAT_CRUISE)
            need = (self.energy.mission_energy(from_x, from_y, task.x, task.y, task.work_cost,
                                               self.id, task.drop, task.part_type) * self._expected_drain
                    + extra_ahead + self.cfg.safety_floor)
            cb.total_required = round(need, 2)
            cb.surplus = round(self.battery - need, 2)
            return (STRAT_CRUISE if self.battery >= need else None), cb

        # Thermal safety check before allowing high-current DIRECT_SPRINT!
        if task.priority >= 4 and self.pack_temp < self.cfg.thermal_limit - 1.5:
            cb_sprint = self.evaluate_task_cost(from_x, from_y, task, STRAT_SPRINT)
            if self.battery - extra_ahead >= cb_sprint.total_required + 16.0:
                return STRAT_SPRINT, cb_sprint

        cb_cruise = self.evaluate_task_cost(from_x, from_y, task, STRAT_CRUISE)
        if self.battery - extra_ahead >= cb_cruise.total_required + 3.0:
            return STRAT_CRUISE, cb_cruise

        cb_eco = self.evaluate_task_cost(from_x, from_y, task, STRAT_ECO)
        if self.battery - extra_ahead >= cb_eco.total_required:
            return STRAT_ECO, cb_eco

        return None, cb_eco

    # -- Public View & ETA --------------------------------------------------

    def view(self) -> RobotView:
        eta = self.eta()
        prog = 1.0 - eta / self._eta0 if self.task and self._eta0 > 0 else 0.0
        esc_e = self.escape_energy_from(self.x, self.y, 0.78 if self.energy.structured else 1.0)
        return RobotView(
            self.id, self.x, self.y, round(self.battery, 2), self.state,
            self.workload, self.task.id if self.task else -1,
            self.carrying, round(eta, 1), round(min(1.0, max(0.0, prog)), 3),
            self.task.kind if self.task else '',
            self.queued.id if self.queued else -1,
            ef_type=self.ef_type,
            part_type=self.task.part_type if self.task else self._handoff_part,
            arm_ext=round(self.arm_ext, 3),
            arm_angle=round(self.arm_angle, 3),
            shelf_tier=self.task.shelf_tier if self.task else 1,
            strategy=self.strategy,
            thought=self.thought,
            return_reserve=round(min(100.0, esc_e), 1),
            handoffs_triggered=self.handoffs_triggered,
            pack_voltage=round(self.pack_voltage, 2),
            pack_current=round(self.pack_current, 1),
            pack_temp=round(self.pack_temp, 1),
            soh=round(self.soh, 1),
            wh_used=round(self.wh_used, 1),
            regen_wh=round(self.regen_wh, 2),
            wheel_regen_wh=round(self.wheel_regen_wh, 2),
            mast_regen_wh=round(self.mast_regen_wh, 2),
            charge_phase=self.charge_phase,
        )

    @property
    def carrying(self) -> bool:
        return (self.state in (CARRYING, HANDOFF_WAIT)
                or (self.state == WORKING and self.phase == 'unload'))

    def eta(self) -> float:
        t = self.task
        if t is None:
            return 0.0
        spd_m, _ = STRATEGY_PROFILES.get(self.strategy, (1.0, 1.0))
        v = self.cfg.speed * (spd_m if self.energy.structured else 1.0)
        stage = self._stage_time()
        carry = self.energy.travel_dist(t.x, t.y, *t.drop) / v if t.drop else 0.0
        if self.state == EXECUTING:
            return self.energy.travel_dist(self.x, self.y, t.x, t.y) / v + self._work_time() + carry
        if self.state == CARRYING:
            return self.energy.travel_dist(self.x, self.y, *t.drop) / v + stage
        if self.state == WORKING and self.phase == 'load':
            return self.work_left + carry + stage
        return self.work_left

    def set_battery(self, value: float) -> None:
        old = self.battery
        self.battery = max(0.0, min(self.cfg.battery_max, value))
        if self.state == DEAD and self.battery > 0:
            self.state = IDLE
            self.strategy = STRAT_IDLE
            self.thought = f'Revived to {self.battery:.0f}% SoC — back online.'
        elif value < old - 5.0 and self.task is not None:
            self.thought = f'⚠ Sudden voltage drop ({old:.0f}% -> {self.battery:.0f}%)! Re-evaluating survival reserve…'

    def assign(self, task: TaskSpec) -> List[RobotEvent]:
        if not self.can_handle_ef(task.ef_required):
            self.thought = f'Declined T{task.id}: requires {task.ef_required.upper()} hand, I have {self.ef_type.upper()}.'
            return [('released', task.id, 'ef_mismatch', None)]

        if self.state in (EXECUTING, WORKING, CARRYING) and self.cfg.queue_ahead > 0 \
                and self.queued is None and self.task is not None:
            end = self.task.drop or (self.task.x, self.task.y)
            ahead = self._remaining(with_return=False) * self._expected_drain
            strat, cb = self.choose_strategy_for_task(end[0], end[1], task, extra_ahead=ahead)
            if strat is None:
                self.thought = (f'Declined lookahead T{task.id}: combined cost {(ahead + cb.total_required):.1f}% '
                                f'exceeds {self.battery:.1f}% SoC.')
                return [('released', task.id, 'insufficient_battery', None)]
            self.queued = task
            self.thought = f'Queued T{task.id} next [{strat}] — combined surplus +{(self.battery - ahead - cb.total_required):.1f}%.'
            return []

        if self.state != IDLE:
            return [('released', task.id, 'busy', None)]

        self.observed_mission_drain = 1.0
        self._surprise_triggered = False
        strat, cb = self.choose_strategy_for_task(self.x, self.y, task)
        if strat is None:
            self.thought = (f'Refused T{task.id}: needs {cb.total_required:.1f}% '
                            f'(incl. {cb.hub_return:.1f}% hub return) > {self.battery:.1f}% SoC.')
            return [('released', task.id, 'insufficient_battery', None)]

        self.task = task
        self.bay = None
        self.state = EXECUTING
        self.strategy = strat
        self.last_cost = cb
        self.phase = ''
        self._idle_time = 0.0
        self._eta0 = self.eta()
        if self.cfg.drain_noise > 0:
            self.mission_drain = max(0.5, self._rng.gauss(1.0, self.cfg.drain_noise))
        else:
            self.mission_drain = 1.0

        self.thought = (f'Accepted T{task.id} [{strat}]: budget {cb.total_required:.1f}% '
                        f'(drive {cb.approach + cb.loaded_carry:.1f}% + work {cb.lift_work:.1f}% '
                        f'+ return {cb.hub_return:.1f}%), +{cb.surplus:.1f}% spare.')
        return []

    def _eff_low_return(self) -> float:
        if self.cfg.stagger_charge <= 0 or not self.energy.structured:
            return self.cfg.low_battery_return
        # Anti-herd wave offset: spread 30 robots smoothly across [low_return - 4%, low_return + 8%]
        return max(18.0, min(55.0, self.cfg.low_battery_return + ((self.id * 7) % 13) - 4.0))

    def _eff_resume_target(self) -> float:
        if self.cfg.stagger_charge <= 0 or not self.energy.structured:
            return self.cfg.resume_charge
        # Stagger resume target around sweet-spot (e.g. 76%..84%) to avoid slow >85% CV taper stalls
        return max(55.0, min(98.0, self.cfg.resume_charge + ((self.id * 5) % 9) - 4.0))

    def _eff_idle_wait(self) -> float:
        if self.cfg.stagger_charge <= 0 or not self.energy.structured:
            return self.cfg.idle_charge_after
        return max(3.0, self.cfg.idle_charge_after * (0.55 + 0.08 * (self.id % 8)))

    # -- Main Simulation Tick -----------------------------------------------

    def step(self, dt: float, neighbors: Sequence[Point] = ()) -> List[RobotEvent]:
        events: List[RobotEvent] = []
        prev_batt = self.battery
        self.vx = self.vy = 0.0
        if self._regen_timer > 0:
            self._regen_timer = max(0.0, self._regen_timer - dt)
        if self._yield_regen_cd > 0:
            self._yield_regen_cd = max(0.0, self._yield_regen_cd - dt)
        if self.state not in (EXECUTING, CARRYING, RETURNING):
            self._last_heading = None
            self._trail.clear()
        if self.state not in (WORKING, HANDOFF_WAIT):
            self.arm_ext = max(0.0, self.arm_ext - dt * 3.0)
        if self.state == DEAD:
            self.pack_current = 0.0
            self.charge_phase = 'DEPLETED'
            return events
        if self.battery <= 0 and self.state != CHARGING:
            return self._die(events)

        if self.state in (EXECUTING, WORKING, CARRYING):
            t = self.task
            self._maybe_trigger_mid_mission_anomaly(dt)

            # Active BMS Thermal Derating: downshift SPRINT -> ECO_CONSERVE if cells exceed thermal_limit!
            if (self.energy.structured and self.pack_temp >= self.cfg.thermal_limit
                    and self.strategy == STRAT_SPRINT):
                self.strategy = STRAT_ECO
                self.thought = (f'🌡 BMS thermal guard ({self.pack_temp:.1f}°C >= {self.cfg.thermal_limit:.0f}°C): '
                                f'throttled SPRINT -> ECO_CONSERVE to protect LiFePO4 cells.')

            # Continuous Self-Aware Re-Evaluation:
            must_handoff, handoff_reason = self._check_survival_and_adapt_strategy()
            if must_handoff:
                esc_min = self.escape_energy_from(self.x, self.y, 0.64) + 0.35
                if (self.peer_rendezvous and self.energy.structured and self.carrying
                        and handoff_reason != 'battery_depleted' and self.battery > esc_min):
                    at = self._rendezvous_point_beside()
                    self._release(handoff_reason, events, at_override=at, enter_rendezvous=True)
                else:
                    self._release(handoff_reason, events)
                    self._start_return(emergency=True)
            elif self.state == EXECUTING:
                if self._move(t.x, t.y, dt, neighbors):
                    self._recover_wheel_regen(1.0)
                    self.state = WORKING
                    self.phase = 'load' if t.drop else 'work'
                    self.work_left = self._stage_time()
            elif self.state == CARRYING:
                if self._move(t.dx, t.dy, dt, neighbors):
                    self._recover_wheel_regen(1.0)
                    self.state = WORKING
                    self.phase = 'unload'
                    self.work_left = self._stage_time()
            else:
                self._work(dt, events)

        elif self.state == HANDOFF_WAIT:
            self._handoff_wait_s += dt
            esc_min = self.escape_energy_from(self.x, self.y, 0.64) + 0.35
            done_tid = self._handoff_tid
            peer = self.relief_peer
            if peer is not None:
                prid, px, py, pstate, pcarrying = peer
                d_peer = distance(self.x, self.y, px, py)
                if pcarrying or (d_peer <= 52.0 and pstate == WORKING and self._handoff_xfer_s >= 1.15):
                    self._clear_handoff_hold()
                    self._start_return(emergency=True)
                    self.thought = (f'✅ Handed T{done_tid} directly to relief AMR R{prid} — '
                                    f'heading to charger ({self.battery:.1f}% SoC).')
                elif d_peer <= 52.0 and pstate in (WORKING, CARRYING):
                    self.arm_angle = math.atan2(py - self.y, px - self.x)
                    self._handoff_xfer_s += dt
                    self.arm_ext = min(0.88, 0.25 + self._handoff_xfer_s * 1.1)
                    self.thought = f'🤝 Transferring T{done_tid} arm-to-arm to relief AMR R{prid}…'
                else:
                    self.arm_angle = math.atan2(py - self.y, px - self.x)
                    self.arm_ext = 0.16
                    self.thought = (f'🤝 Holding T{done_tid} ({self.battery:.0f}% SoC) — '
                                    f'relief R{prid} incoming ({d_peer:.0f}u away)…')
            if self.state == HANDOFF_WAIT and (self._handoff_wait_s >= 18.0 or self.battery <= esc_min):
                self._clear_handoff_hold()
                self._start_return(emergency=True)
                self.thought = (f'↩ Staged T{done_tid} on transfer pad & departing to charger '
                                f'({self.battery:.1f}% SoC reserve guard).')

        if self.state == RETURNING:
            for b in list(self._blocked):
                self._blocked[b] -= dt
                if self._blocked[b] <= 0:
                    del self._blocked[b]
            self._retarget -= dt
            if self._hold > 0 and self._base_target is not None:
                self._blocked[self._base_target] = 8.0
                self._retarget = 0.0

            if self.energy.structured:
                target_taken = (
                    self._base_target is not None
                    and distance(self.x, self.y, *self._base_target) > 15.0
                    and any(distance(ox, oy, *self._base_target) < 11.5 for ox, oy in neighbors)
                )
                if (self._base_target is None
                        or self._hub_of_point_disabled(self._base_target)
                        or (self._retarget <= 0 and target_taken)):
                    self._base_target = self._free_bay(neighbors)
                    self._retarget = 1.2
            else:
                if self._retarget <= 0 or self._base_target is None:
                    self._base_target = self._free_bay(neighbors)
                    self._retarget = 1.0

            # Edge Case Guard: Apron inductive trickle-hold if robot reaches hub apron low (<8%)
            if (self.energy.structured and self.cfg.battery_aware > 0
                    and self.battery < 8.0 and self._near_any_online_hub(135.0)):
                self.battery = min(self.cfg.battery_max, self.battery + self.cfg.charge_rate * 0.45 * dt)

            if self._move(self._base_target[0], self._base_target[1], dt, neighbors):
                self._recover_wheel_regen(1.0)
                self.state = CHARGING
                self.strategy = STRAT_RECHARGE
                self.bay = self._base_target
                self.thought = f'Docked at charger ({self.battery:.0f}% SoC, {self.pack_temp:.1f}°C) — target {self._eff_resume_target():.0f}%.'

        elif self.state == CHARGING:
            res_target = self._eff_resume_target()
            if self._current_hub_disabled():
                self.bay = None
                self.thought = '⚠ Hub power outage! Undocking & evacuating to nearest online hub.'
                if self.battery < res_target:
                    self._start_return(emergency=True)
                else:
                    self.state = IDLE
                    self.strategy = STRAT_IDLE
            else:
                self._charge(dt)
                # Peak-Wave Opportunity Early Undock: exit slow high-SoC taper early (>=64% SoC) when WMS orders surge!
                early_ok = (self.energy.structured and self.cfg.peak_wave_discharge > 0
                            and self.urgent_wave_demand and self.battery >= 64.0
                            and self.pack_temp < self.cfg.thermal_limit - 1.0)
                if self.battery >= res_target or early_ok:
                    self.state = IDLE
                    self.strategy = STRAT_IDLE
                    self.charge_phase = ''
                    if early_ok and self.battery < res_target:
                        self.thought = f'⚡ Opportunity undock at {self.battery:.0f}% SoC (skipping slow CV taper for peak WMS wave).'
                    else:
                        self.thought = f'Charged to {self.battery:.0f}% ({self.pack_voltage:.1f}V) — rejoining fleet auction pool.'

        elif self.state == IDLE:
            self.strategy = STRAT_IDLE
            low_ret = self._eff_low_return()
            res_target = self._eff_resume_target()
            if self._at_base() and not self._current_hub_disabled():
                if distance(self.x, self.y, *self.bay) > self.dock_tol:
                    self._move(self.bay[0], self.bay[1], dt, neighbors)
                self._charge(dt)
            elif self.battery < low_ret:
                self.thought = f'Anti-herd SoC {self.battery:.0f}% < {low_ret:.0f}% — returning for fast CC top-up.'
                self._start_return()
            else:
                self._idle_time += dt
                if (self._idle_time >= self._eff_idle_wait()
                        and self.battery < res_target):
                    self.thought = f'Opportunity top-up: idle {self._idle_time:.0f}s at {self.battery:.0f}% SoC.'
                    self._start_return()

        if self.battery <= 0 and self.state not in (CHARGING,):
            self._die(events)
        self._update_bms(dt, prev_batt)
        return events

    # -- Self-Awareness Internals & Edge-Case Guards ------------------------

    def _maybe_trigger_mid_mission_anomaly(self, dt: float) -> None:
        """In factory mode (`surprise_rate > 0`), occasionally simulate realistic mid-mission
        payload overweight or cell voltage sag so robots demonstrate autonomous ECO adaptation
        and safe PoNR handoffs organically!"""
        if self.cfg.surprise_rate <= 0 or self._surprise_triggered or self.task is None:
            return
        # Small per-second probability during CARRYING or EXECUTING
        if self.state in (CARRYING, EXECUTING) and self._rng.random() < self.cfg.surprise_rate * dt * 0.045:
            self._surprise_triggered = True
            if self._rng.random() < 0.55:
                # Heavy crate / high friction spike
                spike = self._rng.uniform(1.35, 1.75)
                self.mission_drain *= spike
                self.observed_mission_drain = self.mission_drain
                self.thought = f'⚠ Sensor alert on T{self.task.id}: payload/friction drain spiked to {self.mission_drain:.2f}×!'
            else:
                # Battery cell sag: sudden drop, YET strictly floored above safe return reserve + 4%
                # so the robot can ALWAYS execute a textbook safe handoff & reach a charger!
                safe_esc = self.escape_energy_from(self.x, self.y, 0.78) + 4.5
                if self.battery > safe_esc + 8.0:
                    target_b = max(safe_esc, self.battery * 0.42)
                    old_b = self.battery
                    self.battery = target_b
                    self.thought = (f'⚠ Cell sag on T{self.task.id}: SoC dropped {old_b:.0f}% -> {self.battery:.0f}%! '
                                    f'Checking PoNR survival envelope…')

    def _check_survival_and_adapt_strategy(self) -> Tuple[bool, str]:
        """Every tick: verify we can finish `self.task` AND still reach an online charger
        above `safety_floor`. Downshift SPRINT -> CRUISE -> ECO_CONSERVE first; if even
        ECO_CONSERVE breaches our return envelope (or current SoC approaches immediate
        escape energy), trigger SAFE_HANDOFF immediately while we still have plenty of
        battery to get home!"""
        if self.cfg.battery_aware <= 0:
            return False, ''

        if not self.energy.structured:
            # Exact backward-compatible rule for legacy open-field unit tests
            rem_need = self._remaining(with_return=True, drive_mult=1.0) * self._expected_drain
            if self.battery - rem_need < self.cfg.safety_floor:
                return True, 'low_battery'
            return False, ''

        # 1. Immediate Point-of-No-Return (PoNR) check from RIGHT HERE `(self.x, self.y)`!
        esc_now = self.escape_energy_from(self.x, self.y, drive_mult=0.78)
        if self.battery <= esc_now + 3.2:
            return True, 'low_battery'

        # 2. Check remaining mission + return from mission end under current strategy
        _, cur_drv = STRATEGY_PROFILES.get(self.strategy, (1.0, 1.0))
        rem_cur = self._remaining(with_return=True, drive_mult=cur_drv) * self._expected_drain
        if self.battery - rem_cur >= self.cfg.safety_floor + 2.0:
            return False, ''

        # 3. Current strategy is getting tight! Try downshifting to ECO_CONSERVE (0.75x drive energy)
        _, eco_drv = STRATEGY_PROFILES[STRAT_ECO]
        rem_eco = self._remaining(with_return=True, drive_mult=eco_drv) * self._expected_drain
        if self.battery - rem_eco >= self.cfg.safety_floor + 1.2:
            if self.strategy != STRAT_ECO:
                old_s = self.strategy
                self.strategy = STRAT_ECO
                self.thought = (f'🌿 Self-adapted {old_s} -> ECO_CONSERVE on T{self.task.id}: '
                                f'saving 25% drive power to finish & keep {esc_now:.0f}% return reserve.')
            return False, ''

        # 4. Even ECO_CONSERVE cannot finish without risking stranding -> Handoff NOW!
        return True, 'low_battery'

    def _safe_setdown_point(self) -> Point:
        """Ensure a dropped load is placed in a clear walkable aisle, never inside a rack,
        workcell, blockade, or directly on top of a charging stall."""
        wh = self.energy.warehouse
        px, py = self.x, self.y
        if wh.obstacles:
            px, py = wh.clamp_free(px, py, wh.nav_margin)
        # Nudge off charging hub stall centers so we don't block a charger
        for _idx, (bx, by) in self.energy.active_bases():
            d = distance(px, py, bx, by)
            if d < 55.0:
                ux, uy = ((px - bx) / d, (py - by) / d) if d > 1e-3 else (0.0, -1.0)
                px, py = bx + ux * 60.0, by + uy * 60.0
                if wh.obstacles:
                    px, py = wh.clamp_free(px, py, wh.nav_margin)
        return round(px, 1), round(py, 1)

    def _rendezvous_point_beside(self) -> Point:
        """Park cleanly at `_safe_setdown_point()` and return a side-by-side relief pickup
        spot ~28u adjacent so the relief AMR pulls right alongside for arm-to-arm transfer."""
        sx, sy = self._safe_setdown_point()
        self.x, self.y = sx, sy
        wh = self.energy.warehouse
        stand_d = max(27.0, self.min_separation * max(1.25, self.cfg.clearance_margin) + 2.0)
        for deg in (0, 180, 90, -90, 45, -45, 135, -135):
            ang = math.radians(deg)
            px = sx + math.cos(ang) * stand_d
            py = sy + math.sin(ang) * stand_d
            if wh.obstacles and not wh.is_free(px, py, wh.nav_margin):
                continue
            if any(distance(px, py, bx, by) < 52.0 for _, (bx, by) in self.energy.active_bases()):
                continue
            return round(px, 1), round(py, 1)
        return sx, sy

    def _clear_handoff_hold(self) -> None:
        self._handoff_tid = -1
        self._handoff_part = ''
        self._handoff_pt = None
        self._handoff_wait_s = 0.0
        self._handoff_xfer_s = 0.0
        self.relief_peer = None
        self.arm_ext = 0.0

    def _near_any_online_hub(self, radius: float) -> bool:
        return any(distance(self.x, self.y, bx, by) <= radius
                   for _, (bx, by) in self.energy.active_bases())

    def _hub_of_point_disabled(self, pt: Optional[Point]) -> bool:
        if not self.energy.disabled_bases or pt is None:
            return False
        nearest_idx = min(range(len(self.energy.bases)),
                          key=lambda i: distance(pt[0], pt[1],
                                                 self.energy.bases[i][0], self.energy.bases[i][1]))
        return nearest_idx in self.energy.disabled_bases

    def _current_hub_disabled(self) -> bool:
        return self._hub_of_point_disabled(self.bay)

    def _at_base(self) -> bool:
        return self.bay is not None and distance(self.x, self.y, *self.bay) <= self.arrive_tol

    def _start_return(self, emergency: bool = False) -> None:
        self._idle_time = 0.0
        self.bay = None
        self.arm_ext = 0.0
        if self.energy.structured:
            self.mission_drain = 1.0
            self.observed_mission_drain = 1.0
            self._base_target = None
        else:
            self._base_target, _ = self.energy.nearest_base(self.x, self.y, self.id)
        self._retarget = 0.0
        self.state = RETURNING
        self.strategy = STRAT_HANDOFF if emergency else STRAT_RECHARGE

    def _free_bay(self, neighbors: Sequence[Point]) -> Point:
        active = self.energy.active_bases()
        if not self.energy.structured and not self.energy.warehouse.obstacles:
            base = min((b for _, b in active), key=lambda b: distance(self.x, self.y, b[0], b[1]))
            best, best_d = None, float('inf')
            for i in range(1, self.energy.bays_count + 1):
                p = self.energy.bay_at(base, i)
                if p in self._blocked or any(distance(ox, oy, *p) < 12.0 for ox, oy in neighbors):
                    continue
                d = distance(self.x, self.y, *p)
                if d < best_d:
                    best, best_d = p, d
            return best or self.energy.nearest_base(self.x, self.y, self.id)[0]

        # Low-battery robots (<32% SoC) strictly lock onto the SINGLE nearest online hub so they
        # never waste their sacred return reserve driving 445u across the warehouse to another hub!
        if self.battery < 32.0:
            near_hub = min((b for _, b in active),
                           key=lambda b: self.energy.travel_dist(self.x, self.y, b[0], b[1]))
            best_near, bd_near = None, float('inf')
            for i in range(1, self.energy.bays_count + 1):
                p = self.energy.bay_at(near_hub, i)
                if p in self._blocked or any(distance(ox, oy, *p) < 11.5 for ox, oy in neighbors):
                    continue
                if self.energy.warehouse.obstacles and not self.energy.warehouse.is_free(
                        p[0], p[1], self.energy.warehouse.wall_margin):
                    continue
                d = self.energy.travel_dist(self.x, self.y, *p)
                if d < bd_near:
                    bd_near, best_near = d, p
            if best_near is not None:
                return best_near
            # Every bay on nearest hub momentarily occupied -> stage right on its inductive apron!
            apron_y = near_hub[1] + (-36.0 if self.y < near_hub[1] else 36.0)
            return near_hub[0], apron_y

        cap = max(1, min(self.energy.bays_count, int(round(self.cfg.chargers_per_base))))
        best_pt, best_score = None, float('inf')
        for _idx, base in active:
            occupied = 0
            for i in range(1, cap + 1):
                p = self.energy.bay_at(base, i)
                if any(distance(ox, oy, *p) < 12.0 for ox, oy in neighbors):
                    occupied += 1
            hub_pen = max(0, occupied - cap + 1) * 55.0 if occupied >= cap else 0.0
            for i in range(1, self.energy.bays_count + 1):
                p = self.energy.bay_at(base, i)
                if p in self._blocked or any(distance(ox, oy, *p) < 12.0 for ox, oy in neighbors):
                    continue
                if self.energy.warehouse.obstacles and not self.energy.warehouse.is_free(
                        p[0], p[1], self.energy.warehouse.wall_margin):
                    continue
                d = self.energy.travel_dist(self.x, self.y, *p)
                overflow_pen = 90.0 if i > cap else hub_pen
                score = d + overflow_pen
                if score < best_score:
                    best_score = score
                    best_pt = p
        return best_pt or self.energy.nearest_base(self.x, self.y, self.id)[0]

    def _die(self, events: List[RobotEvent]) -> List[RobotEvent]:
        self._clear_handoff_hold()
        self.battery = 0.0
        self.arm_ext = 0.0
        self.state = DEAD
        self.strategy = STRAT_IDLE
        self.thought = '✕ Battery depleted (0% SoC) — stranded.'
        if self.task is not None:
            self._release('battery_depleted', events)
        return events

    def _release(self, reason: str, events: List[RobotEvent],
                 at_override: Optional[Point] = None,
                 enter_rendezvous: bool = False) -> None:
        tid = self.task.id
        ptype = self.task.part_type
        at = at_override if at_override is not None else (self._safe_setdown_point() if self.carrying else None)
        events.append(('released', tid, reason, at))
        self.handoffs_triggered += 1
        if self.energy.structured:
            self.mission_drain = 1.0
            self.observed_mission_drain = 1.0
        esc_e = self.escape_energy_from(self.x, self.y, 0.64 if self.energy.structured else 1.0)
        self.task = None
        self.phase = ''
        if enter_rendezvous and at is not None:
            self.state = HANDOFF_WAIT
            self.strategy = STRAT_HANDOFF
            self._handoff_tid = tid
            self._handoff_part = ptype
            self._handoff_pt = at
            self._handoff_wait_s = 0.0
            self._handoff_xfer_s = 0.0
            self.relief_peer = None
            self.arm_ext = 0.16
            self.thought = (f'🤝 Holding T{tid} for peer relief rendezvous at ({self.x:.0f},{self.y:.0f}) — '
                            f'awaiting handoff before docking ({self.battery:.1f}% SoC, need ~{esc_e:.1f}%).')
        else:
            self.arm_ext = 0.0
            where_txt = f'staged at ({at[0]:.0f},{at[1]:.0f}) & ' if at else ''
            self.thought = (f'🛑 Handed over T{tid} ({reason}): {where_txt}'
                            f'returning to dock with {self.battery:.1f}% SoC (need ~{esc_e:.1f}%).')
        if self.queued is not None:
            events.append(('released', self.queued.id, reason, None))
            self.queued = None

    def _work_time(self) -> float:
        t = self.task
        return t.work_time if t and t.work_time is not None else self.cfg.work_duration

    def _stage_time(self) -> float:
        return self._work_time() / (2.0 if self.task and self.task.drop else 1.0)

    def _stage_energy(self) -> float:
        return self.task.work_cost / (2.0 if self.task and self.task.drop else 1.0)

    def _charge(self, dt: float) -> None:
        if self.battery >= self.cfg.battery_max - 1e-6:
            self.charge_phase = 'FULL'
            return
        rate = self.cfg.charge_rate * max(0.20, min(1.0, self.grid_throttle))
        phase = 'GRID_LIMIT' if self.grid_throttle < 0.85 else 'FAST_CC'
        if self.cfg.cc_cv_charge > 0 and self.battery > 80.0:
            taper = max(0.22, 1.0 - 0.78 * ((self.battery - 80.0) / 20.0))
            rate *= taper
            phase = 'CV_TAPER'
        # Active BMS thermal charge taper if cells approach thermal_limit!
        if self.energy.structured and self.pack_temp >= self.cfg.thermal_limit:
            th_taper = max(0.35, 1.0 - 0.08 * (self.pack_temp - self.cfg.thermal_limit))
            rate *= th_taper
            phase = 'THERMAL_TAPER'
        self.charge_phase = phase
        self.battery = min(self.cfg.battery_max, self.battery + rate * dt)

    def _credit_regen_wh(self, wh_gain: float, is_mast: bool) -> None:
        """Convert physical recuperated Watt-hours into pack SoC % & BMS telemetry."""
        if wh_gain <= 1e-5 or self.battery >= 98.8:
            return
        usable_wh = max(200.0, self.cfg.pack_capacity_wh * (self.soh / 100.0))
        pct_gain = (wh_gain / usable_wh) * 100.0
        before = self.battery
        self.battery = min(99.0, self.battery + pct_gain)
        actual_wh = max(0.0, self.battery - before) * 0.01 * usable_wh
        if actual_wh <= 1e-5:
            return
        if is_mast:
            self.mast_regen_wh += actual_wh
        else:
            self.wheel_regen_wh += actual_wh
        self.regen_wh = self.wheel_regen_wh + self.mast_regen_wh
        self._regen_timer = 1.2 if is_mast else max(self._regen_timer, 0.55)

    def _recover_wheel_regen(self, decel_fraction: float = 1.0) -> None:
        """First-principles kinetic wheel regen: E_k = 0.5 * m_total * v^2 * eta_wheel.
        At 1.5-2.3 m/s warehouse speeds, each stop recovers ~0.04-0.18 Wh (electromagnetic
        service braking saves friction pad wear & chopper resistor heat rather than huge SoC)."""
        if self.cfg.regen_eff <= 0 or not self.energy.structured or self.battery >= 98.8:
            return
        m_chassis = CHASSIS_MASS_KG.get(self.ef_type, 175.0)
        m_load = PART_MASS_KG.get(self.task.part_type, 30.0) if (self.carrying and self.task) else 0.0
        spd_mult = STRATEGY_PROFILES.get(self.strategy, (1.0, 1.0))[0]
        v_ms = NOMINAL_SPEED_MS * spd_mult * (self.cfg.speed / 52.0 if self.cfg.speed > 0 else 1.0)
        eta_wheel = min(0.62, 1.75 * self.cfg.regen_eff)
        joules = 0.5 * (m_chassis + m_load) * (v_ms ** 2) * max(0.1, min(1.0, decel_fraction)) * eta_wheel
        self._credit_regen_wh(joules / 3600.0, is_mast=False)

    def _recover_mast_regen(self, tier: int, include_payload: bool = True) -> None:
        """First-principles vertical servo-mast gravity recuperation:
        E_p = (m_carriage + m_payload) * g * dh * eta_mast.
        Lowering heavy Tier-2/3 pallets recovers ~0.8-1.9 Wh (12-15x a flat wheel stop!)."""
        if self.cfg.regen_eff <= 0 or not self.energy.structured or self.battery >= 98.8:
            return
        m_carr = CARRIAGE_MASS_KG.get(self.ef_type, 40.0)
        ptype = self.task.part_type if self.task else ''
        m_load = PART_MASS_KG.get(ptype, 30.0) if include_payload else 0.0
        dh = TIER_DROP_HEIGHT_M.get(max(1, min(3, int(tier))), 0.08) if include_payload else 0.80
        if dh <= 0.12 and m_load < 50.0:
            return
        eta_mast = min(0.74, 2.15 * self.cfg.regen_eff)
        joules = (m_carr + m_load) * GRAVITY_MS2 * dh * eta_mast
        self._credit_regen_wh(joules / 3600.0, is_mast=True)

    def _spend(self, nominal: float, is_drive: bool = False) -> None:
        drv_m = STRATEGY_PROFILES.get(self.strategy, (1.0, 1.0))[1] if (is_drive and self.energy.structured) else 1.0
        if self.state == CARRYING:
            ptype = self.task.part_type if self.task else ''
            load = part_carry_drain(ptype, self.cfg.loaded_drain) if ptype else self.cfg.loaded_drain
        else:
            load = 1.0
        min_floor = 1.5 if (self.cfg.battery_aware > 0 and self.energy.structured and self.state == RETURNING) else 0.0
        before = self.battery
        self.battery = max(min_floor, self.battery - nominal * drv_m * self.drain_factor * self.mission_drain * load)
        spent_pct = max(0.0, before - self.battery)
        if spent_pct > 0:
            usable_wh = self.cfg.pack_capacity_wh * (self.soh / 100.0)
            self.wh_used += spent_pct * 0.01 * usable_wh
            # Gradual electrochemical cycle aging (0.02% per full equivalent cycle, floored at 80%)
            base_soh = max(84.0, 100.0 - max(0.0, self.drain_factor - 1.0) * 38.0)
            cyc_wear = (self.wh_used / max(300.0, 2.0 * self.cfg.pack_capacity_wh)) * 0.04
            self.soh = max(80.0, round(base_soh - cyc_wear, 2))

    def _update_bms(self, dt: float, prev_batt: float) -> None:
        """Update 16S LiFePO4 terminal voltage, current (A), and cell temperature (°C)."""
        if dt <= 1e-6:
            return
        d_rate = (self.battery - prev_batt) / dt
        if d_rate > 0.02:
            amps = min(105.0, d_rate * 17.0)
        elif self._regen_timer > 0 and self.state not in (CHARGING,):
            amps = 9.5
            self.charge_phase = 'REGEN'
        elif d_rate < -0.01:
            amps = -min(52.0, abs(d_rate) * 16.5 + 2.2)
            if self._regen_timer <= 0:
                self.charge_phase = ''
        else:
            amps = 0.0 if (self.state == IDLE and self._at_base()) else -1.6
            if self.state != CHARGING and self._regen_timer <= 0:
                self.charge_phase = ''

        r_int = 0.042 * (1.0 + (100.0 - self.soh) * 0.032)
        ocv = lifepo4_ocv(self.battery)
        self.pack_current = round(amps, 1)
        self.pack_voltage = round(max(42.0, min(58.4, ocv + amps * r_int)), 2)

        q_heat = ((abs(amps) / 34.0) ** 2) * (0.40 if amps > 0 else 0.30) * (1.0 + (100.0 - self.soh) * 0.02)
        q_cool = 0.052 * (self.pack_temp - self.cfg.ambient_temp)
        self.pack_temp = max(16.0, min(62.0, self.pack_temp + (q_heat - q_cool) * dt))

    def _move(self, tx: float, ty: float, dt: float, neighbors: Sequence[Point]) -> bool:
        if self._arrived(tx, ty, neighbors):
            return True
        wh = self.energy.warehouse
        sub_x, sub_y, final = tx, ty, True
        if wh.obstacles:
            emerg = (self.state == RETURNING and self.battery < 32.0)
            _, wps = wh.route(self.x, self.y, tx, ty, emergency=emerg)
            idx = 0
            while idx < len(wps) - 1 and distance(self.x, self.y, *wps[idx]) <= 18.0:
                idx += 1
            sub_x, sub_y = wps[idx]
            final = (idx == len(wps) - 1)

        return self._move_toward(sub_x, sub_y, tx, ty, final, dt, neighbors)

    def _move_toward(self, wx: float, wy: float, final_tx: float, final_ty: float,
                     is_final: bool, dt: float, neighbors: Sequence[Point]) -> bool:
        d = distance(self.x, self.y, wx, wy)
        if is_final and self._arrived(final_tx, final_ty, neighbors):
            return True
        if self._hold > 0:
            self._hold -= dt
            return False

        wh = self.energy.warehouse
        has_obs = bool(wh.obstacles)
        in_hazard = has_obs and not wh.is_free(self.x, self.y, wh.wall_margin)

        spd_m = STRATEGY_PROFILES.get(self.strategy, (1.0, 1.0))[0] if self.energy.structured else 1.0
        eff_speed = self.cfg.speed * spd_m

        ms, ar = self.min_separation, self.cfg.avoid_radius
        # Edge case deadlock breaker: slightly relax soft comfort margin (never hard `ms`!) if stalled repeatedly
        relax = 0.90 if self._stall_count > 0 else 1.0
        soft = max(ms, ms * self.cfg.clearance_margin * relax)
        goal = math.atan2(wy - self.y, wx - self.x)
        step = min(eff_speed * dt, d if is_final else eff_speed * dt)

        def crowd(nd: float) -> float:
            return min(3.0, max(0.0, (ar - nd) / max(ar - ms, 1.0)))

        near = []
        for ox, oy in neighbors:
            nd0 = math.hypot(self.x - ox, self.y - oy)
            if nd0 >= ar + step:
                continue
            owner = is_final and distance(ox, oy, final_tx, final_ty) <= self.arrive_tol
            near.append((ox, oy, nd0, owner))

        best = None
        for off in range(0, 181, 15):
            for sign in ((1,) if off in (0, 180) else (-1, 1)):
                deg = off * sign
                ang = goal + math.radians(deg)
                nx_, ny_ = self.x + math.cos(ang) * step, self.y + math.sin(ang) * step
                if has_obs and not wh.is_free(nx_, ny_, wh.wall_margin):
                    if not in_hazard:
                        continue
                    cur_min = min(o.distance_to_point(self.x, self.y) for o in wh.obstacles)
                    nxt_min = min(o.distance_to_point(nx_, ny_) for o in wh.obstacles)
                    if nxt_min <= cur_min:
                        continue
                ok, pen = True, 0.0
                for ox, oy, nd0, owner in near:
                    nd = math.hypot(nx_ - ox, ny_ - oy)
                    if nd < (ms if owner else soft) and nd < nd0:
                        ok = False
                        break
                    if not owner:
                        pen += crowd(nd) - crowd(nd0)
                if not ok:
                    continue
                cost = -math.cos(math.radians(deg)) + 2.0 * pen + 0.002 * off \
                    + (0.015 if deg > 0 else 0.0)
                if self._last_heading is not None:
                    cost += 0.8 * (1.0 - math.cos(ang - self._last_heading))
                if best is None or cost < best[0]:
                    best = (cost, nx_, ny_)

        if best is None:
            self._last_heading = None
            return False
        _, nx_, ny_ = best
        self._last_heading = math.atan2(ny_ - self.y, nx_ - self.x)
        self.arm_angle = self._last_heading

        self._trail.append((self.x, self.y))
        if len(self._trail) > STALL_WINDOW:
            self._trail.pop(0)
        if len(self._trail) == STALL_WINDOW:
            path = sum(distance(*self._trail[i], *self._trail[i + 1]) for i in range(STALL_WINDOW - 1))
            net = distance(*self._trail[0], *self._trail[-1])
            if path > 0 and net < 0.3 * path:
                self._trail.clear()
                self._stall_count += 1
                if self._yield_regen_cd <= 0.0:
                    self._recover_wheel_regen(0.45)
                    self._yield_regen_cd = 12.0
                # Staggered random backoff (1.5-3.8s) so two head-on robots never unfreeze synchronously!
                self._hold = STALL_HOLD * (0.55 + 0.65 * self._rng.random())
                self._last_heading = None
                return False
            else:
                self._stall_count = 0

        moved = distance(self.x, self.y, nx_, ny_)
        self.vx, self.vy = (nx_ - self.x) / dt, (ny_ - self.y) / dt
        self.x, self.y = nx_, ny_
        self._spend(self.energy.travel(moved), is_drive=True)
        return self._arrived(final_tx, final_ty, neighbors) if is_final else False

    def _work(self, dt: float, events: List[RobotEvent]) -> None:
        t = self.task
        st_time = max(1e-6, self._stage_time())
        slice_ = min(dt, self.work_left)
        self._spend(self._stage_energy() * slice_ / st_time, is_drive=False)
        self.work_left -= slice_

        frac = max(0.0, min(1.0, 1.0 - self.work_left / st_time))
        if frac < 0.32:
            self.arm_ext = frac / 0.32
        elif frac < 0.72:
            self.arm_ext = 1.0
        else:
            self.arm_ext = max(0.0, (1.0 - frac) / 0.28)

        if t is not None:
            if self.phase in ('load', 'work') and t.rack_x is not None and t.rack_y is not None:
                self.arm_angle = math.atan2(t.rack_y - self.y, t.rack_x - self.x)
            elif self.phase == 'unload' and t.dx is not None:
                self.arm_angle = 0.0 if t.dx > 1000 else math.atan2((t.rack_y or t.dy) - self.y, (t.rack_x or (t.dx + 28.0)) - self.x)

        if self.work_left <= 1e-9:
            self.arm_ext = 0.0
            if self.phase == 'load':
                if t.shelf_tier >= 2 or PART_MASS_KG.get(t.part_type, 0.0) >= 120.0:
                    self._recover_mast_regen(t.shelf_tier, include_payload=True)
                self.state = CARRYING
                self.phase = ''
                # Sensor weigh-in right after lifting crate onto deck!
                if self.cfg.surprise_rate > 0 and not self._surprise_triggered and self._rng.random() < self.cfg.surprise_rate * 0.40:
                    self._surprise_triggered = True
                    self.mission_drain = max(self.mission_drain, self._rng.uniform(1.38, 1.72))
                    self.observed_mission_drain = self.mission_drain
                    self.thought = f'⚖ Load cell alert on T{t.id}: crate 1.{int((self.mission_drain-1)*100)}% heavier than manifest — re-costing carry + hub return!'
                else:
                    self.thought = f'Loaded T{t.id} onto deck [{self.strategy}] — carrying to destination.'
                return

            if self.phase == 'unload' and t is not None and t.part_type not in ('cycle_audit', 'laser_qa'):
                self._recover_mast_regen(1, include_payload=False)
            elif self.phase == 'work' and t is not None and t.shelf_tier >= 2 and t.part_type not in ('cycle_audit', 'laser_qa'):
                self._recover_mast_regen(t.shelf_tier, include_payload=True)

            done_id = self.task.id
            events.append(('completed', done_id, '', None))
            self.workload += 1
            self.task = None
            self.phase = ''
            if self.energy.structured:
                self.mission_drain = 1.0
                self.observed_mission_drain = 1.0
            self.state = IDLE
            self.strategy = STRAT_IDLE
            self.thought = f'Completed T{done_id} ({self.battery:.0f}% SoC left) — ready for next task.'
            if self.queued is not None:
                nxt, self.queued = self.queued, None
                events.extend(self.assign(nxt))
            elif self.energy.structured and self.battery < self.cfg.low_battery_return:
                self._start_return()

    def _must_abort(self) -> bool:
        return self._check_survival_and_adapt_strategy()[0]

    def _remaining(self, with_return: bool = True, drive_mult: float = 1.0) -> float:
        t, e = self.task, self.energy
        end = t.drop or (t.x, t.y)
        stage_e = self._stage_energy()
        mult = part_carry_drain(t.part_type, self.cfg.loaded_drain) if t.part_type else self.cfg.loaded_drain
        ret_e = e.return_energy(*end, self.id) * drive_mult

        if self.state == EXECUTING:
            to_pick = e.travel(e.travel_dist(self.x, self.y, t.x, t.y)) * drive_mult
            carry = e.carry_energy(t.x, t.y, t.drop, t.part_type) * drive_mult
            remaining = to_pick + t.work_cost + carry + ret_e
        elif self.state == CARRYING:
            remaining = (e.travel(e.travel_dist(self.x, self.y, *end)) * mult * drive_mult
                         + stage_e + ret_e)
        else:
            left = stage_e * self.work_left / max(1e-6, self._stage_time())
            if self.phase == 'load':
                remaining = (left + stage_e + e.carry_energy(t.x, t.y, t.drop, t.part_type) * drive_mult
                             + ret_e)
            else:
                remaining = left + ret_e
        return remaining if with_return else remaining - ret_e
