<div align="center">

# Autonomous Warehouse Fleet

**Two TurtleBot3 Waffle robots delivering warehouse orders concurrently, with nearest-robot dispatch, independent Nav2 stacks, zone reservation, and a browser dispatch dashboard.**

![Ubuntu](https://img.shields.io/badge/Ubuntu-24.04-E95420?logo=ubuntu&logoColor=white)
![ROS 2](https://img.shields.io/badge/ROS_2-Jazzy-22314E?logo=ros&logoColor=white)
![Gazebo](https://img.shields.io/badge/Gazebo-Harmonic-F58113)
![Nav2](https://img.shields.io/badge/Nav2-Navigation2-0A7BBB)
![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Dashboard-000000?logo=flask&logoColor=white)
![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)

![Autonomous warehouse fleet demo (2 min 23 s)](media/warehouse-demo.gif)

</div>

---

## Table of Contents

- [Overview](#overview)
- [Key Features](#key-features)
- [Tech Stack](#tech-stack)
- [Screenshots](#screenshots)
- [System Architecture](#system-architecture)
- [How It Works](#how-it-works)
  - [Startup](#1-startup)
  - [Dispatch Policy](#2-dispatch-policy)
  - [Mission Lifecycle](#3-mission-lifecycle)
  - [Dashboard and Reporting](#4-dashboard-and-reporting)
  - [Cross-Aisle Reservation](#5-cross-aisle-reservation)
  - [Navigation Deadline](#6-navigation-deadline)
- [Verified Results](#verified-results)
- [Getting Started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Build](#build)
  - [Launch](#launch)
- [Usage](#usage)
  - [Dashboard](#dashboard)
  - [Demo Script](#demo-script)
  - [ROS Interface](#ros-interface)
  - [Stopping and Resetting](#stopping-and-resetting)
- [Reproducing the Evidence](#reproducing-the-evidence)
- [Configuration](#configuration)
- [Project Layout](#project-layout)
- [Scope and Limitations](#scope-and-limitations)
- [Credits](#credits)
- [License](#license)

---

## Overview

Autonomous Warehouse Fleet is a simulated multi-robot order-fulfilment system. Two TurtleBot3 Waffle robots pick up and deliver orders concurrently inside a Gazebo warehouse. A fleet coordinator assigns each job to the available robot closest to the pickup station. Every robot runs its own LiDAR, localization, and navigation stack, namespaced under `/robot1` and `/robot2`. An operator submits jobs and monitors their progress from a browser.

The project demonstrates, with recorded and reproducible evidence:

- concurrent delivery by two independently navigating robots,
- deterministic, priority-aware, nearest-robot job assignment,
- mutual exclusion of a shared cross-aisle through a reservation mechanism,
- deadline-based cancellation with explicit failure reporting.

## Key Features

| Area | Capability |
| --- | --- |
| **Fleet dispatch** | Orders are sorted by priority and assigned to the nearest available robot. Ties are broken deterministically. |
| **Independent autonomy** | Each robot runs its own LiDAR, AMCL localization, and Nav2 stack under its own namespace. |
| **Shared environment** | A single launch brings up the warehouse world, shared map, and shared simulation clock. |
| **Mission execution** | Navigate to pickup, simulated loading, navigate to drop-off, simulated unloading. Completion is recorded only after both Nav2 goals succeed and unloading finishes. |
| **Traffic management** | An optional reservation serializes the two configured drop-off legs through the cross-aisle. |
| **Fault handling** | A navigation deadline cancels the goal and records an explicit `FAILED` result with a timeout reason. |
| **Operator interface** | A browser dashboard for order entry, per-robot current job, and most recent outcome. |
| **Traceability** | Mission events and CSV results use simulation time. Verification scripts write evidence to `evidence/`. |

## Tech Stack

| Layer | Technology |
| --- | --- |
| Operating system | Ubuntu 24.04 |
| Middleware | ROS 2 Jazzy |
| Simulator | Gazebo Harmonic |
| Navigation | Nav2 (AMCL localization, Nav2 goals) |
| Robot model | ROBOTIS TurtleBot3 Waffle (via `nav2_minimal_tb3_sim`) |
| Fleet logic | Python |
| Dashboard | Flask |
| Build tooling | Colcon, rosdep |

## Screenshots

| Gazebo warehouse | RViz map and LiDAR |
| --- | --- |
| ![Warehouse with shelving, marked stations, and robots](media/gazebo.png) | ![RViz showing the occupancy map and both robots' laser scans](media/rviz.png) |

| Dispatch dashboard |
| --- |
| ![Dispatch dashboard showing order entry and completed deliveries](media/dashboard.png) |

## System Architecture

```mermaid
flowchart LR
    OP([Operator]) -->|submit orders / view status| DASH[Dashboard<br/>Flask]
    OP -->|ros2 service call| SUB
    DASH --> SUB[/fleet/submit/]
    SUB --> FLEET[Fleet Coordinator<br/>fleet.py]
    FLEET -->|status| STAT[/fleet/status/]
    STAT --> DASH

    FLEET -->|Nav2 goals| N1[Nav2 stack<br/>/robot1]
    FLEET -->|Nav2 goals| N2[Nav2 stack<br/>/robot2]

    N1 --> R1[TurtleBot3 Waffle 1<br/>LiDAR + AMCL]
    N2 --> R2[TurtleBot3 Waffle 2<br/>LiDAR + AMCL]

    R1 --- GZ[(Gazebo Harmonic<br/>Warehouse World)]
    R2 --- GZ
    MAP[Shared occupancy map] --> N1
    MAP --> N2
    CLK[Shared simulation clock] -.-> FLEET
    CLK -.-> N1
    CLK -.-> N2
```

**Design notes**

- **Per-robot isolation:** each robot has its own navigation stack under a dedicated namespace, so a fault in one stack does not share state with the other.
- **Single source of truth:** the world and the occupancy map share the same geometry, and all components use the same simulation clock.
- **Centralized coordination:** assignment, reservations, and mission reporting live in one node, `fleet.py`.

## How It Works

### 1. Startup

One launch starts the warehouse, the shared map and simulation clock, and the independent navigation stacks under `/robot1` and `/robot2`. AMCL initializes from the spawn poses configured in the scenario file.

### 2. Dispatch Policy

The fleet coordinator applies the following rules, in order:

1. Queued orders are sorted by **priority**.
2. Orders with equal priority follow **submission order**.
3. Each order is assigned to the **nearest available robot**.
4. Equal distances are resolved by **robot name**.

The same inputs therefore always produce the same assignment.

### 3. Mission Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Assigned: nearest available robot
    Assigned --> NavigatingToPickup
    NavigatingToPickup --> Loading: Nav2 goal succeeded
    Loading --> NavigatingToDropoff: load pause complete
    NavigatingToDropoff --> Unloading: Nav2 goal succeeded
    Unloading --> Completed: unload pause complete
    NavigatingToPickup --> Failed: deadline exceeded
    NavigatingToDropoff --> Failed: deadline exceeded
    Completed --> [*]
    Failed --> [*]
```

A mission is recorded as complete **only after both Nav2 goals succeed and unloading finishes**. Loading and unloading are timed pauses that simulate handling.

### 4. Dashboard and Reporting

The dashboard displays each robot's current job and its most recent outcome. Mission events and CSV results use **simulation time**, so results are independent of wall-clock speed.

### 5. Cross-Aisle Reservation

An optional reservation serializes the two configured drop-off legs through the cross-aisle. A robot **waits at pickup** while the zone is held and proceeds once the reservation is released.

### 6. Navigation Deadline

A navigation deadline triggers goal cancellation and an explicit failure result, so a stalled or unreachable goal never leaves a mission silently pending.

## Verified Results

All results below come from simulation. Times are simulation seconds.

| Scenario | Observed result | Evidence |
| --- | --- | --- |
| **Concurrent delivery** | Both orders completed in the same run. Robot 1 took 19.996 s and robot 2 took 19.792 s. All four navigation goals succeeded. Minimum center separation across 285 Gazebo pose samples was 2.941 m. | [Missions](evidence/baseline/run/missions.csv) · [Check](evidence/baseline/check.txt) |
| **Cross-aisle contention** | Robot 2 waited 14.0 s, resumed after the reservation was released, and completed delivery. | [Events](evidence/contention/run/events.jsonl) · [Check](evidence/contention/check.txt) |
| **Navigation timeout** | Both goals were canceled after an intentionally short deadline. Both orders recorded `FAILED` with a timeout reason. | [Missions](evidence/timeout/run/missions.csv) · [Check](evidence/timeout/check.txt) |

## Getting Started

### Prerequisites

| Requirement | Notes |
| --- | --- |
| Ubuntu 24.04 | Tested platform |
| ROS 2 Jazzy | Installed at `/opt/ros/jazzy` |
| Gazebo Harmonic | Including the Python bindings `gz.transport13` and `gz.msgs10` (needed only by the pose recorder in verification runs) |
| Colcon | Workspace build tool |
| rosdep | Dependency resolution |

### Build

From the root of a clone of this repository:

```bash
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
source install/setup.bash
```

### Launch

```bash
ros2 launch warehouse_fleet warehouse.launch.py gui:=true rviz:=true
```

| Argument | Description |
| --- | --- |
| `gui:=true` | Open the Gazebo GUI |
| `rviz:=true` | Open RViz with the occupancy map and both robots' laser scans |

## Usage

### Dashboard

When the fleet is ready, open the [local dashboard](http://127.0.0.1:5050/) at `http://127.0.0.1:5050/`. Choose a pickup station, a drop-off station, and a priority, then submit the order. The dashboard shows each robot's state, current order, and latest outcome.

### Demo Script

To submit both baseline orders from a second terminal in the repository:

```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 run warehouse_fleet demo.py
```

### ROS Interface

To submit a single order through ROS and follow fleet status:

```bash
ros2 service call /fleet/submit warehouse_fleet/srv/SubmitOrder \
  "{pickup: P1, dropoff: D1, priority: 5}"
ros2 topic echo /fleet/status
```

| Interface | Type | Purpose |
| --- | --- | --- |
| `/fleet/submit` | `warehouse_fleet/srv/SubmitOrder` | Submit an order with `pickup`, `dropoff`, and `priority` |
| `/fleet/status` | Topic | Fleet and mission status |

### Stopping and Resetting

Press `Ctrl+C` in the launch terminal to stop. Relaunch to reset both the simulation and the fleet.

## Reproducing the Evidence

Each verification scenario launches a **fresh simulation** and writes its results under `evidence/`. Stop any interactive launch first, then run from the sourced repository:

```bash
tools/run_check.sh baseline
tools/run_check.sh contention
tools/run_check.sh timeout
```

| Scenario | Command | Output directory |
| --- | --- | --- |
| Concurrent delivery | `tools/run_check.sh baseline` | `evidence/baseline/` |
| Cross-aisle contention | `tools/run_check.sh contention` | `evidence/contention/` |
| Navigation timeout | `tools/run_check.sh timeout` | `evidence/timeout/` |

Each output directory contains the run artifacts (`missions.csv` or `events.jsonl`) and a `check.txt` with the pass/fail assessment.

## Configuration

The scenario is defined in [`src/warehouse_fleet/config/scenario.yaml`](src/warehouse_fleet/config/scenario.yaml). It holds:

- station definitions (pickup and drop-off locations),
- robot spawn poses (used to initialize AMCL),
- timing parameters (loading and unloading durations).

Nav2 and RViz settings are adapted from `nav2_bringup`.

## Project Layout

```text
.
├── src/warehouse_fleet/
│   ├── launch/            # Launch files: simulation and navigation stacks
│   ├── config/
│   │   └── scenario.yaml  # Stations, spawn poses, timing
│   ├── worlds/            # Gazebo warehouse world
│   ├── maps/              # Occupancy map (same geometry as the world)
│   └── scripts/
│       ├── fleet.py       # Assignment, reservations, mission reporting
│       ├── dashboard.py   # Browser interface
│       └── demo.py        # Baseline demo orders
├── tools/
│   └── run_check.sh       # Headless verification runner
├── evidence/              # Recorded results: baseline, contention, timeout
├── media/                 # README images and demo animation
└── LICENSE                # Apache 2.0
```

- [Launch and configuration](src/warehouse_fleet/launch/) start the simulation and navigation stacks.
- [World](src/warehouse_fleet/worlds/) and [occupancy map](src/warehouse_fleet/maps/) share the same geometry.
- [Fleet coordinator](src/warehouse_fleet/scripts/fleet.py) handles assignment, reservations, and mission reporting.
- [Dashboard](src/warehouse_fleet/scripts/dashboard.py) provides the browser interface.
- [Verification tools](tools/) and [recorded evidence](evidence/) document the tested behavior.

## Scope and Limitations

This project is a simulation, and its claims are limited to what the recorded evidence shows.

- **Simulation only.** All evidence comes from Gazebo; no physical robots were used.
- **Simulated handling.** Loading and unloading are timed pauses, not physical manipulation.
- **Reservation coverage.** The reservation test covers the configured routes (the two configured drop-off legs through the cross-aisle), not arbitrary paths.
- **Fleet size.** The verified configuration is two robots.

## Credits

The installed Navigation2 `nav2_minimal_tb3_sim` package supplies the ROBOTIS TurtleBot3 Waffle model and meshes. Nav2 and RViz settings are adapted from `nav2_bringup`. Both upstream packages declare Apache 2.0 licensing.

## License

This project is licensed under the [Apache License 2.0](LICENSE).
