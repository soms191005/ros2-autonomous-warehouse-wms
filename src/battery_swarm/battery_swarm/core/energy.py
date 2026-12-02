import math
from statistics import NormalDist
from typing import Optional, Sequence, Set, Tuple

from .config import SwarmConfig
from .factory import FACTORY_HUB_OFFSETS, PARTS
from .warehouse import HUB_STALL_OFFSETS, WarehouseMap, structured_bay_point

Point = Tuple[float, float]

GOLDEN_ANGLE = 2.399963229728653
BAYS_PER_BASE = 20
BAY_SPACING = 24.0


def bay_point(base: Point, robot_id: int, structured: bool = False,
              factory_mode: bool = False) -> Point:
    """Each robot has its own parking/charging bay around a base."""
    if structured or factory_mode:
        return structured_bay_point(base, robot_id, factory_mode=factory_mode)
    n = max(1, robot_id)
    r = BAY_SPACING * math.sqrt(n - 0.5)
    a = n * GOLDEN_ANGLE
    return base[0] + r * math.cos(a), base[1] + r * math.sin(a)


def distance(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)


def part_carry_drain(part_type: str, default_drain: float) -> float:
    p = PARTS.get(part_type)
    return float(p['carry_drain']) if p else default_drain


class EnergyModel:
    """Nominal (estimated) energy cost of moving, lifting, and carrying parts."""

    def __init__(self, cfg: SwarmConfig, bases: Sequence[Point],
                 warehouse: Optional[WarehouseMap] = None):
        self.cfg = cfg
        self.bases = list(bases)
        self.disabled_bases: Set[int] = set()
        mode = int(round(cfg.warehouse_layout))
        self.warehouse = warehouse or WarehouseMap(
            cfg.map_width, cfg.map_height, cfg.robot_radius,
            structured=(mode > 0), mode=mode,
            one_way=(cfg.one_way_aisles > 0))
        self.drain_mean = 1.0
        self.drain_sd = 0.1
        self.z: Optional[float] = None
        self.refresh_config(cfg)

    def refresh_config(self, cfg: Optional[SwarmConfig] = None) -> None:
        if cfg is not None:
            self.cfg = cfg
        if hasattr(self.warehouse, 'set_one_way'):
            self.warehouse.set_one_way(self.cfg.one_way_aisles > 0)
        v, n = self.cfg.drain_variance, self.cfg.drain_noise
        self.drain_mean = 1.0 + v / 2.0
        var_fleet = v * v / 12.0
        self.drain_sd = math.sqrt(var_fleet + n * n * (var_fleet + self.drain_mean ** 2))
        eps = self.cfg.risk_epsilon
        self.z = NormalDist().inv_cdf(1.0 - min(max(eps, 1e-6), 0.5)) if eps > 0 else None

    @property
    def structured(self) -> bool:
        return self.warehouse.structured

    @property
    def factory_mode(self) -> bool:
        return self.warehouse.factory_mode

    @property
    def bays_count(self) -> int:
        if self.factory_mode:
            return len(FACTORY_HUB_OFFSETS)
        return len(HUB_STALL_OFFSETS) if self.structured else BAYS_PER_BASE

    def bay_at(self, base: Point, slot_id: int) -> Point:
        return bay_point(base, slot_id, structured=self.structured, factory_mode=self.factory_mode)

    def active_bases(self) -> Sequence[Tuple[int, Point]]:
        online = [(i, b) for i, b in enumerate(self.bases) if i not in self.disabled_bases]
        return online if online else list(enumerate(self.bases))

    # -- eligibility ------------------------------------------------------

    @property
    def chance_constrained(self) -> bool:
        return self.z is not None

    def planned_need(self, nominal: float, drain_mean: Optional[float] = None,
                     drain_sd: Optional[float] = None) -> float:
        if not self.chance_constrained:
            return nominal + self.cfg.reserve - self.cfg.safety_floor
        mu = self.drain_mean if drain_mean is None else drain_mean
        sd = self.drain_sd if drain_sd is None else drain_sd
        return (nominal + self.travel(self.cfg.dock_allowance)) * (mu + self.z * sd)

    def affordable(self, battery: float, nominal: float,
                   drain_mean: Optional[float] = None, drain_sd: Optional[float] = None) -> bool:
        if self.cfg.battery_aware <= 0:
            return True
        if not self.chance_constrained:
            return battery - nominal >= self.cfg.reserve
        return battery - self.planned_need(nominal, drain_mean, drain_sd) >= self.cfg.safety_floor

    def travel_dist(self, ax: float, ay: float, bx: float, by: float) -> float:
        if self.warehouse.obstacles:
            return self.warehouse.path_distance(ax, ay, bx, by)
        return distance(ax, ay, bx, by)

    def travel(self, dist: float) -> float:
        return dist * self.cfg.energy_per_unit

    def nearest_base(self, x: float, y: float,
                     robot_id: Optional[int] = None,
                     base_loads: Optional[dict] = None) -> Tuple[Point, float]:
        best_pt: Point = self.bases[0]
        best_dist = float('inf')
        best_score = float('inf')
        cap = max(1, int(round(self.cfg.chargers_per_base)))
        for idx, base in self.active_bases():
            point = self.bay_at(base, robot_id) if robot_id is not None else base
            d = self.travel_dist(x, y, point[0], point[1])
            overload = max(0, (base_loads.get(idx, 0) if base_loads else 0) - cap)
            score = d + overload * 65.0
            if score < best_score:
                best_score = score
                best_dist = d
                best_pt = point
        return best_pt, best_dist

    def return_energy(self, x: float, y: float, robot_id: Optional[int] = None) -> float:
        return self.travel(self.nearest_base(x, y, robot_id)[1])

    def carry_energy(self, task_x: float, task_y: float, drop: Optional[Point],
                     part_type: str = '') -> float:
        if drop is None:
            return 0.0
        mult = part_carry_drain(part_type, self.cfg.loaded_drain) if part_type else self.cfg.loaded_drain
        return self.travel(self.travel_dist(task_x, task_y, drop[0], drop[1])) * mult

    def mission_energy(self, from_x: float, from_y: float,
                       task_x: float, task_y: float, work_cost: float,
                       robot_id: Optional[int] = None, drop: Optional[Point] = None,
                       part_type: str = '') -> float:
        end = drop if drop is not None else (task_x, task_y)
        to_task = self.travel(self.travel_dist(from_x, from_y, task_x, task_y))
        return (to_task + work_cost + self.carry_energy(task_x, task_y, drop, part_type)
                + self.return_energy(end[0], end[1], robot_id))

    def best_case_energy(self, task_x: float, task_y: float, work_cost: float,
                         drop: Optional[Point] = None, part_type: str = '') -> float:
        _, d = self.nearest_base(task_x, task_y)
        end = drop if drop is not None else (task_x, task_y)
        return (self.travel(d) + work_cost + self.carry_energy(task_x, task_y, drop, part_type)
                + self.return_energy(end[0], end[1]))

    def is_serviceable(self, task_x: float, task_y: float, work_cost: float,
                       drop: Optional[Point] = None, part_type: str = '') -> bool:
        if self.cfg.battery_aware <= 0:
            return True
        need = self.best_case_energy(task_x, task_y, work_cost, drop, part_type)
        return self.affordable(self.cfg.battery_max, need)
