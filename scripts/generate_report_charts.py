#!/usr/bin/env python3
"""Generate 4 publication-grade high-DPI PNG engineering diagrams & result charts
from crisp vector SVGs using macOS QuickLook (`qlmanage -t -s 1800`)."""
import math
import os
import re
import shutil
import subprocess

FIG_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'docs', 'report', 'figures'))
os.makedirs(FIG_DIR, exist_ok=True)


def render_svg_to_png(svg_text: str, basename: str) -> str:
    m_w = re.search(r'width="(\d+)"', svg_text)
    m_h = re.search(r'height="(\d+)"', svg_text)
    w = int(m_w.group(1)) if m_w else 1440
    h = int(m_h.group(1)) if m_h else 680
    y_off = (w - h) // 2
    wrapped_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{w}" viewBox="0 0 {w} {w}">'
        f'<rect width="{w}" height="{w}" fill="#ffffff"/>'
        f'<g transform="translate(0, {y_off})">{svg_text}</g>'
        f'</svg>'
    )
    svg_path = os.path.join('/tmp', f'{basename}.svg')
    with open(svg_path, 'w', encoding='utf-8') as f:
        f.write(wrapped_svg)
    subprocess.run(['qlmanage', '-t', '-s', '1800', '-o', '/tmp', svg_path],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    gen_png = f'{svg_path}.png'
    dst_png = os.path.join(FIG_DIR, f'{basename}.png')
    shutil.move(gen_png, dst_png)
    crop_h = int(round(1800.0 * h / w))
    subprocess.run(['/usr/bin/sips', '-c', str(crop_h), '1800', dst_png],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return dst_png


# 1. System & Embedded Robotics Architecture Block Diagram
SVG_ARCH = """<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="680" viewBox="0 0 1440 680">
  <style>
    text { font-family: 'Helvetica Neue', Arial, sans-serif; }
    .title { font-size: 21px; font-weight: 700; fill: #0f172a; }
    .h { font-size: 16px; font-weight: 700; }
    .b { font-size: 13px; fill: #334155; }
    .m { font-size: 12px; font-family: 'Courier New', monospace; fill: #0f172a; font-weight: 600; }
    .lbl { font-size: 12.5px; font-weight: 600; fill: #1e293b; }
  </style>
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>
    </marker>
    <marker id="arrTeal" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#0d9488"/>
    </marker>
  </defs>
  <rect width="1440" height="680" fill="#ffffff"/>
  <rect x="16" y="16" width="1408" height="648" rx="14" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>
  <text x="720" y="52" text-anchor="middle" class="title">Closed-Loop Embedded BMS, Conformal Risk Auction &amp; ROS 2 Swarm Architecture</text>

  <!-- Feedback Top Bus -->
  <path d="M 1185 155 L 1185 96 L 695 96 L 695 155" fill="none" stroke="#0d9488" stroke-width="2.6" marker-end="url(#arrTeal)"/>
  <rect x="706" y="76" width="470" height="34" rx="6" fill="#f0fdfa" stroke="#5eead4"/>
  <text x="941" y="98" text-anchor="middle" class="m" fill="#0f766e">/robot_states (16.6Hz), /task_released (Censored + 3s ACK)</text>

  <!-- Col 1 Top: WMS -->
  <rect x="48" y="155" width="320" height="190" rx="10" fill="#eff6ff" stroke="#2563eb" stroke-width="2.2"/>
  <text x="208" y="186" text-anchor="middle" class="h" fill="#1d4ed8">1. Stateful ABC WMS Engine</text>
  <line x1="68" y1="198" x2="348" y2="198" stroke="#bfdbfe"/>
  <text x="208" y="224" text-anchor="middle" class="b">&#8226; 12 Three-Tier Racks (120 Tracked Slots)</text>
  <text x="208" y="248" text-anchor="middle" class="b">&#8226; Zone-A Golden Fast-Movers (~65% Picks)</text>
  <text x="208" y="272" text-anchor="middle" class="b">&#8226; 4 Goods-to-Person Put-Walls (P1&#8211;P4)</text>
  <text x="208" y="296" text-anchor="middle" class="b">&#8226; Auto Zone-C &#8594; Zone-A Replenishment</text>
  <text x="208" y="320" text-anchor="middle" class="b">&#8226; Recv Docks W1&#8211;W4 &amp; Carrier Docks E1&#8211;E4</text>

  <!-- Col 1 Bottom: Kiva Router -->
  <rect x="48" y="425" width="320" height="190" rx="10" fill="#eef2ff" stroke="#4f46e5" stroke-width="2.2"/>
  <text x="208" y="456" text-anchor="middle" class="h" fill="#3730a3">2. Visibility-Graph Kiva Router</text>
  <line x1="68" y1="468" x2="348" y2="468" stroke="#c7d2fe"/>
  <text x="208" y="494" text-anchor="middle" class="b">&#8226; 8 Alternating &#9650;/&#9660; One-Way Rack Aisles</text>
  <text x="208" y="518" text-anchor="middle" class="b">&#8226; 4.2&#215; Counter-Flow Deadlock Prevention</text>
  <text x="208" y="542" text-anchor="middle" class="b">&#8226; Emergency &lt;32% SoC Direct Bypass</text>
  <text x="208" y="566" text-anchor="middle" class="b">&#8226; Dynamic A* Hazmat Spill Re-Routing</text>
  <text x="208" y="590" text-anchor="middle" class="b">&#8226; Congestion-Aware Pick-Face Selection</text>

  <!-- Col 2 Top: Conformal Auctioneer -->
  <rect x="505" y="155" width="380" height="190" rx="10" fill="#f0fdfa" stroke="#0d9488" stroke-width="2.4"/>
  <text x="695" y="186" text-anchor="middle" class="h" fill="#0f766e">3. Conformal + BMS Central Auctioneer</text>
  <line x1="525" y1="198" x2="865" y2="198" stroke="#99f6e4"/>
  <text x="695" y="224" text-anchor="middle" class="b">&#8226; End-Effector Match (FORK / GRIP / VISN)</text>
  <text x="695" y="248" text-anchor="middle" class="b">&#8226; Split Conformal Quantile q_(1-&#949;) (N=500)</text>
  <text x="695" y="272" text-anchor="middle" class="b">&#8226; Right-Censored Abort Bounds + Fault Filter</text>
  <text x="695" y="296" text-anchor="middle" class="b">&#8226; Dual-Command Backhaul Chaining Bonus</text>
  <text x="695" y="320" text-anchor="middle" class="b">&#8226; Conformal Relay Split &amp; Atomic .tmp Save</text>

  <!-- Col 2 Bottom: Microgrid Orchestrator -->
  <rect x="505" y="425" width="380" height="190" rx="10" fill="#ecfdf5" stroke="#059669" stroke-width="2.4"/>
  <text x="695" y="456" text-anchor="middle" class="h" fill="#047857">4. 4-Hub Microgrid &amp; Smart Charger</text>
  <line x1="525" y1="468" x2="865" y2="468" stroke="#a7f3d0"/>
  <text x="695" y="494" text-anchor="middle" class="b">&#8226; Shared Hub Transformer Cap P_max (kW)</text>
  <text x="695" y="518" text-anchor="middle" class="b">&#8226; Tier-1 Fast-CC Priority (&lt;42% SoC AMRs)</text>
  <text x="695" y="542" text-anchor="middle" class="b">&#8226; High-SoC Top-Up Throttling (Down to 25%)</text>
  <text x="695" y="566" text-anchor="middle" class="b">&#8226; Coprime Modular Anti-Herd Staggering</text>
  <text x="695" y="590" text-anchor="middle" class="b">&#8226; &#8805;64% SoC Peak-Wave Opportunity Undock</text>

  <!-- Col 3 Top: 30 Embedded ROS 2 AMM Nodes -->
  <rect x="1022" y="155" width="368" height="190" rx="10" fill="#fffbeb" stroke="#d97706" stroke-width="2.4"/>
  <text x="1206" y="186" text-anchor="middle" class="h" fill="#b45309">5. 30 Self-Aware ROS 2 AMM Nodes</text>
  <line x1="1042" y1="198" x2="1370" y2="198" stroke="#fde68a"/>
  <text x="1206" y="224" text-anchor="middle" class="b">&#8226; Multi-Strategy: SPRINT &#8594; CRUISE &#8594; ECO</text>
  <text x="1206" y="248" text-anchor="middle" class="b">&#8226; Continuous 10Hz PoNR Escape Envelope</text>
  <text x="1206" y="272" text-anchor="middle" class="b">&#8226; Safe Aisle Set-Down + P5 Peer Rescue</text>
  <text x="1206" y="296" text-anchor="middle" class="b">&#8226; 0.64&#215; Unloaded Limp-Home Propulsion</text>
  <text x="1206" y="320" text-anchor="middle" class="b">&#8226; Single Nearest-Hub Lock (&lt;32% SoC)</text>

  <!-- Col 3 Bottom: 48V 16S LiFePO4 BMS -->
  <rect x="1022" y="425" width="368" height="190" rx="10" fill="#fff7ed" stroke="#ea580c" stroke-width="2.4"/>
  <text x="1206" y="456" text-anchor="middle" class="h" fill="#c2410c">6. Embedded 16S LiFePO4 BMS &amp; Regen</text>
  <line x1="1042" y1="468" x2="1370" y2="468" stroke="#fed7aa"/>
  <text x="1206" y="494" text-anchor="middle" class="b">&#8226; Piecewise OCV + I&#183;R_int(SoH) Load Sag</text>
  <text x="1206" y="518" text-anchor="middle" class="b">&#8226; I&#178;R Joule Heating &amp; Convective Cooling</text>
  <text x="1206" y="542" text-anchor="middle" class="b">&#8226; Active &#8805;42&#176;C Thermal Derate &amp; Taper</text>
  <text x="1206" y="566" text-anchor="middle" class="b">&#8226; 3-Tier Mast Gravity Regen (m&#183;g&#183;&#916;h)</text>
  <text x="1206" y="590" text-anchor="middle" class="b">&#8226; BLDC Wheel Service Braking (&#189;mv&#178;)</text>

  <!-- Arrows -->
  <line x1="368" y1="250" x2="505" y2="250" stroke="#334155" stroke-width="2.3" marker-end="url(#arr)"/>
  <text x="436" y="240" text-anchor="middle" class="lbl">WMS Orders</text>

  <line x1="368" y1="520" x2="505" y2="520" stroke="#334155" stroke-width="2.3" marker-end="url(#arr)"/>
  <text x="436" y="510" text-anchor="middle" class="lbl">A* Costs</text>

  <line x1="208" y1="425" x2="208" y2="345" stroke="#334155" stroke-width="2.3" marker-end="url(#arr)"/>
  <text x="250" y="390" text-anchor="middle" class="lbl">Routes</text>

  <line x1="885" y1="250" x2="1022" y2="250" stroke="#334155" stroke-width="2.3" marker-end="url(#arr)"/>
  <text x="953" y="236" text-anchor="middle" class="m">/task_assignment</text>
  <text x="953" y="268" text-anchor="middle" class="b">(5 Hz Auction)</text>

  <line x1="885" y1="520" x2="1022" y2="520" stroke="#334155" stroke-width="2.3" marker-end="url(#arr)"/>
  <text x="953" y="506" text-anchor="middle" class="m">/swarm_control</text>
  <text x="953" y="538" text-anchor="middle" class="b">(kW Throttles)</text>

  <line x1="695" y1="345" x2="695" y2="425" stroke="#334155" stroke-width="2.3" marker-end="url(#arr)"/>
  <text x="748" y="390" text-anchor="middle" class="lbl">Fleet SoC</text>

  <line x1="1206" y1="345" x2="1206" y2="425" stroke="#334155" stroke-width="2.3" marker-start="url(#arr)" marker-end="url(#arr)"/>
  <text x="1272" y="390" text-anchor="middle" class="lbl">V, I, T, SoH</text>
</svg>"""


# 2. Electro-Thermal 16S LiFePO4 OCV + Sag & CC-CV Curve
def build_lifepo4_svg() -> str:
    def ocv(s):
        if s < 10: return 44.8 + 0.48 * s
        if s < 20: return 49.6 + 0.16 * (s - 10)
        if s <= 85: return 51.2 + 0.028 * (s - 20)
        return 53.02 + 0.252 * (s - 85)

    # Left panel x: 90..650, y: 100..470 (V: 42..58)
    def px1(s): return 90 + (s / 100.0) * 560.0
    def py1(v): return 470 - ((v - 42.0) / 16.0) * 370.0

    ocv_pts = " ".join(f"{px1(s):.1f},{py1(ocv(s)):.1f}" for s in range(0, 101, 2))
    sag_fresh = " ".join(f"{px1(s):.1f},{py1(max(42.0, ocv(s) - 35.0 * 0.042)):.1f}" for s in range(0, 101, 2))
    sag_aged = " ".join(f"{px1(s):.1f},{py1(max(42.0, ocv(s) - 35.0 * 0.042 * (1 + 16*0.032))):.1f}" for s in range(0, 101, 2))

    # Right panel x: 780..1340, y: 100..470 (Current %: 0..110)
    def px2(s): return 780 + (s / 100.0) * 560.0
    def py2(pct): return 470 - (pct / 110.0) * 370.0

    cccv_pts = " ".join(
        f"{px2(s):.1f},{py2(100.0 if s <= 80 else max(22.0, 100.0 - 78.0*(s-80)/20.0)):.1f}"
        for s in range(0, 101, 2)
    )
    therm_pts = " ".join(
        f"{px2(s):.1f},{py2((100.0 if s <= 80 else max(22.0, 100.0 - 78.0*(s-80)/20.0)) * 0.68):.1f}"
        for s in range(0, 101, 2)
    )

    grid1 = "".join(f'<line x1="90" y1="{py1(v):.1f}" x2="650" y2="{py1(v):.1f}" stroke="#e2e8f0"/><text x="78" y="{py1(v)+4:.1f}" text-anchor="end" font-size="12" fill="#475569">{v}V</text>' for v in range(42, 59, 4))
    ticks1 = "".join(f'<line x1="{px1(s):.1f}" y1="470" x2="{px1(s):.1f}" y2="476" stroke="#334155"/><text x="{px1(s):.1f}" y="494" text-anchor="middle" font-size="12" fill="#475569">{s}%</text>' for s in range(0, 101, 20))

    grid2 = "".join(f'<line x1="780" y1="{py2(p):.1f}" x2="1340" y2="{py2(p):.1f}" stroke="#e2e8f0"/><text x="768" y="{py2(p)+4:.1f}" text-anchor="end" font-size="12" fill="#475569">{p}%</text>' for p in range(0, 101, 25))
    ticks2 = "".join(f'<line x1="{px2(s):.1f}" y1="470" x2="{px2(s):.1f}" y2="476" stroke="#334155"/><text x="{px2(s):.1f}" y="494" text-anchor="middle" font-size="12" fill="#475569">{s}%</text>' for s in range(0, 101, 20))

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1420" height="560" viewBox="0 0 1420 560">
      <style>text {{ font-family: 'Helvetica Neue', Arial, sans-serif; }}</style>
      <rect width="1420" height="560" fill="#ffffff"/>
      <text x="710" y="38" text-anchor="middle" font-size="20" font-weight="700" fill="#0f172a">16S LiFePO4 (48V Nominal) Electro-Thermal Pack Characteristics</text>

      <!-- Panel A -->
      <text x="370" y="74" text-anchor="middle" font-size="15" font-weight="700" fill="#1e293b">(a) Open-Circuit Voltage &amp; 35A Load Sag vs. Pack SoH</text>
      <rect x="90" y="100" width="560" height="370" fill="#f8fafc" stroke="#94a3b8"/>
      <rect x="{px1(20):.1f}" y="100" width="{px1(82)-px1(20):.1f}" height="370" fill="#ecfdf5" opacity="0.7"/>
      {grid1}{ticks1}
      <polyline points="{ocv_pts}" fill="none" stroke="#0284c7" stroke-width="3.2"/>
      <polyline points="{sag_fresh}" fill="none" stroke="#0d9488" stroke-width="2.6" stroke-dasharray="8 5"/>
      <polyline points="{sag_aged}" fill="none" stroke="#e11d48" stroke-width="2.6" stroke-dasharray="4 4"/>
      <text x="{px1(51):.1f}" y="124" text-anchor="middle" font-size="12" font-weight="700" fill="#047857">Optimal Flat Plateau Window (20&#8211;82% SoC)</text>
      <rect x="330" y="365" width="305" height="90" rx="6" fill="#ffffff" stroke="#cbd5e1"/>
      <line x1="345" y1="386" x2="380" y2="386" stroke="#0284c7" stroke-width="3.2"/><text x="390" y="390" font-size="12" fill="#1e293b">Open-Circuit Voltage V_ocv(SoC)</text>
      <line x1="345" y1="412" x2="380" y2="412" stroke="#0d9488" stroke-width="2.6" stroke-dasharray="8 5"/><text x="390" y="416" font-size="12" fill="#1e293b">35A Load V_term (100% SoH, 42m&#937;)</text>
      <line x1="345" y1="438" x2="380" y2="438" stroke="#e11d48" stroke-width="2.6" stroke-dasharray="4 4"/><text x="390" y="442" font-size="12" fill="#1e293b">35A Load V_term (84% SoH, 63.5m&#937;)</text>
      <text x="370" y="528" text-anchor="middle" font-size="13" font-weight="600" fill="#334155">State of Charge SoC (%)</text>

      <!-- Panel B -->
      <text x="1060" y="74" text-anchor="middle" font-size="15" font-weight="700" fill="#1e293b">(b) CC&#8211;CV Charging Taper, Thermal Derate &amp; PoNR Envelope</text>
      <rect x="780" y="100" width="560" height="370" fill="#f8fafc" stroke="#94a3b8"/>
      <rect x="780" y="100" width="{px2(18)-780:.1f}" height="370" fill="#ffe4e6" opacity="0.75"/>
      {grid2}{ticks2}
      <line x1="{px2(18):.1f}" y1="100" x2="{px2(18):.1f}" y2="470" stroke="#e11d48" stroke-width="2" stroke-dasharray="6 4"/>
      <line x1="{px2(64):.1f}" y1="100" x2="{px2(64):.1f}" y2="470" stroke="#d97706" stroke-width="2" stroke-dasharray="5 4"/>
      <line x1="{px2(80):.1f}" y1="100" x2="{px2(80):.1f}" y2="470" stroke="#2563eb" stroke-width="2" stroke-dasharray="6 4"/>
      <polyline points="{cccv_pts}" fill="none" stroke="#0d9488" stroke-width="3.4"/>
      <polyline points="{therm_pts}" fill="none" stroke="#f59e0b" stroke-width="2.8" stroke-dasharray="7 5"/>
      <text x="{px2(9):.1f}" y="290" text-anchor="middle" font-size="11.5" font-weight="700" fill="#be123c">Sacred PoNR</text>
      <text x="{px2(9):.1f}" y="306" text-anchor="middle" font-size="11.5" font-weight="700" fill="#be123c">Reserve</text>
      <text x="{px2(64)-6:.1f}" y="122" text-anchor="end" font-size="11.5" font-weight="700" fill="#b45309">64% Wave Undock</text>
      <text x="{px2(80)+6:.1f}" y="122" font-size="11.5" font-weight="700" fill="#1d4ed8">80% CV Knee</text>
      <rect x="895" y="382" width="428" height="72" rx="6" fill="#ffffff" stroke="#cbd5e1"/>
      <line x1="910" y1="404" x2="945" y2="404" stroke="#0d9488" stroke-width="3.4"/><text x="955" y="408" font-size="12" fill="#1e293b">Nominal CC&#8211;CV Charge Profile (T &lt; 42&#176;C, 5.2 kW max)</text>
      <line x1="910" y1="432" x2="945" y2="432" stroke="#f59e0b" stroke-width="2.8" stroke-dasharray="7 5"/><text x="955" y="436" font-size="12" fill="#1e293b">Active BMS Thermal Taper Profile (T = 46&#176;C)</text>
      <text x="1060" y="528" text-anchor="middle" font-size="13" font-weight="600" fill="#334155">State of Charge SoC (%)</text>
    </svg>"""


# 3. 5-Seed Empirical Policy Comparison Bar Chart
SVG_POLICIES = """<svg xmlns="http://www.w3.org/2000/svg" width="1420" height="580" viewBox="0 0 1420 580">
  <style>text { font-family: 'Helvetica Neue', Arial, sans-serif; }</style>
  <rect width="1420" height="580" fill="#ffffff"/>
  <text x="710" y="38" text-anchor="middle" font-size="20" font-weight="700" fill="#0f172a">Multi-Seed 30-AMR Warehouse Policy Evaluation (5 Seeds &#215; 360s, 22% Anomaly Rate)</text>

  <!-- Panel 1: Completed Orders -->
  <text x="245" y="78" text-anchor="middle" font-size="15" font-weight="700" fill="#1e293b">(a) Completed WMS Orders (Higher = Better)</text>
  <rect x="65" y="95" width="360" height="390" fill="#f8fafc" stroke="#94a3b8"/>
  <line x1="65" y1="395" x2="425" y2="395" stroke="#e2e8f0"/><line x1="65" y1="305" x2="425" y2="305" stroke="#e2e8f0"/><line x1="65" y1="215" x2="425" y2="215" stroke="#e2e8f0"/><line x1="65" y1="125" x2="425" y2="125" stroke="#e2e8f0"/>
  <!-- Bars: 85.0, 195.6, 195.0, 182.0 (scale 220 -> 352px => 1.6 px/unit, base y=485) -->
  <rect x="95" y="349" width="56" height="136" rx="4" fill="#ef4444"/><text x="123" y="340" text-anchor="middle" font-size="12.5" font-weight="700" fill="#b91c1c">85.0</text>
  <rect x="177" y="172" width="56" height="313" rx="4" fill="#64748b"/><text x="205" y="163" text-anchor="middle" font-size="12.5" font-weight="700" fill="#334155">195.6</text>
  <rect x="259" y="173" width="56" height="312" rx="4" fill="#3b82f6"/><text x="287" y="164" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1d4ed8">195.0</text>
  <rect x="341" y="194" width="56" height="291" rx="4" fill="#0d9488"/><text x="369" y="185" text-anchor="middle" font-size="12.5" font-weight="700" fill="#0f766e">182.0*</text>
  <text x="123" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Greedy</text>
  <text x="205" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Fixed-20%</text>
  <text x="287" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Gaussian</text>
  <text x="369" y="508" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f766e">Proposed</text>

  <!-- Panel 2: Stranded (Dead) Robots -->
  <text x="710" y="78" text-anchor="middle" font-size="15" font-weight="700" fill="#1e293b">(b) Stranded / Depleted AMRs (0 = Ideal)</text>
  <rect x="530" y="95" width="360" height="390" fill="#f8fafc" stroke="#94a3b8"/>
  <line x1="530" y1="395" x2="890" y2="395" stroke="#e2e8f0"/><line x1="530" y1="305" x2="890" y2="305" stroke="#e2e8f0"/><line x1="530" y1="215" x2="890" y2="215" stroke="#e2e8f0"/>
  <rect x="560" y="181" width="56" height="304" rx="4" fill="#ef4444"/><text x="588" y="171" text-anchor="middle" font-size="13" font-weight="700" fill="#b91c1c">15.20 Dead</text>
  <rect x="642" y="479" width="56" height="6" rx="2" fill="#10b981"/><text x="670" y="470" text-anchor="middle" font-size="12.5" font-weight="700" fill="#047857">0.00</text>
  <rect x="724" y="479" width="56" height="6" rx="2" fill="#10b981"/><text x="752" y="470" text-anchor="middle" font-size="12.5" font-weight="700" fill="#047857">0.00</text>
  <rect x="806" y="479" width="56" height="6" rx="2" fill="#0d9488"/><text x="834" y="470" text-anchor="middle" font-size="12.5" font-weight="700" fill="#0f766e">0.00</text>
  <text x="588" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Greedy</text>
  <text x="670" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Fixed-20%</text>
  <text x="752" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Gaussian</text>
  <text x="834" y="508" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f766e">Proposed</text>

  <!-- Panel 3: Peak Hub Transformer Load (kW) -->
  <text x="1175" y="78" text-anchor="middle" font-size="15" font-weight="700" fill="#1e293b">(c) Peak Hub Transformer Load (32 kW Cap)</text>
  <rect x="995" y="95" width="360" height="390" fill="#f8fafc" stroke="#94a3b8"/>
  <!-- Scale 50kW -> 350px => 7 px/kW, base y=485. 32kW line at y = 485 - 224 = 261 -->
  <rect x="1025" y="187" width="56" height="298" rx="4" fill="#f97316"/><text x="1053" y="176" text-anchor="middle" font-size="12.5" font-weight="700" fill="#c2410c">42.6 kW</text>
  <rect x="1107" y="179" width="56" height="306" rx="4" fill="#f97316"/><text x="1135" y="168" text-anchor="middle" font-size="12.5" font-weight="700" fill="#c2410c">43.7 kW</text>
  <rect x="1189" y="188" width="56" height="297" rx="4" fill="#f59e0b"/><text x="1217" y="177" text-anchor="middle" font-size="12.5" font-weight="700" fill="#b45309">42.5 kW</text>
  <rect x="1271" y="261" width="56" height="224" rx="4" fill="#0d9488"/><text x="1299" y="286" text-anchor="middle" font-size="12" font-weight="700" fill="#ffffff">32.0 kW</text>
  <line x1="995" y1="261" x2="1355" y2="261" stroke="#e11d48" stroke-width="2.2" stroke-dasharray="7 4"/>
  <rect x="1216" y="232" width="132" height="22" rx="4" fill="#fff1f2" stroke="#fda4af"/>
  <text x="1282" y="247" text-anchor="middle" font-size="11" font-weight="700" fill="#be123c">32.0 kW Grid Cap</text>
  <text x="1053" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Greedy</text>
  <text x="1135" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Fixed-20%</text>
  <text x="1217" y="508" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">Gaussian</text>
  <text x="1299" y="508" text-anchor="middle" font-size="11.5" font-weight="700" fill="#0f766e">Proposed</text>

  <text x="710" y="552" text-anchor="middle" font-size="12.5" fill="#475569">*Proposed enforces Kiva one-way aisle circulation (+18% structural loop distance, zero head-on deadlocks) AND caps per-hub power at 32.0 kW (-26.8% peak shaving) while harvesting 72.3 Wh regen.</text>
</svg>"""


# 4. Heavy-Tailed Conformal Risk Calibration & First-Principles Regen Breakdown
SVG_CONF_REGEN = """<svg xmlns="http://www.w3.org/2000/svg" width="1420" height="540" viewBox="0 0 1420 540">
  <style>text { font-family: 'Helvetica Neue', Arial, sans-serif; }</style>
  <rect width="1420" height="540" fill="#ffffff"/>
  <text x="710" y="38" text-anchor="middle" font-size="20" font-weight="700" fill="#0f172a">Statistical Tail-Risk Calibration &amp; First-Principles Regeneration Physics</text>

  <!-- Left: Heavy-Tailed Risk Calibration -->
  <text x="365" y="76" text-anchor="middle" font-size="15" font-weight="700" fill="#1e293b">(a) Heavy-Tailed Drain Violation Rate (Target &#949; = 2.0%, 20 Seeds)</text>
  <rect x="85" y="96" width="560" height="365" fill="#f8fafc" stroke="#94a3b8"/>
  <!-- Scale 0..9% -> 365px => 40.5 px/% , base y=461. Target 2.0% at y = 461 - 81 = 380 -->
  <rect x="135" y="177" width="96" height="284" rx="5" fill="#3b82f6"/>
  <text x="183" y="166" text-anchor="middle" font-size="13" font-weight="700" fill="#1d4ed8">7.00%</text>
  <text x="183" y="486" text-anchor="middle" font-size="12" font-weight="600" fill="#334155">Bayesian Gaussian</text>
  <text x="183" y="503" text-anchor="middle" font-size="11" fill="#64748b">(Light-Tail Assumption)</text>

  <rect x="315" y="166" width="96" height="295" rx="5" fill="#f59e0b"/>
  <text x="363" y="155" text-anchor="middle" font-size="13" font-weight="700" fill="#b45309">7.27%</text>
  <text x="363" y="486" text-anchor="middle" font-size="12" font-weight="600" fill="#334155">Conformal (Exact Only)</text>
  <text x="363" y="503" text-anchor="middle" font-size="11" fill="#b45309">(Survivorship Bias)</text>

  <rect x="495" y="340" width="96" height="121" rx="5" fill="#0d9488"/>
  <text x="543" y="328" text-anchor="middle" font-size="13.5" font-weight="700" fill="#0f766e">2.98% (-59%)</text>
  <text x="543" y="486" text-anchor="middle" font-size="12" font-weight="700" fill="#0f766e">Conformal + Censored</text>
  <text x="543" y="503" text-anchor="middle" font-size="11" fill="#0f766e">(Ours: Abort Lower Bounds)</text>

  <line x1="85" y1="380" x2="645" y2="380" stroke="#059669" stroke-width="2.4" stroke-dasharray="7 4"/>
  <rect x="470" y="388" width="164" height="24" rx="4" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="552" y="404" text-anchor="middle" font-size="11.5" font-weight="700" fill="#047857">Target Risk &#949; = 2.00%</text>

  <!-- Right: Single-Event First-Principles Regen Wh -->
  <text x="1055" y="76" text-anchor="middle" font-size="15" font-weight="700" fill="#1e293b">(b) Single-Event Energy Recuperation: Wheel (&#189;mv&#178;) vs. Mast (mg&#916;h)</text>
  <rect x="775" y="96" width="560" height="365" fill="#f8fafc" stroke="#94a3b8"/>
  <!-- Horizontal bars x0 = 1005, max 2.1 Wh -> 305px => 145 px/Wh -->
  <text x="995" y="152" text-anchor="end" font-size="11.8" font-weight="600" fill="#334155">Unloaded FORK Stop (2 m/s)</text>
  <rect x="1005" y="135" width="10" height="26" rx="3" fill="#38bdf8"/>
  <text x="1023" y="153" font-size="12" font-weight="700" fill="#0284c7">0.064 Wh (Wheel &#189;mv&#178;)</text>

  <text x="995" y="218" text-anchor="end" font-size="11.8" font-weight="600" fill="#334155">Loaded FORK Sprint Stop</text>
  <rect x="1005" y="201" width="26" height="26" rx="3" fill="#0284c7"/>
  <text x="1039" y="219" font-size="12" font-weight="700" fill="#0369a1">0.181 Wh (Wheel &#189;mv&#178;)</text>

  <text x="995" y="284" text-anchor="end" font-size="11.8" font-weight="600" fill="#334155">Tier-3 GRIP Tote Lower (3.2m)</text>
  <rect x="1005" y="267" width="51" height="26" rx="3" fill="#34d399"/>
  <text x="1064" y="285" font-size="12" font-weight="700" fill="#047857">0.349 Wh (Mast mg&#916;h)</text>

  <text x="995" y="350" text-anchor="end" font-size="11.8" font-weight="600" fill="#334155">Tier-2 FORK Pallet Lower (1.55m)</text>
  <rect x="1005" y="333" width="132" height="26" rx="3" fill="#10b981"/>
  <text x="1145" y="351" font-size="12" font-weight="700" fill="#047857">0.908 Wh (Mast mg&#916;h)</text>

  <text x="995" y="416" text-anchor="end" font-size="11.8" font-weight="700" fill="#0f766e">Tier-3 FORK Pallet Lower (3.2m)</text>
  <rect x="1005" y="399" width="272" height="28" rx="4" fill="#0d9488"/>
  <text x="1277" y="391" text-anchor="end" font-size="12.5" font-weight="700" fill="#0f766e">1.874 Wh (29.2&#215; Wheel Stop!)</text>

  <line x1="1005" y1="112" x2="1005" y2="448" stroke="#475569" stroke-width="1.5"/>
  <text x="1055" y="492" text-anchor="middle" font-size="12" fill="#475569">Recuperated Energy Delivered to 48V LiFePO4 Pack per Event (Wh)</text>
</svg>"""


def main():
    for svg, name in [
        (SVG_ARCH, 'chart_01_system_architecture'),
        (build_lifepo4_svg(), 'chart_02_lifepo4_electrothermal'),
        (SVG_POLICIES, 'chart_03_policy_benchmarks'),
        (SVG_CONF_REGEN, 'chart_04_conformal_and_regen'),
    ]:
        out = render_svg_to_png(svg, name)
        print('Generated:', out, os.path.getsize(out), 'bytes')


if __name__ == '__main__':
    main()
