"""Structured Warehouse (`1000x600`, mode=1) and Integrated Smart Factory (`1800x1000`, mode=2)
layouts, station catalogues, and cached visibility-graph A* routing.

Pure Python (no ROS imports).
"""
from dataclasses import dataclass
import heapq
import math
from typing import Dict, List, Optional, Sequence, Tuple

from .factory import FACTORY_BASES, FACTORY_HUB_OFFSETS, RACK_PART_MAP

Point = Tuple[float, float]

WAREHOUSE_BASES: Tuple[Point, ...] = (
    (190.0, 300.0),
    (500.0, 300.0),
    (810.0, 300.0),
)

HUB_STALL_OFFSETS: Tuple[Point, ...] = tuple(
    (dx, dy)
    for dy in (-21.0, 21.0)
    for dx in (-90.0, -54.0, -18.0, 18.0, 54.0, 90.0)
)


@dataclass(frozen=True)
class Rect:
    id: str
    x: float
    y: float
    w: float
    h: float
    kind: str = 'rack'      # 'rack' | 'cell' | 'blockade'
    label: str = ''
    part_type: str = ''

    @property
    def x2(self) -> float:
        return self.x + self.w

    @property
    def y2(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w * 0.5

    @property
    def cy(self) -> float:
        return self.y + self.h * 0.5

    def contains(self, px: float, py: float, margin: float = 0.0) -> bool:
        return (self.x - margin <= px <= self.x + self.w + margin
                and self.y - margin <= py <= self.y + self.h + margin)

    def distance_to_point(self, px: float, py: float) -> float:
        dx = max(self.x - px, 0.0, px - (self.x + self.w))
        dy = max(self.y - py, 0.0, py - (self.y + self.h))
        return math.hypot(dx, dy)

    def nearest_point_outside(self, px: float, py: float, margin: float) -> Point:
        x0, y0 = self.x - margin, self.y - margin
        x1, y1 = self.x + self.w + margin, self.y + self.h + margin
        if not (x0 < px < x1 and y0 < py < y1):
            return px, py
        candidates = [
            (abs(px - x0), (x0 - 1.0, py)),
            (abs(x1 - px), (x1 + 1.0, py)),
            (abs(py - y0), (px, y0 - 1.0)),
            (abs(y1 - py), (px, y1 + 1.0)),
        ]
        return min(candidates, key=lambda item: item[0])[1]


@dataclass(frozen=True)
class Station:
    id: str
    label: str
    x: float
    y: float
    role: str   # 'inbound' | 'outbound' | 'pick_face' | 'scan_point' | 'cell_in' | 'cell_out'
    zone: str
    part_type: str = ''


@dataclass(frozen=True)
class Zone:
    id: str
    label: str
    x: float
    y: float
    w: float
    h: float
    kind: str   # 'inbound' | 'storage' | 'charging' | 'assembly' | 'outbound'


def structured_bay_point(base: Point, slot_id: int, factory_mode: bool = False) -> Point:
    """Structured parallel charging stall around `base` (1-indexed)."""
    offsets = FACTORY_HUB_OFFSETS if factory_mode else HUB_STALL_OFFSETS
    idx = (max(1, slot_id) - 1) % len(offsets)
    ring = (max(1, slot_id) - 1) // len(offsets)
    ox, oy = offsets[idx]
    if ring > 0:
        oy = (-50.0 if oy < 0 else 50.0)
    return base[0] + ox, base[1] + oy


def _seg_intersects_aabb(ax: float, ay: float, bx: float, by: float,
                         x0: float, y0: float, x1: float, y1: float) -> bool:
    dx = bx - ax
    dy = by - ay
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if abs(p) < 1e-12:
            if q < 0.0:
                return False
        else:
            t = q / p
            if p < 0.0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return t0 <= t1


# --- Mode 1 (1000 x 600 Warehouse) builders ----------------------------------

def build_default_racks() -> List[Rect]:
    racks: List[Rect] = []
    cols = [130.0, 268.0, 406.0, 548.0, 686.0, 824.0]
    w = 46.0
    for idx, x in enumerate(cols, start=1):
        racks.append(Rect(f'A{idx}', x, 72.0, w, 132.0, 'rack', f'A{idx}'))
        racks.append(Rect(f'B{idx}', x, 396.0, w, 132.0, 'rack', f'B{idx}'))
    return racks


def build_default_zones() -> List[Zone]:
    return [
        Zone('inbound', 'INBOUND RECEIVING', 8.0, 56.0, 58.0, 488.0, 'inbound'),
        Zone('north_storage', 'NORTH STORAGE · RACKS A1–A6', 118.0, 62.0, 764.0, 152.0, 'storage'),
        Zone('concourse', 'CENTRAL CHARGING & EXPRESS CONCOURSE', 100.0, 220.0, 800.0, 160.0, 'charging'),
        Zone('south_storage', 'SOUTH STORAGE · RACKS B1–B6', 118.0, 386.0, 764.0, 152.0, 'storage'),
        Zone('outbound', 'OUTBOUND PACK & SHIP', 934.0, 56.0, 58.0, 488.0, 'outbound'),
    ]


def build_default_stations(racks: Sequence[Rect]) -> List[Station]:
    stations: List[Station] = []
    for i, y in enumerate((102.0, 186.0, 414.0, 498.0), start=1):
        stations.append(Station(f'W{i}', f'Dock W{i}', 68.0, y, 'inbound', 'Inbound West'))
    for i, y in enumerate((102.0, 186.0, 414.0, 498.0), start=1):
        stations.append(Station(f'E{i}', f'Pack E{i}', 932.0, y, 'outbound', 'Outbound East'))
    offset = 22.0
    for rk in racks:
        if rk.kind != 'rack':
            continue
        wing = 'North Wing' if rk.cy < 300 else 'South Wing'
        for b_idx, frac in enumerate((0.24, 0.50, 0.76), start=1):
            py = round(rk.y + rk.h * frac, 1)
            lx, rx = round(rk.x - offset, 1), round(rk.x2 + offset, 1)
            stations.append(Station(f'{rk.id}-L{b_idx}', f'{rk.label}·W{b_idx}', lx, py, 'pick_face', wing))
            stations.append(Station(f'{rk.id}-R{b_idx}', f'{rk.label}·E{b_idx}', rx, py, 'pick_face', wing))
            if b_idx == 2:
                stations.append(Station(f'{rk.id}-S', f'{rk.label} Scan', lx, py, 'scan_point', wing))
    return stations


# --- Mode 2 (1800 x 1000 High-Efficiency ABC-Slotted WMS Facility) builders --

RACK_SHORT_LABELS: Dict[str, str] = {
    'C1': 'C1 · Bulk Pallet',   'C2': 'C2 · Bulk Pallet',
    'C3': 'C3 · Bulk Pallet',   'C4': 'C4 · ABC Replen',
    'B1': 'B1 · Std Totes',     'B2': 'B2 · Std Totes',
    'B3': 'B3 · Cold/Fragile',  'B4': 'B4 · Cold/Fragile',
    'A1': 'A1 · Golden Fast',   'A2': 'A2 · Golden Fast',
    'A3': 'A3 · Golden Fast',   'A4': 'A4 · Prime Fragile',
}


def build_factory_structures() -> List[Rect]:
    """12 three-tier ABC velocity-slotted racks (Zones C, B, A) + 4 Goods-to-Person Put-Walls (P1..P4)."""
    out: List[Rect] = []
    w = 52.0
    h = 286.0
    rack_cols = [
        (170.0, 'C1', 'C2'),
        (340.0, 'C3', 'C4'),
        (530.0, 'B1', 'B2'),
        (700.0, 'B3', 'B4'),
        (890.0, 'A1', 'A2'),
        (1060.0, 'A3', 'A4'),
    ]
    for x, north_id, south_id in rack_cols:
        pt_n = RACK_PART_MAP.get(north_id, 'std_tote')
        pt_s = RACK_PART_MAP.get(south_id, 'std_tote')
        out.append(Rect(north_id, x, 88.0, w, h, 'rack', RACK_SHORT_LABELS[north_id], pt_n))
        out.append(Rect(south_id, x, 626.0, w, h, 'rack', RACK_SHORT_LABELS[south_id], pt_s))

    # 4 High-Speed Goods-to-Person Put-Wall & Pack Stations centered at cx=1395.0
    pack_specs = [
        ('P1', 'P1 · Express Prime',   165.0),
        ('P2', 'P2 · Multi-Item',      355.0),
        ('P3', 'P3 · Fragile & Cold',  645.0),
        ('P4', 'P4 · Bulk Palletizer', 835.0),
    ]
    for pid, lbl, cy in pack_specs:
        out.append(Rect(pid, 1343.0, cy - 48.0, 104.0, 96.0, 'cell', lbl))
    return out


def build_factory_zones() -> List[Zone]:
    return [
        Zone('inbound', 'INBOUND RECEIVING & DECANT DOCKS', 12.0, 72.0, 82.0, 856.0, 'inbound'),
        Zone('zone_c_n', 'ZONE C · BULK PALLET RESERVE (NORTH)', 152.0, 72.0, 260.0, 316.0, 'storage'),
        Zone('zone_b_n', 'ZONE B · STANDARD & COLD STORAGE (NORTH)', 512.0, 72.0, 260.0, 316.0, 'storage'),
        Zone('zone_a_n', 'ZONE A · GOLDEN FAST-MOVERS (NORTH)', 872.0, 72.0, 260.0, 316.0, 'storage'),
        Zone('superhighway', 'CENTRAL CHARGING & EXPRESS SUPERHIGHWAY', 140.0, 400.0, 1520.0, 200.0, 'charging'),
        Zone('zone_c_s', 'ZONE C · BULK RESERVE & REPLEN (SOUTH)', 152.0, 612.0, 260.0, 316.0, 'storage'),
        Zone('zone_b_s', 'ZONE B · STANDARD & COLD STORAGE (SOUTH)', 512.0, 612.0, 260.0, 316.0, 'storage'),
        Zone('zone_a_s', 'ZONE A · GOLDEN FAST-MOVERS (SOUTH)', 872.0, 612.0, 260.0, 316.0, 'storage'),
        Zone('putwalls', 'GOODS-TO-PERSON PUT-WALLS & PACK (P1–P4)', 1275.0, 88.0, 235.0, 824.0, 'assembly'),
        Zone('outbound', 'OUTBOUND CARRIER LINEHAUL DOCKS', 1680.0, 88.0, 106.0, 824.0, 'outbound'),
    ]


def build_factory_stations(structures: Sequence[Rect]) -> List[Station]:
    stations: List[Station] = []
    dock_specs = [
        ('W1', 'Recv Dock W1 (Bulk)',    165.0, 'bulk_pallet'),
        ('W2', 'Recv Dock W2 (Std)',     335.0, 'std_tote'),
        ('W3', 'Recv Dock W3 (Express)', 665.0, 'fast_tote'),
        ('W4', 'Recv Dock W4 (Cold)',    835.0, 'fragile_bin'),
    ]
    for did, lbl, y, pt in dock_specs:
        stations.append(Station(did, lbl, 82.0, y, 'inbound', 'Inbound Receiving', pt))

    carrier_labels = (
        'Carrier Dock E1 (Prime Air)',
        'Carrier Dock E2 (Parcel Ground)',
        'Carrier Dock E3 (Cold Chain)',
        'Carrier Dock E4 (LTL Freight)',
    )
    for i, (y, clbl) in enumerate(zip((165.0, 355.0, 645.0, 835.0), carrier_labels), start=1):
        stations.append(Station(f'E{i}', clbl, 1715.0, y, 'outbound', 'Outbound Shipping', 'ship_cage'))

    offset = 26.0
    for rk in structures:
        if rk.kind == 'rack':
            wing = 'North Racks' if rk.cy < 500 else 'South Racks'
            for b_idx in range(5):
                py = round(rk.y + (b_idx + 0.5) * (rk.h / 5.0), 1)
                lx, rx = round(rk.x - offset, 1), round(rk.x2 + offset, 1)
                stations.append(Station(f'{rk.id}-L{b_idx + 1}', f'{rk.id}·W{b_idx + 1}', lx, py, 'pick_face', wing, rk.part_type))
                stations.append(Station(f'{rk.id}-R{b_idx + 1}', f'{rk.id}·E{b_idx + 1}', rx, py, 'pick_face', wing, rk.part_type))
                if b_idx == 2:
                    stations.append(Station(f'{rk.id}-S', f'{rk.id} Cycle-Audit', lx, py, 'scan_point', wing, rk.part_type))
        elif rk.kind == 'cell':
            stations.append(Station(f'{rk.id}-IN', f'{rk.id} Put-Wall', rk.cx - 80.0, rk.cy, 'cell_in', 'Pack Wall'))
            stations.append(Station(f'{rk.id}-OUT', f'{rk.id} Dispatch', rk.cx + 80.0, rk.cy, 'cell_out', 'Pack Wall'))
    return stations


PRESET_BLOCKADES: Dict[str, List[Rect]] = {
    'aisle_spill': [
        Rect('blk_central_n', 456.0, 114.0, 88.0, 44.0, 'blockade', 'Spill C-North'),
        Rect('blk_aisle_s', 318.0, 440.0, 84.0, 44.0, 'blockade', 'Spill B2-B3'),
    ],
    'factory_spill': [
        Rect('blk_f_aisle_c', 238.0, 195.0, 86.0, 56.0, 'blockade', 'Spill Aisle C1-C3'),
        Rect('blk_f_golden', 958.0, 725.0, 86.0, 56.0, 'blockade', 'Spill Golden A2-A4'),
        Rect('blk_f_putwall', 1175.0, 325.0, 96.0, 60.0, 'blockade', 'Spill Put-Wall P2'),
    ],
}

# Alternating Kiva-style one-way vertical rack aisles: -1 = Northbound (-y), +1 = Southbound (+y)
WAREHOUSE_AISLE_DIR: Dict[int, int] = {
    86: -1, 222: 1, 360: -1, 500: 1, 640: -1, 778: 1, 914: -1,
}
FACTORY_AISLE_DIR: Dict[int, int] = {
    118: -1, 281: 1, 461: -1, 641: 1, 821: -1, 1001: 1, 1185: -1, 1285: 1,
}


class WarehouseMap:
    """Obstacle-aware geometry, station lookup, and cached visibility-graph A* planner."""

    def __init__(self, width: float = 1000.0, height: float = 600.0,
                 robot_radius: float = 13.0, structured: bool = True,
                 mode: Optional[int] = None,
                 extra_obstacles: Sequence[Rect] = (),
                 one_way: bool = False):
        self.width = width
        self.height = height
        self.robot_radius = robot_radius
        self.nav_margin = robot_radius + 5.0
        self.wall_margin = robot_radius + 2.0
        self.one_way = bool(one_way)
        if mode is None:
            self.mode = (2 if width >= 1500.0 else 1) if structured else 0
        else:
            self.mode = int(mode)
        self.structured = self.mode > 0
        if self.mode >= 2:
            all_structs = build_factory_structures()
            self.racks = [r for r in all_structs if r.kind == 'rack']
            self.cells_rects = [r for r in all_structs if r.kind == 'cell']
            self.zones = build_factory_zones()
            self.stations = build_factory_stations(all_structs)
            self.aisle_dir = dict(FACTORY_AISLE_DIR)
        elif self.mode == 1:
            self.racks = build_default_racks()
            self.cells_rects = []
            self.zones = build_default_zones()
            self.stations = build_default_stations(self.racks)
            self.aisle_dir = dict(WAREHOUSE_AISLE_DIR)
        else:
            self.racks = []
            self.cells_rects = []
            self.zones = []
            self.stations = []
            self.aisle_dir = {}

        self.blockades: List[Rect] = list(extra_obstacles)
        self._nodes: List[Point] = []
        self._adj: List[List[Tuple[int, float]]] = []
        self._dist_matrix: List[List[float]] = []
        self._next_hop: List[List[int]] = []
        self._dist_direct: List[List[float]] = []
        self._next_hop_direct: List[List[int]] = []
        self._path_cache: Dict[Tuple[int, int, int, int, int], Tuple[float, Tuple[Point, ...]]] = {}
        self.rebuild()

    def set_one_way(self, enabled: bool) -> None:
        flag = bool(enabled)
        if flag != self.one_way:
            self.one_way = flag
            self.rebuild()

    @property
    def factory_mode(self) -> bool:
        return self.mode >= 2

    @property
    def obstacles(self) -> List[Rect]:
        return self.racks + self.cells_rects + self.blockades

    def set_blockades(self, blockades: Sequence[Rect]) -> None:
        self.blockades = list(blockades)
        self.rebuild()

    def add_blockade(self, rect: Rect) -> None:
        self.blockades = [b for b in self.blockades if b.id != rect.id] + [rect]
        self.rebuild()

    def clear_blockades(self) -> None:
        if self.blockades:
            self.blockades = []
            self.rebuild()

    def is_free(self, x: float, y: float, margin: Optional[float] = None) -> bool:
        m = self.wall_margin if margin is None else margin
        if x < m or x > self.width - m or y < m or y > self.height - m:
            return False
        return not any(obs.contains(x, y, m) for obs in self.obstacles)

    def clamp_free(self, x: float, y: float, margin: Optional[float] = None) -> Point:
        m = self.nav_margin if margin is None else margin
        px = max(m, min(self.width - m, x))
        py = max(m, min(self.height - m, y))
        for _ in range(4):
            moved = False
            for obs in self.obstacles:
                if obs.contains(px, py, m):
                    px, py = obs.nearest_point_outside(px, py, m)
                    px = max(m, min(self.width - m, px))
                    py = max(m, min(self.height - m, py))
                    moved = True
            if not moved:
                break
        return px, py

    def line_of_sight(self, ax: float, ay: float, bx: float, by: float,
                      margin: Optional[float] = None) -> bool:
        if not self.obstacles:
            return True
        m = self.nav_margin if margin is None else margin
        for obs in self.obstacles:
            if _seg_intersects_aabb(ax, ay, bx, by,
                                    obs.x - m, obs.y - m, obs.x2 + m, obs.y2 + m):
                return False
        return True

    def _violates_one_way(self, ax: float, ay: float, bx: float, by: float) -> bool:
        """True if segment `(ax,ay)->(bx,by)` drives counter-flow inside a vertical rack aisle."""
        if not self.one_way or not self.aisle_dir:
            return False
        dy = by - ay
        if abs(bx - ax) > 48.0 or abs(dy) < 55.0:
            return False
        y_lo, y_hi = min(ay, by), max(ay, by)
        if self.mode >= 2:
            in_rack_band = (y_lo < 378.0 and y_hi > 96.0) or (y_lo < 916.0 and y_hi > 624.0)
        else:
            in_rack_band = (y_lo < 206.0 and y_hi > 70.0) or (y_lo < 530.0 and y_hi > 394.0)
        if not in_rack_band:
            return False
        mx = 0.5 * (ax + bx)
        nearest_x = min(self.aisle_dir, key=lambda kx: abs(kx - mx))
        if abs(nearest_x - mx) > 54.0:
            return False
        return (dy * self.aisle_dir[nearest_x]) < 0

    def _directed_edge_cost(self, ax: float, ay: float, bx: float, by: float, d: float) -> float:
        if not self.one_way:
            return d
        if self._violates_one_way(ax, ay, bx, by):
            return d * 4.2
        if self.mode >= 2 and abs(by - ay) <= 22.0 and abs(bx - ax) >= 60.0:
            my = 0.5 * (ay + by)
            if abs(my - 412.0) <= 16.0 and bx < ax:
                return d * 1.32
            if abs(my - 588.0) <= 16.0 and bx > ax:
                return d * 1.32
        return d

    def rebuild(self) -> None:
        self._path_cache.clear()
        if not self.obstacles:
            self._nodes = []
            self._adj = []
            self._dist_matrix = []
            self._next_hop = []
            self._dist_direct = []
            self._next_hop_direct = []
            return

        cand: List[Point] = []
        if self.mode >= 2:
            aisle_xs = [118.0, 281.0, 461.0, 641.0, 821.0, 1001.0, 1185.0, 1285.0, 1505.0, 1655.0]
            highway_ys = [46.0, 165.0, 260.0, 412.0, 500.0, 588.0, 740.0, 835.0, 954.0]
            for x in aisle_xs:
                for y in highway_ys:
                    cand.append((x, y))
        elif self.mode == 1:
            aisle_xs = [86.0, 222.0, 360.0, 500.0, 640.0, 778.0, 914.0]
            highway_ys = [38.0, 138.0, 236.0, 300.0, 364.0, 462.0, 562.0]
            for x in aisle_xs:
                for y in highway_ys:
                    cand.append((x, y))

        pad = self.nav_margin + 5.0
        corner_sources = self.blockades if self.structured else self.obstacles
        for obs in corner_sources:
            for cx in (obs.x - pad, obs.x2 + pad):
                for cy in (obs.y - pad, obs.y2 + pad):
                    cand.append((cx, cy))

        nodes: List[Point] = []
        for x, y in cand:
            if self.is_free(x, y, self.nav_margin - 1.0):
                if all(math.hypot(x - nx, y - ny) > 10.0 for nx, ny in nodes):
                    nodes.append((x, y))

        n = len(nodes)
        INF = float('inf')
        dist_dir = [[INF] * n for _ in range(n)]
        nxt_dir = [[-1] * n for _ in range(n)]
        dist_ow = [[INF] * n for _ in range(n)]
        nxt_ow = [[-1] * n for _ in range(n)]
        adj: List[List[Tuple[int, float]]] = [[] for _ in range(n)]

        for i in range(n):
            dist_dir[i][i] = dist_ow[i][i] = 0.0
            nxt_dir[i][i] = nxt_ow[i][i] = i
            ax, ay = nodes[i]
            for j in range(i + 1, n):
                bx, by = nodes[j]
                if self.line_of_sight(ax, ay, bx, by, self.nav_margin - 1.5):
                    d = math.hypot(ax - bx, ay - by)
                    dist_dir[i][j] = dist_dir[j][i] = d
                    nxt_dir[i][j] = j
                    nxt_dir[j][i] = i
                    dist_ow[i][j] = self._directed_edge_cost(ax, ay, bx, by, d)
                    dist_ow[j][i] = self._directed_edge_cost(bx, by, ax, ay, d)
                    nxt_ow[i][j] = j
                    nxt_ow[j][i] = i
                    adj[i].append((j, d))
                    adj[j].append((i, d))

        for k in range(n):
            dk_d = dist_dir[k]
            for i in range(n):
                dik = dist_dir[i][k]
                if dik == INF:
                    continue
                di = dist_dir[i]
                ni = nxt_dir[i]
                nik = ni[k]
                for j in range(n):
                    alt = dik + dk_d[j]
                    if alt < di[j]:
                        di[j] = alt
                        ni[j] = nik

        if self.one_way:
            for k in range(n):
                dk_o = dist_ow[k]
                for i in range(n):
                    dik = dist_ow[i][k]
                    if dik == INF:
                        continue
                    di = dist_ow[i]
                    ni = nxt_ow[i]
                    nik = ni[k]
                    for j in range(n):
                        alt = dik + dk_o[j]
                        if alt < di[j]:
                            di[j] = alt
                            ni[j] = nik
        else:
            dist_ow = dist_dir
            nxt_ow = nxt_dir

        self._nodes = nodes
        self._adj = adj
        self._dist_direct = dist_dir
        self._next_hop_direct = nxt_dir
        self._dist_matrix = dist_ow
        self._next_hop = nxt_ow

    def route(self, ax: float, ay: float, bx: float, by: float,
              emergency: bool = False) -> Tuple[float, Tuple[Point, ...]]:
        if not self.obstacles:
            return math.hypot(bx - ax, by - ay), ((bx, by),)

        use_ow = self.one_way and not emergency
        if (not use_ow or not self._violates_one_way(ax, ay, bx, by)) and self.line_of_sight(ax, ay, bx, by, self.nav_margin - 2.0):
            return math.hypot(bx - ax, by - ay), ((bx, by),)

        cell_sz = 16.0 if self.mode >= 2 else 12.0
        key = (int(ax // cell_sz), int(ay // cell_sz),
               int(bx // cell_sz), int(by // cell_sz),
               1 if use_ow else 0)
        cached = self._path_cache.get(key)
        if cached is not None:
            pts = cached[1][:-1] + ((bx, by),)
            total = self._polyline_len((ax, ay), pts)
            return total, pts

        sa = self.clamp_free(ax, ay, self.wall_margin + 1.0)
        sb = self.clamp_free(bx, by, self.wall_margin + 1.0)
        escaped = math.hypot(sa[0] - ax, sa[1] - ay) > 1.5
        if (not use_ow or not self._violates_one_way(sa[0], sa[1], sb[0], sb[1])) and self.line_of_sight(sa[0], sa[1], sb[0], sb[1], self.nav_margin - 2.5):
            wps = (sa, (bx, by)) if escaped else ((bx, by),)
            res = (self._polyline_len((ax, ay), wps), wps)
            if len(self._path_cache) > 40000:
                self._path_cache.clear()
            self._path_cache[key] = res
            return res

        nodes = self._nodes
        n = len(nodes)
        if n == 0:
            return math.hypot(bx - ax, by - ay), ((bx, by),)

        s_order = sorted(range(n), key=lambda i: abs(nodes[i][0] - sa[0]) + abs(nodes[i][1] - sa[1]))[:10]
        g_order = sorted(range(n), key=lambda i: abs(nodes[i][0] - sb[0]) + abs(nodes[i][1] - sb[1]))[:10]

        start_links: List[Tuple[int, float]] = []
        goal_links: List[Tuple[int, float]] = []
        for i in s_order:
            nx, ny = nodes[i]
            if self.line_of_sight(sa[0], sa[1], nx, ny, self.nav_margin - 2.5):
                d0 = math.hypot(nx - sa[0], ny - sa[1])
                start_links.append((i, self._directed_edge_cost(sa[0], sa[1], nx, ny, d0) if use_ow else d0))
        for i in g_order:
            nx, ny = nodes[i]
            if self.line_of_sight(sb[0], sb[1], nx, ny, self.nav_margin - 2.5):
                d0 = math.hypot(nx - sb[0], ny - sb[1])
                goal_links.append((i, self._directed_edge_cost(nx, ny, sb[0], sb[1], d0) if use_ow else d0))

        if not start_links:
            si0 = s_order[0]
            start_links.append((si0, math.hypot(nodes[si0][0] - sa[0], nodes[si0][1] - sa[1])))
        if not goal_links:
            gj0 = g_order[0]
            goal_links.append((gj0, math.hypot(nodes[gj0][0] - sb[0], nodes[gj0][1] - sb[1])))

        best_d = float('inf')
        best_pair: Optional[Tuple[int, int]] = None
        dm = self._dist_matrix if use_ow else self._dist_direct
        nh = self._next_hop if use_ow else self._next_hop_direct
        for si, sd in start_links:
            dsi = dm[si]
            for gj, gd in goal_links:
                cand_d = sd + dsi[gj] + gd
                if cand_d < best_d:
                    best_d = cand_d
                    best_pair = (si, gj)

        if best_pair is None or not math.isfinite(best_d):
            pts = self._grid_fallback(sa, sb, (bx, by))
            if escaped:
                pts = (sa,) + pts
            total = self._polyline_len((ax, ay), pts)
            res = (total, pts)
            if len(self._path_cache) > 40000:
                self._path_cache.clear()
            self._path_cache[key] = res
            return res

        si, gj = best_pair
        chain: List[Point] = [sa] if escaped else [(ax, ay)]
        cur = si
        guard = 0
        while cur != -1 and guard <= n:
            chain.append(nodes[cur])
            if cur == gj:
                break
            cur = nh[cur][gj]
            guard += 1
        chain.append((bx, by))

        smoothed = self._smooth_chain(chain, respect_one_way=use_ow)
        waypoints = ((sa,) + tuple(smoothed[1:])) if escaped else tuple(smoothed[1:])
        total = self._polyline_len((ax, ay), waypoints)
        res = (total, waypoints)
        if len(self._path_cache) > 40000:
            self._path_cache.clear()
        self._path_cache[key] = res
        return total, waypoints

    def path_distance(self, ax: float, ay: float, bx: float, by: float) -> float:
        return self.route(ax, ay, bx, by)[0]

    def point_along_route(self, ax: float, ay: float, bx: float, by: float, frac: float) -> Point:
        total, wps = self.route(ax, ay, bx, by)
        if total <= 1e-6 or frac <= 0.0:
            return ax, ay
        if frac >= 1.0:
            return bx, by
        target = total * frac
        px, py = ax, ay
        acc = 0.0
        for wx, wy in wps:
            seg = math.hypot(wx - px, wy - py)
            if acc + seg >= target and seg > 1e-6:
                t = (target - acc) / seg
                rx = px + (wx - px) * t
                ry = py + (wy - py) * t
                return self.clamp_free(rx, ry, self.nav_margin)
            acc += seg
            px, py = wx, wy
        return bx, by

    def station_label_near(self, x: float, y: float, radius: float = 34.0) -> str:
        best: Optional[Station] = None
        bd = radius
        for st in self.stations:
            d = math.hypot(st.x - x, st.y - y)
            if d < bd:
                bd = d
                best = st
        return best.label if best else ''

    def _smooth_chain(self, chain: List[Point], respect_one_way: bool = False) -> List[Point]:
        if len(chain) <= 2:
            return chain
        out = [chain[0]]
        i = 0
        while i < len(chain) - 1:
            nxt_i = i + 1
            for j in range(len(chain) - 1, i + 1, -1):
                if respect_one_way and self._violates_one_way(chain[i][0], chain[i][1], chain[j][0], chain[j][1]):
                    continue
                if self.line_of_sight(chain[i][0], chain[i][1], chain[j][0], chain[j][1],
                                      self.nav_margin - 2.0):
                    nxt_i = j
                    break
            out.append(chain[nxt_i])
            i = nxt_i
        return out

    @staticmethod
    def _polyline_len(start: Point, wps: Sequence[Point]) -> float:
        total = 0.0
        px, py = start
        for wx, wy in wps:
            total += math.hypot(wx - px, wy - py)
            px, py = wx, wy
        return total

    def _grid_fallback(self, sa: Point, sb: Point, exact_goal: Point) -> Tuple[Point, ...]:
        step = 24.0 if self.mode >= 2 else 20.0
        cols, rows = int(self.width // step), int(self.height // step)
        sc = (max(1, min(cols - 1, int(round(sa[0] / step)))),
              max(1, min(rows - 1, int(round(sa[1] / step)))))
        gc = (max(1, min(cols - 1, int(round(sb[0] / step)))),
              max(1, min(rows - 1, int(round(sb[1] / step)))))
        pq = [(0.0, sc)]
        g_cost = {sc: 0.0}
        parent: Dict[Tuple[int, int], Tuple[int, int]] = {}
        dirs = ((-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
                (-1, -1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (1, 1, 1.4142))
        while pq:
            _, cur = heapq.heappop(pq)
            if cur == gc:
                break
            cx, cy = cur
            for dx, dy, w in dirs:
                nx, ny = cx + dx, cy + dy
                if not (1 <= nx < cols and 1 <= ny < rows):
                    continue
                wx, wy = nx * step, ny * step
                if not self.is_free(wx, wy, self.wall_margin):
                    continue
                ng = g_cost[cur] + w * step
                if ng < g_cost.get((nx, ny), float('inf')):
                    g_cost[(nx, ny)] = ng
                    parent[(nx, ny)] = cur
                    h = math.hypot(gc[0] - nx, gc[1] - ny) * step
                    heapq.heappush(pq, (ng + h, (nx, ny)))
        if gc not in parent and sc != gc:
            return (exact_goal,)
        cells = [gc]
        cur = gc
        while cur in parent:
            cur = parent[cur]
            cells.append(cur)
        cells.reverse()
        chain = [sa] + [(c[0] * step, c[1] * step) for c in cells[1:-1]] + [exact_goal]
        return tuple(self._smooth_chain(chain)[1:])

    def to_dict(self) -> dict:
        lanes = []
        if self.mode >= 2:
            for ax, d in sorted(self.aisle_dir.items()):
                lanes.append(dict(x=ax, y1=98.0, y2=368.0, dir='N' if d < 0 else 'S'))
                lanes.append(dict(x=ax, y1=632.0, y2=906.0, dir='N' if d < 0 else 'S'))
        elif self.mode == 1:
            for ax, d in sorted(self.aisle_dir.items()):
                lanes.append(dict(x=ax, y1=76.0, y2=200.0, dir='N' if d < 0 else 'S'))
                lanes.append(dict(x=ax, y1=400.0, y2=524.0, dir='N' if d < 0 else 'S'))
        return {
            'structured': self.structured,
            'mode': self.mode,
            'one_way': self.one_way,
            'width': self.width,
            'height': self.height,
            'aisle_lanes': lanes,
            'racks': [dict(id=r.id, x=r.x, y=r.y, w=r.w, h=r.h, kind=r.kind,
                           label=r.label, part=r.part_type)
                      for r in self.racks],
            'cells': [dict(id=c.id, x=c.x, y=c.y, w=c.w, h=c.h, kind=c.kind, label=c.label)
                      for c in self.cells_rects],
            'blockades': [dict(id=b.id, x=b.x, y=b.y, w=b.w, h=b.h, kind=b.kind, label=b.label)
                          for b in self.blockades],
            'zones': [dict(id=z.id, label=z.label, x=z.x, y=z.y, w=z.w, h=z.h, kind=z.kind)
                      for z in self.zones],
            'stations': [dict(id=s.id, label=s.label, x=s.x, y=s.y, role=s.role,
                              zone=s.zone, part=s.part_type)
                         for s in self.stations],
        }
