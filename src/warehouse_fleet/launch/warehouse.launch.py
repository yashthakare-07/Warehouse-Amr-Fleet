from pathlib import Path
import os
import tempfile
import xml.etree.ElementTree as ET

from ament_index_python.packages import get_package_share_directory as share
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    TimerAction,
    OpaqueFunction,
    RegisterEventHandler,
)
from launch.event_handlers import OnShutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
import shutil
import yaml


def setup(context):
    value = lambda name: LaunchConfiguration(name).perform(context)
    pkg = Path(share("warehouse_fleet"))
    tb = Path(share("nav2_minimal_tb3_sim"))
    temp = Path(tempfile.mkdtemp(prefix="warehouse-"))
    scenario = yaml.safe_load((pkg / "config/scenario.yaml").read_text())
    world = ET.parse(pkg / "worlds/warehouse.sdf")
    nodes = []
    bridge = []

    def wire(topic, ros, gz, command=False, ros_topic=None):
        bridge.append(
            dict(
                ros_topic_name=ros_topic or topic,
                gz_topic_name=topic,
                ros_type_name=ros,
                gz_type_name="gz.msgs." + gz,
                direction="ROS_TO_GZ" if command else "GZ_TO_ROS",
            )
        )

    wire("/clock", "rosgraph_msgs/msg/Clock", "Clock")

    def node(package, executable, name, namespace="", params=None, **kw):
        nodes.append(
            Node(
                package=package,
                executable=executable,
                name=name,
                namespace=namespace,
                parameters=[{"use_sim_time": True}, *(params or [])],
                output="screen",
                **kw,
            )
        )

    node(
        "nav2_map_server",
        "map_server",
        "map_server",
        params=[{"yaml_filename": str(pkg / "maps/warehouse.yaml")}],
    )

    def manager(ns, names):
        node(
            "nav2_lifecycle_manager",
            "lifecycle_manager",
            "lifecycle_manager",
            ns,
            [{"autostart": True, "node_names": names, "bond_timeout": 8.0}],
        )
        nodes[-1] = TimerAction(period=6.0, actions=[nodes[-1]])

    manager("", ["map_server"])
    for ns, (x, y, yaw) in scenario["robots"].items():
        source = (
            (tb / "urdf/gz_waffle.sdf.xacro")
            .read_text()
            .replace("$(arg namespace)", "/" + ns)
        )
        model = ET.fromstring(source).find("model")
        model.set("name", ns)
        model.find("pose").text = f"{x} {y} 0.01 0 0 {yaw}"
        for link in model.findall("link"):
            for sensor in link.findall("sensor"):
                if sensor.get("type") != "gpu_lidar":
                    link.remove(sensor)
        for tag in ["frame_id", "child_frame_id", "gz_frame_id"]:
            for element in model.iter(tag):
                element.text = f"{ns}/{element.text}"
        world.getroot().find("world").append(model)
        for topic, ros, gz in [
            ("scan", "sensor_msgs/msg/LaserScan", "LaserScan"),
            ("odom", "nav_msgs/msg/Odometry", "Odometry"),
            ("tf", "tf2_msgs/msg/TFMessage", "Pose_V"),
            ("joint_states", "sensor_msgs/msg/JointState", "Model"),
            ("cmd_vel", "geometry_msgs/msg/Twist", "Twist"),
        ]:
            wire(
                f"/{ns}/{topic}",
                ros,
                gz,
                topic == "cmd_vel",
                "/tf" if topic == "tf" else None,
            )
        urdf = (
            (tb / "urdf/turtlebot3_waffle.urdf")
            .read_text()
            .replace("/models/", "/models/turtlebot3_model/meshes/")
        )
        node(
            "robot_state_publisher",
            "robot_state_publisher",
            "robot_state_publisher",
            ns,
            [{"frame_prefix": ns + "/", "robot_description": urdf}],
        )
        raw = (pkg / "config/nav2.yaml").read_text().replace("ROBOT/", ns + "/")
        cfg = yaml.safe_load(raw)
        cfg["amcl"]["ros__parameters"].update(
            set_initial_pose=True, initial_pose=dict(x=x, y=y, z=0.0, yaw=yaw)
        )
        path = temp / f"{ns}.yaml"
        path.write_text(yaml.safe_dump({ns: cfg}))
        processes = [
            ("nav2_amcl", "amcl"),
            ("nav2_controller", "controller_server"),
            ("nav2_planner", "planner_server"),
            ("nav2_behaviors", "behavior_server"),
            ("nav2_bt_navigator", "bt_navigator"),
        ]
        for package, name in processes:
            node(package, name, name, ns, [str(path)], remappings=[("map", "/map")])
        manager(ns, [name for _, name in processes])
    world.write(temp / "world.sdf")
    (temp / "bridge.yaml").write_text(yaml.safe_dump(bridge))
    node(
        "ros_gz_bridge",
        "parameter_bridge",
        "warehouse_bridge",
        params=[{"config_file": str(temp / "bridge.yaml")}],
    )
    sim = ["gz", "sim", "-r"]
    if value("gui").lower() != "true":
        sim += ["-s", "--headless-rendering"]
    nodes.insert(
        0, ExecuteProcess(cmd=sim + [str(temp / "world.sdf")], output="screen")
    )
    node(
        "warehouse_fleet",
        "fleet.py",
        "fleet",
        params=[
            {
                "scenario": str(pkg / "config/scenario.yaml"),
                "output_dir": value("output_dir"),
                "reservations": value("reservations").lower() == "true",
                "goal_timeout_override": float(value("goal_timeout")),
            }
        ],
    )
    if value("dashboard").lower() == "true":
        node(
            "warehouse_fleet",
            "dashboard.py",
            "dashboard",
            additional_env={
                "PYTHONPATH": str(Path.cwd() / ".python")
                + os.pathsep
                + os.environ.get("PYTHONPATH", "")
            },
            params=[{"scenario": str(pkg / "config/scenario.yaml")}],
        )
    if value("rviz").lower() == "true":
        node(
            "rviz2",
            "rviz2",
            "rviz",
            arguments=["-d", str(pkg / "config/warehouse.rviz")],
        )
    managers = [n for n in nodes if isinstance(n, TimerAction)]
    nodes = [n for n in nodes if n not in managers] + managers
    nodes.append(
        RegisterEventHandler(
            OnShutdown(
                on_shutdown=[
                    OpaqueFunction(
                        function=lambda ctx: shutil.rmtree(temp, ignore_errors=True)
                    )
                ]
            )
        )
    )
    return nodes


def generate_launch_description():
    defaults = dict(
        gui="false",
        rviz="false",
        dashboard="true",
        reservations="false",
        goal_timeout="0.0",
        output_dir=str(Path.cwd() / "evidence"),
    )
    return LaunchDescription(
        [
            *(DeclareLaunchArgument(k, default_value=v) for k, v in defaults.items()),
            OpaqueFunction(function=setup),
        ]
    )
