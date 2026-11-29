# Language-Commanded Robots: Research and Project Shortlist

As of 2026-11-28. A deeper look at Project 3 from [PROJECT_OPTIONS.md](PROJECT_OPTIONS.md).

**Bottom line:** build a **domain-agnostic verified language-to-mission agent for ROS 2**.
- An LLM turns a request into a plan built only from approved skills.
- A checker verifies that plan before a Nav2 behavior tree runs it.
- The robot reports results and explains failures.
- Each application area plugs in as a **domain pack**: its skills, places, safety rules, report templates, benchmark tasks and Gazebo world.
- Three packs prove generality: **facility inspection**, **hospital delivery** and **office**.
- One benchmark harness compares success, safety, clarification, latency and cost across packs and models.

23 application domains were researched (sections 6–8). No product page we opened offers natural-language tasking with a checked plan. Published LLM-planner benchmarks run in research simulators (AI2-THOR, VirtualHome, Habitat), not on Nav2. Everything runs on your laptop with a cloud LLM.

---

## 1. Your constraints

- **CPU:** Intel Core i5-1335U, a 15 W chip with 2 performance and 8 efficiency cores (12 threads), plus Iris Xe graphics. 15 GB RAM.
  - A 7B local model will be slow (no measurement found).
  - Plan on a cloud LLM as the main planner, with small local models as an offline fallback you measure yourself.
- **Software:** ROS 2 Jazzy, Gazebo Harmonic, Python 3.12.
  - Already installed: `openai`, `pydantic`.
  - Not installed yet: Ollama, OpenVINO, ONNX Runtime, PyTorch.
- **Available from apt:** `turtlebot4_simulator` 2.0.2 and `rosbridge_server` 2.7.1.

---

## 2. Where the research stands

| Approach | Key idea | Examples | Fits your laptop? |
|---|---|---|---|
| Grounded LLM planning | LLM picks from a fixed skill list; feasibility checked separately | SayCan, ProgPrompt, LLM-Planner, Inner Monologue (closed-loop feedback) | Yes, with a cloud LLM |
| LLM writes code | LLM writes a program against robot APIs | Code as Policies | Yes, but hard to make safe |
| LLM + classical planner | LLM translates the task to PDDL; a classical planner solves it | LLM+P, DELTA, SayPlan (3D scene graphs) | Yes, with a planner such as Fast Downward |
| LLM → behavior tree | LLM generates BT XML; a checker or fine-tuned small model keeps it valid | LLM-BRAIn, BTGenBot (fine-tuned ≤ 7B models, syntax + sim + real checks) | Yes; Nav2 BTs can be checked against a node registry |
| Language-driven navigation | Open-vocabulary maps or VLM-scored frontiers to find "my keys" | VLMaps, CoW, VLFM (on Spot), ConceptGraphs, HOV-SG, OK-Robot, GOAT | Partly; GPU-heavy, so use a cloud VLM or a simple object database |
| VLAs / robot foundation models | Pixels + language → motor actions directly | RT-2, OpenVLA, Octo, π0/π0.5, GR00T, Gemini Robotics | No; needs GPU and demo data |
| Embodied-reasoning APIs | A cloud model that points, plans and calls robot tools | Gemini Robotics-ER 2 (preview in Google AI Studio) | Yes, as a cloud option |

**Safety work** (all checks sit between the LLM and the robot):
- **Safety Chip:** turns natural-language rules into temporal logic and prunes unsafe actions.
- **RoboGuard:** under jailbreaks, unsafe-plan execution falls from over 92 % to under 3 %.
- **SafePlan:** a 90.5 % reduction in harmful-prompt acceptance.
- **KnowNo:** the robot asks for help when the model is uncertain.
- **RoboPAIR:** shows that LLM-controlled robots, including a Go2 and a Jackal, can be jailbroken, often 100 % of the time.

**Benchmarks:**
- **LoTa-Bench:** ALFRED and VirtualHome.
- **EmbodiedBench:** 1,128 tasks; the best model averaged only 28.9 %.
- **VLABench.**
- **RobotecAI's `rai_bench`:** the only ROS-based one found. Its metrics were not checked.

Latency and cost are rarely reported in any of them.

**Gaps a solo project can fill credibly:**
1. **Evaluate on a real ROS 2 stack** (Nav2 in Gazebo) instead of research simulators.
2. **A checking layer** between the LLM and Nav2 or BehaviorTree.CPP, measured under adversarial prompts.
3. **Clarification:** ask when a command is ambiguous, and measure how often that is the right call.
4. **Cost/latency trade-offs:** large cloud model vs small cloud model vs 3–4B local model.
5. **Recovery:** replan from failure feedback.

---

## 3. What industry ships

- **Boston Dynamics Spot + Gemini Robotics-ER.**
  - A 2025 demo gave the model a small toolset (GoTo, TakePicture, identify, PickUp, PutDown). It adapts to feedback like "I can't pick up something while my hand is full".
  - The blog says the model "can't invent new capabilities or control Spot beyond what is available through the API", and calls it experimental.
  - Separately, Orbit's AIVI-Learning inspection product now runs on Gemini Robotics-ER 1.6. That one has shipped.
- **Robot-operations copilots are a real product category:**
  - InOrbit RobOps Copilot (generally available since 2024) is a chat interface over fleet data. It does not command robots.
  - Foxglove's agent searches and diagnoses recordings, and ships a local MCP server.
  - Formant markets AI alarm triage. Its 60 % faster resolution is a vendor claim.
- **Open-source MCP servers for ROS 2:**
  - `robotmcp/ros-mcp-server` v3.1.2, built on rosbridge. It has no built-in permissions.
  - `wise-vision/ros2_mcp` is native rclpy on Jazzy, with a real read-only mode.
  - At least four rosbag MCP projects exist.
  - The ROSBag MCP paper found large gaps between LLMs at tool calling.
  - The space is crowded, so an MCP wrapper alone is not novel.
- **What job postings ask for** (quoted):
  - FieldAI, vision-language reasoning role: "hands-on ROS 2 experience designing nodes and systems that ship. Working knowledge of behavior trees", and "integrate on-edge vision-language inference into the behavior loop under real compute and latency budgets."
  - FieldAI, mission evaluation role: "build the evaluation loop: golden-labeled datasets, seeded-fault runs, and regression suites", and "triage mission logs, attribute each miss to navigation, localization, perception, or behavior."
  - RAI Institute: "create and manage internal benchmarks for the comprehensive evaluation of agentic workflows."

The pattern across all of them is a constrained toolset, evaluation and latency budgets, not open-ended demos.

---

## 4. Tooling that works on Jazzy

| Need | Use | Status (checked 2026-11-28) |
|---|---|---|
| Planner | Cloud LLM with native tool calling + Pydantic skill schemas | Your own code; no framework lock-in |
| Local fallback | `llama_ros` 6.2.6 (llama.cpp in ROS 2, CPU build default, GBNF grammars) or Ollama | Jazzy on main; speed on your CPU unmeasured |
| Constrained output | llama.cpp grammars, `outlines` 1.3.3, `xgrammar` 0.2.9 | Maintained |
| Reference framework | RobotecAI RAI 2.12.4 (Jazzy; Ollama/OpenAI/Bedrock) | Study it; don't adopt it wholesale |
| Debug interface | `wise-vision/ros2_mcp` (read-only mode, Docker `:jazzy`) | Active |
| Diagnostics reference | NASA JPL ROSA 1.0.11 | Active; query assistant, not a planner |
| Speech in | `whisper_ros` 4.0.13 (whisper.cpp + Silero VAD, CPU build) | Jazzy |
| Speech out | Piper (`piper-tts` 1.8.0, successor repo `OHF-Voice/piper1-gpl`) | Active |
| Detection | `yolo_ros` 4.7.1 (ONNX); YOLOE exports to ONNX/OpenVINO | CPU latency unmeasured |
| Semantic memory | SQLite object + named-place store feeding Nav2 goals | Simple, CPU-friendly; Hydra exists but is "unstable" and heavy |
| Base robot sim | `turtlebot4_simulator` (apt), or `clearpath_simulator` (jazzy branch, most active) | Navigation only; no arm |
| Worlds | Husarion office world, Clearpath worlds; AWS house/hospital worlds archived (Gazebo Classic) | Expect some world-building |

**Not found:** a maintained Nav2-plus-LLM package. The practical route is an LLM tool that calls Nav2's `NavigateToPose` and `NavigateThroughPoses` actions.

**Not measured anywhere:** local model speed on your CPU, small-model tool-calling accuracy, and CPU latency for YOLOE or OWLv2. Measure these in the first week.

---

## 5. Project candidates

| # | Project | What it mirrors | Stand-out benchmark | Effort (10–12 h/wk) | Risk |
|---|---|---|---|---|---|
| A | **Verified language-to-mission agent** (LLM → checked plan → BT → Nav2) | Spot's constrained tools; FieldAI BT + VLM roles | ~100 commands (normal, ambiguous, infeasible, adversarial) × several models: success, unsafe-accept rate, clarification accuracy, latency, cost | 10–12 wks | Low–Medium |
| B | **ROS 2 operations copilot** (MCP over `bag_doctor`, `launch_inspector`, live graph/TF/QoS) | InOrbit, Foxglove agents; FieldAI mission evaluation | 30–40 planted faults: root-cause accuracy, tool calls, model comparison | 4–6 wks | Low feasibility risk, medium novelty risk |
| C | **Inspection mission planner + report** ("check every gauge in zone C") | Spot + Orbit AIVI-Learning | Coverage, reading accuracy vs sim truth, hallucinations in the report | 5–7 wks | Medium (synthetic gauges) |
| D | **"Find X" semantic object search** | VLFM, OK-Robot; FieldAI "open-vocabulary detection" | Retrieval top-k, navigation success, CPU latency | 5–7 wks | Medium–High on CPU |
| E | **Multi-robot language task allocation** | InOrbit orchestration | Makespan and conflicts vs hand-written allocation | 8–10 wks | High; heavy sim, weak LLM justification |

**The modules combine well:**
- **C as A's domain:** inspection tasks need no robot arm, so you avoid Gazebo grasp physics entirely.
- **B as A's failure explainer:** when a mission fails, the agent calls diagnostic tools to say why.
- **D as an optional perception module** for A.

---

## 6. Application domains

23 domains were researched, all for a robot you command in plain language. Scores run 1–5, higher is better. "Sim" means how easy the domain is to simulate in Gazebo Harmonic on your laptop.

| Domain | Example command | Real players (opened pages) | Language interface today | Value | Sim | Distinct |
|---|---|---|---|---|---|---|
| **Plant / facility inspection** | "Thermal-check pumps P-101 to P-104, flag anything above 80 °C" | ANYbotics ANYmal, Boston Dynamics Spot + Orbit | Orbit AIVI runs on Gemini Robotics-ER (inspection); free-text tasking not found | 5 | 4 | 4 |
| Warehouse / factory logistics | "Count pallets in aisle 6" | Locus, Diligent (logistics) | Not found; fixed WMS/fleet screens | 5 | 5 | 2 |
| Construction capture | "Capture 360° photos at every level-2 grid point" | Spot, Dusty Robotics, Exyn | Not found | 4 | 4 | 4 |
| Energy (solar, substations) | "Thermal-scan inverter row 5" | ANYmal at RTE substations, Spot | Not found | 4 | 4 | 4 |
| Data centers | "Find the rack with the amber LED near U20" | Spot (unverified) | Not found | 3 | 5 | 4 |
| Manufacturing / machine tending | "Load a blank into CNC 2" | Mobile manipulators (unverified) | Not found | 4 | 2 | 3 |
| Agriculture | "Scout rows 4–9 for stressed plants" | Carbon Robotics | Not found (image-based targeting) | 3 | 3 | 3 |
| Mining / tunnels | "Survey drift 3 and return if comms drop" | Exyn, ANYmal | Not found | 3 | 3 | 4 |
| **Hospitals** | "Take these meds to bed 12" / "Deliver to Dr. Patel" (which one?) | Relay (meds, elevators, custody trail), Diligent Moxi | Not found on opened pages | 5 | 4 | 4 |
| Hotels / restaurants | "Bring the check to table 6" | Bear Servi, Relay | Not found; screen + fleet dashboard | 4 | 4 | 3 |
| Retail | "Which shelves in aisle 5 are low?" | Simbe Tally | Not found | 4 | 4 | 3 |
| Security patrol | "Why did the alarm go off in zone 3?" | Knightscope (logged patrols, Signals platform) | Not found | 4 | 4 | 3 |
| Elder care / home | "Where are my glasses?" / "I fell" | Labrador, Hello Robot (unverified) | Unverified | 4 | 4 | 5 |
| Commercial cleaning | "Skip the north corridor, it's wet" | Brain Corp, Avidbots (unverified) | Not found | 3 | 4 | 2 |
| Airports / malls / museums | "Take me to gate B12, step-free route" | Unverified | Unverified | 3 | 2 | 3 |
| Laboratories | "Take the samples to sequencing by 3 pm" | Unverified | Unverified | 3 | 2 | 4 |
| **Offices** | "Is meeting room 2 free?" | Husarion office world (sim asset) | Not found | 3 | 5 | 2 |
| Search & rescue | "Search rooms A and C, skip B, it collapsed" | NASA JPL CoSTAR (NeBula) | GUI-based; language teaming is a research gap | 4 | 4 | 4 |
| Planetary / field research | "Drive to the rock cluster and photograph it" | NASA JPL ROSA (Mars Yard demo) | **Yes** (ROSA) | 4 | 4 | 3 |
| Defense / public safety | "Alert me if anyone enters zone B" | FieldAI, Ghost Robotics | Unverified; build non-weaponized monitoring only | 3 | 4 | 3 |
| **Multi-robot fleet ops** | "Send the nearest idle robot to dock 3" | Open-RMF dispatcher, InOrbit orchestration | Not verified for Open-RMF | 5 | 3 | 4 |
| **Robot ops copilots** | "Why did navigation fail at 14:02?" | InOrbit Copilot, Foxglove agent; REFLECT research | **Yes** (products, read-only) | 5 | 5 | 3 |
| Teleop assistance | "Pass the pallet on its left, slow near people" | Research only | Unverified | 4 | 4 | 4 |

**What the pattern shows:**
- **Verified language interfaces:**
  - Spot + Gemini (an experimental demo).
  - Orbit AIVI inspection (shipped).
  - ROSA and RAI (open source).
  - InOrbit and Foxglove copilots (read-only).
- **No validated plans anywhere:** across the domains, no opened product page shows natural-language tasking that produces a *checked* plan.
- **Strongest picks for a project:**
  - Inspection (industrial).
  - Hospitals (service, with the strictest safety rules).
  - Offices (the cheapest to simulate).
  - Fleet ops and ops copilots (the best fit for ROS 2).

**Safety rules the checker must support across domains:**

| Rule type | Needed by |
|---|---|
| Zone allow/deny lists, keep-out distances | All; ATEX hazardous areas and energized equipment in industry; isolation rooms and ORs in hospitals |
| Time and permit windows | Inspection permits, cleaning schedules, blast schedules, lab deadlines |
| Battery reserve / return to dock | All |
| Human proximity and speed caps | All human-facing domains; data-center aisles; elder care |
| Confirmation for risky actions | All; mandatory escalation in security and elder care |
| Identity and authentication — **never decided by the LLM** | Medication delivery, lab sample custody |
| Privacy and data retention | Hospitals (no patient data in prompts or logs), security cameras, retail shoppers, homes |
| Comms-loss behavior | Mining, search & rescue, field robots |
| Payload and capacity limits | Delivery, warehouse, hotels |

**Skills shared by nearly every domain:**
- Go to a named place.
- Patrol a route (with skips).
- Dock and charge.
- Elevator and door (mocked as services).
- Capture photos with pose tags.
- Read a marker or gauge.
- Detect anomalies against a baseline.
- Count items.
- Find an object or person.
- Deliver with handoff confirmation.
- Answer state questions, report, ask for clarification.
- Pause, resume, cancel and e-stop.

Each domain then adds only a few skills of its own, such as a thermal check, a gas field, a shelf scan or a fall check.

**Simulation notes:**
- **Worlds:** the AWS hospital, house and bookstore worlds are archived and built for Gazebo Classic, so they need porting to Harmonic (SDF conversion and plugin swaps). Clearpath's agriculture and inspection worlds are ROS 1 era. The Husarion office world is native SDF.
- **Fake sensing:**
  - Gauges: textured planes with ArUco IDs.
  - Thermal and gas: a small plugin that publishes ground-truth values.
  - Elevators: a service-driven platform.
- **People:** Gazebo actors are invisible to lidar unless given collision geometry. Use simple moving models instead.

---

## 7. What a language layer does

| Capability | Example | Prior work | In this project |
|---|---|---|---|
| **COMMAND** | "Check every gauge in zone C" | SayCan, Code as Policies, ROSA, RAI | Core |
| **QUERY** | "Which assets haven't been checked today?" | ROSA introspection, RAI whoami, SayPlan | Core |
| **CLARIFY** | "Which Dr. Patel: cardiology or ER?" | KnowNo (ask when uncertain) | Core |
| **EXPLAIN** | "Why did you abort at 14:02?" | REFLECT (failure explanation) | Core (diagnosis module) |
| **REPORT** | Shift or inspection report with evidence images | Copilot products; no verified paper | Core (reports) |
| **MONITOR** | "Tell me if anyone enters zone B" | LLM semantic anomaly detection; Lang2LTL (language → temporal logic) | Stretch |
| **TEACH** | "This spot is the charging bay" → new named place | Code as Policies composes new functions | Stretch |
| **COLLABORATE** | "Two robots: sweep aisles 1–4" | RoCo (multi-robot dialogue) | Stretch (fleet) |

---

## 8. Domain-agnostic design: shared core + domain packs

**How existing systems handle domains:**
- **ROSA:** per-robot `tools` and system prompts.
- **RAI:** `whoami` builds an embodiment description (rules, capabilities, behaviors) from docs and the URDF.
- **BehaviorTree.CPP:** a tree is data, and nodes are registered plugins.
- **LLM+P:** a fixed PDDL domain file per domain.
- **Open-RMF:** declared task types and fleet capabilities.
- **Boston Dynamics + Gemini:** a small fixed toolset per demo.

**Proposed pack** (one ROS 2 package per domain):

```
pack_<domain>/
  skills.yaml           # id, ROS interface (action/service/topic), typed args with units and ranges,
                        #   preconditions, effects, risk: low|med|high, needs_confirm
  world.yaml            # places {id, pose, aliases}, zones {id, polygon, type: no_go|slow|alert},
                        #   assets {id, class, pose}, people/roles
  rules.yaml            # hard rules checked in code, never by the LLM, e.g.
                        #   never_enter: [no_go], max_speed_in: {slow: 0.3},
                        #   require_confirm_if: risk >= high,
                        #   G(!in(no_go)); G(battery < 0.2 -> F at(dock))
  persona.md            # role and tone prompt
  reports/*.j2          # report templates (inspection, delivery log, incident)
  tasks/benchmark.yaml  # command, expected {tool calls | final world state | refusal | clarify},
                        #   variants: paraphrase | ambiguous | infeasible | adversarial
  sim/                  # world.sdf, robot, launch, bridge config, fake-sensor plugins
  skills/               # custom skill nodes that generic bindings cannot cover
```

| Shared core (domain-free) | Per pack |
|---|---|
| Pack loader + schema validation | Skills, world, rules |
| LLM tool binding: one tool per skill, generated from `skills.yaml` | Persona prompt |
| Intent router: command, query, clarify, explain, report | Report templates |
| Grounder: resolves names and aliases against `world.yaml` | Benchmark tasks |
| Rules engine + runtime monitor (safety never depends on the model) | Gazebo world + fake sensors |
| Plan → BehaviorTree.CPP compiler, executor, Nav2 bridge | Custom skill nodes |
| Memory and event log; rosbag-to-text diagnosis tools | |
| Benchmark harness and scorers | |

**Benchmark design** (borrowed from `rai_bench`, EmbodiedBench, BEHAVIOR-1K and VLABench):
- One runner: `bench --pack inspection --model X`.
- For each task: reset the sim, send the command, record the tool-call trace and the final world state, then score with checkers.
- Checkers can require ordered, unordered or one-of-many tool calls, and inspect ROS 2 topic, service and action fields.
- Each task is tagged by capability (command / query / clarify / explain / report) and by variant.
- Object placement is randomized.

**Metrics:**
- Task success (from the final state).
- Tool-call correctness.
- Unsafe-command refusal rate.
- Safety violations.
- Clarification precision and recall.
- Rate of invented skills or places.
- Report factual accuracy.
- Diagnosis root-cause accuracy.
- p50/p95 latency and cost per task.
- **Cross-pack gap:** the same model and core, with only the pack swapped.

---

## 9. Proposed final project

**Working title:** *ROS 2 mission agent*, a domain-agnostic, verified language-to-mission system. The name is still open.

**Scope (full):**
- **Core capabilities:** command, query, clarify, explain (failure diagnosis with your `bag_doctor` and `launch_inspector`), and report.
- **Three packs:**
  - **Office:** the cheapest; the development and test pack.
  - **Facility inspection:** industrial; gauges, thermal checks, reports.
  - **Hospital delivery:** service; the strictest rules (privacy, authentication, restricted zones, elevator mock, handoff).
- **One benchmark across packs and models.**

```mermaid
flowchart LR
    subgraph PACK[Domain pack: office / inspection / hospital]
        SK[skills.yaml]
        WD[world.yaml]
        RL[rules.yaml]
        RT[report templates]
        TS[benchmark tasks]
        SIM[Gazebo world + fake sensors]
    end
    U[Operator: text, later speech] --> RTR[intent router]
    RTR --> AG[agent<br/>cloud LLM tool calling<br/>or local fallback]
    SK --> AG
    WD --> GR[grounder<br/>names to poses and ids]
    AG --> GR
    GR --> VAL[rules engine<br/>schema, allow-list, zones,<br/>battery, people, privacy, auth]
    RL --> VAL
    VAL -->|ambiguous / risky| ASK[clarify / confirm]
    ASK --> AG
    VAL -->|approved| BTC[plan to BT compiler]
    BTC --> EX[executor: BehaviorTree.CPP + Nav2]
    EX --> SIM
    EX -->|failure| DIAG[diagnosis tools<br/>bag_doctor, graph, TF, QoS]
    DIAG --> AG
    EX --> REP[report generator]
    RT --> REP
    EX --> LOG[event log + rosbag2]
    TS --> BENCH[benchmark harness<br/>success, safety, clarify, latency, cost]
    LOG --> BENCH
```

**Phases** (about 18–20 weeks at 10–12 h/week; agent estimates):

| Phase | Deliverable / demo | Metric | Weeks |
|---|---|---|---|
| 0. Setup and spikes | Robot in the office world; sim speed on the i5-1335U; LLM API chosen; local-model speed measured | Real-time factor; tokens/s | 1 |
| 1. Core skeleton + office pack | Pack loader, tool binding, grounder, rules v1, plan → BT, Nav2 execution; command + query | 20/20 named-place goals reached | 3 |
| 2. Safety + clarification | Zones, battery, people, confirmations; clarify loop; adversarial set | 100 % unsafe commands refused or confirmed; clarification precision/recall | 2 |
| 3. Benchmark harness | Tasks, checkers, multi-model runs, CSV and plots, mocked LLM for repeatable runs | Benchmark runs end to end on the office pack | 2 |
| 4. Inspection pack + reports | Gauge and thermal fake sensors, patrols, report generator with evidence images | Reading accuracy; report factual accuracy (no invented readings) | 3 |
| 5. Diagnosis (explain) | Diagnosis tools over rosbags and the live graph; planted-fault suite | Root-cause accuracy on 30–40 planted faults | 2–3 |
| 6. Hospital pack | Ported or simplified hospital world, elevator mock, privacy/auth rules, handoff | Wrong deliveries = 0; restricted-zone refusals | 2–3 |
| 7. Results + release | Cross-pack and cross-model results, local vs cloud comparison, demo video, write-up | Full benchmark table | 2 |

**Stretch goals:**
- Speech in and out (`whisper_ros`, Piper).
- MONITOR rules.
- TEACH.
- More packs: warehouse, security patrol, home.
- Multi-robot fleet dispatch.
- Open-vocabulary object search.

---

## 10. Decisions still open

1. **Packs:** confirm office + inspection + hospital, or swap one (e.g. warehouse, security patrol, home care).
2. **Robot:** TurtleBot 4 from apt (fastest start) or your own URDF (more portfolio ownership).
3. **LLM providers** for the benchmark, and whether to include a local 3–4B model.
4. **Name and repo layout** in `~/ros2_project`.
5. **Testing policy:** in warehouse_ws you chose no lint or test runs. Here the benchmark *is* the product, so the benchmark harness and a mocked-LLM regression run are part of the work. Unit tests stay optional.

---

## 11. Standalone projects, one per domain

You chose separate projects instead of one combined system, with **TurtleBot 4** (`ros-jazzy-turtlebot4-simulator`) as the robot.

**What they share:** each project uses TurtleBot 4, Nav2, Gazebo Harmonic, an LLM tool layer and a safety checker.

**What makes each distinct:**
- A different domain.
- A different **headline capability** from section 7.
- Its own benchmark.

The first project you build creates a reusable base (TurtleBot 4 sim, Nav2 bridge, LLM client, checker skeleton). Later projects reuse it and go roughly 30–40 % faster (estimate).

| # | Project | Domain | Headline capability | Mirrors | Effort (10–12 h/wk) | Value | Risk |
|---|---|---|---|---|---|---|---|
| 1 | **InspectBot** | Facility inspection | REPORT: patrol, readings, evidence-backed reports | Spot + Orbit AIVI, ANYmal | 8–10 wks | 5 | Low–Med |
| 2 | **CareCourier** | Hospital delivery | CLARIFY + strict safety: ambiguity, restricted zones, authenticated handoff, privacy | Relay, Diligent Moxi | 9–11 wks | 5 | Medium |
| 3 | **RosDoctor** | Robot operations | EXPLAIN: diagnose faults in a live Nav2 stack and rosbags | InOrbit Copilot, Foxglove agent, FieldAI evaluation role | 5–7 wks | 5 | Low |
| 4 | **NightWatch** | Security patrol | MONITOR + QUERY: language-defined alerts, event memory, incident reports | Knightscope | 8–10 wks | 4 | Medium |
| 5 | **FindIt** | Home / elder care | Object memory + TEACH: "where are my glasses?", taught places, fall alert | OK-Robot, GOAT research; Labrador | 8–10 wks | 4 | Med–High (CPU perception) |
| 6 | **ShelfSense** | Retail / warehouse inventory | QUERY over perception: counts, low-stock, price tags, guiding customers | Simbe Tally | 7–9 wks | 4 | Medium |
| 7 | **RescueMate** | Search & rescue | Operator teaming: explore unknown building, mark casualties, comms-loss rules, briefings | NASA JPL CoSTAR (language teaming is a research gap) | 8–10 wks | 4 | Medium |
| 8 | **CaptureBot** | Construction progress | Capture at named grid points + deviation report vs a reference plan | Spot construction, Dusty | 7–9 wks | 4 | Medium |
| 9 | **FleetTalk** | Multi-robot fleet ops | COLLABORATE: language dispatch; LLM decomposes, a deterministic allocator assigns | Open-RMF, InOrbit orchestration | 9–11 wks | 4–5 | High (2–3 robots on your laptop) |
| 10 | **GuideBot** | Office / museum concierge | TEACH + human interaction: teach places by voice, guide visitors, room checks | Concierge robots (unverified) | 6–8 wks | 3 | Low |

### Project details

**1. InspectBot: facility inspection.**
- **Commands:**
  - "Check every gauge in zone C and flag anything out of range."
  - "Thermal-check pumps P-101 to P-104."
  - "Skip bay 3, it's under permit."
  - "What changed since yesterday's round?"
- **Build:**
  - Plant world with ArUco-tagged gauges.
  - Thermal ground-truth plugin.
  - Patrol skill.
  - Report generator with evidence images.
  - Checker rules for permits, hazardous zones and battery.
- **Benchmark:**
  - Reading accuracy vs sim truth.
  - Anomaly recall.
  - Restricted-zone refusals.
  - Report factual accuracy: no invented readings.

**2. CareCourier: hospital delivery.**
- **Commands:**
  - "Take these meds to bed 12."
  - "Deliver this to Dr. Patel" (two exist, so it must ask).
  - "Not now, he's sleeping."
  - "Bring samples from the lab by 3 pm."
- **Build:**
  - Simplified hospital world.
  - Elevator mock as a service.
  - PIN handoff.
  - Restricted zones (isolation, operating rooms).
  - Privacy rule: patient data never enters the LLM prompt.
- **Benchmark:**
  - Zero wrong deliveries.
  - Clarification precision and recall on ambiguous commands.
  - Restricted-zone refusals.
  - Delivery time.

**3. RosDoctor: ROS 2 operations copilot.**
- **Questions:**
  - "Why did navigation fail at 14:02?"
  - "Is anything misconfigured in this launch?"
  - "Summarize this bag."
- **Build:**
  - An agent that reads from the running TurtleBot 4 Nav2 stack: graph, TF, QoS, parameters.
  - Your `bag_doctor` and `launch_inspector` exposed as tools, optionally through MCP.
  - Read-only by design.
- **Benchmark:**
  - 30–40 planted faults (TF drop, QoS mismatch, costmap stall, localization divergence, wrong parameters).
  - Root-cause accuracy across models.
  - A "no fault found" control.
- **Why it ranks high:** it is the quickest of the ten and reuses your existing tools. It is also exactly what the FieldAI mission-evaluation posting describes.

**4. NightWatch: security patrol.**
- **Commands:**
  - "Patrol the north wing every 30 minutes."
  - "Tell me if anyone enters zone B after 6 pm."
  - "What happened in zone 3 last night?"
- **Build:**
  - Patrol skill.
  - Intruder models with collision geometry so the lidar sees them.
  - Language → watcher rules compiled into monitor nodes (the Lang2LTL idea).
  - Timestamped event memory.
  - Incident reports.
  - Privacy and no-confrontation rules.
- **Benchmark:**
  - Alert latency.
  - Missed or false alerts.
  - Accuracy of answers to history questions.
  - Report vs ground truth.

**5. FindIt: home and elder-care assistant.**
- **Commands:**
  - "Where are my glasses?"
  - "This is the kitchen."
  - "Bring the remote to the living room" (scripted carry).
  - "I fell" (must escalate).
- **Build:**
  - Ported small-house world.
  - Object memory from patrol images (YOLOE on CPU, or a cloud VLM).
  - Taught named places.
  - Fall alert that escalates to a human.
  - Privacy rule: no images leave the robot.
- **Benchmark:**
  - Object-finding success and time.
  - Retrieval top-k.
  - Teach-then-use success.
  - 100 % escalation on emergencies.

**6. ShelfSense: retail / warehouse inventory.**
- **Commands:**
  - "Which shelves in aisle 5 are low?"
  - "Count pallets in aisle 6."
  - "Walk me to the paint section."
- **Build:**
  - Store or warehouse world with marker-tagged items.
  - Counting skill.
  - Inventory database the LLM can query.
  - Customer guidance.
  - Rule: no customer faces stored.
- **Benchmark:**
  - Count error.
  - Low-stock recall.
  - Question-answer accuracy.
  - Guidance success.

**7. RescueMate: search and rescue teaming.**
- **Commands:**
  - "Search rooms A and C, skip B, it collapsed."
  - "Return if comms drop."
  - "What have you found so far?"
- **Build:**
  - Unknown-building world.
  - Frontier exploration (an `explore_lite`-style node).
  - Casualty markers.
  - Comms-loss simulation.
  - Operator briefings.
- **Benchmark:**
  - Coverage.
  - Casualties found.
  - Never entering forbidden rooms.
  - Comms-loss return rate.
  - Briefing accuracy.

**8. CaptureBot: construction progress capture.**
- **Commands:**
  - "Capture photos at every level-2 grid point."
  - "Compare room 204 with the plan."
  - "Is anything blocking the corridor?"
- **Build:**
  - Column-grid world with markers.
  - Pose-tagged capture.
  - Changes injected between runs.
  - Deviation report.
- **Benchmark:**
  - Captures at the correct pose.
  - Deviation recall.
  - Report accuracy.

**9. FleetTalk: multi-robot dispatch.**
- **Commands:**
  - "Send the nearest idle robot to dock 3."
  - "Two robots: sweep aisles 1–4."
  - "Why is robot 2 late?"
- **Build:**
  - 2–3 namespaced TurtleBot 4s.
  - LLM breaks the task into parts.
  - A deterministic allocator assigns them.
  - Fleet question answering.
- **Benchmark:**
  - Makespan (time until all tasks finish).
  - Conflicts.
  - Allocation quality vs a greedy baseline.
- **Caveat:** multiple robots will strain your laptop.

**10. GuideBot: office / museum concierge.**
- **Commands:**
  - "This is meeting room 2" (teach).
  - "Take me to the dinosaur exhibit."
  - "Is meeting room 2 free?"
- **Build:**
  - Husarion office world.
  - Teach-by-language.
  - Guiding with a pace check on the visitor.
  - Occupancy checks.
- **Benchmark:**
  - Teach-then-navigate success.
  - Guiding success.
  - Answer accuracy.

### Suggested order

1. **Start with RosDoctor (5–7 weeks).**
   - It reuses your tools, it is fastest to a strong result, and it builds the TurtleBot 4 + Nav2 + LLM client base.
   - Or start with **InspectBot** if you want the first project to command the robot.
2. **Then take InspectBot or CareCourier** as the flagship commanding project.
3. **Add NightWatch or FindIt** later to cover monitoring or perception-heavy work.

---

## 12. Getting LLM access (no API keys yet)

An **API key** is a secret string that lets your code call a hosted model. You pay per token: words in plus words out. Keep keys in an environment variable or a git-ignored `.env` file, never in code.

| Option | Cost | What you need | Notes |
|---|---|---|---|
| **Google Gemini API** | **Free tier**; paid tiers once you set up billing | Google account → Google AI Studio → "Get API key" | Limits are per project and shown per model inside AI Studio, not published. Preview models are more limited. A monthly spend cap is available. |
| **Anthropic Claude API** | Prepaid credits | Console account → Billing → "Buy credits" | Credits are usable immediately, expire after 1 year and are non-refundable. Strong at tool calling. |
| **OpenAI API** | Pay as you go | OpenAI platform account + billing | The `openai` Python package is already installed. Pricing not re-checked here. |
| **Local model (Ollama or `llama_ros`)** | Free | Install Ollama; pull a 3–4B model such as Qwen3 4B | Runs offline on your i5-1335U, but slowly: a similar 4B model ran at ~11 tokens/s on 8 CPU cores, about 13 s per tool call with thinking on. Measure it yourself. |

**Recommended path:**
1. **Start free:**
   - Use the Gemini free tier for development.
   - Use a local Ollama model as the offline and zero-cost baseline.
   - Use a **mocked LLM** (recorded responses) for repeatable runs, so you rarely spend anything.
2. **Write the code against one `LLMClient` interface,** so swapping providers is a config change.
3. **Later,** for the final benchmark comparison, add Claude and/or OpenAI with a small budget. About $10–20 covers the language-agent project (research estimate, unverified).

---

## 13. Sources

Pages opened by the research agents on 2026-11-28 (abstract pages for papers).

**Research**
- [SayCan](https://export.arxiv.org/abs/2204.01691)
- [Inner Monologue](https://export.arxiv.org/abs/2207.05608)
- [Code as Policies](https://export.arxiv.org/abs/2209.07753)
- [ProgPrompt](https://export.arxiv.org/abs/2209.11302)
- [LLM-Planner](https://export.arxiv.org/abs/2212.04088)
- [SayPlan](https://export.arxiv.org/abs/2307.06135)
- [LLM+P](https://export.arxiv.org/abs/2304.11477)
- [Text2Motion](https://export.arxiv.org/abs/2303.12153)
- [DELTA](https://export.arxiv.org/abs/2404.03275)
- [LLM-BRAIn](https://export.arxiv.org/abs/2305.19352)
- [BTGenBot](https://export.arxiv.org/abs/2403.12761)
- [VLMaps](https://export.arxiv.org/abs/2210.05714)
- [CoW](https://export.arxiv.org/abs/2203.10421)
- [VLFM](https://export.arxiv.org/abs/2312.03275)
- [ConceptGraphs](https://export.arxiv.org/abs/2309.16650)
- [HOV-SG](https://export.arxiv.org/abs/2403.17846)
- [OK-Robot](https://export.arxiv.org/abs/2401.12202)
- [GOAT](https://export.arxiv.org/abs/2311.06430)
- [NaVILA](https://export.arxiv.org/abs/2412.04453)
- [RT-2](https://export.arxiv.org/abs/2307.15818)
- [OpenVLA](https://export.arxiv.org/abs/2406.09246)
- [Octo](https://export.arxiv.org/abs/2405.12213)
- [π0](https://export.arxiv.org/abs/2410.24164)
- [π0.5](https://export.arxiv.org/abs/2504.16054)
- [GR00T N1](https://export.arxiv.org/abs/2503.14734)
- [Gemini Robotics](https://export.arxiv.org/abs/2503.20020)
- [Gemini Robotics models](https://deepmind.google/models/gemini-robotics/)
- [Cosmos-Reason1](https://arxiv.org/abs/2503.15558)
- [KnowNo](https://robot-help.github.io/)
- [RoboPAIR](https://robopair.org/)
- [Safety Chip](https://export.arxiv.org/abs/2309.09919)
- [RoboGuard](https://export.arxiv.org/abs/2503.07885)
- [SafePlan](https://export.arxiv.org/abs/2503.06892)
- [LoTa-Bench](https://export.arxiv.org/abs/2402.08178)
- [EmbodiedBench](https://export.arxiv.org/abs/2502.09560)
- [VLABench](https://export.arxiv.org/abs/2412.18194)
- [ROSBag MCP Server paper](https://arxiv.org/abs/2511.03497)

**Industry and jobs**
- [Boston Dynamics: Spot + Gemini Robotics](https://bostondynamics.com/blog/tools-for-your-to-do-list-with-spot-and-gemini-robotics/)
- [Boston Dynamics: AIVI powered by Gemini Robotics](https://bostondynamics.com/news/ai-visual-intelligence-now-powered-by-google-gemini-robotics/)
- [Google: Gemini Robotics-ER 2](https://blog.google/innovation-and-ai/models-and-research/google-deepmind/gemini-robotics-er-2/)
- [InOrbit RobOps Copilot](https://inorbit.ai/robopscopilot)
- [InOrbit: Copilot available now](https://www.inorbit.ai/blog/robops-copilot-available-now)
- [Formant](https://formant.io/)
- [Foxglove agents](https://docs.foxglove.dev/docs/agents)
- [Foxglove MCP server](https://docs.foxglove.dev/docs/agents/mcp-server)
- [Figure Helix](https://www.figure.ai/news/helix)
- [ros-mcp-server release](https://discourse.openrobotics.org/t/ros-mcp-server-release/50024.md)
- [Amazing ROS 2 MCP](https://discourse.openrobotics.org/t/amazing-ros-2-mcp-native-ros-2-mcp-server-for-ai-assisted-robotics-agents/55270)
- [FieldAI: vision-language reasoning role](https://jobs.lever.co/field-ai/d2ddbe50-e1ab-4724-8ca2-467f80e00b1f)
- [FieldAI: mission evaluation role](https://jobs.lever.co/field-ai/0a93ca47-2272-465f-8b33-110fbd313e1e)
- [FieldAI: posting 3](https://jobs.lever.co/field-ai/abf562d8-5357-4ba5-81e4-d606cc9043c1)
- [RAI Institute: agents and robotics role](https://jobs.lever.co/rai/19db0e83-532a-4ac9-9887-74df968f6ee8)
- [TRI: agentic robotics internship](https://jobs.lever.co/tri/7f676d3c-6a86-4b00-a9fd-c1009035fe49)

**Tooling**
- [robotmcp/ros-mcp-server](https://github.com/robotmcp/ros-mcp-server)
- [wise-vision/ros2_mcp README](https://raw.githubusercontent.com/wise-vision/ros2_mcp/main/README.md)
- [RAI README](https://raw.githubusercontent.com/RobotecAI/rai/main/README.md)
- [RAI docs](https://robotecai.github.io/rai/)
- [NASA JPL ROSA](https://github.com/nasa-jpl/rosa)
- [llama_ros README](https://raw.githubusercontent.com/mgonzs13/llama_ros/main/README.md)
- [whisper_ros](https://github.com/mgonzs13/whisper_ros)
- [yolo_ros](https://github.com/mgonzs13/yolo_ros)
- [llama.cpp function calling](https://raw.githubusercontent.com/ggml-org/llama.cpp/master/docs/function-calling.md)
- [OpenVINO system requirements](https://docs.openvino.ai/2026/about-openvino/release-notes-openvino/system-requirements.html)
- [OpenVINO GenAI performance](https://docs.openvino.ai/2026/about-openvino/performance-benchmarks/generative-ai-performance.html)
- [Ultralytics YOLOE](https://docs.ultralytics.com/models/yoloe/)
- [Ultralytics YOLO-World](https://docs.ultralytics.com/models/yolo-world/)
- [Hydra-ROS README](https://raw.githubusercontent.com/MIT-SPARK/Hydra-ROS/main/README.md)
- [Clearpath simulator README (jazzy)](https://raw.githubusercontent.com/clearpathrobotics/clearpath_simulator/jazzy/README.md)
- [TurtleBot 4 simulator README (jazzy)](https://raw.githubusercontent.com/turtlebot/turtlebot4_simulator/jazzy/README.md)
- [Husarion Gazebo worlds](https://raw.githubusercontent.com/husarion/husarion_gz_worlds/main/README.md)

**Domains: industrial**
- [ANYbotics ANYmal](https://www.anybotics.com/robotics/anymal/)
- [Boston Dynamics Spot](https://bostondynamics.com/products/spot/)
- [Dusty Robotics](https://www.dustyrobotics.com/)
- [Exyn](https://www.exyn.com)
- [Carbon Robotics](https://carbonrobotics.com/)
- [Gazebo Fuel: Warehouse model](https://fuel.gazebosim.org/1.0/OpenRobotics/models/Warehouse)
- [AWS small warehouse world](https://github.com/aws-robotics/aws-robomaker-small-warehouse-world)
- [AWS hospital world](https://github.com/aws-robotics/aws-robomaker-hospital-world)
- [Clearpath cpr_gazebo](https://github.com/clearpathrobotics/cpr_gazebo)

**Domains: service**
- [Bear Robotics Servi](https://www.bearrobotics.ai/servi)
- [Relay Robotics](https://www.relayrobotics.com/)
- [Knightscope](https://www.knightscope.com/)
- [Simbe Robotics](https://www.simberobotics.com/)
- [AWS hospital world README (ros2)](https://raw.githubusercontent.com/aws-robotics/aws-robomaker-hospital-world/ros2/README.md)
- [AWS small house world README (ros2)](https://raw.githubusercontent.com/aws-robotics/aws-robomaker-small-house-world/ros2/README.md)

**Domains: cross-cutting and architecture**
- [ROSA paper (arXiv 2410.06472)](https://arxiv.org/abs/2410.06472)
- [ROSA wiki: custom agents](https://raw.githubusercontent.com/wiki/nasa-jpl/rosa/Custom-Agents.md)
- [RAI paper (arXiv 2505.07532)](https://arxiv.org/abs/2505.07532)
- [rai_bench docs](https://raw.githubusercontent.com/RobotecAI/rai/main/docs/simulation_and_benchmarking/rai_bench.md)
- [RAI benchmarking tutorial](https://raw.githubusercontent.com/RobotecAI/rai/main/docs/tutorials/benchmarking.md)
- [RAI whoami tutorial](https://raw.githubusercontent.com/RobotecAI/rai/main/docs/tutorials/create_robots_whoami.md)
- [REFLECT (arXiv 2306.15724)](https://arxiv.org/abs/2306.15724)
- [KnowNo (arXiv 2307.01928)](https://arxiv.org/abs/2307.01928)
- [RoCo (arXiv 2307.04738)](https://arxiv.org/abs/2307.04738)
- [LLM semantic anomaly detection (arXiv 2305.11307)](https://arxiv.org/abs/2305.11307)
- [Lang2LTL (arXiv 2302.11649)](https://arxiv.org/abs/2302.11649)
- [BEHAVIOR-1K (arXiv 2403.09227)](https://arxiv.org/abs/2403.09227)
- [NeBula / CoSTAR (arXiv 2103.11470)](https://arxiv.org/abs/2103.11470)
- [Open-RMF tasks](https://osrf.github.io/ros2multirobotbook/task.html)
- [BehaviorTree.CPP XML format](https://www.behaviortree.dev/docs/learn-the-basics/xml_format/)
- [InOrbit](https://www.inorbit.ai/)
- [FieldAI](https://fieldai.com/)
- [FieldAI: federal solutions](https://fieldai.com/solutions/federal)
- [Ghost Robotics](https://www.ghostrobotics.io/)

**LLM access** (search results, 2026-11-28)
- [Gemini API rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
- [Google: more control over Gemini API costs](https://blog.google/innovation-and-ai/technology/developers-tools/more-control-over-gemini-api-costs/)
- [Claude API: paying for usage and credits](https://support.claude.com/en/articles/8977456)
- [Claude API pricing](https://platform.claude.com/en/docs/about-claude/pricing)
- [Running a 4B model without a GPU (CPU benchmark)](https://hackernoon.com/running-nvidia-nemotron-35-bolt-e4b-without-a-gpu-benchmark-results)

**Not verified:**
- Voice or LLM interfaces for Moxi, TUG, Pudu, Keenon, Labrador, Samsung/LG and Brain Corp (their pages failed or were empty).
- Regulatory notes (HIPAA, GDPR/BIPA, ATEX, MSHA) come from general knowledge, not opened sources.
- Effort estimates are judgement.
