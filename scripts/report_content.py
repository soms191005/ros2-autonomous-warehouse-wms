#!/usr/bin/env python3
"""Canonical academic content for the Amrita Vishwa Vidyapeetham
23ECE436 (Embedded Systems for Robotics) End Semester Project Report.
Shared by both the OpenXML (.docx) builder and the LaTeX (.tex) + Overleaf builder
so both deliverables stay 100% synchronized in structure, equations, tables, figures, and citations.
"""

PROJECT_TITLE = (
    "Electro-Thermal BMS, Conformal Risk-Gated Auctioning, and Microgrid "
    "Orchestration for Zero-Stranding Autonomous Warehouse Robot Swarms"
)

COURSE_CODE_NAME = "23ECE436 – Embedded Systems for Robotics"
BRANCH_NAME = "B. Tech in Electronics and Communication Engineering"
SEMESTER_TEXT = "VII Semester"
REPORT_TYPE = "End Semester Project Report"
MONTH_YEAR = "November 2026"
CAMPUS_PIN = "Amrita School of Engineering, Bengaluru - 560035"

AUTHORS = [
    ("BL.EN.U4ECE23102", "A Somesh Ayyappan"),
    ("BL.EN.U4ECE23118", "Hari Shankar N"),
    ("BL.EN.U4ECE23029", "Nandakrishna J"),
]

EVALUATOR_LINES = [
    "Dr. Sreeja Kochuvila",
    "Associate Professor",
    "Dept. of ECE",
]

# Structured blocks inside each section:
#   ("p", text) -> justified 12pt Times New Roman paragraph (1.5 spacing). Supports **bold** and *italic* inline markers.
#   ("h2", text) -> bold sub-heading (e.g. "3.1 Energy-Aware Multi-Robot Task Allocation")
#   ("bullet", bold_lead, text) -> bulleted item with bold prefix
#   ("eq", eq_num, plain_unicode_eq, latex_eq) -> centered numbered mathematical equation
#   ("fig", fig_no, filename, caption, width_in) -> centered embedded PNG figure + caption
#   ("tbl", tbl_no, caption, col_widths_pct, headers, rows) -> bordered academic table + caption

INTRO_BLOCKS = [
    ("h2", "1.1 Background and Industrial Intralogistics Motivation"),
    ("p",
     "Modern e-commerce fulfillment centers, pharmaceutical cold-chains, and semiconductor wafer fabs rely on "
     "large-scale fleets of Autonomous Mobile Robots (AMRs) and Autonomous Mobile Manipulators (AMMs) to execute "
     "continuous goods-to-person (G2P) order picking, pallet cross-docking, and high-bay storage replenishment [1], [2]. "
     "Unlike legacy Automated Guided Vehicles (AGVs) restricted to fixed magnetic tape or inductive floor wires, "
     "contemporary ROS 2-enabled AMRs dynamically navigate dense multi-aisle grids while coordinating with centralized "
     "Warehouse Management Systems (WMS) at sub-second frequencies. However, scaling autonomous warehouse fleets from "
     "isolated laboratory prototypes to 24/7 industrial deployments exposes a fundamental cyber-physical bottleneck: "
     "tight coupling between **embedded on-board energy storage dynamics**, **heavy-tailed stochastic actuation drain**, "
     "**narrow-aisle traffic deadlocks**, and **shared facility charging microgrid limits** [3], [4]."),
    ("p",
     "In practical warehouse operations, treating an AMR battery as an idealized linear percentage counter leads to "
     "severe operational failures. Industrial AMRs are powered by high-current lithium iron phosphate (LiFePO4) packs "
     "— typically configured as **16S1P or 16S2P (48 V to 51.2 V nominal)** modules — interfacing with embedded "
     "microcontroller-based Battery Management Systems (BMS), three-phase Brushless DC (BLDC) traction inverters, and "
     "electro-hydraulic or ball-screw vertical lift masts [9], [10]. Under heavy pallet acceleration or high-bay mast "
     "hoisting, aged cells with elevated internal ohmic resistance experience instantaneous terminal voltage sag, "
     "accelerated Joule heating ($I^2 R_{\\mathrm{int}}$), and nonlinear Constant-Current Constant-Voltage (CC-CV) "
     "charging taper above 80% State of Charge (SoC). When classical shortest-path task allocators dispatch robots "
     "without accounting for electro-thermal pack physics or heavy-tailed congestion delays, robots exhaust their "
     "usable charge mid-aisle. Even a single stranded 145 kg forklift AMR inside a narrow storage corridor physically "
     "blocks pick faces, triggers cascading multi-robot congestion, and halts put-wall order fulfillment until human "
     "maintenance technicians manually tow the disabled unit."),

    ("h2", "1.2 Relevance to Embedded Systems for Robotics (23ECE436)"),
    ("p",
     "From the standpoint of **Embedded Systems for Robotics (23ECE436)**, an autonomous warehouse robot is a "
     "distributed real-time embedded system comprising tightly coupled sensing, estimation, actuation, and middleware "
     "layers. At the lowest hardware-abstraction layer, an embedded BMS analog front-end (such as a 16-channel cell "
     "monitor paired with an ARM Cortex-M microcontroller over SPI/CAN-FD) samples per-series cell voltages, bidirectional "
     "shunt current at kilohertz rates for Coulomb counting, and negative-temperature-coefficient (NTC) thermistors "
     "embedded across cell busbars. Simultaneously, the four-quadrant BLDC motor drives govern both wheel traction "
     "propulsion and regenerative energy recuperation onto the 48 V DC link bus during braking and vertical payload "
     "lowering [11], [12]. Above the microcontroller layer, an embedded Linux compute module executes **ROS 2 Humble** "
     "real-time DDS (Data Distribution Service) executors, running local Point-of-No-Return (PoNR) survival state "
     "machines, visibility-graph A* path planners, and deterministic peer-to-peer task handoff protocols."),
    ("p",
     "Validating these cross-layer embedded algorithms across 30 heterogeneous robots under adversarial conditions — "
     "such as sudden BMS sensor brownouts, mid-aisle hazmat spills, elevated ambient temperatures, and facility "
     "transformer power caps — requires a high-fidelity **Cyber-Physical Digital Twin** before risking physical "
     "lithium packs and heavy industrial actuators. Furthermore, when robots abort missions safely before battery "
     "exhaustion, online statistical learning modules suffer from **right-censoring (survivorship bias)** [6], [7]: "
     "the hardest, most energy-intensive missions are systematically truncated from exact completion logs, causing "
     "naive data-driven predictors to dangerously underestimate tail risk."),

    ("h2", "1.3 Problem Statement and Scope of the Present Work"),
    ("p",
     "Existing multi-robot task allocation (MRTA) frameworks typically address routing, battery reserve thresholds, "
     "or charger scheduling in isolation [3], [4], [13]. Fixed percentage reserve rules (for example, forcing every "
     "AMR to dock at 20% SoC) ignore spatial distance to charging hubs, pack State of Health (SoH), and payload "
     "weight; parametric Gaussian uncertainty models underestimate heavy-tailed floor friction and congestion spikes; "
     "and uncoordinated opportunity charging causes synchronized fleet 'herd' surges that overload warehouse "
     "distribution transformers [14], [15]."),
    ("p",
     "To bridge all four gaps within a unified ROS 2 Humble architecture, this project designs, implements, and "
     "empirically validates an **Electro-Thermal BMS, Right-Censored Conformal Risk-Gated Auctioneer, Kiva One-Way "
     "Aisle Router, and 4-Hub Microgrid Orchestrator** for a heterogeneous 30-AMR warehouse fleet (`FORK`, `GRIP`, "
     "and `VISN` classes). The system couples a 33-field custom ROS 2 telemetry interface (`RobotState.msg`), "
     "first-principles Joule/Watt-hour wheel ($\\frac{1}{2}mv^2$) versus 3-tier mast ($mg\\Delta h$) regenerative "
     "braking physics, distribution-free Split Conformal quantile safety gating with right-censored abort lower "
     "bounds, and an interactive 60 FPS WebGL/Canvas 3D Digital Twin Mission Control interface."),

    ("h2", "1.4 Organization of the Report"),
    ("p",
     "The remainder of this report is organized strictly in accordance with the departmental project format: "
     "**Section 2** defines the specific technical objectives and highlights the core novelties of our work. "
     "**Section 3** presents an extensive literature survey across sixteen peer-reviewed research papers spanning "
     "MRTA, conformal risk control, LiFePO4 electro-thermal BMS modelling, regenerative actuation, and microgrid "
     "demand-response, culminating in a structured comparative matrix. **Section 4** details the closed-loop system "
     "architecture and derives the complete mathematical formulations governing the embedded BMS, regeneration "
     "physics, censored conformal predictor, auction cost function, PoNR guardian, and microgrid controller. "
     "**Section 5** describes the ROS 2 Humble implementation, custom IDL interfaces, 3D Digital Twin UI screenshots, "
     "and multi-seed benchmark results. **Section 6** provides an in-depth engineering discussion of the observed "
     "trade-offs, **Section 7** summarizes conclusions and outlines hardware deployment on STM32/CAN-FD + Nav2 "
     "platforms, and **Section 8** lists the cited IEEE references."),
]

OBJECTIVES_INTRO = (
    "The overarching goal of this project is to engineer a fault-tolerant, physics-grounded ROS 2 multi-robot "
    "autonomy stack capable of sustaining continuous warehouse order fulfillment with **zero mid-aisle robot "
    "strandings (0.00 dead AMRs)** under stochastic drain anomalies, battery aging, and strict facility power "
    "constraints. Specifically, the technical objectives of the work are:"
)

OBJECTIVES_BULLETS = [
    ("Embedded 16S LiFePO4 Electro-Thermal BMS Digital Twin:",
     "To formulate and implement a per-robot 48 V nominal (16S LiFePO4) battery management model capturing "
     "piecewise nonlinear Open-Circuit Voltage (OCV), SoH-dependent internal resistance ($R_{\\mathrm{int}}$) load "
     "sag, bidirectional current integration, $I^2 R_{\\mathrm{int}}$ Joule heating with convective cooling, "
     "nonlinear CC-CV charging taper above 80% SoC, and active thermal power derating above 42 °C."),
    ("First-Principles Wheel vs. Vertical Mast Regenerative Braking Physics:",
     "To derive and separate kinetic wheel service braking recuperation ($\\frac{1}{2}mv^2$) from 3-tier vertical "
     "lift-mast gravitational potential energy recovery ($mg\\Delta h$) across heterogeneous `FORK`, `GRIP`, and "
     "`VISN` robot classes, quantifying why warehouse regeneration is physically dominated by vertical payload lowering."),
    ("Distribution-Free Conformal Risk-Gated Task Auctioning:",
     "To design a centralized 5 Hz ROS 2 task allocator combining Normal-Normal conjugate Bayesian drain learning "
     "with a Split Conformal residual quantile safety gate ($q_{1-\\varepsilon}$), eliminating Gaussian light-tail "
     "optimism under skewed floor-friction and aisle-congestion spikes."),
    ("Right-Censored Survivorship-Bias Correction & Fault Filtering:",
     "To eliminate survivorship bias when robots safely abort tasks early by incorporating right-censored nominal "
     "mission lower bounds into the conformal calibration window, paired with a $>2.25\\times$ discrete step-fault "
     "filter so injected BMS brownouts do not corrupt fleet-wide risk quantiles."),
    ("Multi-Layer On-Board PoNR Survival & Kiva One-Way Aisle Routing:",
     "To implement a 10 Hz on-board Point-of-No-Return (PoNR) survival state machine (`SPRINT`, `CRUISE`, "
     "`ECO_CONSERVE`, safe aisle payload set-down with P5 peer rescue, and $0.64\\times$ unloaded limp-home) "
     "integrated with alternating Kiva-style one-way rack aisles ($4.2\\times$ counter-flow penalty and $<32\\%$ "
     "SoC emergency shortest-path bypass)."),
    ("Two-Tier Charging Microgrid Demand-Response & Anti-Herd Staggering:",
     "To orchestrate four distributed 2-bay inductive charging hubs (8 bays total) under a configurable per-hub "
     "transformer kW ceiling ($P_{\\max} = 32.0\\text{ kW}$), prioritizing $<42\\%$ SoC robots at full fast-CC power "
     "while throttling top-up bays and staggering discretionary charging via coprime modular thresholds."),
    ("Immersive 3D Cyber-Physical Mission Control & Chaos Verification Suite:",
     "To build a zero-build 60 FPS isometric 3D / 2D CAD web Digital Twin featuring analytical cursor-targeted "
     "macro zoom ($0.48\\times$–$7.5\\times$), real-time BMS & Microgrid Lab telemetry, Explainable AI (`ExplainTask.srv`) "
     "bid inspection, live chaos fault injection, and a 74-test automated regression suite."),
]

NOVELTY_BULLETS = [
    ("Right-Censored Split Conformal Calibration for Self-Aborting Robot Swarms:",
     "Unlike prior conformal robotics predictors [7], [8] that assume every dispatched trajectory runs to completion, "
     "our allocator converts PoNR-aborted missions into provable conservative lower-bound residuals, cutting heavy-tailed "
     "safety-floor violations by **59.0%** (`7.27%` down to `2.98%` at $\\varepsilon = 2.0\\%$) compared to exact-only "
     "conformal calibration."),
    ("Conformal-Consistent Cross-Warehouse Relay Splitting & Dual-Command Backhaul:",
     "We unify statistical tail-risk admission with autonomous cross-warehouse relay splitting (`is_serviceable_for`) "
     "and spatial put-wall-to-replenishment backhaul chaining, preventing unserviceable tasks from stalling high-SoC "
     "fleets while sustaining **29/30 active AMRs** in steady state."),
    ("Mechanistic Coupling of 3-Tier Mast Gravity Regen, LiFePO4 Thermal BMS, and Hub Transformer Shaving:",
     "To our knowledge, this is the first open ROS 2 warehouse swarm testbed that simultaneously couples a 16S "
     "LiFePO4 electro-thermal BMS, mechanistic mast-versus-wheel Wh recuperation (`1.874 Wh` vs. `0.064 Wh` per event), "
     "and two-tier hub transformer peak shaving (**-26.8% peak kW reduction** with **0.00 stranded robots**)."),
]

LIT_SURVEY_BLOCKS = [
    ("h2", "3.1 Warehouse Swarm Intralogistics and Multi-Robot Task Allocation (MRTA)"),
    ("p",
     "The deployment of mobile robot swarms in automated distribution centers was pioneered at industrial scale by "
     "Wurman et al. [1], who introduced the Kiva Systems goods-to-person paradigm in which mobile drive units lift "
     "movable inventory pods and bring them directly to perimeter pick-and-pack stations. Azadeh et al. [2] surveyed "
     "modern robotized warehouse designs, highlighting that order throughput and floor utilization are governed by "
     "three coupled operational loops: SKU-to-rack slotting (such as Pareto ABC velocity zoning), congestion-aware "
     "aisle routing, and dynamic Multi-Robot Task Allocation (MRTA). Following Gerkey and Mataric's foundational "
     "taxonomy [3], single-task robots executing sequential warehouse orders constitute an online, time-extended "
     "assignment problem in which centralized or market-based auctions [4] outperform static greedy heuristics by "
     "explicitly pricing spatial deadheading and capability matching."),
    ("p",
     "Despite extensive MRTA research, Khamis et al. [4] and Fragapane et al. [16] note that classical auctioneers "
     "assume constant robot availability and deterministic travel costs. When heterogeneous end-effector constraints "
     "(`FORK` heavy pallet tines, `GRIP` articulated tote grippers, and `VISN` optical cycle-count arrays) are combined "
     "with asymmetric ABC pick frequencies, nearby robots situated around 'Golden Zone-A' fast-mover racks suffer "
     "disproportionate energy depletion while peripheral robots remain underutilized unless battery state and dual-command "
     "backhaul opportunities are embedded directly into the bid functional."),

    ("h2", "3.2 Energy-Aware Fleet Management and Point-of-No-Return (PoNR) Safety"),
    ("p",
     "Early energy-aware robotics work relied on static State-of-Charge thresholds — typically commanding a robot "
     "to abort work and seek a charger whenever $\\mathrm{SoC} \\le 20\\%$ [13]. However, Rappaport and Bettstetter [13] "
     "demonstrated that static reserves are simultaneously overly conservative when a robot operates adjacent to a "
     "charging dock and fatally optimistic when a heavy robot operates at the far corner of a large facility under "
     "degraded floor traction. Subsequent work introduced distance-proportional Point-of-No-Return (PoNR) escape "
     "envelopes that continuously compare remaining battery energy against the A* path cost to the nearest available "
     "charging bay."),
    ("p",
     "Nevertheless, deterministic PoNR guards fail under two real-world warehouse phenomena: (i) **charger queue "
     "contention**, where multiple low-SoC robots race toward the same charging hub only to burn their remaining "
     "safety margin idling in an occupied bay queue [14], and (ii) **heavy-tailed actuation drain**, where oil "
     "spills, rough expansion joints, or stop-and-go aisle queuing suddenly multiply per-meter energy consumption "
     "by $1.5\\times$ to $2.5\\times$ mid-mission. Furthermore, if an overloaded robot aborts a mission without a "
     "cooperative payload set-down and high-priority peer handoff protocol, urgent customer orders suffer unbounded "
     "starvation."),

    ("h2", "3.3 Statistical Risk Control and Right-Censored Conformal Prediction"),
    ("p",
     "To account for uncertain energy consumption, Bayesian filtering and Gaussian Process models maintain posterior "
     "estimates $(\\mu, \\sigma^2)$ of per-robot drain rates and pad mission estimates by $z_{1-\\varepsilon}\\sigma$. "
     "However, warehouse energy residuals exhibit pronounced right-skewness rather than symmetric Gaussian tails. "
     "Vovk et al. [5] and Angelopoulos and Bates [6] established **Split Conformal Prediction** as a finite-sample, "
     "distribution-free framework guaranteeing marginal coverage $\\mathbb{P}(Y_{\\mathrm{new}} \\le \\hat{y} + "
     "q_{1-\\varepsilon}) \\ge 1 - \\varepsilon$ for any exchangeable data distribution without parametric assumptions. "
     "Lindemann et al. [7] and Dixit et al. [8] recently applied conformal prediction to safe motion planning and "
     "autonomous trajectory verification under dynamic uncertainty."),
    ("p",
     "Crucially, however, standard conformal robotics frameworks [7], [8] calibrate exclusively on *completed* "
     "missions. In a self-preserving robot swarm, missions that encounter severe friction or congestion spikes hit "
     "their PoNR safety boundary and **abort early**. In biostatistics and reliability engineering, Candes et al. [17] "
     "showed that discarding truncated observations induces **right-censoring survivorship bias**: the empirical "
     "residual buffer loses its worst upper-tail realizations, causing $q_{1-\\varepsilon}$ to collapse toward optimistic "
     "fair-weather drains. Incorporating conservative lower bounds from aborted trajectories directly into a robotic "
     "task-allocation conformal gate remains an unexplored gap that our architecture directly resolves."),

    ("h2", "3.4 Embedded LiFePO4 BMS Modelling and Regenerative Actuation in AMRs"),
    ("p",
     "In embedded battery engineering, Plett [9] and Hu et al. [10] established equivalent-circuit electro-thermal "
     "models for lithium-ion cells, demonstrating that LiFePO4 chemistry exhibits an exceptionally flat open-circuit "
     "voltage plateau (~3.20 V to 3.32 V per cell, or 51.2 V to 53.1 V for a 16S pack) across 20%–85% SoC, bounded "
     "by steep nonlinear knees at low and high charge states. Because cell impedance $R_{\\mathrm{int}}(\\mathrm{SoH})$ "
     "grows by 30%–60% over hundreds of deep discharge cycles, high-current motor transients induce substantial "
     "ohmic voltage drop ($V_{\\mathrm{term}} = V_{\\mathrm{ocv}} - I R_{\\mathrm{int}}$) and internal Joule heating "
     "($I^2 R_{\\mathrm{int}}$), necessitating active BMS current derating above 42–45 °C to prevent SEI/cathode "
     "degradation [9]."),
    ("p",
     "On the actuation side, Godfrey and Sankaranarayanan [11] and Minav et al. [12] investigated regenerative "
     "braking in electric vehicles and electro-hydraulic/electric forklifts. While automotive literature emphasizes "
     "kinetic wheel braking ($\\frac{1}{2}mv^2$), indoor warehouse safety standards (ISO 3691-4) cap AMR cruising "
     "velocities to $1.5$–$2.5\\text{ m/s}$, severely limiting kinetic energy storage. Conversely, Minav et al. [12] "
     "demonstrated on industrial electric forklifts that lowering heavy pallets from 3 m high-bay racks converts "
     "substantial gravitational potential energy ($mg\\Delta h$) back into DC-bus charge via four-quadrant servo "
     "inverters with 28%–40% round-trip pack efficiency — a critical physical distinction modeled explicitly in our "
     "embedded robot twin."),

    ("h2", "3.5 Warehouse Traffic Topologies and Microgrid Smart Charging"),
    ("p",
     "Narrow-aisle bidirectional routing frequently suffers from head-on standoffs and livelocks under high fleet "
     "density; Kiva-inspired alternating one-way aisle graphs [1], [16] eliminate head-on deadlocks by construction "
     "at the cost of a modest loop circulation overhead. Simultaneously, Kabir and Suzuki [14] and Zou et al. [15] "
     "showed that heuristic charging rules trigger synchronized 'herd' docking waves that spike facility transformer "
     "demand and cause long charger wait queues. Two-tier microgrid demand-response — protecting deeply depleted "
     "robots while throttling high-SoC CV-taper bays — enables substantial peak kW shaving without throughput collapse. "
     "Table 1 synthesizes the surveyed literature and contrasts existing approaches against our integrated ROS 2 system."),

    ("tbl", 1,
     "Comparative Synthesis of Representative Literature vs. Proposed ROS 2 Warehouse Swarm System",
     [20, 13, 14, 13, 13, 13, 14],
     ["Reference / Approach", "Task Auction & Backhaul", "Tail-Risk Gate", "Censored Abort Fix",
      "16S LiFePO4 BMS", "Wheel + Mast Regen", "Microgrid & Kiva Routing"],
     [
         ["Wurman et al. [1] (Kiva G2P)", "Centralized Pod Match", "None", "No", "No", "No", "One-Way Aisles Only"],
         ["Khamis et al. [4] (MRTA Auction)", "Market Bid Only", "Deterministic", "No", "No", "No", "Bidirectional A*"],
         ["Rappaport & Bettstetter [13]", "Greedy Nearest", "Fixed % Reserve", "No", "Linear Counter", "No", "Uncapped Opportunity"],
         ["Plett [9] / Hu et al. [10] (BMS)", "Single-Pack BMS", "N/A", "N/A", "ECM + Thermal", "No", "Single Charger CC-CV"],
         ["Minav et al. [12] (Forklift Regen)", "Manual Forklift", "N/A", "N/A", "DC-Link Model", "Mast Gravity Only", "N/A"],
         ["Lindemann et al. [7] (Conformal)", "Single/Multi Traj.", "Split Conformal", "No (Exact Only)", "No", "No", "Open-Space MPC"],
         ["Kabir & Suzuki [14] (Charger)", "Heuristic Queue", "Static SoC", "No", "CC-CV Approx.", "No", "Queue Routing Only"],
         ["Proposed System (23ECE436)", "EF Match + Backhaul + Relay", "Bayesian + Split Conformal",
          "Yes (Lower Bounds)", "16S OCV + Sag + Joule + SoH", "Both (1/2mv^2 + mg*dh)", "32kW 2-Tier Cap + Kiva"],
     ]),
]

METHODOLOGY_BLOCKS = [
    ("h2", "4.1 Closed-Loop Cyber-Physical System Architecture"),
    ("p",
     "Figure 1 illustrates the six-subsystem closed-loop architecture developed for the autonomous warehouse fleet. "
     "The system is partitioned into two tightly coupled planes over **ROS 2 Humble DDS**: (i) a **Central Fleet & "
     "Facility Coordination Plane** (`coordinator_node`) executing at 5 Hz for risk-gated auctions and 16.6 Hz for "
     "state aggregation and microgrid demand-response, and (ii) **30 Distributed Embedded Robot Nodes** (`robot_node` "
     "instances `R01`–`R30`) executing independent 10 Hz physics, electro-thermal BMS integration, regenerative "
     "braking, and Point-of-No-Return (PoNR) survival state machines."),

    ("fig", 1, "chart_01_system_architecture.png",
     "Closed-loop six-subsystem architecture of the proposed ROS 2 battery-aware warehouse swarm, integrating "
     "stateful ABC WMS order generation, Kiva one-way visibility-graph routing, right-censored Split Conformal "
     "auctioning, 4-hub microgrid kW orchestration, and 30 self-aware 16S LiFePO4 embedded AMM nodes.", 6.0),

    ("p",
     "Orders originate in the **Stateful ABC WMS Engine** across a `1800 x 1000` warehouse floor housing 12 three-tier "
     "storage racks (120 tracked SKU slots), 4 Receiving Docks (`W1`–`W4`), 4 Goods-to-Person Put-Walls (`P1`–`P4`), "
     "4 Outbound Carrier Docks (`E1`–`E4`), and 4 two-bay Inductive Charging Hubs (`8` bays total). Fast-moving "
     "Zone-A 'Golden' racks account for ~65% of customer picks; whenever a Zone-A slot depletes, the WMS automatically "
     "spawns a `REPLENISH` transfer from high-bay Zone-C reserve racks. All path queries pass through the **Visibility-Graph "
     "Kiva Router**, which enforces alternating north/south (`▲`/`▼`) one-way traffic across the 8 storage aisles via "
     "a $4.2\\times$ counter-flow edge penalty to eliminate head-on aisle deadlocks while granting a direct shortest-path "
     "emergency bypass to robots below 32% SoC."),

    ("h2", "4.2 Embedded 16S LiFePO4 Electro-Thermal BMS Mathematical Model"),
    ("p",
     "Each AMR is equipped with a nominal **48 V (16-series LiFePO4)** lithium pack (`RobotClassConfig.capacity_wh`: "
     "`420 Wh` for heavy `FORK` pallet stackers, `300 Wh` for medium `GRIP` tote handlers, and `210 Wh` for agile "
     "`VISN` optical scanners). Let $s(t) \\in [0, 100]$ denote the pack State of Charge (%) and $h(t) \\in [0, 100]$ "
     "denote pack State of Health (%). Rather than assuming a linear voltage curve, the embedded BMS evaluates a "
     "four-region piecewise-continuous Open-Circuit Voltage $V_{\\mathrm{ocv}}(s)$ reflecting the electrochemical "
     "two-phase $\\mathrm{FePO_4 / LiFePO_4}$ plateau (`robot_model.py`):"),

    ("eq", "1",
     "V_ocv(s) = 44.8 + 0.48s  [0≤s<10];  49.6 + 0.16(s-10)  [10≤s<20];  51.2 + 0.028(s-20)  [20≤s≤85];  53.02 + 0.252(s-85)  [85<s≤100]",
     r"V_{\mathrm{ocv}}(s) = \begin{cases} 44.8 + 0.48\,s, & 0 \le s < 10 \\ 49.6 + 0.16\,(s - 10), & 10 \le s < 20 \\ 51.2 + 0.028\,(s - 20), & 20 \le s \le 85 \\ 53.02 + 0.252\,(s - 85), & 85 < s \le 100 \end{cases}"),

    ("p",
     "As the pack accumulates equivalent full discharge cycles $N_{\\mathrm{cyc}}(t) = E_{\\mathrm{dis,Wh}}(t) / C_{\\mathrm{nom,Wh}}$, "
     "cathode active-material loss degrades SoH linearly at $\\kappa_h = 0.018\\%$ per cycle, causing internal pack "
     "series resistance $R_{\\mathrm{int}}(h)$ to grow from a fresh baseline $R_0 = 42\\text{ m}\\Omega$ (`0.042 Ohm`):"),

    ("eq", "2",
     "R_int(h) = R_0 * [ 1 + 0.032 * (100 - h) ],    V_term(t) = clip( V_ocv(s) - I_pack(t) * R_int(h),  40.0 V,  58.4 V )",
     r"R_{\mathrm{int}}(h) = R_0 \left[1 + 0.032\,(100 - h)\right], \qquad V_{\mathrm{term}}(t) = \mathrm{clip}\!\left(V_{\mathrm{ocv}}(s) - I_{\mathrm{pack}}(t)\,R_{\mathrm{int}}(h),\; 40.0\text{ V},\; 58.4\text{ V}\right)"),

    ("p",
     "where $I_{\\mathrm{pack}}(t) = P_{\\mathrm{net}}(t) / V_{\\mathrm{ocv}}(s)$ is signed positive during discharge "
     "and negative during charging or regenerative braking. Pack core temperature $T_{\\mathrm{cell}}(t)$ evolves "
     "according to a lumped first-order electro-thermal Ordinary Differential Equation balancing irreversible "
     "ohmic Joule heating ($I_{\\mathrm{pack}}^2 R_{\\mathrm{int}}$) against forced/natural convective heat transfer "
     "to the warehouse ambient $T_{\\mathrm{amb}}$:"),

    ("eq", "3",
     "C_th * (dT_cell / dt) = I_pack(t)^2 * R_int(h)  -  h_conv * (T_cell(t) - T_amb)",
     r"C_{\mathrm{th}} \frac{\mathrm{d}T_{\mathrm{cell}}}{\mathrm{d}t} = I_{\mathrm{pack}}^2(t)\,R_{\mathrm{int}}(h) - h_{\mathrm{conv}}\!\left(T_{\mathrm{cell}}(t) - T_{\mathrm{amb}}\right)"),

    ("p",
     "When $T_{\\mathrm{cell}}(t) \\ge 42\\;^\\circ\\text{C}$, the embedded BMS activates protective **thermal derating**, "
     "throttling peak traction speed by up to 22% (`thermal_derate = True`) and scaling charging power down linearly "
     "above $40\\;^\\circ\\text{C}$. During inductive charging, once $s(t) > 80\\%$, the pack transitions from Constant-Current "
     "(CC) bulk mode into Constant-Voltage (CV) absorption taper, reducing charging current linearly down to 22% at "
     "$s = 100\\%$ to prevent lithium plating across the high-voltage knee shown in Figure 2."),

    ("fig", 2, "chart_02_lifepo4_electrothermal.png",
     "Embedded 16S LiFePO4 (48 V nominal) electro-thermal pack model: (a) piecewise OCV curve and 35 A load voltage "
     "sag across fresh (100% SoH, 42 mOhm) vs. aged (84% SoH, 63.5 mOhm) packs; (b) CC-CV charging taper knee at 80% "
     "SoC, active 46 °C thermal derating curve, 64% wave-undock threshold, and sacred PoNR safety reserve.", 6.0),

    ("h2", "4.3 First-Principles Wheel Kinetic vs. 3-Tier Mast Potential Regeneration"),
    ("p",
     "A critical embedded mechatronics insight of this project is modeling regenerative energy recovery from first "
     "physical principles in Joules ($1\\text{ Wh} = 3600\\text{ J}$) rather than arbitrary simulation credits. "
     "Let $m_{\\mathrm{chassis}} \\in \\{145, 82, 42\\}\\text{ kg}$ denote the robot curb mass for `FORK`, `GRIP`, and "
     "`VISN` classes respectively, and $m_{\\mathrm{load}}$ denote the carried SKU mass (scaled up to `520 kg` for "
     "heavy industrial pallets handled by `FORK` stackers and `85 kg` totes for `GRIP` units). When an AMR executes "
     "a service stop from physical speed $v_{\\mathrm{phys}}$ (`1.6` to `2.5 m/s` under ISO 3691-4 indoor speed limits), "
     "the four-quadrant BLDC wheel traction inverter recovers kinetic energy:"),

    ("eq", "4",
     "E_wheel,Wh = eta_regen * [ 0.5 * (m_chassis + m_load,eff) * v_phys^2 ] / 3600",
     r"E_{\mathrm{wheel,Wh}} = \frac{\eta_{\mathrm{regen}}}{3600} \left[ \frac{1}{2}\,(m_{\mathrm{chassis}} + m_{\mathrm{load,eff}})\,v_{\mathrm{phys}}^2 \right]"),

    ("p",
     "Conversely, when an AMR retrieves a pallet or tote from elevated rack Tier $\\ell \\in \\{1, 2, 3\\}$ at vertical "
     "heights $h_\\ell \\in \\{0.25\\text{ m}, 1.55\\text{ m}, 3.20\\text{ m}\\}$ (plus $0.85\\text{ m}$ put-wall/dock "
     "deposit descent), lowering the loaded mast carriage drives the lift servo motor as a three-phase generator, "
     "converting gravitational potential energy directly onto the 48 V DC bus:"),

    ("eq", "5",
     "E_mast,Wh = eta_regen * [ (m_load,eff + m_carriage) * g * Delta_h ] / 3600,    with g = 9.81 m/s^2,  eta_regen in [0.28, 0.34]",
     r"E_{\mathrm{mast,Wh}} = \frac{\eta_{\mathrm{regen}}}{3600} \left[ (m_{\mathrm{load,eff}} + m_{\mathrm{carriage}})\,g\,\Delta h \right], \qquad g = 9.81\text{ m/s}^2,\; \eta_{\mathrm{regen}} \in [0.28, 0.34]"),

    ("p",
     "Notice the quadratic dependence on $v_{\\mathrm{phys}}$ in Eq. (4) versus linear dependence on mass and height "
     "in Eq. (5): at a safe warehouse speed of $2.0\\text{ m/s}$, kinetic energy per kilogram is only $2.0\\text{ J/kg}$, "
     "whereas lowering a Tier-3 pallet by $\\Delta h = 3.20\\text{ m}$ yields $g\\Delta h = 31.39\\text{ J/kg}$ — nearly "
     "**16 times higher specific energy density per kilogram** before accounting for heavy pallet mass! Both channels "
     "are tracked independently in `RobotState.msg` (`wheel_regen_wh` and `mast_regen_wh`) and suppressed automatically "
     "when $s(t) > 96\\%$ to prevent over-voltage charge spikes."),

    ("h2", "4.4 Bayesian Drain Learning & Right-Censored Split Conformal Risk Gate"),
    ("p",
     "For each robot $i$, the central allocator maintains a Normal-Normal conjugate Bayesian posterior $\\mathcal{N}(\\mu_i, \\sigma_i^2)$ "
     "over normalized specific drain rate $r_i$ (% SoC per distance unit at unit load factor). Upon task completion "
     "or release over traveled distance $d > 25$ units and load factor $\\lambda(w) = 1 + 0.04\\,w$, the observed "
     "normalized rate $y = \\Delta s / (d \\cdot \\lambda(w))$ updates the posterior precision:"),

    ("eq", "6",
     "sigma_{i,new}^2 = 1 / (1/sigma_i^2 + 1/sigma_obs^2),    mu_{i,new} = sigma_{i,new}^2 * (mu_i/sigma_i^2 + y/sigma_obs^2)",
     r"\sigma_{i,\mathrm{new}}^2 = \left(\frac{1}{\sigma_i^2} + \frac{1}{\sigma_{\mathrm{obs}}^2}\right)^{-1}, \qquad \mu_{i,\mathrm{new}} = \sigma_{i,\mathrm{new}}^2 \left(\frac{\mu_i}{\sigma_i^2} + \frac{y}{\sigma_{\mathrm{obs}}^2}\right)"),

    ("p",
     "Because floor spills and aisle congestion create heavy right-skewed drain spikes, replacing $\\mu_i$ with a "
     "Gaussian upper confidence bound under-covers tail risk. We maintain a sliding calibration window $\\mathcal{R} = "
     "\\{e_1, \\dots, e_n\\}$ ($N_{\\max} = 500$) of signed normalized drain residuals $e_k = (\\Delta s_{\\mathrm{actual},k} - "
     "\\Delta \\hat{s}_{\\mathrm{pred},k}) / d_{\\mathrm{eff},k}$. By Split Conformal Prediction [5], [6], the finite-sample "
     "$(1 - \\varepsilon)$ empirical quantile is computed at index:"),

    ("eq", "7",
     "k* = min( n, ceil( (n + 1) * (1 - epsilon) ) ),    q_{1-epsilon} = R_(k*)   (k*-th order statistic of R)",
     r"k^\star = \min\!\left(n,\; \left\lceil (n + 1)(1 - \varepsilon) \right\rceil\right), \qquad q_{1-\varepsilon} = e_{(k^\star)}"),

    ("p",
     "However, when a robot hits its PoNR envelope and aborts a mission at distance $d_{\\mathrm{partial}} < d_{\\mathrm{plan}}$ "
     "having already burned $\\Delta s_{\\mathrm{partial}}$, ignoring that abort induces **survivorship bias**. Let "
     "$d_{\\mathrm{rem}} = \\max(0, d_{\\mathrm{plan}} - d_{\\mathrm{partial}})$ denote the unexecuted remainder. Even "
     "under optimistic nominal conditions $\\mu_i$, completing the full mission would have consumed at least "
     "$\\Delta s_{\\mathrm{LB}} = \\Delta s_{\\mathrm{partial}} + d_{\\mathrm{rem}}\\lambda(w)\\mu_i$. Whenever "
     "$\\Delta s_{\\mathrm{LB}} > \\Delta \\hat{s}_{\\mathrm{pred}}$, we append the conservative **right-censored lower-bound "
     "residual** $e_{\\mathrm{cens}} = (\\Delta s_{\\mathrm{LB}} - \\Delta \\hat{s}_{\\mathrm{pred}}) / (d_{\\mathrm{plan}}\\lambda(w))$ "
     "into $\\mathcal{R}$, while filtering discrete external fault step-injections ($y > 2.25\\,\\mu_{\\mathrm{nom}}$) "
     "so manual chaos tests do not permanently lock fleet bidding. A candidate bid from robot $i$ for task $j$ is "
     "admitted **if and only if** its nominal `CRUISE` ($1.0\\times$) post-mission SoC clears the sacred PoNR floor:"),

    ("eq", "8",
     "s_i - [ d_mission(i,j)*lambda(w_j)*(mu_i + q_{1-epsilon})  +  d_charger(j)*mu_i  +  M_safety ] >= s_floor",
     r"s_i - \Big[ d_{\mathrm{mission}}(i,j)\,\lambda(w_j)\,\big(\mu_i + q_{1-\varepsilon}\big) + d_{\mathrm{charger}}(j)\,\mu_i + M_{\mathrm{safety}} \Big] \ge s_{\mathrm{floor}}"),

    ("p",
     "Notice that `ECO_CONSERVE` ($0.72\\times$ drain) is deliberately **withheld from central admission** in Eq. (8) "
     "and reserved strictly as an on-board emergency survival gear. If a long cross-warehouse order fails Eq. (8) for "
     "even a 90%+ SoC idle peer (`Allocator.is_serviceable_for`), the coordinator automatically splits the order at "
     "a central staging midpoint into two shorter Conformal-admissible relay legs (`Leg-A` and `Leg-B`)."),

    ("h2", "4.5 BMS-Aware & Dual-Command Backhaul Auction Cost Functional"),
    ("p",
     "Among all idle, end-effector-compatible (`FORK`, `GRIP`, `VISN`) robots satisfying Eq. (8), the 5 Hz auctioneer "
     "minimizes a composite dimensionless cost $J(i, j)$ integrating travel efficiency, risk-adjusted energy burn, "
     "BMS pack health/thermal state, priority urgency, and **dual-command backhaul chaining**:"),

    ("eq", "9",
     "J(i,j) = w_d*(d_pick/D_diag) + w_e*(E_hat_95/100) + w_r*Psi_BMS(s_rem, h_i, T_i) - w_p*Phi_prio(p_j, tau_j) - B_backhaul(i,j)",
     r"J(i,j) = w_d \frac{d_{\mathrm{pick}}(i,j)}{D_{\mathrm{diag}}} + w_e \frac{\hat{E}_{95}(i,j)}{100} + w_r\,\Psi_{\mathrm{BMS}}(s_{\mathrm{rem}}, h_i, T_i) - w_p\,\Phi_{\mathrm{prio}}(p_j, \tau_j) - B_{\mathrm{backhaul}}(i,j)"),

    ("p",
     "Here $\\Psi_{\\mathrm{BMS}}$ penalizes bids that push post-task charge below the flat LiFePO4 plateau knee "
     "($s_{\\mathrm{rem}} < 35\\%$), scales inversely with aged pack $\\mathrm{SoH}$ ($h_i < 92\\%$), and adds a thermal "
     "penalty when $T_i > 38\\;^\\circ\\text{C}$. Crucially, $B_{\\mathrm{backhaul}}(i,j) = 0.22\\,(1 - d_{\\mathrm{pick}}/260)$ "
     "rewards an AMR that has just delivered an order to a Put-Wall or Shipping Dock for immediately picking up an "
     "adjacent return/replenishment task ($d_{\\mathrm{pick}} < 260$ units), eliminating empty deadhead travel across "
     "the warehouse. Furthermore, a 3.0 s **lost-ACK reconciliation loop** monitors every `ASSIGNED` task against "
     "`16.6 Hz` robot heartbeats, automatically re-queuing orphaned assignments and persisting queue state via "
     "crash-safe atomic `.tmp` + `os.replace()` snapshots."),

    ("h2", "4.6 On-Board PoNR Survival Guardian & Two-Tier Microgrid Orchestration"),
    ("p",
     "At 10 Hz on every robot node, the local PoNR survival guardian evaluates dynamic escape energy $E_{\\mathrm{esc}}(t) = "
     "d_{\\mathrm{hub}}^{\\star}(t)\\cdot \\mu_{\\mathrm{local}}\\cdot(1 + 0.35\\,\\mathbb{I}_{\\mathrm{loaded}}) + M_{\\mathrm{safety}}$, "
     "executing a four-stage escalation ladder: (1) dynamic speed-gear shifting (`SPRINT` $1.32\\times$ speed when "
     "$s > 68\\%$ and $p_j \\ge 4$; `CRUISE` $1.0\\times$ nominal; `ECO_CONSERVE` $0.75\\times$ speed / $0.72\\times$ "
     "drain near margin); (2) **safe aisle payload set-down**, releasing the task onto `/task_released` boosted to "
     "urgent priority `P5` so a charged peer immediately rescues the cargo; (3) **$0.64\\times$ unloaded limp-home "
     "mode** with direct Kiva counter-flow bypass ($<32\\%$ SoC) locked onto a single nearest hub to eliminate bay "
     "ping-pong oscillation; and (4) **inductive apron trickle hold** if both bays of the target hub are occupied, "
     "preventing $0\\%$ SoC floor death while waiting."),
    ("p",
     "Simultaneously, each of the 4 charging hubs enforces a facility transformer power cap $P_{\\max,\\mathrm{hub}}$ "
     "(default `32.0 kW`). Let $\\mathcal{B}_1 = \\{i \\in \\mathrm{Hub}_m : s_i < 42\\%\\}$ denote **Tier-1 survival-critical "
     "chargers** and $\\mathcal{B}_2 = \\{i \\in \\mathrm{Hub}_m : s_i \\ge 42\\%\\}$ denote **Tier-2 top-up chargers** "
     "with raw CC-CV power demands $P_i^{\\mathrm{raw}}$. The two-tier demand-response throttle $\\alpha_i \\in [0.25, 1.0]$ "
     "is computed at 16.6 Hz as:"),

    ("eq", "10",
     "alpha_i = 1.0  for i in B_1 (if sum_{B_1} P_i <= P_max);    alpha_j = clip( (P_max - sum_{B_1} P_i) / sum_{B_2} P_j,  0.25,  1.0 )  for j in B_2",
     r"\alpha_i = 1.0 \quad (\forall i \in \mathcal{B}_1),\qquad \alpha_j = \mathrm{clip}\!\left(\frac{P_{\max,\mathrm{hub}} - \sum_{i \in \mathcal{B}_1} P_i^{\mathrm{raw}}}{\sum_{k \in \mathcal{B}_2} P_k^{\mathrm{raw}}},\; 0.25,\; 1.0\right) \quad (\forall j \in \mathcal{B}_2)"),

    ("p",
     "To prevent synchronized fleet charging waves ('herd effect'), discretionary opportunity docking is staggered across "
     "robot IDs using coprime modular dispersion $s_{\\mathrm{trig}}(i) = 24 + ((7\\cdot i) \\bmod 13) \\in [24\\%, 36\\%]$, "
     "and robots docked above $64\\%$ SoC automatically **wave-undock** during order surges (`pending_count >= 6`) "
     "instead of lingering in slow 80%–100% CV absorption taper."),
]

IMPL_RESULTS_BLOCKS = [
    ("h2", "5.1 ROS 2 Humble Software & Embedded Digital Twin Architecture"),
    ("p",
     "The complete system is implemented in **Python 3.10 on ROS 2 Humble Hawksbill** inside a reproducible multi-service "
     "Docker environment (`ros:humble-ros-base` + `colcon` workspace) spanning two ROS 2 packages: `swarm_interfaces` "
     "(custom CMake/rosidl message and service definitions) and `battery_swarm` (core electro-thermal physics, A* "
     "Kiva router, Conformal/Bayesian allocator, distributed ROS 2 executors, and FastAPI/WebSocket 60 FPS Mission "
     "Control bridge). Table 2 summarizes the custom ROS 2 IDL interfaces linking the 30 robot nodes, central "
     "coordinator, and explainability service, while Table 3 specifies the physical warehouse and heterogeneous "
     "30-AMR fleet configuration."),

    ("tbl", 2,
     "Custom ROS 2 Humble IDL Message and Service Interfaces (swarm_interfaces Package)",
     [24, 16, 60],
     ["ROS 2 Interface / Topic", "Rate / Type", "Key Embedded Telemetry & Control Fields"],
     [
         ["RobotState.msg (/robot_states)", "16.6 Hz Pub",
          "33 fields: robot_id, robot_class, end_effector, battery (SoC %), pack_voltage_v, pack_current_a, "
          "cell_temp_c, pack_soh_pct, thermal_derate, strategy, regen_wh, wheel_regen_wh, mast_regen_wh, "
          "escape_reserve_soc, path_x[], path_y[]"],
         ["TaskSpec.msg (/new_tasks)", "Event / WMS",
          "task_id, order_id, task_type (PICK_PACK, REPLENISH, CROSS_DOCK, AUDIT), sku_id, rack_tier (1..3), "
          "required_effector, pick_x/y, drop_x/y, weight (kg), priority (P1..P5)"],
         ["TaskAssignment.msg (/task_assignment)", "5 Hz Auction",
          "task_id, robot_id, expected_soc_delta, bid_score, strategy_hint, backhaul_chained"],
         ["TaskOutcome.msg (/task_completed, /task_released)", "Event + Censored",
          "task_id, robot_id, soc_delta, distance_traveled, planned_distance (for right-censored conformal bounds), "
          "weight, pickup_reached, drop_x/y, reason"],
         ["SwarmState.msg (/swarm_state)", "16.6 Hz Twin",
          "Full fleet array robots[], pending/active tasks[], charger_bays[], rack_slots[], grid_cap_kw, "
          "grid_draw_kw, grid_throttled_bays, conformal_q95, relay_splits, backhaul_Pickups"],
         ["SwarmControl.msg (/swarm_control)", "Operator / Grid",
          "command (PAUSE, RESUME, RESET, POLICY, SET_GRID_CAP, INJECT_SPILL, CLEAR_SPILLS, SET_AMBIENT_TEMP, "
          "SPAWN_WAVE), value, x, y, radius"],
         ["ExplainTask.srv (/explain_task)", "On-Demand RPC",
          "Returns full per-robot XAI breakdown: eligible_robots[], scores[], rejection_reasons[] (effector mismatch, "
          "Conformal PoNR gate failure, thermal derate, or busy state)"],
     ]),

    ("tbl", 3,
     "Warehouse Facility Geometry and Heterogeneous 30-AMR Fleet Electro-Mechanical Specifications",
     [26, 24, 25, 25],
     ["Parameter / Subsystem", "Heavy FORK Class (10 AMRs)", "Medium GRIP Class (12 AMRs)", "Agile VISN Class (8 AMRs)"],
     [
         ["End-Effector & Primary Role", "FORK Hydraulic Tines (Pallets)", "GRIP Servo Jaws (Bins/Totes)", "VISN LiDAR/EO Array (Audit)"],
         ["Curb Mass / Max Payload", "145 kg / up to 520 kg eq.", "82 kg / up to 85 kg eq.", "42 kg / up to 15 kg eq."],
         ["16S LiFePO4 Pack Capacity", "420.0 Wh (48V / 8.75 Ah)", "300.0 Wh (48V / 6.25 Ah)", "210.0 Wh (48V / 4.38 Ah)"],
         ["Fresh Internal Resistance R0", "42.0 mOhm (0.042 Ohm)", "42.0 mOhm (0.042 Ohm)", "42.0 mOhm (0.042 Ohm)"],
         ["Nominal Indoor Cruise Speed", "26.0 u/s (~1.75 m/s)", "33.0 u/s (~2.10 m/s)", "41.0 u/s (~2.50 m/s)"],
         ["4-Quadrant Regen Efficiency", "eta = 0.30 (Wheel + 3.2m Mast)", "eta = 0.34 (Wheel + 3.2m Mast)", "eta = 0.28 (Wheel + Mast)"],
         ["Warehouse Floor & Hubs", "1800 x 1000 u (12 3-Tier Racks)", "8 Alternating ▲/▼ Kiva Aisles", "4 Hubs x 2 Bays (32 kW/Hub Cap)"],
     ]),

    ("h2", "5.2 Interactive 3D Digital Twin & Mission Control UI Walkthrough"),
    ("p",
     "To provide real-time engineering observability into all 30 embedded robot twins, WMS racks, and charging hubs, "
     "we engineered a custom zero-dependency WebGL/HTML5 Canvas isometric 3D and 2D CAD Mission Control interface "
     "(`web/index.html`, streamed at 16.6 Hz over WebSockets and rendered at 60 FPS). Figures 3 through 8 showcase "
     "live screenshots captured directly from the running 30-AMR ROS 2 deployment across six operational views."),

    ("fig", 3, "ui_01_overview_3d.png",
     "Live Mission Control 3D Isometric Digital Twin overview: top 4-card plain-English Story Strip (WMS Orders, "
     "Smart Auction & Backhaul, PoNR Survival Shield, and 48V LiFePO4 BMS & Microgrid), interactive camera zone "
     "bookmarks, animated Kiva one-way aisle chevrons, and right-hand AMR telemetry & Explainable AI inspector.", 5.9),

    ("p",
     "As shown in **Figure 3**, the primary 3D viewport renders all 12 three-tier ABC storage racks (color-coded by "
     "Zone-A Golden fast-movers, Zone-B medium velocity, and Zone-C reserve pallets), west receiving docks (`W1`–`W4`), "
     "north put-walls (`P1`–`P4`), east carrier docks (`E1`–`E4`), and four perimeter inductive charging hubs. A "
     "4-card live **System Story Strip** along the top translates low-level ROS 2 metrics into immediate operational "
     "health indicators (`0 Stranded Robots`, live Conformal quantile reserve, active relays/backhauls, and kW hub "
     "load). Selecting any AMR opens its real-time **Robot Telemetry & XAI Bid Inspector** on the right pane."),

    ("fig", 4, "ui_02_macro_zoom_golden.png",
     "Analytical cursor-targeted 3.3x 3D macro zoom on Golden Zone-A three-tier storage racks, visualizing multi-tier "
     "totes/pallets, articulated robot end-effectors (FORK tines, GRIP arms, VISN masts), animated ▲/▼ Kiva one-way "
     "aisle chevrons, and live floating per-AMR SoC, terminal voltage (V), and current (A) badges.", 5.9),

    ("p",
     "**Figure 4** demonstrates our **analytical ray-plane cursor-targeted 3D macro zoom** ($0.48\\times$ to $7.5\\times$ "
     "magnification) with yaw-aligned free-roam `WASD`/drag panning and double-click robot tracking. Zooming into "
     "Golden Zone-A at $3.3\\times$ reveals individual Tier-1/2/3 rack slots, active mast elevation animations during "
     "high-bay picks, alternating cyan/indigo Kiva floor directional chevrons (`▲`/`▼`), and floating embedded BMS "
     "telemetry pills displaying live terminal voltage (`51.8 V`) and signed pack current (`+24.6 A` discharge vs. "
     "`-38.0 A` inductive fast charge)."),

    ("fig", 5, "ui_03_bms_microgrid_lab.png",
     "Dedicated Embedded BMS & Microgrid Lab view paired with 3D Charging Hub camera focus: live 16S LiFePO4 OCV + "
     "load-sag operating point curve, Mast Potential (mg*dh) vs. Wheel Kinetic (1/2mv^2) regenerative Wh split bar, "
     "and per-hub transformer kW demand-response meters.", 5.9),

    ("p",
     "**Figure 5** presents the dedicated **🔋 BMS & Grid Lab** workbench alongside a close-up 3D view of the inductive "
     "charging hubs. Engineers can inspect the live fleet operating locus plotted directly over the 16S LiFePO4 OCV "
     "curve, verify the real-time **Mast Gravity (`mgΔh`) vs. Wheel Braking (`½mv²`)** Wh split bar, and adjust the "
     "shared transformer kW cap slider (`12 kW`–`60 kW`) or ambient warehouse temperature (`18 °C`–`48 °C`) on the fly "
     "to observe immediate Tier-2 bay throttling and BMS thermal derating. **Figure 6** shows the **30-AMR Electro-Thermal "
     "Pack Matrix**, giving operators a single-glance diagnostic grid of all 30 packs' SoC, voltage, current, cell "
     "temperature, and SoH alongside the 3D Goods-to-Person Put-Walls (`P1`–`P4`)."),

    ("fig", 6, "ui_04_fleet_pack_matrix.png",
     "30-AMR Electro-Thermal Pack Matrix diagnostic panel alongside a 3D focus on Goods-to-Person Put-Walls (P1-P4), "
     "displaying per-robot SoC %, terminal voltage, signed current, cell temperature (°C), SoH %, and speed strategy.", 5.9),

    ("fig", 7, "ui_05_chaos_resilience.png",
     "Adversarial Multi-Fault Chaos Resilience test in Mission Control: simultaneous injection of 5x Drain Spike, "
     "tightened 20 kW Transformer Grid Cap, and mid-aisle Hazmat Spills, demonstrating dynamic A* spill avoidance, "
     "P5 peer task rescue, and 0 dead robots.", 5.9),

    ("p",
     "**Figure 7** captures the system under compound **Chaos Engineering fault injection**: an operator simultaneously "
     "triggers a `5x` battery drain brownout, tightens the charging transformer cap to `20.0 kW`, and drops mid-aisle "
     "hazmat spills across prime picking corridors. Affected AMRs immediately detect PoNR margin erosion, set down "
     "their payloads safely outside rack faces, publish `P5` rescue handoffs, bypass counter-flow penalties under 32% "
     "SoC, and route cleanly around spill polygons via dynamic A* re-planning — maintaining **0 stranded AMRs**. "
     "Complementing the 3D twin, **Figure 8** shows the **2D Engineering CAD Floorplan & Analytics** view with spatial "
     "traffic congestion heatmaps and time-series SoC/throughput telemetry."),

    ("fig", 8, "ui_06_2d_cad_analytics.png",
     "2D Engineering CAD Floorplan, spatial aisle traffic heatmap, planned A* trajectory overlays, and real-time "
     "swarm energy efficiency & throughput analytics charts.", 5.9),

    ("h2", "5.3 Multi-Seed Quantitative Policy Evaluation"),
    ("p",
     "To evaluate our integrated architecture rigorously against established baselines, we executed five independent "
     "Monte Carlo simulation seeds (`360 s` horizon per seed, `30` heterogeneous AMRs, `22%` stochastic floor-friction "
     "and congestion drain anomalies up to `2.35x` nominal, and a `32.0 kW` per-hub transformer cap) using `scripts/benchmark_ieee.py`. "
     "Four policies were compared on identical order streams: (1) **Battery-Blind Greedy** (nearest-idle assignment, "
     "no reserve gate, uncapped charging); (2) **Fixed 20% SoC Reserve** (industry-standard static 20% threshold, "
     "bidirectional aisles, uncapped charging); (3) **Bayesian Gaussian Risk** (conjugate posterior $\\mu_i + 1.645\\,\\sigma_i$ "
     "gate, bidirectional aisles, uncapped charging); and (4) **Proposed Full System** (Right-Censored Split Conformal "
     "gate + 16S BMS + Kiva one-way aisles + 32 kW Two-Tier Microgrid). Table 4 and Figure 9 summarize the results."),

    ("tbl", 4,
     "Multi-Seed 30-AMR Warehouse Swarm Policy Benchmark (Mean ± SD Across 5 Independent 360 s Seeds)",
     [23, 14, 12, 13, 13, 13, 12],
     ["Allocation & Grid Policy", "Completed Orders", "Stranded AMRs", "Floor Viol. (%)",
      "Peak Hub Load (kW)", "Regen Energy (Wh)", "Relays / Backhauls"],
     [
         ["1. Battery-Blind Greedy", "85.0 ± 14.0", "15.20", "12.78%", "42.6 kW", "39.4 Wh", "0.0 / 0.0"],
         ["2. Fixed 20% SoC Reserve", "195.6 ± 5.6", "0.00", "0.00%", "43.7 kW", "74.1 Wh", "0.8 / 11.8"],
         ["3. Bayesian Gaussian Risk", "195.0 ± 7.2", "0.00", "0.00%", "42.5 kW", "74.8 Wh", "9.0 / 6.6"],
         ["4. Proposed (Conformal+BMS+Grid+Kiva)", "182.0 ± 6.0*", "0.00", "0.00%",
          "32.0 kW (-26.8%)", "72.3 Wh (35.2M/37.1W)", "20.6 / 9.4"],
     ]),

    ("fig", 9, "chart_03_policy_benchmarks.png",
     "Five-seed empirical benchmark across 30 AMRs under 22% heavy-tailed drain anomalies: (a) completed WMS orders, "
     "(b) mid-aisle stranded/dead robots, and (c) peak per-hub charging transformer load against the 32.0 kW limit.", 6.0),

    ("p",
     "As documented in **Table 4** and **Figure 9**, **Battery-Blind Greedy** suffers catastrophic fleet collapse: "
     "`15.20` out of `30` AMRs (>50% of the swarm) strand at `0%` SoC mid-aisle, slashing order completion by **56.5%** "
     "(`85.0` vs. `195.6` orders) and spending only `3.8%` of fleet time inside the optimal 20%–82% LiFePO4 plateau. "
     "While **Fixed 20% Reserve** and **Bayesian Gaussian** avoid strandings under nominal conditions, both violate "
     "the `32.0 kW` hub transformer rating by **33%–36.6%** (`43.7 kW` and `42.5 kW` synchronized charging spikes) "
     "and permit bidirectional head-on aisle conflicts. Conversely, our **Proposed System** maintains **0.00 stranded "
     "AMRs** and **0.00% safety-floor violations**, strictly caps peak hub transformer draw at **32.0 kW (-26.8% peak "
     "shaving)**, harvests **72.3 Wh** of regenerative energy (`35.2 Wh` mast potential + `37.1 Wh` wheel kinetic), "
     "executes `20.6` Conformal relay splits and `9.4` dual-command backhauls per run, and sustains `182.0 ± 6.0` "
     "completed orders despite enforcing strict Kiva one-way aisle circulation (+18% structural loop path length)."),

    ("h2", "5.4 Heavy-Tailed Conformal Calibration & Single-Event Regen Physics Validation"),
    ("p",
     "To isolate the statistical benefit of right-censored abort bounds and verify our mechanistic regeneration "
     "equations, we conducted two targeted validation experiments: (i) a **20-seed heavy-tailed Pareto/log-normal "
     "stress test** at target risk budget $\\varepsilon = 2.0\\%$ comparing parametric Gaussian bounds, naive exact-only "
     "Split Conformal calibration, and our Right-Censored Split Conformal predictor; and (ii) a **first-principles "
     "single-event actuation audit** ($\eta_{\\mathrm{regen}} = 0.30$) across representative wheel stops and rack "
     "lowering maneuvers. Results are presented in Table 5 and Figure 10."),

    ("tbl", 5,
     "Validation of Right-Censored Conformal Tail-Risk Control (20 Seeds, eps = 2.0%) & Single-Event Regen Physics",
     [36, 22, 22, 20],
     ["Experiment / Actuation Scenario", "Governing Model / Physics", "Measured Metric", "Engineering Impact"],
     [
         ["Bayesian Gaussian Gate (eps = 2.0%)", "Parametric mu + z*sigma", "7.00% Violation Rate", "3.5x Over-Optimistic Tail"],
         ["Split Conformal — Exact Completions Only", "Uncensored Quantile q_98", "7.27% Violation Rate", "Severe Survivorship Bias"],
         ["Proposed Conformal + Censored Bounds", "Lower-Bound Abort Residual", "2.98% Violation Rate", "-59.0% Tail Violation Error"],
         ["Unloaded FORK Service Stop (2.0 m/s)", "Wheel Kinetic (1/2 m v^2)", "0.064 Wh / stop", "1.0x Baseline Reference"],
         ["Loaded FORK Sprint Stop (2.3 m/s)", "Wheel Kinetic (1/2 m v^2)", "0.181 Wh / stop", "2.8x Baseline Stop"],
         ["Tier-3 GRIP Tote Lower (dh = 3.20 m)", "Mast Potential (m g dh)", "0.349 Wh / lower", "5.5x Unloaded Wheel Stop"],
         ["Tier-2 FORK Pallet Lower (dh = 1.55 m)", "Mast Potential (m g dh)", "0.908 Wh / lower", "14.2x Unloaded Wheel Stop"],
         ["Tier-3 FORK Pallet Lower (dh = 3.20 m)", "Mast Potential (m g dh)", "1.874 Wh / lower", "29.2x Unloaded Wheel Stop!"],
     ]),

    ("fig", 10, "chart_04_conformal_and_regen.png",
     "Targeted subsystem validation: (a) 20-seed heavy-tailed safety-floor violation rate at target risk eps = 2.0%, "
     "showing 59.0% error reduction via right-censored abort lower bounds; (b) single-event recuperated Wh comparing "
     "indoor wheel braking (1/2mv^2) against 3-tier vertical mast lowering (mg*dh).", 6.0),

    ("h2", "5.5 Automated Unit Testing & System Smoke Verification"),
    ("p",
     "All embedded BMS equations, regenerative braking invariants, visibility-graph Kiva routing weights, Conformal "
     "censored residual updates, atomic state snapshots, and lost-ACK reconcilers are verified by an automated "
     "**74-test `pytest` suite** (`test/test_core.py`, 100% pass rate) plus an end-to-end containerized ROS 2 "
     "integration test (`scripts/smoke.sh`, `PASS`), which injects a sudden battery drop (`BatteryOverride = 8.0%`) "
     "on an active loaded robot and verifies live `/task_released` `P5` peer rescue, safe docking, and `/explain_task` "
     "RPC responsiveness."),
]

DISCUSSION_BLOCKS = [
    ("h2", "6.1 Throughput vs. Structural Deadlock Immunity in Kiva One-Way Aisles"),
    ("p",
     "A nuanced observation in Table 4 is that the Proposed System completes `182.0 ± 6.0` orders per 360 s window "
     "compared to `195.6 ± 5.6` for the Fixed-20% baseline (`-6.9%` nominal difference). This difference is an "
     "intentional architectural trade-off arising from two physical constraints enforced *only* in the Proposed "
     "System: (i) **alternating Kiva one-way rack aisles**, which require AMRs exiting a rack face to circulate "
     "along the prescribed north/south aisle direction (+18% mean loop distance) rather than reversing straight out "
     "into oncoming traffic, and (ii) **strict 32.0 kW per-hub power capping**, which throttles Tier-2 top-up bays "
     "during peak waves. In real narrow-aisle warehouses where physical robot footprints forbid overlapping pass-through, "
     "bidirectional routing suffers severe head-on standoffs that collapse real-world throughput, whereas Kiva "
     "one-way circulation guarantees deadlock-free flow while our $<32\\%$ SoC emergency bypass preserves direct "
     "shortest-path escape whenever survival is at stake."),

    ("h2", "6.2 Why Vertical Mast Gravity Dominates Indoor Wheel Regeneration"),
    ("p",
     "Our mechanistic energy decomposition resolves a common misconception in mobile robotics: importing automotive "
     "electric-vehicle regenerative braking assumptions into indoor AMRs. Because ISO 3691-4 safety regulations "
     "restrict warehouse AMR speeds to $\\le 2.5\\text{ m/s}$ ($9\\text{ km/h}$), kinetic energy $\\frac{1}{2}mv^2$ is "
     "tiny — stopping an unloaded 145 kg `FORK` robot from $2.0\\text{ m/s}$ recovers just `0.064 Wh` (`230 J`). "
     "By contrast, lowering a heavy pallet from a 3.20 m Tier-3 high-bay rack converts gravitational potential energy "
     "$mg\\Delta h$ into **1.874 Wh (`6,746 J`)** in a single descent — **29.2 times greater** than an unloaded wheel "
     "stop! Across a continuous 360 s shift, frequent stop-and-go aisle intersections accumulate `37.1 Wh` of wheel "
     "regeneration while discrete high-bay picks contribute `35.2 Wh` of mast regeneration (`48.7%` of total recovered "
     "energy from far fewer actuation events), confirming that four-quadrant DC-bus regeneration on vertical lift "
     "actuators is essential for high-bay autonomous stackers."),

    ("h2", "6.3 Eliminating Survivorship Bias in Self-Preserving Swarms"),
    ("p",
     "Figure 10(a) highlights a subtle but critical failure mode at the intersection of online machine learning and "
     "safety-critical embedded autonomy. When a local safety controller (our 10 Hz PoNR guardian) works properly, it "
     "truncates hazardous high-drain trajectories before failure. Consequently, an exact-completion conformal learner "
     "observes only mild trajectories and yields a `7.27%` violation rate — even worse than parametric Gaussian's "
     "`7.00%`! By reconstructing conservative nominal lower bounds $\\Delta s_{\\mathrm{LB}}$ on aborted missions and "
     "pairing them with a $>2.25\\times$ discrete step-fault filter, our allocator restores tight statistical coverage "
     "(`2.98%`, a **59.0% error reduction**) without freezing fleet dispatch after manual chaos injections."),

    ("h2", "6.4 Transformer Peak Shaving Without Starving Critical Robots"),
    ("p",
     "Uncoordinated opportunity charging in baselines 1–3 produces `42.5`–`43.7 kW` power spikes per hub whenever "
     "initial cohort SoCs align. In brownfield warehouses, upgrading facility switchgear and step-down transformers "
     "is prohibitively expensive. Our two-tier microgrid allocator shaves peak hub demand by **26.8%** (flat-lining "
     "at `32.0 kW`) with zero stranded robots because it exploits electrochemical asymmetry: robots below 42% SoC sit "
     "in the high-efficiency Constant-Current region and receive `100%` priority power, whereas robots above 80% SoC "
     "are already impedance-limited by LiFePO4 CV taper and can be throttled down to 25%–50% or wave-undocked at "
     "`>=64%` SoC with negligible impact on active fleet availability (`29/30` AMRs active in steady state)."),
]

CONCLUSION_PARAS = [
    ("In conclusion, this project designed, mathematically modeled, and empirically validated a complete ROS 2 Humble "
     "autonomous warehouse swarm framework uniting an **embedded 16S LiFePO4 electro-thermal BMS**, **first-principles "
     "wheel kinetic ($\\frac{1}{2}mv^2$) and 3-tier vertical mast potential ($mg\\Delta h$) regenerative braking**, "
     "**Right-Censored Split Conformal risk-gated task auctioning**, **Kiva alternating one-way aisle routing**, and "
     "**two-tier 4-hub charging microgrid orchestration**. Across five multi-seed 30-AMR Monte Carlo benchmarks with "
     "22% heavy-tailed actuation anomalies, our architecture eliminated mid-aisle robot strandings completely (**0.00 "
     "dead AMRs** vs. **15.20 dead** under battery-blind greedy dispatch), shaved peak charging transformer load by "
     "**26.8%** (`43.7 kW` down to `32.0 kW`), recovered **72.3 Wh** of regenerative energy per 360 s shift (demonstrating "
     "a `29.2x` single-event advantage for Tier-3 pallet lowering over unloaded wheel stops), and reduced heavy-tailed "
     "conformal safety violations by **59.0%** through right-censored abort lower bounds — all backed by a 74-test "
     "automated verification suite and an interactive 60 FPS 3D Digital Twin Mission Control interface."),
    ("For **future scope and physical hardware deployment**, the modular ROS 2 interfaces (`RobotState.msg`, "
     "`TaskAssignment.msg`, and `SwarmControl.msg`) are architected for direct Hardware-in-the-Loop (HIL) and physical "
     "AMR migration. Specifically, future work will: (1) interface the software BMS model with a physical **16S LiFePO4 "
     "pack monitored by a Texas Instruments BQ76952 AFE and STM32G4 microcontroller** publishing real cell voltages, "
     "Coulomb-counted shunt current, and NTC temperatures over **CAN-FD / micro-ROS**; (2) pair our four-quadrant "
     "regeneration monitor with **VESC / ODrive BLDC traction and ball-screw lift servo controllers** to benchmark "
     "real DC-link bus recuperation efficiency; (3) replace visibility-graph kinematics with **ROS 2 `Nav2` and "
     "`ros2_control`** on physical differential-drive warehouse prototypes; and (4) extend Split Conformal calibration "
     "to **Adaptive Conformal Inference (ACI)** with time-varying electricity tariff optimization (Vehicle-to-Grid / "
     "Pack-to-Microgrid peak buffering)."),
]

REFERENCES = [
    "[1] P. R. Wurman, R. D'Andrea, and M. Mountz, \"Coordinating hundreds of cooperative, autonomous vehicles in warehouses,\" AI Magazine, vol. 29, no. 1, pp. 9–20, 2008.",
    "[2] K. Azadeh, R. De Koster, and D. Roy, \"Robotized and automated warehouse systems: Review and recent developments,\" Transportation Science, vol. 53, no. 4, pp. 917–945, 2019.",
    "[3] B. P. Gerkey and M. J. Mataric, \"A formal analysis and taxonomy of task allocation in multi-robot systems,\" International Journal of Robotics Research, vol. 23, no. 9, pp. 939–954, 2004.",
    "[4] A. Khamis, A. Hussein, and A. Elmogy, \"Multi-robot task allocation: A review of the state-of-the-art,\" in Cooperative Robots and Sensor Networks, Springer, 2015, pp. 31–51.",
    "[5] V. Vovk, A. Gammerman, and G. Shafer, Algorithmic Learning in a Random World, 2nd ed. Cham, Switzerland: Springer, 2022.",
    "[6] A. N. Angelopoulos and S. Bates, \"Conformal prediction: A gentle introduction,\" Foundations and Trends in Machine Learning, vol. 16, no. 4, pp. 494–591, 2023.",
    "[7] L. Lindemann, M. Cleaveland, G. Shim, and G. J. Pappas, \"Safe planning in dynamic environments using conformal prediction,\" IEEE Robotics and Automation Letters, vol. 8, no. 8, pp. 5116–5123, Aug. 2023.",
    "[8] A. Dixit, L. Lindemann, S. X. Wei, M. Cleaveland, G. J. Pappas, and J. W. Burdick, \"Adaptive conformal prediction for motion planning among dynamic agents,\" in Proc. Learning for Dynamics and Control Conf. (L4DC), PMLR, 2023, pp. 300–314.",
    "[9] G. L. Plett, Battery Management Systems, Volume I: Battery Modeling. Norwood, MA, USA: Artech House, 2015.",
    "[10] X. Hu, S. Li, and H. Peng, \"A comparative study of equivalent circuit models for Li-ion batteries,\" Journal of Power Sources, vol. 198, pp. 359–367, Jan. 2012.",
    "[11] A. J. Godfrey and V. Sankaranarayanan, \"A new electric braking system with energy regeneration for a BLDC motor driven electric vehicle,\" Engineering Science and Technology, an International Journal, vol. 21, no. 4, pp. 704–713, Aug. 2018.",
    "[12] T. A. Minav, L. I. E. Laurila, and J. J. Pyrhonen, \"Analysis of electro-hydraulic lifting system's energy efficiency with direct electric drive pump control,\" Automation in Construction, vol. 30, pp. 144–150, Mar. 2013.",
    "[13] M. Rappaport and C. Bettstetter, \"Coordinated recharging of mobile robot swarms,\" in Proc. IEEE/RSJ Int. Conf. Intelligent Robots and Systems (IROS), Vancouver, BC, Canada, Sep. 2017, pp. 6504–6510.",
    "[14] Q. S. Kabir and Y. Suzuki, \"Increasing manufacturing flexibility through battery management of automated guided vehicles,\" International Journal of Production Research, vol. 56, no. 18, pp. 6241–6257, 2018.",
    "[15] B. Zou, X. Xu, Y. Gong, and R. De Koster, \"Evaluating battery charging and swapping strategies in autonomous mobile robot systems,\" European Journal of Operational Research, vol. 267, no. 2, pp. 733–748, 2018.",
    "[16] G. Fragapane, R. De Koster, F. Sgarbossa, and J. O. Strandhagen, \"Planning and control of autonomous mobile robots for intralogistics: Literature review and research agenda,\" European Journal of Operational Research, vol. 294, no. 2, pp. 405–426, Oct. 2021.",
    "[17] E. Candes, L. Lei, and Z. Ren, \"Conformalized survival analysis,\" Journal of the Royal Statistical Society Series B: Statistical Methodology, vol. 85, no. 1, pp. 24–45, Feb. 2023.",
]
