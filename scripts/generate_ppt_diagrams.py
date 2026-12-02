#!/usr/bin/env python3
"""Generate 2 dedicated high-DPI BMS & Battery-Awareness diagrams specifically for the
23ECE436 End Semester Project Presentation (.pptx)."""
import os
import re
import shutil
import subprocess

FIG_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs", "report", "figures"))
os.makedirs(FIG_DIR, exist_ok=True)


def render_svg_to_png(svg_text: str, basename: str) -> str:
    m_w = re.search(r'width="(\d+)"', svg_text)
    m_h = re.search(r'height="(\d+)"', svg_text)
    w = int(m_w.group(1))
    h = int(m_h.group(1))
    y_off = (w - h) // 2
    wrapped = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{w}" viewBox="0 0 {w} {w}">'
        f'<rect width="{w}" height="{w}" fill="#ffffff"/>'
        f'<g transform="translate(0, {y_off})">{svg_text}</g>'
        f"</svg>"
    )
    svg_path = f"/tmp/{basename}.svg"
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(wrapped)
    subprocess.run(["qlmanage", "-t", "-s", "1800", "-o", "/tmp", svg_path],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    dst = os.path.join(FIG_DIR, f"{basename}.png")
    shutil.move(f"{svg_path}.png", dst)
    crop_h = int(round(1800.0 * h / w))
    subprocess.run(["/usr/bin/sips", "-c", str(crop_h), "1800", dst],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.remove(svg_path)
    return dst


SVG_BMS_TWIN = """<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="720" viewBox="0 0 1440 720">
  <style>
    text { font-family: 'Helvetica Neue', Arial, sans-serif; }
    .title { font-size: 22px; font-weight: 800; fill: #0f172a; }
    .sub { font-size: 14px; font-weight: 600; fill: #475569; }
    .bh { font-size: 16.5px; font-weight: 800; }
    .bt { font-size: 13.2px; fill: #1e293b; }
    .eq { font-size: 12.5px; font-family: 'Courier New', monospace; font-weight: 700; fill: #0f172a; }
    .tag { font-size: 12px; font-weight: 700; }
  </style>
  <defs>
    <marker id="a1" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#0f766e"/>
    </marker>
    <marker id="a2" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#ea580c"/>
    </marker>
    <marker id="a3" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d4ed8"/>
    </marker>
  </defs>

  <rect width="1440" height="720" fill="#ffffff"/>
  <rect x="14" y="14" width="1412" height="692" rx="16" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
  <text x="720" y="48" text-anchor="middle" class="title">Embedded 16S LiFePO4 BMS, 4-Quadrant Regen &amp; ROS 2 Signal Chain (23ECE436)</text>
  <text x="720" y="72" text-anchor="middle" class="sub">Real-Time 10 Hz Electro-Thermal Physics Integration + 16.6 Hz DDS Telemetry Across 30 Heterogeneous AMRs</text>

  <!-- Block 1: 16S LiFePO4 Pack & Sensors -->
  <rect x="38" y="105" width="390" height="265" rx="12" fill="#ecfdf5" stroke="#059669" stroke-width="2.5"/>
  <text x="233" y="136" text-anchor="middle" class="bh" fill="#047857">1. 16S LiFePO4 Pack &amp; Analog Sensing</text>
  <line x1="58" y1="148" x2="408" y2="148" stroke="#a7f3d0" stroke-width="1.5"/>
  <text x="58" y="176" class="bt">&#8226; Nominal 48V&#8211;51.2V (16 Series FePO4 Cells)</text>
  <text x="58" y="202" class="bt">&#8226; Class Capacities: FORK 420Wh | GRIP 300Wh | VISN 210Wh</text>
  <text x="58" y="228" class="bt">&#8226; Per-Tap Voltage Sense + Shunt Current I_pack (A)</text>
  <text x="58" y="254" class="bt">&#8226; Busbar NTC Thermistor Feedback T_cell (&#176;C)</text>
  <rect x="56" y="274" width="354" height="78" rx="8" fill="#ffffff" stroke="#6ee7b7"/>
  <text x="233" y="298" text-anchor="middle" class="eq">R_int(SoH) = 42m&#937; &#183; [1 + 0.032(100 - SoH)]</text>
  <text x="233" y="322" text-anchor="middle" class="eq">V_term = clip(V_ocv(s) - I&#183;R_int, 40V, 58.4V)</text>
  <text x="233" y="343" text-anchor="middle" class="tag" fill="#047857">Captures Instantaneous Heavy-Load Voltage Sag</text>

  <!-- Block 2: 4-Quadrant BLDC & Lift-Mast Regen -->
  <rect x="38" y="415" width="390" height="265" rx="12" fill="#eff6ff" stroke="#2563eb" stroke-width="2.5"/>
  <text x="233" y="446" text-anchor="middle" class="bh" fill="#1d4ed8">2. 4-Quadrant BLDC &amp; 3-Tier Mast Regen</text>
  <line x1="58" y1="458" x2="408" y2="458" stroke="#bfdbfe" stroke-width="1.5"/>
  <text x="58" y="486" class="bt">&#8226; Wheel Kinetic Stop: E_w = &#951;&#183;(&#189; m_tot v&#178;) / 3600</text>
  <text x="58" y="512" class="bt">&#8226; Indoor v &#8804; 2.5 m/s &#8594; Only 0.064&#8211;0.181 Wh / stop</text>
  <text x="58" y="538" class="bt">&#8226; 3-Tier Mast Lower: E_m = &#951;&#183;(m_eff g &#916;h) / 3600</text>
  <text x="58" y="564" class="bt">&#8226; Tier-3 (3.2m) FORK Lower &#8594; 1.874 Wh (29.2&#215; Wheel!)</text>
  <rect x="56" y="584" width="354" height="78" rx="8" fill="#ffffff" stroke="#93c5fd"/>
  <text x="233" y="609" text-anchor="middle" class="eq">&#951;_regen &#8712; [0.28, 0.34] onto 48V DC Link</text>
  <text x="233" y="633" text-anchor="middle" class="eq">Auto Over-Charge Cutoff when SoC &gt; 96.0%</text>
  <text x="233" y="653" text-anchor="middle" class="tag" fill="#1d4ed8">Prevents High-Voltage Knee Lithium Plating</text>

  <!-- Block 3: Embedded BMS Estimator & Thermal Guard -->
  <rect x="520" y="105" width="420" height="575" rx="12" fill="#fff7ed" stroke="#ea580c" stroke-width="2.6"/>
  <text x="730" y="138" text-anchor="middle" class="bh" fill="#c2410c">3. Embedded BMS Estimator &amp; Protection</text>
  <line x1="542" y1="150" x2="918" y2="150" stroke="#fed7aa" stroke-width="1.5"/>

  <rect x="544" y="168" width="372" height="108" rx="8" fill="#ffffff" stroke="#fdba74"/>
  <text x="730" y="191" text-anchor="middle" class="tag" fill="#9a3412">A. 4-Region Nonlinear LiFePO4 OCV Curve</text>
  <text x="730" y="214" text-anchor="middle" class="bt">Steep 0&#8211;20% knee &#8594; Flat 51.2&#8211;53.0V Plateau</text>
  <text x="730" y="236" text-anchor="middle" class="bt">(20&#8211;85% SoC) &#8594; Steep 85&#8211;100% CV Top Knee</text>
  <text x="730" y="260" text-anchor="middle" class="eq" fill="#0f766e">Target Fleet Window: 20% &#8804; SoC &#8804; 82%</text>

  <rect x="544" y="294" width="372" height="114" rx="8" fill="#ffffff" stroke="#fdba74"/>
  <text x="730" y="317" text-anchor="middle" class="tag" fill="#9a3412">B. Lumped Joule Electro-Thermal ODE</text>
  <text x="730" y="342" text-anchor="middle" class="eq">C_th(dT/dt) = I&#178;&#183;R_int(SoH) - h_c(T - T_amb)</text>
  <text x="730" y="367" text-anchor="middle" class="bt">&#8226; T_cell &#8805; 42&#176;C: Active Traction Derate (-22% Speed)</text>
  <text x="730" y="391" text-anchor="middle" class="bt">&#8226; T_cell &gt; 40&#176;C: Linear Fast-Charge Current Taper</text>

  <rect x="544" y="426" width="372" height="112" rx="8" fill="#ffffff" stroke="#fdba74"/>
  <text x="730" y="449" text-anchor="middle" class="tag" fill="#9a3412">C. CC&#8211;CV Inductive Taper &amp; Cycle SoH Aging</text>
  <text x="730" y="473" text-anchor="middle" class="bt">&#8226; Bulk Constant-Current (100% kW) for SoC &#8804; 80%</text>
  <text x="730" y="497" text-anchor="middle" class="bt">&#8226; CV Absorption Taper (100% &#8594; 22%) for SoC &gt; 80%</text>
  <text x="730" y="521" text-anchor="middle" class="eq">SoH_loss = 0.018% per Eq. Full Discharge Cycle</text>

  <rect x="544" y="556" width="372" height="104" rx="8" fill="#fef2f2" stroke="#fca5a5"/>
  <text x="730" y="580" text-anchor="middle" class="tag" fill="#b91c1c">D. Hardware Migration Ready (Future HIL)</text>
  <text x="730" y="604" text-anchor="middle" class="bt">Drop-in match for TI BQ76952 (16S SPI/I2C AFE)</text>
  <text x="730" y="628" text-anchor="middle" class="bt">+ STM32G4 Microcontroller over CAN-FD / micro-ROS</text>

  <!-- Block 4: ROS 2 Humble Autonomy Consumers -->
  <rect x="1032" y="105" width="370" height="575" rx="12" fill="#f0fdfa" stroke="#0d9488" stroke-width="2.6"/>
  <text x="1217" y="138" text-anchor="middle" class="bh" fill="#0f766e">4. Battery-Aware ROS 2 Consumers</text>
  <line x1="1054" y1="150" x2="1380" y2="150" stroke="#99f6e4" stroke-width="1.5"/>

  <rect x="1054" y="168" width="326" height="106" rx="8" fill="#ffffff" stroke="#5eead4"/>
  <text x="1217" y="191" text-anchor="middle" class="tag" fill="#0f766e">RobotState.msg (33 Fields @ 16.6 Hz)</text>
  <text x="1217" y="215" text-anchor="middle" class="eq">battery, pack_voltage_v, current_a</text>
  <text x="1217" y="238" text-anchor="middle" class="eq">cell_temp_c, pack_soh_pct, derate</text>
  <text x="1217" y="260" text-anchor="middle" class="eq">wheel_regen_wh, mast_regen_wh</text>

  <rect x="1054" y="294" width="326" height="114" rx="8" fill="#ffffff" stroke="#5eead4"/>
  <text x="1217" y="317" text-anchor="middle" class="tag" fill="#0f766e">Conformal + BMS Auctioneer (5 Hz)</text>
  <text x="1217" y="342" text-anchor="middle" class="bt">&#8226; Censored Split Conformal q_95 Gate</text>
  <text x="1217" y="366" text-anchor="middle" class="bt">&#8226; Penalizes Aged SoH &amp; Hot Packs</text>
  <text x="1217" y="390" text-anchor="middle" class="bt">&#8226; Auto 2-Leg Relay Split &amp; Backhaul</text>

  <rect x="1054" y="428" width="326" height="110" rx="8" fill="#ffffff" stroke="#5eead4"/>
  <text x="1217" y="451" text-anchor="middle" class="tag" fill="#0f766e">On-Board PoNR Survival (10 Hz)</text>
  <text x="1217" y="476" text-anchor="middle" class="bt">&#8226; SPRINT &#8594; CRUISE &#8594; ECO_CONSERVE</text>
  <text x="1217" y="500" text-anchor="middle" class="bt">&#8226; Safe Cargo Set-Down + P5 Handoff</text>
  <text x="1217" y="524" text-anchor="middle" class="bt">&#8226; &lt;32% SoC Kiva Bypass + Hub Lock</text>

  <rect x="1054" y="556" width="326" height="104" rx="8" fill="#ffffff" stroke="#5eead4"/>
  <text x="1217" y="579" text-anchor="middle" class="tag" fill="#0f766e">2-Tier 32 kW Hub Microgrid</text>
  <text x="1217" y="603" text-anchor="middle" class="bt">&#8226; &lt;42% SoC: 100% Fast-CC Protected</text>
  <text x="1217" y="627" text-anchor="middle" class="bt">&#8226; &#8805;42% SoC: Throttled + 64% Undock</text>

  <!-- Connecting Arrows -->
  <line x1="428" y1="235" x2="520" y2="235" stroke="#0f766e" stroke-width="3" marker-end="url(#a1)"/>
  <text x="474" y="224" text-anchor="middle" class="tag" fill="#0f766e">V, I, T</text>

  <line x1="428" y1="540" x2="520" y2="490" stroke="#1d4ed8" stroke-width="3" marker-end="url(#a3)"/>
  <text x="472" y="498" text-anchor="middle" class="tag" fill="#1d4ed8">-I_regen</text>

  <line x1="940" y1="220" x2="1032" y2="220" stroke="#ea580c" stroke-width="3" marker-end="url(#a2)"/>
  <text x="986" y="208" text-anchor="middle" class="tag" fill="#c2410c">DDS Pub</text>

  <line x1="1032" y1="482" x2="940" y2="482" stroke="#0f766e" stroke-width="3" marker-end="url(#a1)"/>
  <text x="986" y="470" text-anchor="middle" class="tag" fill="#0f766e">kW / Gear</text>
</svg>"""


SVG_PONR_LADDER = """<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="690" viewBox="0 0 1440 690">
  <style>
    text { font-family: 'Helvetica Neue', Arial, sans-serif; }
    .title { font-size: 22px; font-weight: 800; fill: #0f172a; }
    .sub { font-size: 14px; font-weight: 600; fill: #475569; }
    .sh { font-size: 15.5px; font-weight: 800; }
    .sb { font-size: 13px; fill: #1e293b; }
    .badge { font-size: 13px; font-weight: 800; fill: #ffffff; }
  </style>
  <rect width="1440" height="690" fill="#ffffff"/>
  <rect x="14" y="14" width="1412" height="662" rx="16" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
  <text x="720" y="48" text-anchor="middle" class="title">5-Stage Battery-Awareness &amp; Point-of-No-Return (PoNR) Zero-Stranding Ladder</text>
  <text x="720" y="72" text-anchor="middle" class="sub">Defense-in-Depth Across SoC Operating Regimes: From High-Plateau Sprint to Guaranteed Zero-Death Docking</text>

  <!-- Left SoC Thermometer Bar -->
  <rect x="52" y="102" width="108" height="544" rx="12" fill="#e2e8f0" stroke="#94a3b8" stroke-width="2"/>
  <rect x="58" y="108" width="96" height="102" rx="8" fill="#0ea5e9"/>
  <text x="106" y="155" text-anchor="middle" class="badge">100&#8211;68%</text>
  <text x="106" y="175" text-anchor="middle" class="badge">HIGH SoC</text>

  <rect x="58" y="216" width="96" height="102" rx="8" fill="#0d9488"/>
  <text x="106" y="263" text-anchor="middle" class="badge">68&#8211;36%</text>
  <text x="106" y="283" text-anchor="middle" class="badge">PLATEAU</text>

  <rect x="58" y="324" width="96" height="102" rx="8" fill="#eab308"/>
  <text x="106" y="371" text-anchor="middle" class="badge">36&#8211;24%</text>
  <text x="106" y="391" text-anchor="middle" class="badge">STAGGER</text>

  <rect x="58" y="432" width="96" height="102" rx="8" fill="#f97316"/>
  <text x="106" y="479" text-anchor="middle" class="badge">SoC &#8804; PoNR</text>
  <text x="106" y="499" text-anchor="middle" class="badge">ABORT</text>

  <rect x="58" y="540" width="96" height="100" rx="8" fill="#e11d48"/>
  <text x="106" y="586" text-anchor="middle" class="badge">&lt;32% SoC</text>
  <text x="106" y="606" text-anchor="middle" class="badge">RESCUE</text>

  <!-- Stage 1 -->
  <rect x="190" y="106" width="1205" height="96" rx="10" fill="#f0f9ff" stroke="#0284c7" stroke-width="2.2"/>
  <text x="214" y="136" class="sh" fill="#0369a1">Stage 1 — High-Plateau SPRINT Gear (1.32&#215; Speed) &amp; &#8805;64% Opportunity Wave-Undock</text>
  <text x="214" y="162" class="sb">&#8226; AMRs with SoC &gt; 68% unlock SPRINT propulsion (1.32&#215; speed) for urgent P4/P5 Put-Wall &amp; Carrier-Dock orders.</text>
  <text x="214" y="186" class="sb">&#8226; Docked AMRs at &#8805;64% SoC auto-undock when queue &#8805; 6 tasks, skipping slow 80&#8211;100% CV taper to keep 29/30 AMRs active.</text>

  <!-- Stage 2 -->
  <rect x="190" y="214" width="1205" height="96" rx="10" fill="#f0fdfa" stroke="#0d9488" stroke-width="2.2"/>
  <text x="214" y="244" class="sh" fill="#0f766e">Stage 2 — Pre-Dispatch Censored Split Conformal Gate (q_95) + BMS Health Bid Weighting</text>
  <text x="214" y="270" class="sb">&#8226; Strict CRUISE (1.0&#215;) admission: SoC_i - [d_mission&#183;&#955;(w)&#183;(&#956;_i + q_95) + d_hub&#183;&#956;_i + M_safety] &#8805; s_floor (ECO withheld!).</text>
  <text x="214" y="294" class="sb">&#8226; Cross-warehouse tasks unserviceable even at 90% SoC are auto-split into 2 Conformal-safe Relay Legs; aged/hot packs penalized.</text>

  <!-- Stage 3 -->
  <rect x="190" y="322" width="1205" height="96" rx="10" fill="#fefce8" stroke="#ca8a04" stroke-width="2.2"/>
  <text x="214" y="352" class="sh" fill="#a16207">Stage 3 — Coprime Modular Anti-Herd Staggering &amp; On-Board ECO_CONSERVE Gear</text>
  <text x="214" y="378" class="sb">&#8226; Discretionary charger seek dispersed via s_trig(id) = 24 + (7&#183;id mod 13)% &#8712; [24%, 36%], breaking synchronized fleet stampedes.</text>
  <text x="214" y="402" class="sb">&#8226; Active AMRs approaching margin downshift autonomously to ECO_CONSERVE (0.75&#215; speed &#8594; 0.72&#215; specific energy drain).</text>

  <!-- Stage 4 -->
  <rect x="190" y="430" width="1205" height="96" rx="10" fill="#fff7ed" stroke="#ea580c" stroke-width="2.2"/>
  <text x="214" y="460" class="sh" fill="#c2410c">Stage 4 — 10 Hz Dynamic PoNR Trigger, Safe Aisle Payload Set-Down &amp; P5 Peer Rescue</text>
  <text x="214" y="486" class="sb">&#8226; If friction/congestion spikes push SoC &#8804; E_escape(d*_hub, load) + M_safety, AMR sets cargo safely beside the rack (no aisle block).</text>
  <text x="214" y="510" class="sb">&#8226; Publishes /task_released (boosted to P5 urgent rescue + logs right-censored lower bound) &amp; enters 0.64&#215; unloaded limp-home.</text>

  <!-- Stage 5 -->
  <rect x="190" y="538" width="1205" height="104" rx="10" fill="#fff1f2" stroke="#e11d48" stroke-width="2.4"/>
  <text x="214" y="568" class="sh" fill="#be123c">Stage 5 — Emergency Kiva One-Way Bypass, Nearest-Hub Lock, Tier-1 100% Fast-CC &amp; Apron Hold</text>
  <text x="214" y="594" class="sb">&#8226; &lt;32% SoC unlocks direct shortest-path A* routing (bypasses 4.2&#215; Kiva one-way loop) + locks onto single nearest Charging Hub.</text>
  <text x="214" y="618" class="sb">&#8226; Receives protected Tier-1 100% kW power under 32 kW grid cap + inductive apron trickle-hold if bays full &#8594; 0.00 DEAD ROBOTS!</text>
</svg>"""


def main():
    for svg, name in [
        (SVG_BMS_TWIN, "ppt_bms_hardware_twin"),
        (SVG_PONR_LADDER, "ppt_ponr_survival_ladder"),
    ]:
        out = render_svg_to_png(svg, name)
        print("Generated:", out, os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
