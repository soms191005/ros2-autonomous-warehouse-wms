# ROS 2 Autonomous Warehouse & WMS Digital Twin

An ultra-high-efficiency **`1800 × 1000` Autonomous Goods-to-Person Fulfillment Center & Warehouse Management System (WMS)** powered by **30 self-aware Mobile Manipulators** running as real **ROS 2 Humble** nodes (`/robot_1` … `/robot_30` via multi-node `rclpy` executors).

## Warehouse Engineering & Intralogistics Architecture

1. **12 Three-Tier ABC Velocity-Slotted Smart Racks (`120` Discrete 3D Shelf Slots):**
   - **Zone C (`C1–C4`, West):** Bulk Pallet Reserve & ABC Forward-Replenishment stock adjacent to **Inbound Receiving & Decant Docks (`W1–W4`)**.
   - **Zone B (`B1–B4`, Mid):** Standard-Velocity Order Totes (`B1–B2`) and Fragile / Cold-Chain SKUs (`B3–B4`).
   - **Zone A (`A1–A4`, Golden Zone — East):** Fast-Mover SKUs slotted at ergonomic Tier 1 & Tier 2 heights right beside the Put-Walls so **~62%+ of order picks** travel minimal distance.
   - **Congestion-Aware Slot Selection & Forward Replenishment:** The WMS scores stocked pick faces by `distance_to_putwall + aisle_crowd_penalty + tier_lift_cost` and automatically dispatches `Zone C → Zone A` forward-pick replenishment before Golden shelves starve.

2. **4 High-Speed Goods-to-Person Put-Walls (`P1–P4`) & Dual-Command Backhauls:**
   - **Put-Walls (`P1: Express Prime`, `P2: Multi-Item`, `P3: Fragile & Cold`, `P4: Bulk Palletizer`)** consolidate inducted totes into customer orders and stage sealed **Carrier Cages** on Eastbound roller chutes for **Outbound Linehaul Docks (`E1–E4`)**.
   - **Dual-Command Backhaul Chaining:** The ROS 2 auction strongly rewards pairing an inbound Put-Wall tote delivery with an immediate **Empty Tote Backhaul** (`Put-Wall → Zone A/B`) or **Carrier Cage Dispatch** (`Put-Wall → Dock E1–E4`) to slash empty deadhead travel.

3. **30 Self-Aware Heterogeneous Mobile Manipulators (`FORK`, `GRIP`, `VISN`):**
   - **Heavy Pallet Fork (`FORK`):** Hauls Zone-C bulk pallets, ABC replenishment cases, and sealed outbound carrier cages.
   - **High-Speed Tote Gripper (`GRIP`):** Pulls Golden-Zone & standard order totes, putaway bins, and empty-tote backhauls.
   - **Vacuum + 3D LiDAR Arm (`VISN`):** Picks fragile/cold-chain SKUs and executes autonomous 3D barcode cycle-count audits.
   - **Multi-Strategy Self-Awareness & Sacred Hub-Return Guardian (`PoNR`):** Every AMR evaluates itemized mission energy (`drive + lift + carry + return_to_nearest_online_hub + safety_floor`), dynamically selects `DIRECT_SPRINT`, `NOMINAL_CRUISE`, or `ECO_CONSERVE` (`-25%` drive power), and executes a safe aisle set-down (`SAFE_HANDOFF` with `🆘` rescue beacon) before ever violating its Point-of-No-Return charger reserve.

## Run (Docker — macOS & Linux)

```bash
docker compose up --build -d
```

Open **http://localhost:8080** in your browser (starts in **3D Isometric Warehouse** view at **`1×` real-time** speed; switch anytime to **2D Warehouse CAD** or `0.5× / 2× / 4× / 8×` speed).

## Verification

```bash
# Run all 66 unit, A* routing, self-awareness, edge-case, and WMS slotting/backhaul tests
docker compose run --rm --entrypoint /entrypoint.sh swarm python3 -m pytest /ws/src/battery_swarm/test -q

# Run live 30-node ROS 2 mid-mission battery handoff smoke test (prints PASS / FAIL)
docker compose run --rm --entrypoint /entrypoint.sh swarm /ws/scripts/smoke.sh
```
