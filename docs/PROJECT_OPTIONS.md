# ROS 2 Project Options

As of 2026-11-28. Researched for choosing the next ROS 2 portfolio project in `~/ros2_project`.

**Bottom line:** six projects fit your laptop and fill real gaps.
- **Best overall:** the bin-picking robot arm (Project 1).
- **Strongest hardware story:** the ESP32 robot with a real-time study (Project 4).
- **Fastest credible win:** the GPS farm-coverage rover (Project 2).

Every package version below was checked against your machine's `apt` on 2026-11-28. Effort assumes 10–12 hours a week.

---

## 1. At a glance

| # | Project | Main skills it adds | Real hardware | Laptop fit | Effort | Risk | Best for roles in |
|---|---|---|---|---|---|---|---|
| 1 | Bin-picking robot arm | MoveIt 2, Task Constructor, ros2_control, point clouds, grasping, BT recovery | Optional: SO-101 arm, ~$230–300 | High (watch RAM) | 14–17 wks | Medium | Manipulation, industrial automation |
| 2 | GPS farm-coverage rover | robot_localization, Nav2 GPS, Fields2Cover, fault tolerance | Optional: RTK rover, ~$850–1,100 | High | ~10 wks (12 with detector) | Low–Medium | Agriculture, outdoor autonomy |
| 3 | Language-command robot agent | LLM tool calling, safety validation, BT, Nav2, evaluation | None (API ~$10–30) | High | ~11 wks | Low–Medium | AI / embodied-AI robotics |
| 4 | ESP32 robot + real-time study | ros2_control driver, FreeRTOS firmware, micro-ROS, PREEMPT_RT, tracing | Required: ~$60–170 | High | 11–15 wks | Medium | Embedded, controls, robot platforms |
| 5 | PX4 inspection drone | PX4 + ROS 2 bridge, offboard control, failsafes, geo-perception | Optional: ~$700–1,000 kit | Medium (camera sim untested) | 13–15 wks | Medium–High | Drones, defence |
| 6 | Arm that learns from demonstrations | LeRobot/ACT, data pipeline, MuJoCo + ros2_control, CPU inference | Optional: SO-101 kit, ~$299 | Medium | 10–15 wks | High | ML manipulation startups |

Effort numbers are the research agents' estimates, not sourced figures. The first quick estimates (5–10 weeks) were too optimistic once each project was broken into phases.

**Effort vs. portfolio value** (my judgement, not measured):

```mermaid
quadrantChart
    title Effort vs portfolio value
    x-axis Less effort --> More effort
    y-axis Lower value --> Higher value
    quadrant-1 Big bets
    quadrant-2 Best value
    quadrant-3 Quick extras
    quadrant-4 Avoid
    "1 Bin-picking arm": [0.80, 0.85]
    "2 GPS coverage rover": [0.35, 0.60]
    "3 Language agent": [0.45, 0.70]
    "4 ESP32 + real-time": [0.60, 0.82]
    "5 PX4 drone": [0.72, 0.62]
    "6 Imitation learning": [0.62, 0.66]
```

---

## 2. Starting point

**Already built:**
- **Warehouse AMR** (`~/warehouse_ws`): Nav2, AMCL, behavior trees, ArUco perception, fleet manager, Flask UI, docs.
- **Arm basics** (`~/Projects`): 1-DOF and 2-DOF arms with custom ros2_control controllers, no MoveIt yet.
- **Dev tools** (`~/ros_project`): `bag_doctor` and `launch_inspector`.
- **Work:** an AUV stack in `~/pralay2_ros2_isaacsim`. Keep it separate from portfolio work.

**Machine:**
- Intel Raptor Lake laptop: 12 threads, Iris Xe integrated graphics (no NVIDIA), 15 GB RAM.
- Ubuntu 24.04.5 with the HWE 7.0 kernel (not real-time).
- ROS 2 Jazzy, Gazebo Harmonic, gz_ros2_control 1.2.20 installed.

**What that rules out and in:**
- No local Isaac Sim, Isaac ROS or CUDA models.
- Train on Google Colab Pro, then run inference on the CPU with OpenVINO or ONNX Runtime. OpenVINO suits Intel chips well.
- Gazebo camera and lidar rendering on Iris Xe was never benchmarked by any source found. Every simulation project should start with a one-day performance spike.

**Key packages available on your machine** (`apt-cache policy`, 2026-11-28):

| Package | Candidate version | Used by |
|---|---|---|
| ros-jazzy-moveit | 2.12.4 | 1, 6 |
| ros-jazzy-moveit-task-constructor-core | 0.1.8 | 1 |
| ros-jazzy-ur-simulation-gz | 2.6.0 | 1 |
| ros-jazzy-mujoco-ros2-control | 0.1.4 | 6 |
| ros-jazzy-ros2-control | 4.50.0 | all |
| ros-jazzy-gz-ros2-control | 1.2.20 | 1, 2, 4, 6 |
| ros-jazzy-ros-gz | 1.0.25 | all sims |
| ros-jazzy-robot-localization | 3.8.4 | 2, 4 |
| ros-jazzy-fields2cover | 2.1.1 | 2 |
| ros-jazzy-behaviortree-cpp | 4.11.0 | 1, 2, 3 |
| ros-jazzy-rmw-zenoh-cpp | 0.2.13 | 4 (optional) |
| ros-jazzy-ros2trace | 8.2.6 | 4 |
| micro-ROS agent | no apt package: Docker image or source build | 4 |

---

## 3. What employers want (2025–2026)

Ranked from a small sample of job postings and recruiter guides. Treat the ranking as directional, not a survey.

1. **Modern C++ (17/20)**, real-time-safe style. Named in nearly every posting.
2. **Core ROS 2:** rclcpp, colcon, tf2, launch, lifecycle.
3. **Nav2** and mobile navigation.
4. **Simulation:** Gazebo or Isaac Sim, plus RViz.
5. **ros2_control and MoveIt 2**, mostly in manipulation roles.
6. **Real-time and embedded control:** PREEMPT_RT, deterministic C++.
7. **Perception and SLAM.**
8. **Docker, CI/CD, testing.**
9. **DDS / middleware / QoS tuning**, with Zenoh rising.
10. **ML deployment, micro-ROS**, mostly in embedded roles. Rust showed up in no posting found.

**You already cover** 1–4. **The gaps** are 5 (ros2_control and MoveIt), 6 (real-time and embedded) and 7 (3D perception).

**Ecosystem news worth knowing:**
- **ROS 2 Lyrical Luth** was released on 2026-05-23. Jazzy stays the LTS your stack targets.
- **rmw_zenoh** became Tier 1 in Kilted (May 2025). Fast DDS stays the default in Lyrical.
- **ros2_control in Lyrical** added new data types, interface-claim modes, `handle_exceptions` and new broadcasters. Jazzy keeps getting backports.
- **MoveIt Pro 10** (PickNik, commercial) requires Jazzy and is built around behavior trees. That matches your BT experience.
- **LeRobot and VLA models** are entering production manipulation (Nomagic, Dexterity). Every report stresses that a classical safety layer is still needed.
- **Open-RMF** is moving to a "next generation" modular design with no firm dates.

**What makes a portfolio project stand out** (practitioner advice, not surveys):
- A 30–60 s demo video.
- A reproducible README that explains the trade-offs.
- Measured results, not just "it works".
- Tests, plus Docker and CI.
- Real hardware where possible.

The most-cited mistakes are "simulation only" and "repackaged tutorial". Two or three deep projects beat many shallow ones.

---

## 4. Project 1 — Bin-picking robot arm

**Pitch:** A UR5e arm with a parallel gripper and a depth camera picks randomly placed parts from a bin and sorts them into a kit tray. It plans with MoveIt Task Constructor, finds grasps from the point cloud, and recovers from failures with a behavior tree. Every claim is backed by a 100-trial benchmark.

**Real-world use:** e-commerce piece picking, depalletizing and machine tending. Boston Dynamics Stretch is one example of this category.

### Architecture

```mermaid
flowchart LR
    subgraph GZ[Gazebo Harmonic]
        ARM[UR5e + gripper]
        CAM[RGB-D camera]
        BIN[Bin + random part spawner]
    end
    CAM -->|/camera/points| PER[perception_node<br/>crop, plane removal, clustering]
    PER -->|/perception/objects| GRASP[grasp_planner_node<br/>antipodal, then GPD/ONNX]
    BT[bt_orchestrator<br/>BehaviorTree.CPP v4] -->|plan_grasps| GRASP
    BT -->|pick_place action| MTC[mtc_server<br/>MoveIt Task Constructor]
    MTC --> MG[move_group]
    MG -->|follow_joint_trajectory| JTC[joint_trajectory_controller]
    MTC -->|gripper_cmd| GC[gripper_action_controller]
    JTC --> ARM
    GC --> ARM
    BT -->|/bench/events| LOG[benchmark_logger<br/>CSV + ground-truth pose check]
```

The behavior tree retries a failed pick in this order: re-perceive, try the next-best grasp, then fall back to a scripted motion. Success is judged from the part's true pose in Gazebo, not from the robot's belief.

### Stack (Jazzy)
- **Arm:** `ur_simulation_gz` 2.6.0 and `ur_description`. Add your own gripper (e.g. Robotiq 2F-85); the UR sim ships without one.
- **Planning:** MoveIt 2.12.4 and moveit_task_constructor 0.1.8 (apt; source branch `ros2`).
- **Control:** ros2_control 4.50 and gz_ros2_control 1.2.20. The demos include a mimic-joint parallel gripper.
- **Perception:** `pcl_ros` 2.6.6, and Open3D 0.20 via pip (Python 3.12 wheels exist).
- **Grasping:** an analytic antipodal sampler first. GPD later; it is ROS 1 only, so you wrap the C++ library yourself, and its README recommends OpenVINO on Intel. GraspNet-baseline needs CUDA ops, so skip it.
- **Orchestration:** BehaviorTree.CPP 4.11.

### Phases

| Phase | Demo | Metric | Weeks |
|---|---|---|---|
| 1. Sim bring-up | Arm, gripper and camera in Gazebo; MoveIt in RViz; scripted single-cube pick | Real-time factor on Iris Xe; 20/20 scripted picks | 2–3 |
| 2. Perception | Object poses overlaid in RViz | Pose error (mm, °) over 100 spawns; node latency | 2 |
| 3. MTC pick and place | Bin-to-tray with analytic grasps | Success over 100 trials; planning time median/p95 | 3–4 |
| 4. BT recovery | Injected failures recovered | % recovered; cycle time per pick | 2 |
| 5. Learned grasps | A/B test against analytic grasps in clutter | Success on 100 trials each; CPU inference ms | 3–4 |
| 6. Kitting and report | Multi-class kitting, video, results table | Picks per hour; reproducible benchmark | 2 |

### Risks
- **Grasping physics in Gazebo:** fingers slip and contacts are unstable.
  - First try high-friction, position-controlled fingers.
  - Fallback: gz-sim's maintained `DetachableJoint` system (example world `detachable_joint.sdf`) attaches the part when the gripper closes. Disclose it in the write-up if you use it.
- **Mimic-joint gripper bugs:** gz_ros2_control has issues #344, #628, #951 and #952 open, and #480 reports gripper success returned before the motion ends. Use a single driven joint if they bite.
- **RAM:** Gazebo, RViz, MoveIt and OpenVINO together are tight on 15 GB. Run Gazebo headless (`-s`) and the camera at 5–10 Hz.
- **No ROS 2 port of GPD:** budget about a week for the wrapper.

### References
- [Birobot](https://github.com/Mostafasaad1/Birobot) is the closest match: Jazzy, Harmonic, MoveIt, MTC, BT.CPP v4 and PCL on a dual UR10e.
- [so101_mtc](https://github.com/PiotrKonopkaRobotyka/so101_mtc) runs MTC on an SO-101 in MuJoCo and reports 49/50 successes. It is a good template for the benchmark format.

### Hardware extension
An SO-101 arm costs about $122 for the follower alone, or about $230 for leader and follower. Add about $50–100 for a camera. Its hobby servos limit repeatability, so report that honestly. It also sets up Project 6.

---

## 5. Project 2 — GPS farm-coverage rover

**Pitch:** An outdoor rover takes a field polygon and plans back-and-forth swaths with headland turns. It fuses GPS, IMU and wheel odometry, follows the pattern with Nav2, avoids obstacles, survives a 30 s GPS dropout, and reports coverage %.

**Real-world use:**
- Carbon Robotics: LaserWeeder and autonomy kits for John Deere tractors.
- Husqvarna Automower EPOS: RTK GPS with virtual boundaries instead of a buried wire.
- Sabanto: tractor autonomy as a service.

### Architecture

```mermaid
flowchart LR
    subgraph GZ[Gazebo Harmonic field world]
        ROVER[Rover: NavSat, IMU, wheel odom, 2D lidar]
    end
    ROVER -->|ros_gz_bridge: /gps /imu /odom| EKF1[ekf_odom<br/>odom to base_link]
    ROVER --> NST[navsat_transform_node]
    EKF1 --> NST
    NST -->|/odometry/gps| EKF2[ekf_map<br/>map to odom]
    HEALTH[gps_health<br/>fix, covariance, innovation] -->|gate GPS on dropout| EKF2
    FIELD[field_planner<br/>lat/lon polygon, fromLL] -->|ComputeCoveragePath| COV[opennav_coverage<br/>Fields2Cover 2.1.1]
    COV -->|nav_msgs/Path| MM[mission_manager BT]
    MM -->|FollowPath| NAV[Nav2 controller<br/>RPP or MPPI + costmaps]
    NAV -->|/cmd_vel| ROVER
    EKF2 --> MET[coverage_metrics<br/>coverage %, overlap %, cross-track error]
```

TF tree: `map → odom → base_link → {gps_link, imu_link, lidar_link}`. Two EKFs is the standard Nav2 GPS layout.

### Stack (Jazzy)
- **Localization:** robot_localization 3.8.4, with `FromLL`/`ToLL`/`SetDatum` services.
- **Navigation:** Nav2 `FollowGPSWaypoints` (action server `follow_gps_waypoints`).
- **Reference demo:** `nav2_gps_waypoint_follower_demo` in navigation2_tutorials, `jazzy` branch. It was ported to new Gazebo in Jan 2026.
- **Coverage:** opennav_coverage, built from source on branch `jazzy-v2` (maintained, last commit 2026-11-26), on Fields2Cover 2.1.1 from apt.
- **Simulation:** Gazebo Harmonic `NavSat` sensor plus `<spherical_coordinates>` in the world. The bridge maps it as `/gps@sensor_msgs/msg/NavSatFix@gz.msgs.NavSat`.
- **World:** no ready Harmonic farm world was found, so plan to build a flat or low-poly field yourself.

### Phases

| Phase | Demo | Metric | Weeks |
|---|---|---|---|
| 1. Field world and rover | Teleop with GPS/IMU bridged | Fix vs ground truth < 0.1 m | 1.5 |
| 2. Dual-EKF fusion | Rover drives a loop | Position RMSE vs ground truth | 2 |
| 3. Coverage planning | Swaths and headlands in RViz | Planned coverage %, overlap % | 1.5 |
| 4. Path following | Full pattern executed | Mean/max cross-track error; coverage % | 2 |
| 5. Obstacles and GPS dropout | Rock in the field; GPS killed for 30 s | Drift (m) during dropout; recovery time | 2 |
| 6. Metrics and write-up | Dashboard and video; optional weed detector | Coverage ≥ 95 %, overlap ≤ 10 % | 1.5 (+2) |

### Risks
- **Coverage turns vs the controller:** Fields2Cover Dubins turns may be tighter than the rover can follow. Smooth the path and test the turn radius early.
- **Yaw at startup:** GPS plus IMU gives a poor initial heading. Configure the heading source carefully.
- **Overlap with your warehouse robot:** it reuses Nav2 and BT. The new content is GNSS fusion, coverage and fault handling.

### Hardware extension
Two ZED-F9P RTK boards (about $500–600), or one board plus a free NTRIP correction service. Add a small skid-steer chassis and a Pi 5. The total is about $850–1,100 (estimate).

---

## 6. Project 3 — Language-command robot agent

**Pitch:** you type or say "bring the red tote from shelf B to dock 2".
- An LLM agent turns the command into a typed task plan.
- A validator checks every plan against an allow-list and the world state, and risky actions wait for your confirmation.
- A behavior tree executes the plan with Nav2.
- A 50-command benchmark measures success rate, latency, unsafe-plan rejection and cost.

It is a new standalone sim, not bolted onto the warehouse robot.

**Real-world use:**
- Boston Dynamics' Spot tour guide used the ChatGPT API, Whisper and BLIP-2. It reported frequent hallucinations and up to 6 s latency.
- Google's Code as Policies recommends bounding the primitives an LLM can call.
- A Field AI job posting asks for on-edge vision-language inference inside behavior trees.

### Architecture

```mermaid
flowchart LR
    MIC[Mic / CLI / web text] --> ASR[asr_node<br/>faster-whisper int8]
    ASR -->|/user/text| AG[agent_node<br/>LLMClient: cloud / local / mock]
    WS[world_state_node<br/>semantic map] -->|/world_state| AG
    AG -->|TaskPlan| VAL[validator_node<br/>schema, allow-list, entities, bounds, risk]
    VAL -->|needs confirmation| UI[confirm UI]
    UI --> VAL
    VAL -->|approved| EX[task_executor<br/>ExecutePlan action, BT]
    FB[deterministic fallback<br/>template grammar] --> EX
    EX -->|NavigateToPose| NAV[Nav2]
    EX -->|PickPlace| PP[pick/place sim action]
    EX -->|/perceive| PERC[perception_node<br/>detector or small VLM]
    EX --> BENCH[benchmark_logger<br/>rosbag2 + CSV]
```

### Stack
- **Agent:** a thin custom agent using the LLM SDK's native tool calling with Pydantic schemas. It is auditable, mockable in CI, and avoids LangChain churn.
- **Related work, not dependencies:**
  - RobotecAI RAI 2.12.4 has first-class Jazzy support, voice, perception and a benchmark package, and added Nav2 workspace-bounds validation.
  - NASA JPL ROSA (`jpl-rosa` 1.0.11) is mainly a ROS introspection assistant.
- **Speech:** faster-whisper `small.en` int8. The README benchmark ran on a desktop i7, so expect a short command to take about 1–2 s on your laptop (extrapolated).
- **Vision:**
  - SmolVLM2-256M with OpenVINO answered in 0.48–0.74 s on a 20-core desktop chip. Expect slower on yours.
  - Larger VLMs on CPU are unverified. Use a cloud VLM as the fallback.
- **Safety backing:** RoboGuard cut attack success from 92.3 % to 2.3 % by checking LLM plans against formal specs. It needs an accurate world model.

### Phases

| Phase | Demo | Metric | Weeks |
|---|---|---|---|
| 1. Sim world, Nav2, typed action API | Scripted "go to dock 2" | 20/20 goals reach the named dock | 2 |
| 2. Agent and validator (text) | Typed command end to end, mock and cloud LLM | ≥ 95 % schema-valid plans on 20 commands | 2 |
| 3. BT executor, confirmation, fallback | Risky action pauses; LLM outage falls back | 100 % of adversarial set rejected or confirmed; fallback ≥ 80 % | 2 |
| 4. World state and perception | "What do you see?" | Answer correctness vs sim ground truth | 2 |
| 5. Speech | Spoken pick-and-deliver | Word error rate; ASR latency < 2 s | 1 |
| 6. 50-command benchmark | Report and video | Success %, p50/p95 latency, failure table, cost/command | 2 |

### Risks
- **Latency** (1–6 s per cloud call): stream feedback to the user and cache prompts.
- **Hallucinated places or objects:** the validator rejects anything not in the world state.
- **Non-determinism:** use temperature 0, record and replay transcripts, and report pass@k.
- **Overlap with warehouse ideas:** keep the world and robot new.
- **Cost:** API spend is roughly $10–30 during development; a mocked LLM makes CI free.

---

## 7. Project 4 — Real ESP32 robot + real-time study

**Pitch:**
- **Robot:** build a small differential-drive robot on an ESP32 and write your own ros2_control hardware interface. The same controllers run in Gazebo through a launch argument that switches between simulation and the real robot.
- **Navigation:** add Nav2 with a lidar on the real robot.
- **Study:** measure control-loop timing variation (jitter) on the stock kernel versus PREEMPT_RT, with LTTng tracing and CPU isolation.
- **Gap filled:** no public ros2_control-plus-micro-ROS example and no Jazzy real-time latency benchmark turned up in the research.

### Architecture

```mermaid
flowchart LR
    subgraph ESP[ESP32 firmware, FreeRTOS / ESP-IDF]
        ENC[PCNT encoder counting + PWM]
        PID[100-200 Hz wheel PID]
        COM[comms task<br/>COBS+CRC serial, or micro-ROS]
        WD[watchdog: stop motors]
    end
    COM <-->|USB-UART baseline| HW
    COM <-.->|micro-ROS UART / WiFi UDP<br/>comparison| AGENT[micro_ros_agent<br/>Docker jazzy] -.-> HW
    subgraph LAPTOP[Laptop, ROS 2 Jazzy]
        HW[DiffBotSystem plugin<br/>SystemInterface read/write]
        CM[controller_manager 100+ Hz]
        DDC[diff_drive_controller + joint_state_broadcaster]
        NAV2[Nav2 + slam_toolbox + RPLIDAR C1]
        TR[ros2_tracing LTTng + cyclictest<br/>stock vs PREEMPT_RT]
    end
    HW --> CM --> DDC
    NAV2 -->|/cmd_vel| DDC
    SIM[gz_ros2_control in Gazebo] -. same controller YAML .- CM
```

### Stack
- **Firmware:** `micro_ros_espidf_component`, `jazzy` branch. It supports ESP32, S2, S3, C3, C6 and P4 on ESP-IDF 5.2–6.0. UDP is the default transport, and UART is selected by config.
  - `micro_ros_arduino` supports only the plain ESP32 Dev Module over USB serial and says it is "not ready for production".
- **Agent:** `microros/micro-ros-agent:jazzy` Docker image. There is no apt package.
- **ros2_control 4.50:**
  - Jazzy adds a new `on_init(HardwareComponentInterfaceParams)` overload; the old signature is deprecated.
  - `read`/`write` take time and period arguments.
  - Reference: `ros2_control_demos` example_2 (DiffBot) on the `jazzy` branch.
  - Josh Newans' `diffdrive_arduino` has no Jazzy branch, so use it only as a reference.
- **Real-time kernel:** on Ubuntu 24.04, `pro attach` then `pro enable realtime-kernel`. Ubuntu Pro is free for personal use on up to 5 machines.
- **Tooling:** `ros2trace` 8.2.6, plus `reference-system` and `ros2-performance` for benchmark design.

### Parts list (estimates where marked)

| Item | Price | Note |
|---|---|---|
| ESP32-S3 DevKitC-1 | $19.95 (Adafruit) | Generic ESP32 boards ~$5–8 (estimate) |
| TB6612FNG motor driver | $14.77 (SparkFun) | Clones ~$2–4 (estimate) |
| 2 × DC gearmotors with quadrature encoders | ~$15–30 (estimate) | JGA25-370 type; Pololu premium ~$33 each |
| Chassis, 2S/3S battery, buck converter, IMU | ~$30–50 (estimate) | MPU6050 or BNO055 |
| RPLIDAR C1 (optional) | $79.99 (Waveshare) | 12 m range, 8–12 Hz |
| **Total** | **~$60–90 without lidar, ~$140–170 with** | Indian shop prices not checked |

You already have Arduino experience, and the ESP32 needs the same skills plus FreeRTOS.

### Phases

| Phase | Demo | Metric | Weeks |
|---|---|---|---|
| 1. Firmware: encoders, PWM, PID | Wheel velocity tracking | Step-response settling time; encoder noise | 2 |
| 2. Serial protocol + hardware interface | Teleop through diff_drive_controller | Actual loop rate, cycle jitter; odometry drift per 5 m square | 2–3 |
| 3. Sim/real parity | One launch arg switches Gazebo and the real robot | Sim vs real odometry error, same YAML | 1–2 |
| 4. micro-ROS transports | UART and WiFi UDP vs serial baseline | Round-trip latency histogram; dropped messages % | 2 |
| 5. Nav2 + lidar | Autonomous goals on the real robot | Goal success rate; final pose error | 2–3 |
| 6. Real-time study | Stock vs PREEMPT_RT, CPU isolation, mlockall, under stress | Loop-period jitter p99/p99.9; cyclictest max | 2–3 |

### Risks
- **WiFi jitter:** micro-ROS over WiFi is non-deterministic. Keep serial as the primary link and label WiFi as a comparison.
- **Real-time kernel:** it may break WiFi or other drivers. Keep the stock kernel as a boot option and test it in week 1.
- **Odometry:** cheap encoders and backlash hurt it. Buy encoded motors and calibrate wheel radius and track width.
- **Scope:** cut Nav2, Zenoh and lidar first.

---

## 8. Project 5 — PX4 inspection drone

**Pitch:** A PX4 x500 quadcopter in Gazebo flies a lawnmower survey over a solar farm from ROS 2 offboard nodes.
- It geotags camera frames and flags panel defects with a CPU model trained on Colab.
- It projects each defect to a GPS position and writes an inspection report.
- It survives injected faults (battery, geofence, link loss).
- Stretch goal: precision landing on an ArUco pad.

**Real-world use:**
- Skydio X10 inspects utilities and bridges. Caltrans claims it saved $100K on one bridge inspection.
- Flyability Elios 3 does confined-space inspection in oil and gas, mining and power.

### Architecture

```mermaid
flowchart LR
    GZ[Gazebo Harmonic headless<br/>x500_mono_cam_down] <--> PX4[PX4 SITL v1.17]
    PX4 <-->|uXRCE-DDS| AG[MicroXRCEAgent v2.4.3<br/>udp4 :8888]
    AG <--> OFF[offboard_controller<br/>arm, takeoff, survey, RTL]
    MP[mission_planner<br/>polygon to lawnmower] -->|/mission/waypoints| OFF
    AG -->|/fmu/out/*| FS[failsafe_monitor<br/>battery, geofence, link]
    FS -->|vehicle_command RTL/land| AG
    GZ -->|ros_gz_bridge /camera/image_raw| CAP[capture_node<br/>geotagged frames]
    AG -->|global position, attitude| CAP
    CAP --> DET[detector<br/>ONNX / OpenVINO CPU]
    DET -->|Detection2DArray| GEO[geo_projection<br/>pixel to lat/lon]
    GEO --> REP[report_generator<br/>HTML/PDF + rosbag2]
```

### Stack
- **PX4:** use v1.17. v1.18.0 came out on 2026-11-24 and is too new.
- **ROS 2:** PX4's docs name Jazzy on Ubuntu 24.04 as the recommended platform. Use Micro-XRCE-DDS-Agent 2.4.3, and `px4_msgs` on the branch matching your firmware (e.g. `release/1.17`).
- **Gazebo:** pin Harmonic. On 24.04, PX4 otherwise uses the newest Gazebo installed.
  - Useful models: `gz_x500_mono_cam_down` (works with the ArUco world for precision landing), `_depth` and `_lidar_down`.
  - `PX4_GZ_STANDALONE=1` and `HEADLESS=1` cut load.
- **Offboard rules:** stream an `OffboardControlMode` heartbeat at 2 Hz or faster before arming; aim for 20–50 Hz. PX4 leaves offboard mode if the stream stops for longer than `COM_OF_LOSS_T`.
- **Advanced:** `px4-ros2-interface-lib` (Auterion) registers ROS 2 flight modes as real PX4 modes, with mode executors.
- **ArduPilot:** its ROS 2 interface (AP_DDS) officially supports only Humble and is "early stage". PX4 is easier on Jazzy.

### Phases

| Phase | Demo | Metric | Weeks |
|---|---|---|---|
| 1. SITL, agent, offboard hover | Takeoff, hover, land | Hover RMSE; setpoint-rate jitter | 2 |
| 2. Survey | Lawnmower over a polygon | Waypoint error (m); coverage % | 2 |
| 3. Camera + geotags | Geotagged frames | Geotag error vs truth; frame drop % | 1.5 |
| 4. Detection + projection | Defects on a map | Precision/recall, CPU ms/frame; location error (m) | 3–4 |
| 5. Failsafes + fault injection | Battery drop, geofence breach, agent kill | Mission success % over N runs | 2 |
| 6. Report + stretch | ArUco precision landing or 2 drones | Landing error (cm) | 2–3 |

### Risks
- **Graphics load:** the camera sim on Iris Xe is untested. A forum report traced a 5 % real-time factor to high-poly meshes, not the GPU. Use a simple world, a 640×480 camera at 5–10 Hz and headless mode, and test this in week 1.
- **Version drift:** pin the PX4 tag, `px4_msgs` branch and agent version together. The message translation node is experimental.
- **Sim-to-real gap for defects:** train on real public solar-defect data and report the gap honestly.

### Hardware extension
The Holybro X500 V2 dev kit costs from $609 and was sold out when checked. A complete setup is about $700–1,000 (estimate). Real flight also needs a safe test site and, depending on your country, drone registration.

---

## 9. Project 6 — Arm that learns from demonstrations

**Pitch:**
1. Teleoperate a simulated SO-101 arm to record 50–200 pick-and-place demonstrations with rosbag2.
2. Convert them to a LeRobot dataset.
3. Train an ACT policy on Colab.
4. Run it on the CPU inside a ROS 2 node.
5. Compare it against a scripted MoveIt baseline, plus an ablation on demo count.

**Real-world use:** Nomagic reports its VLA halved robot-caused interventions in warehouse picking. Their chief scientist notes ~80 % accuracy is useless in a warehouse, and a classical software harness still catches errors. That is exactly the gap a measured comparison shows.

### Architecture

```mermaid
flowchart LR
    TEL[Teleop: leader arm / gamepad / keyboard] -->|joint commands| RC[ros2_control]
    subgraph SIM[MuJoCo via mujoco_ros2_control]
        ARM[SO-101 + 2 cameras]
    end
    RC --> ARM
    ARM -->|images + /joint_states| REC[episode recorder<br/>rosbag2 per episode]
    REC --> CONV[converter<br/>bag to LeRobot v3 dataset]
    CONV --> COLAB[Colab: lerobot-train ACT<br/>then Diffusion / SmolVLA]
    COLAB --> CKPT[checkpoint, optional ONNX]
    CKPT --> POL[policy_node, Python 3.12<br/>chunked ACT, 15-30 Hz]
    ARM --> POL
    POL --> RC
    EVAL[eval harness<br/>reset service, random poses,<br/>success from sim state] --> POL
    BASE[MoveIt scripted baseline] --> RC
```

### Stack
- **LeRobot:** 0.7.1 now requires Python ≥ 3.12, the same as Jazzy, so the old 3.10 mismatch is gone.
  - Datasets use format v3.0; call `finalize()` before uploading.
  - Policies: ACT, Diffusion, SmolVLA and Pi0.
- **Simulator:** `mujoco_ros2_control` 0.1.4 from apt. It is the official ros-controls package, with RGB-D cameras, headless mode, a sim speed factor and step/reset services.
  - Its URDF-to-MJCF converter is "highly experimental".
  - MuJoCo is likely better than Gazebo for grasp contacts. Do a one-day spike on both.
- **Bridges:**
  - `lerobot-ros` (ycheng517) is tested on Jazzy and Python 3.12, with ros2_control and MoveIt Servo.
  - `rosetta` has the cleanest design, but is tested only on Lyrical and needs lerobot < 0.6.2. Borrow its ideas and write your own thin bridge.
- **Export:** LeRobot has no built-in ONNX export (issue #3146), but `torch.onnx.export` reportedly works for ACT.

### Phases

| Phase | Demo | Metric | Weeks |
|---|---|---|---|
| 1. Sim + scripted baseline | MoveIt pick-and-place on SO-101 | ≥ 90 % over 50 trials | 2–3 |
| 2. Teleop + recording | 50 demos recorded | Bags round-trip cleanly | 1–2 |
| 3. Dataset converter | Dataset loads and replays in LeRobot | Visual replay check | 1–2 |
| 4. ACT training | Loss curve; offline rollouts | Success over 30 rollouts | 2 |
| 5. ROS policy node on CPU | Policy drives the sim arm | Inference Hz, p95 latency; success over 50 trials vs baseline | 2–3 |
| 6. Ablation + stretch | 25/50/100/200 demos; Diffusion/SmolVLA; real arm | Success vs demo count | 2–3 |

### Risks
- **Looks like a toy if sim-only:** use domain randomization, the baseline comparison and the ablation, and publish the dataset. A real SO-101 is the strongest fix.
- **CPU speed:** no published CPU latency exists for ACT, Diffusion or SmolVLA. ACT with action chunking is plausible at 15–30 Hz but must be measured. Diffusion and SmolVLA on CPU are risky.
- **Data collection effort:** 100 demos take about 1–2 h with a leader arm, and longer with a keyboard.

### Hardware extension
The Seeed SO-ARM101 assembled kit (leader, follower and one USB camera) costs $299. The unassembled bundle is about $297.

---

## 10. Also considered, ranked lower

- **3D LiDAR SLAM benchmark:** KISS-ICP, FAST-LIO2 and RTAB-Map scored against ground truth with `evo`.
  - **Why lower:** solid, but better as one phase inside Project 2 or 4. Jazzy builds of KISS-ICP and FAST-LIO2 are unverified.
- **Self-driving car stack:** Ackermann steering, Smac Hybrid-A* and lane following.
  - **Why lower:** reinforcement learning in Gazebo is slow, and Autoware's full Jazzy support is unconfirmed.
- **Autonomous surface boat:** VRX has a Jazzy branch.
  - **Why lower:** Gazebo wave simulation fails to build on Harmonic, and it sits too close to your work domain.
- **Quadruped:** CHAMP and Go2 community repos.
  - **Why lower:** weeks of gait tuning, and every repo relies on a single maintainer.
- **Open-RMF facility integration:**
  - **Why lower:** heavy, the roadmap is changing, and the community is thin. Better as an add-on to a fleet manager.
- **Multi-robot over rmw_zenoh with network chaos tests:**
  - **Why lower:** strong for middleware roles, and best as an extension of your warehouse fleet manager rather than a new project.

---

## 11. Recommendation

Pick by the job you want next:

| If you want… | Pick | Why |
|---|---|---|
| Manipulation / industrial automation | **1. Bin-picking arm** | Fills the biggest gap (MoveIt, ros2_control, 3D perception) with measurable results; Project 6 can reuse the same arm later |
| The broadest hiring signal, with real hardware | **4. ESP32 + real-time** | The only option covering C++ drivers, embedded, real-time Linux and real hardware together; the cheapest hardware too |
| A quick, low-risk win | **2. GPS coverage rover** | ~10 weeks, all parts on apt, a clear step beyond indoor navigation |
| AI robotics / embodied AI | **3. Language agent** or **6. Imitation learning** | 3 is lower risk; 6 is more novel but CPU inference and sim realism are open questions |
| Drones / defence | **5. PX4 drone** | Officially supported on Jazzy; heaviest sim load |

**My pick is Project 1, with the SO-101 hardware extension.**
- It closes your biggest skill gap.
- It reuses your behavior-tree and controller experience.
- It produces a benchmark table recruiters can read in seconds.
- The real arm answers the "simulation only" criticism and leads naturally into Project 6.

If you'd rather buy hardware now, Project 4 is a close second.

**Next step once you choose:**
1. A one-day performance spike: does the chosen sim run at a usable real-time factor on Iris Xe?
2. A `docs/PROJECT_PLAN.md` with phases, decisions and a repo layout, in the same style as warehouse_ws.

---

## 12. Sources

Pages actually opened by the research agents.

**Industry and ecosystem**
- [Open Robotics: Kilted Kaiju release](https://www.openrobotics.org/blog/2025/5/23/ros-2-kilted-kaiju-released)
- [ROS 2 Lyrical Luth released](https://discourse.openrobotics.org/t/ros-2-lyrical-luth-released/55021)
- [Lyrical and Fast DDS as default](https://discourse.openrobotics.org/t/ros-2-lyrical-luth-and-11-years-of-fast-dds-as-ros-2-default-middleware/55062)
- [ros2_control in Lyrical: what's new](https://discourse.openrobotics.org/t/ros2-control-in-lyrical-luth-whats-new/59593)
- [Next-generation Open-RMF roadmap](https://discourse.openrobotics.org/t/next-generation-open-rmf-roadmap/53820)
- [MoveIt Pro 10.0 release notes](https://docs.picknik.ai/release-notes/2026/09/01/10.0.0/)
- [Makai Ocean job posting](https://discourse.openrobotics.org/t/robotics-software-engineer-makai-ocean-engineering/43617)
- [Open Navigation hiring post](https://discourse.openrobotics.org/t/open-navigation-hiring-robotics-engineer-to-support-nav2-ros-2-mobile-robotics-partners/51414)
- [Direct Recruiters: top robotics skills](https://directrecruiters.com/dri-recruiter-insights/top-skills-robotics-companies-are-hiring-for-right-now/)

**Project 1 — Bin-picking arm**
- [moveit_task_constructor](https://github.com/moveit/moveit_task_constructor)
- [gz_ros2_control docs (Jazzy)](https://control.ros.org/jazzy/doc/gz_ros2_control/doc/index.html)
- [UR ROS 2 Gazebo simulation](https://github.com/UniversalRobots/Universal_Robots_ROS2_GZ_Simulation)
- [gz-sim DetachableJoint](https://github.com/gazebosim/gz-sim/blob/gz-sim8/src/systems/detachable_joint/DetachableJoint.hh)
- [BehaviorTree.CPP](https://github.com/BehaviorTree/BehaviorTree.CPP)
- [GPD](https://github.com/atenpas/gpd)
- [graspnet-baseline](https://github.com/graspnet/graspnet-baseline)
- [Open3D on PyPI](https://pypi.org/project/open3d/)
- [rosdistro Jazzy distribution.yaml](https://raw.githubusercontent.com/ros/rosdistro/master/jazzy/distribution.yaml)
- [Birobot](https://github.com/Mostafasaad1/Birobot)
- [so101_mtc](https://github.com/PiotrKonopkaRobotyka/so101_mtc)
- [SO-ARM100 / SO-101](https://github.com/TheRobotStudio/SO-ARM100)

**Project 2 — GPS coverage rover**
- [robot_localization on ROS Index](https://index.ros.org/p/robot_localization/)
- [fields2cover on ROS Index](https://index.ros.org/p/fields2cover/)
- [opennav_coverage, jazzy-v2 branch](https://github.com/open-navigation/opennav_coverage/tree/jazzy-v2)
- [Fields2Cover](https://github.com/Fields2Cover/Fields2Cover)
- [Nav2 GPS waypoint follower demo (Jazzy)](https://github.com/ros-navigation/navigation2_tutorials/tree/jazzy/nav2_gps_waypoint_follower_demo)
- [FollowGPSWaypoints action](https://api.nav2.org/actions/jazzy/followgpswaypoints.html)
- [Gazebo spherical coordinates](https://gazebosim.org/api/sim/8/spherical_coordinates.html)
- [ros_gz_bridge README](https://github.com/gazebosim/ros_gz/blob/jazzy/ros_gz_bridge/README.md)
- [Carbon Robotics](https://www.carbonrobotics.com/)
- [Husqvarna robotic mowers](https://www.husqvarna.com/us/robotic-lawn-mowers/)
- [Sabanto robotics engineer posting](https://jobs.dcvc.com/companies/sabanto/jobs/81720624-robotics-engineer)
- [hexafarms senior robotics engineer posting](https://careers.speedinvest.com/companies/hexafarms/jobs/85308080-senior-robotics-engineer-autonomy)

**Project 3 — Language agent**
- [RobotecAI RAI](https://github.com/RobotecAI/rai)
- [RAI paper (arXiv 2505.07532)](https://arxiv.org/abs/2505.07532)
- [NASA JPL ROSA](https://github.com/nasa-jpl/rosa)
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- [Hugging Face: OpenVINO VLM blog](https://huggingface.co/blog/openvino-vlm)
- [RoboGuard (arXiv 2503.07885)](https://ar5iv.labs.arxiv.org/html/2503.07885)
- [Google: Code as Policies](https://research.google/blog/robots-that-write-their-own-code/)
- [Boston Dynamics: Robots that can chat](https://bostondynamics.com/blog/robots-that-can-chat/)
- [Field AI job posting](https://jobs.lever.co/field-ai/d2ddbe50-e1ab-4724-8ca2-467f80e00b1f)

**Project 4 — ESP32 + real-time**
- [micro_ros_espidf_component README (jazzy)](https://raw.githubusercontent.com/micro-ROS/micro_ros_espidf_component/jazzy/README.md)
- [micro_ros_arduino](https://github.com/micro-ROS/micro_ros_arduino)
- [micro-ROS Agent](https://github.com/micro-ROS/micro-ROS-Agent)
- [Writing a new hardware component (Jazzy)](https://control.ros.org/jazzy/doc/ros2_control/hardware_interface/doc/writing_new_hardware_component.html)
- [ros2_control_demos example_2](https://raw.githubusercontent.com/ros-controls/ros2_control_demos/jazzy/example_2/README.md)
- [diffdrive_arduino](https://github.com/joshnewans/diffdrive_arduino)
- [Enable Real-time Ubuntu](https://ubuntu.com/real-time/docs/latest/how-to/enable-real-time-ubuntu/)
- [ros2_tracing README (jazzy)](https://raw.githubusercontent.com/ros2/ros2_tracing/jazzy/README.md)
- [reference-system](https://raw.githubusercontent.com/ros-realtime/reference-system/main/README.md)
- [Adafruit ESP32-S3 DevKitC-1](https://www.adafruit.com/product/5364)
- [SparkFun TB6612FNG](https://www.sparkfun.com/products/14451)
- [Pololu 100:1 gearmotor](https://www.pololu.com/product/3490)
- [Waveshare RPLIDAR C1](https://www.waveshare.com/rplidar-c1.htm)

**Project 5 — PX4 drone**
- [PX4 ROS 2 user guide](https://docs.px4.io/main/en/ros2/user_guide)
- [PX4 Gazebo simulation](https://docs.px4.io/main/en/sim_gazebo_gz/)
- [PX4 Gazebo vehicles](https://docs.px4.io/main/en/sim_gazebo_gz/vehicles)
- [PX4 uXRCE-DDS middleware](https://docs.px4.io/main/en/middleware/uxrce_dds)
- [PX4 offboard mode](https://docs.px4.io/main/en/flight_modes/offboard)
- [PX4 releases](https://github.com/PX4/PX4-Autopilot/releases)
- [px4_msgs](https://github.com/PX4/px4_msgs)
- [px4-ros2-interface-lib](https://github.com/Auterion/px4-ros2-interface-lib)
- [ArduPilot ROS 2 docs](https://ardupilot.org/dev/docs/ros2.html)
- [Forum: slow real-time factor in Gazebo Harmonic](https://discuss.ardupilot.org/t/gazebo-harmonic-slow-real-time-factor-on-baylands-world/125284)
- [PX4 + ROS hiring post](https://discuss.px4.io/t/hiring-senior-robotics-engineer-px4-and-ros-integration-for-vtol-delivery-drone/40248)
- [Skydio](https://www.skydio.com/)
- [Flyability](https://www.flyability.com/)
- [Holybro X500 kits](https://holybro.com/collections/x500-kits)

**Project 6 — Imitation learning**
- [LeRobot](https://github.com/huggingface/lerobot)
- [LeRobot pyproject.toml](https://raw.githubusercontent.com/huggingface/lerobot/main/pyproject.toml)
- [LeRobot ONNX export issue #3146](https://github.com/huggingface/lerobot/issues/3146)
- [rosetta](https://github.com/iblnkn/rosetta)
- [lerobot-ros README](https://raw.githubusercontent.com/ycheng517/lerobot-ros/main/README.md)
- [mujoco_ros2_control docs (Jazzy)](https://control.ros.org/jazzy/doc/mujoco_ros2_control/doc/index.html)
- [ACT paper (arXiv 2304.13705)](https://arxiv.org/abs/2304.13705)
- [SmolVLA paper (arXiv 2506.01844)](https://arxiv.org/abs/2506.01844)
- [Seeed SO-ARM101 assembled kit](https://www.seeedstudio.com/SO-ARM-101-Assembled-Kit-Pro-p-6691.html)
- [Fortune: Nomagic's warehouse AI](https://fortune.com/2026/07/08/nomagics-new-ai-lab-headed-by-former-google-deepmind-researcher-claims-success-in-early-deployment-of-ai-brain-for-warehouse-robots/)

**Not verified anywhere:**
- Gazebo rendering speed on Iris Xe.
- CPU latency of ACT, Diffusion and SmolVLA.
- Indian (INR) part prices.
- Effort estimates.
