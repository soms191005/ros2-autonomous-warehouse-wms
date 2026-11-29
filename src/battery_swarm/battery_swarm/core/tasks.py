"""Task kinds and semantic warehouse task generation. Pure logic, no ROS.

Robots are type-agnostic (any robot can do any task, like the identical drive
units of a goods-to-person warehouse). What differs is the *task*: how long it
ties a robot up, how much battery the work itself uses, and whether it moves a
load from a pickup point to a drop-off point (travel while loaded drains more,
see `SwarmConfig.loaded_drain`).

When a structured `WarehouseMap` is active, tasks spawn at realistic stations:
  - Pick: rack pick-faces along storage aisles (A1..A6, B1..B6)
  - Transport: Rack -> Outbound Pack Station (order fulfillment) or
               Inbound Receiving Dock -> Rack / Pack Station (cross-dock / putaway)
  - Scan: barcode/RFID scan points along storage aisles
  - Restock: pallet replenishment at Inbound Docks or deep rack bays
"""
from dataclasses import dataclass
import math
import random
from typing import Dict, Optional, Sequence, Tuple

from .config import DEFAULT_BASES
from .warehouse import WarehouseMap

PICK = 'pick'
TRANSPORT = 'transport'
SCAN = 'scan'
RESTOCK = 'restock'


@dataclass(frozen=True)
class TaskKind:
    name: str
    label: str
    work_time: float                    # simulated seconds of on-site work (load+unload for transport)
    work_energy: Tuple[float, float]    # battery % the work itself uses (uniform range)
    weight: float                       # share of automatically generated tasks
    two_point: bool = False             # pickup -> drop-off


KINDS: Dict[str, TaskKind] = {k.name: k for k in (
    TaskKind(PICK, 'Pick', 3.0, (1.5, 3.0), 0.40),
    TaskKind(TRANSPORT, 'Transport', 4.0, (2.0, 4.0), 0.35, two_point=True),
    TaskKind(SCAN, 'Inventory scan', 8.0, (2.0, 4.0), 0.15),
    TaskKind(RESTOCK, 'Restock', 15.0, (6.0, 10.0), 0.10),
)}

MIN_TRANSPORT = 150.0   # a drop-off is at least this far from its pickup
EDGE = 30.0             # keep generated points this far from the map edge
PAD_CLEAR = 130.0       # ...and outside the charging pads in open-field mode
HUB_CLEAR = 70.0        # clearance from structured hub center


def kind_of(name: Optional[str]) -> TaskKind:
    return KINDS.get(name or PICK, KINDS[PICK])


def _point(rng: random.Random, width: float, height: float,
           bases: Sequence[Tuple[float, float]],
           warehouse: Optional[WarehouseMap] = None) -> Tuple[float, float]:
    """A walkable storage-area point outside charging pads and obstacles."""
    clear = HUB_CLEAR if (warehouse and warehouse.structured) else PAD_CLEAR
    for _ in range(200):
        x, y = rng.uniform(EDGE, width - EDGE), rng.uniform(EDGE, height - EDGE)
        if not all(math.hypot(x - bx, y - by) >= clear for bx, by in bases):
            continue
        if warehouse and not warehouse.is_free(x, y, warehouse.nav_margin):
            continue
        return x, y
    return width * 0.5, EDGE + 10.0


def _warehouse_task_points(rng: random.Random, kind_name: str,
                           warehouse: WarehouseMap) -> Tuple[Tuple[float, float], Optional[Tuple[float, float]]]:
    inbound = [s for s in warehouse.stations if s.role == 'inbound' and warehouse.is_free(s.x, s.y)]
    outbound = [s for s in warehouse.stations if s.role == 'outbound' and warehouse.is_free(s.x, s.y)]
    picks = [s for s in warehouse.stations if s.role == 'pick_face' and warehouse.is_free(s.x, s.y)]
    scans = [s for s in warehouse.stations if s.role == 'scan_point' and warehouse.is_free(s.x, s.y)]

    def jitter(st):
        # Slight +/- 3u variation along Y so consecutive tasks at same face don't stack identically
        jy = rng.uniform(-3.0, 3.0)
        return warehouse.clamp_free(st.x, st.y + jy, warehouse.wall_margin + 2.0)

    if kind_name == PICK and picks:
        return jitter(rng.choice(picks)), None

    if kind_name == SCAN and (scans or picks):
        return jitter(rng.choice(scans or picks)), None

    if kind_name == RESTOCK and (inbound or picks):
        pool = inbound if (inbound and rng.random() < 0.55) else (picks or inbound)
        return jitter(rng.choice(pool)), None

    if kind_name == TRANSPORT and picks and outbound:
        roll = rng.random()
        if roll < 0.60:
            # Order fulfillment: Rack Pick-Face -> Outbound Pack Station
            src = jitter(rng.choice(picks))
            candidates = [s for s in outbound if math.hypot(s.x - src[0], s.y - src[1]) >= MIN_TRANSPORT]
            dst = jitter(rng.choice(candidates or outbound))
            return src, dst
        if inbound and roll < 0.88:
            # Putaway: Inbound Receiving Dock -> Storage Rack Face
            src = jitter(rng.choice(inbound))
            candidates = [s for s in picks if math.hypot(s.x - src[0], s.y - src[1]) >= MIN_TRANSPORT]
            dst = jitter(rng.choice(candidates or picks))
            return src, dst
        if inbound:
            # Cross-dock express: Inbound Dock -> Outbound Pack Station
            src = jitter(rng.choice(inbound))
            dst = jitter(rng.choice(outbound))
            return src, dst

    p1 = _point(rng, warehouse.width, warehouse.height, (), warehouse)
    if kind_name == TRANSPORT:
        for _ in range(100):
            p2 = _point(rng, warehouse.width, warehouse.height, (), warehouse)
            if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) >= MIN_TRANSPORT:
                return p1, p2
        return p1, (warehouse.width - 70.0, warehouse.height - 90.0)
    return p1, None


def random_task(rng: random.Random, width: float = 1000.0, height: float = 600.0,
                bases: Sequence[Tuple[float, float]] = DEFAULT_BASES,
                warehouse: Optional[WarehouseMap] = None) -> dict:
    """One random task, drawn from the kind mix: keyword arguments for Allocator.add_task."""
    names = list(KINDS)
    kind = KINDS[rng.choices(names, weights=[KINDS[n].weight for n in names])[0]]
    if warehouse is not None and warehouse.structured:
        (x, y), drop = _warehouse_task_points(rng, kind.name, warehouse)
    else:
        x, y = _point(rng, width, height, bases, warehouse)
        drop = None
        if kind.two_point:
            while True:
                dx, dy = _point(rng, width, height, bases, warehouse)
                if math.hypot(dx - x, dy - y) >= MIN_TRANSPORT:
                    drop = (dx, dy)
                    break
    return dict(x=round(x, 1), y=round(y, 1), priority=rng.randint(1, 5),
                work_cost=round(rng.uniform(*kind.work_energy), 2),
                kind=kind.name,
                drop=(round(drop[0], 1), round(drop[1], 1)) if drop else None)
