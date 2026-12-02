# ROS 2 Battery-Aware Warehouse Swarm & 48V LiFePO4 BMS Digital Twin

A full-scale **`1800 × 1000` Battery-Aware Autonomous Warehouse & BMS Digital Twin** powered by **30 self-aware Mobile Manipulators** running as real **ROS 2 Humble** nodes (`/robot_1` … `/robot_30` via multi-node `rclpy` executors).

## Flagship Battery & BMS Engineering

1. **Onboard 48V / 1.5 kWh (`16S LiFePO4`) Electro-Thermal BMS (`RobotModel` + `RobotState.msg`):**
   - **Real Open-Circuit Voltage (`OCV`) & Ohmic Sag:** Models the flat `51.2V–53.0V` LiFePO4 plateau, steep `<10%` discharge knee, and live `V = OCV ± I · R_int(SoH)` voltage sag/rise.
   - **Joule Heating & Active Thermal Derating (`>42°C`):** Tracks cell temperature (`°C`) from $I^2 R_{\text{int}}$ heating vs convective cooling; automatically downshifts `DIRECT_SPRINT → ECO_CONSERVE` and enters `THERMAL_TAPER` during charging if cells overheat.
   - **State of Health (`SoH %`) & Cycle Wear:** Tracks heterogeneous pack health (`88%–100% SoH`) and cumulative Wh throughput; auction scoring steers marathon hauls toward high-SoH cool packs while aged packs work nearby Golden-Zone picks.
   - **Regenerative Braking & Mast-Lowering Recovery (`♻ regen_wh`):** Captures kinetic braking energy on station arrivals and gravitational potential energy when lowering Tier 2/3 loads.

2. **Smart Charging & Microgrid Demand-Response Orchestrator:**
   - **Chance-Constrained Risk Gate + Online Bayesian Drain Learning:** Guarantees $P(\text{SoC}_{\text{end}} < 5\%) \le \varepsilon$ (`1%`) using per-robot Normal–Normal motor drain posteriors.
   - **Sacred Hub-Return Guardian (`PoNR`) & Unloaded Limp-Home (`-36%` Power):** Every robot continuously protects its exact return-to-dock battery reserve, safely handing off loads (`🆘 RESCUE` floor beacon) and locking onto the nearest online hub (`0` dead robots).
   - **Shared Hub Microgrid Transformer Balancer (`kW` Cap):** Enforces per-hub kW limits (`compute_grid_throttles()`), prioritizing urgent `<42%` SoC AMRs for full fast-CC current (`0–80%`) while throttling `>42%` top-ups.
   - **Anti-Herd Staggered Charging & Surge Early Undocking (`>=64%` SoC):** Desynchronizes charging thresholds across all 30 robots to eliminate charging stampedes and exits slow `>80%` CV taper early during peak WMS order waves.

3. **ABC Velocity-Slotted WMS (`12` Three-Tier Racks + `4` Put-Walls + Dual-Command Backhauls):**
   - Slotting fast-movers in **Zone A (`A1–A4`)** adjacent to **Put-Walls `P1–P4`** plus **Dual-Command Backhaul Chaining (`🔗`)** minimizes `Wh / Order` and maximizes `Orders / kWh`.

## Run (Docker — macOS & Linux)

```bash
docker compose up --build -d
```

Open **http://localhost:8080** in your browser. Explore the **🔋 BMS & Grid** tab, toggle the **🔋 BMS HUD** on the 3D/2D canvas, and stress-test **5× Battery Brownout**, **20kW Microgrid Cap**, **40°C Pack Heatwave**, and **Hub 2 Power Outage** live!

## Verification

```bash
# Run all 70 unit, BMS electro-thermal, microgrid, PoNR survival, and WMS tests
docker compose run --rm --entrypoint /entrypoint.sh swarm python3 -m pytest /ws/src/battery_swarm/test -q

# Run live 30-node ROS 2 mid-mission battery handoff smoke test (prints PASS / FAIL)
docker compose run --rm --entrypoint /entrypoint.sh swarm /ws/scripts/smoke.sh
```
