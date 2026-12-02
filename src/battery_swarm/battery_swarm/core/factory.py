"""Ultra-High-Efficiency Warehouse Management System (WMS) & Intralogistics Engine (`1800 x 1000`).
Pure Python, no ROS imports.

Models a textbook high-throughput Goods-to-Person Fulfillment Center:
  1. Inbound Receiving & Decant Docks (W1..W4): supplier pallets/totes arrive and trigger
     directed **Putaway** into ABC velocity-slotted 3-tier racks.
  2. 12 Three-Tier Smart Storage Racks (`C1..C4` Bulk Reserve, `B1..B4` Standard Velocity,
     `A1..A4` Golden-Zone Fast Movers right next to the Pack Wall!):
       - ~62% of picks hit **Zone A (Golden Zone)** -> minimal travel distance & max Wh/order!
       - Congestion-aware slot selection picks from uncongested parallel aisles!
       - Automatic **Forward-Pick Replenishment** (`Zone C Reserve -> Zone A Golden Shelf`)
         keeps fast-mover slots stocked!
  3. 4 High-Speed Put-Wall & Pack Stations (`P1: Express Prime`, `P2: Multi-Item`,
     `P3: Fragile/Cold-Chain`, `P4: Heavy Freight Palletizer`):
       - Consolidate delivered totes into sealed outbound carrier cages, track **Orders Packed**
         and trigger **Empty-Tote Backhaul** + **Carrier Dispatch (`P1..P4 -> Ship Docks E1..E4`)**!
  4. 3 Specialized Mobile Manipulator End-Effectors (`FORK`, `GRIP`, `VISN`) matched to SKU handling.
"""
from dataclasses import dataclass, field
import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

Point = Tuple[float, float]

EF_FORK = 'fork'
EF_GRIPPER = 'gripper'
EF_VISION = 'vision'

EF_CATALOG: Dict[str, dict] = {
    EF_FORK: {
        'id': EF_FORK, 'label': 'Heavy Pallet Fork Mast', 'short': 'FORK',
        'color': '#f59e0b', 'desc': 'Handles heavy bulk pallets, Zone-C reserve stock & outbound carrier cages',
    },
    EF_GRIPPER: {
        'id': EF_GRIPPER, 'label': 'High-Speed Tote Gripper', 'short': 'GRIP',
        'color': '#38bdf8', 'desc': 'Pulls Golden-Zone & standard order totes, putaway bins & empty-tote backhauls',
    },
    EF_VISION: {
        'id': EF_VISION, 'label': 'Vacuum + 3D LiDAR Arm', 'short': 'VISN',
        'color': '#c084fc', 'desc': 'Picks fragile/cold-chain SKUs & executes autonomous 3D barcode cycle-counts',
    },
}

# Warehouse SKU / Handling Unit Classes (retains backward-compatible keys for tests + rich WMS SKUs)
PARTS: Dict[str, dict] = {
    'fast_tote': {
        'id': 'fast_tote', 'label': 'Zone-A Express Tote', 'ef': EF_GRIPPER,
        'carry_drain': 1.24, 'load_s': 5.5, 'unload_s': 4.8, 'work_energy': (2.2, 3.6),
        'color': '#fbbf24',
    },
    'std_tote': {
        'id': 'std_tote', 'label': 'Zone-B Order Tote', 'ef': EF_GRIPPER,
        'carry_drain': 1.30, 'load_s': 6.2, 'unload_s': 5.2, 'work_energy': (2.6, 4.0),
        'color': '#38bdf8',
    },
    'fragile_bin': {
        'id': 'fragile_bin', 'label': 'Fragile / Cold SKU', 'ef': EF_VISION,
        'carry_drain': 1.16, 'load_s': 5.8, 'unload_s': 5.2, 'work_energy': (2.0, 3.3),
        'color': '#c084fc',
    },
    'bulk_pallet': {
        'id': 'bulk_pallet', 'label': 'Zone-C Bulk Pallet', 'ef': EF_FORK,
        'carry_drain': 1.48, 'load_s': 7.5, 'unload_s': 6.8, 'work_energy': (3.8, 5.5),
        'color': '#fb923c',
    },
    'ship_cage': {
        'id': 'ship_cage', 'label': 'Sealed Carrier Cage', 'ef': EF_FORK,
        'carry_drain': 1.52, 'load_s': 7.2, 'unload_s': 6.5, 'work_energy': (3.8, 5.6),
        'color': '#2dd4bf',
    },
    'replen_case': {
        'id': 'replen_case', 'label': 'ABC Forward Replen', 'ef': EF_FORK,
        'carry_drain': 1.42, 'load_s': 6.8, 'unload_s': 6.2, 'work_energy': (3.4, 4.8),
        'color': '#34d399',
    },
    'empty_tote': {
        'id': 'empty_tote', 'label': 'Empty Tote Backhaul', 'ef': EF_GRIPPER,
        'carry_drain': 1.10, 'load_s': 4.2, 'unload_s': 4.2, 'work_energy': (1.6, 2.5),
        'color': '#94a3b8',
    },
    'cycle_audit': {
        'id': 'cycle_audit', 'label': '3D LiDAR Cycle-Count', 'ef': EF_VISION,
        'carry_drain': 1.05, 'load_s': 5.2, 'unload_s': 5.2, 'work_energy': (2.0, 3.2),
        'color': '#e879f9',
    },
    # Legacy aliases so existing unit tests referencing chassis/motor/battery_pack/pcb/laser_qa work seamlessly
    'chassis': {
        'id': 'chassis', 'label': 'Heavy Pallet SKU', 'ef': EF_FORK,
        'carry_drain': 1.50, 'load_s': 7.5, 'unload_s': 6.8, 'work_energy': (3.8, 5.5),
        'color': '#fb923c',
    },
    'battery_pack': {
        'id': 'battery_pack', 'label': 'High-Density Pallet', 'ef': EF_FORK,
        'carry_drain': 1.45, 'load_s': 7.2, 'unload_s': 6.5, 'work_energy': (3.6, 5.2),
        'color': '#34d399',
    },
    'motor': {
        'id': 'motor', 'label': 'Standard Bin SKU', 'ef': EF_GRIPPER,
        'carry_drain': 1.30, 'load_s': 6.2, 'unload_s': 5.4, 'work_energy': (2.6, 4.2),
        'color': '#38bdf8',
    },
    'pcb': {
        'id': 'pcb', 'label': 'Fragile Electronics Bin', 'ef': EF_VISION,
        'carry_drain': 1.15, 'load_s': 5.6, 'unload_s': 5.0, 'work_energy': (2.0, 3.3),
        'color': '#c084fc',
    },
    'finished_unit': {
        'id': 'finished_unit', 'label': 'Outbound Carrier Cage', 'ef': EF_FORK,
        'carry_drain': 1.52, 'load_s': 7.2, 'unload_s': 6.5, 'work_energy': (3.8, 5.6),
        'color': '#2dd4bf',
    },
    'laser_qa': {
        'id': 'laser_qa', 'label': '3D LiDAR Cycle-Count', 'ef': EF_VISION,
        'carry_drain': 1.05, 'load_s': 5.2, 'unload_s': 5.2, 'work_energy': (2.0, 3.2),
        'color': '#e879f9',
    },
}

# 4 Inductive Charging Hubs along the Central Highway & Fulfillment Plaza (40 stalls total)
FACTORY_BASES: Tuple[Point, ...] = (
    (310.0, 500.0),    # Hub 1: West Reserve Concourse
    (710.0, 500.0),    # Hub 2: Central Velocity Concourse
    (1110.0, 500.0),   # Hub 3: Golden-Zone Concourse
    (1555.0, 500.0),   # Hub 4: Outbound Shipping Plaza
)

FACTORY_HUB_OFFSETS: Tuple[Point, ...] = tuple(
    (dx, dy)
    for dy in (-22.0, 22.0)
    for dx in (-90.0, -54.0, -18.0, 18.0, 54.0, 90.0)
)


def ef_for_robot(robot_id: int, total_robots: int = 30) -> str:
    """Balanced WMS fleet mix: 30% Pallet Fork, 44% High-Speed Tote Gripper, 26% Vision/Fragile."""
    mod = (robot_id - 1) % 10
    if mod in (0, 4, 8):
        return EF_FORK
    if mod in (1, 2, 5, 6, 9):
        return EF_GRIPPER
    return EF_VISION


@dataclass
class ShelfSlot:
    slot_id: str
    rack_id: str
    abc_zone: str            # 'A' (Golden Fast), 'B' (Standard), 'C' (Bulk Reserve)
    bay: int
    tier: int
    side: str
    part_type: str
    pick_x: float
    pick_y: float
    shelf_x: float
    shelf_y: float
    qty: int = 2
    reserved_pick: int = 0
    reserved_restock: int = 0


@dataclass
class PackStation:
    id: str
    stage: int               # 1..4 station index
    label: str
    x: float
    y: float
    w: float = 104.0
    h: float = 96.0
    drop_x: float = 0.0      # West induction point where AMRs deliver picked totes
    drop_y: float = 0.0
    out_x: float = 0.0       # East dispatch point where AMRs pick sealed carrier cages
    out_y: float = 0.0
    inputs: Dict[str, int] = field(default_factory=dict)     # totes inducted waiting to pack
    in_flight: Dict[str, int] = field(default_factory=dict)  # totes en route
    wip: bool = False        # actively packing an order wave
    progress: float = 0.0
    cycle_time: float = 9.5
    ready_out: int = 0       # sealed carrier cages ready for outbound truck dock
    out_in_flight: int = 0
    empty_totes: int = 0
    orders_packed: int = 0


# 12 Racks mapped by ABC Velocity Zone:
#   C1..C4 (West, x=175, 345)   -> Zone C Bulk Reserve
#   B1..B4 (Mid,  x=545, 715)   -> Zone B Standard & Fragile/Cold
#   A1..A4 (East, x=915, 1085)  -> Zone A Golden-Zone Fast Movers (closest to Pack Wall!)
RACK_PART_MAP: Dict[str, str] = {
    'C1': 'bulk_pallet', 'C2': 'bulk_pallet',
    'C3': 'bulk_pallet', 'C4': 'replen_case',
    'B1': 'std_tote',    'B2': 'std_tote',
    'B3': 'fragile_bin', 'B4': 'fragile_bin',
    'A1': 'fast_tote',   'A2': 'fast_tote',
    'A3': 'fast_tote',   'A4': 'fragile_bin',
}

RACK_ABC_ZONE: Dict[str, str] = {
    'C1': 'C', 'C2': 'C', 'C3': 'C', 'C4': 'C',
    'B1': 'B', 'B2': 'B', 'B3': 'B', 'B4': 'B',
    'A1': 'A', 'A2': 'A', 'A3': 'A', 'A4': 'A',
}

DOCK_PART_MAP: Dict[str, str] = {
    'W1': 'bulk_pallet',
    'W2': 'std_tote',
    'W3': 'fast_tote',
    'W4': 'fragile_bin',
}


class FactoryPlant:
    """High-Efficiency Warehouse Management System (WMS): ABC slotting, congestion-aware
    aisle picking, forward-pick replenishment, put-wall consolidation, and carrier shipping."""

    def __init__(self, racks: Sequence, stations: Sequence, seed: int = 42):
        self.rng = random.Random(seed)
        self.slots: Dict[str, ShelfSlot] = {}
        self.cells: List[PackStation] = []    # Named `cells` in state dict for clean API compatibility
        self.units_assembled: int = 0         # Total customer orders packed across P1..P4
        self.units_shipped: int = 0           # Total consolidated carrier cages shipped at Docks E1..E4
        self.zone_a_picks: int = 0
        self.total_picks: int = 0
        self._aux_cooldown: float = 2.8
        self._replen_cooldown: float = 6.0
        self._task_links: Dict[int, Tuple[str, str, str]] = {}

        self._init_slots(racks)
        self._init_pack_stations()
        self.docks = {s.id: (s.x, s.y, s.label) for s in stations if s.role == 'inbound'}
        self.ship_bays = [(s.x, s.y, s.label) for s in stations if s.role == 'outbound']

    def _init_slots(self, racks: Sequence) -> None:
        offset = 26.0
        for rk in racks:
            if rk.kind != 'rack':
                continue
            ptype = RACK_PART_MAP.get(rk.id, 'std_tote')
            abc = RACK_ABC_ZONE.get(rk.id, 'B')
            bays = 5
            bh = rk.h / bays
            for b_idx in range(bays):
                cy = round(rk.y + (b_idx + 0.5) * bh, 1)
                for side, px, sx in (
                    ('L', round(rk.x - offset, 1), round(rk.x + rk.w * 0.26, 1)),
                    ('R', round(rk.x + rk.w + offset, 1), round(rk.x + rk.w * 0.74, 1)),
                ):
                    # Golden Zone A favors faster Tier 1 & Tier 2 ergonomic heights!
                    tier = ((b_idx % 2) + 1) if abc == 'A' else (((b_idx + (0 if side == 'L' else 1)) % 3) + 1)
                    sid = f'{rk.id}-{side}{b_idx + 1}'
                    qty = 2 if (b_idx + tier) % 5 != 0 else 1
                    self.slots[sid] = ShelfSlot(
                        slot_id=sid, rack_id=rk.id, abc_zone=abc,
                        bay=b_idx, tier=tier, side=side,
                        part_type=ptype, pick_x=px, pick_y=cy,
                        shelf_x=sx, shelf_y=cy, qty=qty,
                    )

    def _init_pack_stations(self) -> None:
        specs = [
            ('P1', 1, 'Put-Wall P1 · Express Prime',  1395.0, 165.0, {'fast_tote': 2}, 5.5),
            ('P2', 2, 'Put-Wall P2 · Multi-Item',     1395.0, 355.0, {'fast_tote': 2, 'std_tote': 2}, 6.8),
            ('P3', 3, 'Put-Wall P3 · Fragile & Cold', 1395.0, 645.0, {'fragile_bin': 2}, 6.2),
            ('P4', 4, 'Palletizer P4 · Bulk Freight', 1395.0, 835.0, {'bulk_pallet': 2}, 7.8),
        ]
        for pid, stg, lbl, cx, cy, init_buf, cyc in specs:
            ps = PackStation(
                id=pid, stage=stg, label=lbl, x=cx, y=cy, w=104.0, h=96.0,
                drop_x=cx - 80.0, drop_y=cy,
                out_x=cx + 80.0, out_y=cy,
                inputs=dict(init_buf),
                in_flight={k: 0 for k in init_buf},
                wip=True, progress=0.25 * stg,
                cycle_time=cyc,
            )
            self.cells.append(ps)

    def step(self, dt: float, allow_spawn: bool = True, max_open_tasks: int = 28,
             current_open: int = 0, robot_positions: Sequence[Point] = ()) -> List[dict]:
        # 1. Step each Put-Wall / Pack Station
        for ps in self.cells:
            has_totes = any(v >= 1 for v in ps.inputs.values())
            if not ps.wip:
                if has_totes and ps.ready_out < 4:
                    # Consume 1 tote from highest-stocked input buffer to pack a customer order
                    best_k = max(ps.inputs, key=lambda k: ps.inputs[k])
                    if ps.inputs[best_k] >= 1:
                        ps.inputs[best_k] -= 1
                        ps.empty_totes += 1
                        ps.wip = True
                        ps.progress = 0.0
            else:
                ps.progress += dt / ps.cycle_time
                if ps.progress >= 1.0:
                    ps.wip = False
                    ps.progress = 0.0
                    ps.orders_packed += 1
                    self.units_assembled += 1
                    # Every 2 packed orders fills 1 outbound carrier cage ready for shipping dock!
                    if ps.orders_packed % 2 == 0:
                        ps.ready_out += 1

        if not allow_spawn or current_open >= max_open_tasks:
            return []

        spawned: List[dict] = []

        # 2. Outbound Carrier Dispatch: Sealed Carrier Cage at P1..P4 -> Outbound Truck Dock E1..E4
        for ps in self.cells:
            if ps.ready_out - ps.out_in_flight > 0 and len(spawned) < 4 and self.ship_bays:
                # Match P1->E1, P2->E2, P3->E3, P4->E4 (nearest straight-shot shipping dock!)
                sx, sy, slbl = self.ship_bays[min(len(self.ship_bays) - 1, ps.stage - 1)]
                pinfo = PARTS['ship_cage']
                ps.out_in_flight += 1
                spawned.append(dict(
                    x=ps.out_x, y=ps.out_y, drop=(sx, sy),
                    priority=4, kind='transport',
                    work_cost=round(self.rng.uniform(*pinfo['work_energy']), 2),
                    work_time=pinfo['load_s'] + pinfo['unload_s'],
                    ef_required=pinfo['ef'], part_type='ship_cage', shelf_tier=1,
                    rack_x=ps.x + 30.0, rack_y=ps.y,
                    from_label=f'{ps.id} Outbound', to_label=slbl,
                    _factory_link=('ship_unit', ps.id, 'ship_cage'),
                ))

        # 3. ABC Velocity-Slotted & Congestion-Aware Goods-to-Person Picking -> Put-Walls P1..P4
        for ps in self.cells:
            for ptype, count in ps.inputs.items():
                target_buf = 4 if ptype == 'fast_tote' else 3
                promised = count + ps.in_flight.get(ptype, 0)
                if promised < target_buf and len(spawned) < 7:
                    slot = self._pick_optimal_slot(ptype, ps.drop_x, ps.drop_y, robot_positions)
                    if slot is not None:
                        pinfo = PARTS[ptype]
                        slot.reserved_pick += 1
                        ps.in_flight[ptype] = ps.in_flight.get(ptype, 0) + 1
                        self.total_picks += 1
                        if slot.abc_zone == 'A':
                            self.zone_a_picks += 1
                        tier_extra_t = (slot.tier - 1) * 1.0
                        tier_extra_e = (slot.tier - 1) * 0.55
                        prio = 5 if count == 0 else (4 if slot.abc_zone == 'A' else 3)
                        spawned.append(dict(
                            x=slot.pick_x, y=slot.pick_y,
                            drop=(ps.drop_x, ps.drop_y + self.rng.uniform(-10.0, 10.0)),
                            priority=prio, kind='transport',
                            work_cost=round(self.rng.uniform(*pinfo['work_energy']) + tier_extra_e, 2),
                            work_time=round(pinfo['load_s'] + pinfo['unload_s'] + tier_extra_t, 1),
                            ef_required=pinfo['ef'], part_type=ptype, shelf_tier=slot.tier,
                            rack_x=slot.shelf_x, rack_y=slot.shelf_y,
                            from_label=f'Zone-{slot.abc_zone} {slot.slot_id}',
                            to_label=f'{ps.id} Put-Wall',
                            _factory_link=('supply_cell', f'{slot.slot_id}|{ps.id}', ptype),
                        ))

        # 4. Forward-Pick ABC Replenishment (Zone-C Bulk Reserve -> Depleted Zone-A Golden Shelf!)
        self._replen_cooldown -= dt
        if self._replen_cooldown <= 0 and len(spawned) < 8:
            self._replen_cooldown = self.rng.uniform(3.2, 5.5)
            low_golden = [s for s in self.slots.values()
                          if s.abc_zone == 'A' and s.qty == 0 and s.reserved_restock == 0]
            reserve_src = [s for s in self.slots.values()
                           if s.abc_zone == 'C' and (s.qty - s.reserved_pick) > 0]
            if low_golden and reserve_src:
                dst_s = self.rng.choice(low_golden)
                src_s = self.rng.choice(reserve_src)
                src_s.reserved_pick += 1
                dst_s.reserved_restock += 1
                pinfo = PARTS['replen_case']
                spawned.append(dict(
                    x=src_s.pick_x, y=src_s.pick_y,
                    drop=(dst_s.pick_x, dst_s.pick_y),
                    priority=3, kind='transport',
                    work_cost=round(self.rng.uniform(*pinfo['work_energy']), 2),
                    work_time=pinfo['load_s'] + pinfo['unload_s'],
                    ef_required=EF_FORK, part_type='replen_case', shelf_tier=dst_s.tier,
                    rack_x=src_s.shelf_x, rack_y=src_s.shelf_y,
                    from_label=f'Reserve {src_s.slot_id}',
                    to_label=f'Golden {dst_s.slot_id}',
                    _factory_link=('abc_replen', f'{src_s.slot_id}|{dst_s.slot_id}', 'replen_case'),
                ))

        # 5. Inbound Receiving Putaway (Recv Docks W1..W4 -> Depleted Zone B/C Rack Slots)
        # Note: Zone-A Golden racks are replenished via Zone-C Reserve (Step 4), keeping W->B/C crisp & single-leg!
        empty_bc = [s for s in self.slots.values()
                    if s.abc_zone in ('B', 'C') and s.qty <= 0 and s.reserved_restock == 0]
        if empty_bc and len(spawned) < 8 and self.rng.random() < 0.70:
            slot = self.rng.choice(empty_bc)
            dock_id = next((dk for dk, pt in DOCK_PART_MAP.items() if pt == slot.part_type), 'W1')
            if dock_id in self.docks:
                dx0, dy0, dlbl = self.docks[dock_id]
                pinfo = PARTS.get(slot.part_type, PARTS['std_tote'])
                slot.reserved_restock += 1
                spawned.append(dict(
                    x=dx0, y=dy0, drop=(slot.pick_x, slot.pick_y),
                    priority=3, kind='transport',
                    work_cost=round(self.rng.uniform(*pinfo['work_energy']) + 0.6, 2),
                    work_time=round(pinfo['load_s'] + pinfo['unload_s'] + 1.2, 1),
                    ef_required=pinfo['ef'], part_type=slot.part_type, shelf_tier=slot.tier,
                    rack_x=slot.shelf_x, rack_y=slot.shelf_y,
                    from_label=dlbl, to_label=f'Putaway {slot.slot_id}',
                    _factory_link=('restock_slot', slot.slot_id, slot.part_type),
                ))

        # 6. Empty-Tote Backhauls (Put-Wall -> Zone A/B Rack) & 3D LiDAR Cycle-Count Audits
        self._aux_cooldown -= dt
        if self._aux_cooldown <= 0 and len(spawned) < 9:
            self._aux_cooldown = self.rng.uniform(2.0, 3.8)
            if self.rng.random() < 0.52:
                # Backhaul empty pick totes from Pack Station right back into nearby Zone-A/B storage!
                tote_ps = [p for p in self.cells if p.empty_totes >= 1]
                ps = self.rng.choice(tote_ps or self.cells)
                ps.empty_totes = max(0, ps.empty_totes - 1)
                near_slots = [s for s in self.slots.values() if s.abc_zone in ('A', 'B')]
                dst_s = self.rng.choice(near_slots or list(self.slots.values()))
                pinfo = PARTS['empty_tote']
                spawned.append(dict(
                    x=ps.drop_x, y=ps.drop_y + self.rng.uniform(-14.0, 14.0),
                    drop=(dst_s.pick_x, dst_s.pick_y),
                    priority=2, kind='transport',
                    work_cost=round(self.rng.uniform(*pinfo['work_energy']), 2),
                    work_time=pinfo['load_s'] + pinfo['unload_s'],
                    ef_required=EF_GRIPPER, part_type='empty_tote', shelf_tier=1,
                    rack_x=dst_s.shelf_x, rack_y=dst_s.shelf_y,
                    from_label=f'{ps.id} Empty Tote', to_label=f'{dst_s.rack_id} Return',
                    _factory_link=('aux', ps.id, 'empty_tote'),
                ))
            else:
                # Autonomous 3D LiDAR Barcode & Slotting Cycle-Count (`vision` EF)
                slot = self.rng.choice(list(self.slots.values()))
                pinfo = PARTS['cycle_audit']
                spawned.append(dict(
                    x=slot.pick_x, y=slot.pick_y, drop=None,
                    priority=2, kind='scan',
                    work_cost=round(self.rng.uniform(*pinfo['work_energy']), 2),
                    work_time=10.5,
                    ef_required=EF_VISION, part_type='cycle_audit', shelf_tier=slot.tier,
                    rack_x=slot.shelf_x, rack_y=slot.shelf_y,
                    from_label=f'Audit {slot.slot_id} (T{slot.tier})', to_label='',
                    _factory_link=('scan', slot.slot_id, 'cycle_audit'),
                ))

        return spawned

    def _pick_optimal_slot(self, part_type: str, dst_x: float, dst_y: float,
                           robot_positions: Sequence[Point] = ()) -> Optional[ShelfSlot]:
        """WMS Nerd Magic: select the stocked SKU slot with the lowest
        `travel_distance_to_putwall + aisle_congestion_penalty + tier_lift_penalty`!"""
        avail = [s for s in self.slots.values()
                 if s.part_type == part_type and (s.qty - s.reserved_pick) > 0]
        if not avail:
            any_slots = [s for s in self.slots.values() if s.part_type == part_type]
            if not any_slots:
                return None
            s = self.rng.choice(any_slots)
            s.qty = 2
            return s

        def slot_cost(s: ShelfSlot) -> float:
            d_pack = math.hypot(dst_x - s.pick_x, dst_y - s.pick_y)
            crowd = sum(1 for rx, ry in robot_positions
                        if abs(rx - s.pick_x) < 55.0 and abs(ry - s.pick_y) < 90.0)
            tier_pen = (s.tier - 1) * 28.0
            jitter = self.rng.uniform(0.0, 35.0)
            return d_pack + crowd * 140.0 + tier_pen + jitter

        return min(avail, key=slot_cost)

    def register_task(self, task_id: int, link: Optional[Tuple[str, str, str]]) -> None:
        if link:
            self._task_links[task_id] = link

    def on_pickup_loaded(self, task_id: int) -> None:
        link = self._task_links.get(task_id)
        if not link:
            return
        ktag, target, _ptype = link
        if ktag in ('supply_cell', 'abc_replen'):
            sid = target.split('|')[0]
            sl = self.slots.get(sid)
            if sl:
                sl.qty = max(0, sl.qty - 1)
                sl.reserved_pick = max(0, sl.reserved_pick - 1)
        elif ktag == 'ship_unit':
            for ps in self.cells:
                if ps.id == target:
                    ps.ready_out = max(0, ps.ready_out - 1)
                    ps.out_in_flight = max(0, ps.out_in_flight - 1)

    def on_task_completed(self, task_id: int) -> None:
        link = self._task_links.pop(task_id, None)
        if not link:
            return
        ktag, target, ptype = link
        if ktag == 'supply_cell':
            sid, pid = target.split('|')
            sl = self.slots.get(sid)
            if sl and sl.reserved_pick > 0:
                sl.qty = max(0, sl.qty - 1)
                sl.reserved_pick = max(0, sl.reserved_pick - 1)
            for ps in self.cells:
                if ps.id == pid:
                    ps.in_flight[ptype] = max(0, ps.in_flight.get(ptype, 1) - 1)
                    ps.inputs[ptype] = min(5, ps.inputs.get(ptype, 0) + 1)
        elif ktag == 'abc_replen':
            src_id, dst_id = target.split('|')
            src_s = self.slots.get(src_id)
            if src_s and src_s.reserved_pick > 0:
                src_s.qty = max(0, src_s.qty - 1)
                src_s.reserved_pick = max(0, src_s.reserved_pick - 1)
            dst_s = self.slots.get(dst_id)
            if dst_s:
                dst_s.reserved_restock = max(0, dst_s.reserved_restock - 1)
                dst_s.qty = 2
        elif ktag == 'restock_slot':
            sl = self.slots.get(target)
            if sl:
                sl.reserved_restock = max(0, sl.reserved_restock - 1)
                sl.qty = 2
        elif ktag == 'ship_unit':
            self.units_shipped += 1

    def zone_fill_pct(self, abc: str) -> int:
        z_slots = [s for s in self.slots.values() if s.abc_zone == abc]
        if not z_slots:
            return 100
        cur = sum(s.qty for s in z_slots)
        cap = len(z_slots) * 2
        return round(100 * cur / max(1, cap))

    def to_state_dict(self) -> dict:
        golden_hit = round(100 * self.zone_a_picks / max(1, self.total_picks))
        return {
            'units_assembled': self.units_assembled,   # Orders Packed at Put-Walls
            'units_shipped': self.units_shipped,       # Carrier Cages Shipped at Docks E1..E4
            'golden_hit_pct': golden_hit,
            'zone_fill': {
                'A': self.zone_fill_pct('A'),
                'B': self.zone_fill_pct('B'),
                'C': self.zone_fill_pct('C'),
            },
            'cells': [
                dict(
                    id=ps.id, stage=ps.stage, label=ps.label,
                    x=ps.x, y=ps.y, w=ps.w, h=ps.h,
                    drop_x=ps.drop_x, drop_y=ps.drop_y, out_x=ps.out_x, out_y=ps.out_y,
                    inputs=ps.inputs, in_flight=ps.in_flight,
                    wip=ps.wip, progress=round(ps.progress, 3),
                    ready_out=ps.ready_out, orders_packed=ps.orders_packed,
                )
                for ps in self.cells
            ],
            'slots': [
                dict(id=s.slot_id, rack=s.rack_id, zone=s.abc_zone, bay=s.bay, tier=s.tier,
                     part=s.part_type, sx=s.shelf_x, sy=s.shelf_y, qty=s.qty)
                for s in self.slots.values() if s.qty > 0
            ],
        }
