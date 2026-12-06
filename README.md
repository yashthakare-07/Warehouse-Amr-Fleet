# Autonomous Warehouse Fleet

Two TurtleBot3 Waffle robots pick up and deliver orders concurrently in a simulated warehouse. The fleet assigns each job to the available robot closest to pickup. Each robot uses its own LiDAR, localization, and navigation stack. An operator can submit jobs and watch their progress from a browser.

**Stack** · Ubuntu 24.04 · ROS 2 Jazzy · Gazebo Harmonic · Nav2 · Python · Flask

[Watch the 2 min 23 sec demo](media/warehouse-demo.mp4)

| Gazebo warehouse | RViz map and LiDAR |
| --- | --- |
| ![Warehouse with shelving, marked stations, and robots](media/gazebo.png) | ![RViz showing the occupancy map and both robots' laser scans](media/rviz.png) |

![Dispatch dashboard showing order entry and completed deliveries](media/dashboard.png)

## How it works

1. One launch starts the warehouse, shared map and simulation clock, and independent navigation stacks under `/robot1` and `/robot2`. AMCL initializes from the configured spawn poses.
2. The fleet sorts queued orders by priority and assigns each to the nearest available robot. Equal priorities follow submission order. Equal distances use the robot name.
3. The robot navigates to pickup, pauses to simulate loading, navigates to drop-off, and pauses to simulate unloading. The fleet records completion only after both Nav2 goals succeed and unloading finishes.
4. The dashboard displays each robot’s current job and most recent outcome. Mission events and CSV results use simulation time.

An optional reservation serializes the two configured drop-off legs through the cross-aisle. A robot waits at pickup while the zone is held. A navigation deadline triggers cancellation and an explicit failure result.

## Verified results

| Scenario | Observed result | Evidence |
| --- | --- | --- |
| Concurrent delivery | Both orders completed in the same run. Robot 1 took 19.996 s and robot 2 took 19.792 s. All four navigation goals succeeded. Minimum center separation across 285 Gazebo pose samples was 2.941 m. | [Missions](evidence/baseline/run/missions.csv) · [Check](evidence/baseline/check.txt) |
| Cross-aisle contention | Robot 2 waited 14.0 s, resumed after the reservation was released, and completed delivery. | [Events](evidence/contention/run/events.jsonl) · [Check](evidence/contention/check.txt) |
| Navigation timeout | Both goals were canceled after an intentionally short deadline. Both orders recorded `FAILED` with a timeout reason. | [Missions](evidence/timeout/run/missions.csv) · [Check](evidence/timeout/check.txt) |

Times are simulation seconds. Loading and unloading are timed operations. The reservation test covers the configured routes, and the evidence comes from simulation.

## Run locally

On Ubuntu 24.04 with ROS 2 Jazzy, Gazebo Harmonic, Colcon, and rosdep installed, open a terminal in a clone of this repository:

```bash
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
source install/setup.bash
ros2 launch warehouse_fleet warehouse.launch.py gui:=true rviz:=true
```

Open the [local dashboard](http://127.0.0.1:5050/) when the fleet is ready, or submit both baseline orders from another terminal in the repository:

```bash
source /opt/ros/jazzy/setup.bash
source install/setup.bash
ros2 run warehouse_fleet demo.py
```

To submit a single order through ROS:

```bash
ros2 service call /fleet/submit warehouse_fleet/srv/SubmitOrder \
  "{pickup: P1, dropoff: D1, priority: 5}"
ros2 topic echo /fleet/status
```

Press Ctrl+C in the launch terminal to stop. Relaunch to reset the simulation and fleet. For headless verification, stop the interactive launch, then run any of the following from the sourced repository:

```bash
tools/run_check.sh baseline
tools/run_check.sh contention
tools/run_check.sh timeout
```

The scripts launch a fresh simulation and write results under `evidence/`. The pose recorder uses the Gazebo Harmonic Python bindings `gz.transport13` and `gz.msgs10` from the Gazebo installation.

## Project layout

- [Launch and configuration](src/warehouse_fleet/launch/) start the simulation and navigation stacks. [Scenario YAML](src/warehouse_fleet/config/scenario.yaml) defines stations, spawn poses, and timing.
- [World](src/warehouse_fleet/worlds/) and [occupancy map](src/warehouse_fleet/maps/) share the same geometry.
- [Fleet coordinator](src/warehouse_fleet/scripts/fleet.py) handles assignment, reservations, and mission reporting. [Dashboard](src/warehouse_fleet/scripts/dashboard.py) provides the browser interface.
- [Verification tools](tools/) and [recorded evidence](evidence/) document the tested behavior.

## Credits and license

The installed Navigation2 `nav2_minimal_tb3_sim` package supplies the ROBOTIS TurtleBot3 Waffle model and meshes. Nav2 and RViz settings are adapted from `nav2_bringup`. Both upstream packages declare Apache 2.0 licensing. The warehouse fleet project uses [Apache 2.0](LICENSE).
