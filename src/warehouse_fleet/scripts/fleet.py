#!/usr/bin/env python3
import csv
import heapq
import json
import math
from pathlib import Path
from datetime import datetime, timezone
from dataclasses import dataclass
import yaml
import rclpy
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from rclpy.action import ActionClient
from rclpy.qos import QoSProfile, DurabilityPolicy
from action_msgs.msg import GoalStatus
from lifecycle_msgs.srv import GetState
from nav2_msgs.action import NavigateToPose
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener, TransformException
from warehouse_fleet.srv import SubmitOrder


@dataclass
class Robot:
    name: str
    action: ActionClient
    lifecycle: object
    active: bool = False
    poll: object = None
    pose: tuple = None
    state: str = "STARTING"
    order: dict = None
    latest: dict = None
    future: object = None
    handle: object = None
    deadline: float = 0.0
    wait_start: float = 0.0
    zone: str = ""


class Fleet(Node):
    def __init__(self):
        super().__init__("fleet")
        param = lambda k, v: self.declare_parameter(k, v).value
        self.cfg = yaml.safe_load(Path(param("scenario", "")).read_text())
        self.zones = (
            self.cfg["reservation_groups"] if param("reservations", False) else {}
        )
        self.timeout = param("goal_timeout_override", 0.0) or self.cfg["goal_timeout"]
        self.out = Path(param("output_dir", "evidence")) / datetime.now(
            timezone.utc
        ).strftime("%Y%m%dT%H%M%S%fZ")
        self.out.mkdir(parents=True)
        self.events = (self.out / "events.jsonl").open("x", buffering=1)
        self.results = (self.out / "missions.csv").open("x", buffering=1)
        self.csv = csv.writer(self.results)
        self.csv.writerow(
            ["order_id", "robot_id", "result", "elapsed_sim_s", "wait_sim_s", "reason"]
        )
        self.tf = Buffer()
        self.listener = TransformListener(self.tf, self)
        self.robots = [
            Robot(
                n,
                ActionClient(self, NavigateToPose, f"/{n}/navigate_to_pose"),
                self.create_client(GetState, f"/{n}/bt_navigator/get_state"),
            )
            for n in sorted(self.cfg["robots"])
        ]
        self.queue = []
        self.seq = 0
        self.owners = {}
        self.ready = False
        self.pub = self.create_publisher(
            String,
            "/fleet/status",
            QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self.service = self.create_service(SubmitOrder, "/fleet/submit", self.submit)
        self.create_timer(0.2, self.step)
        self.get_logger().info(f"Run evidence {self.out}")

    def now_s(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def event(self, event, r=None, order=None, **extra):
        o = order or (r.order if r else None)
        data = dict(
            sim_s=round(self.now_s(), 3),
            event=event,
            robot=r.name if r else None,
            order=o["id"] if o else None,
            **extra,
        )
        self.events.write(json.dumps(data) + "\n")
        self.get_logger().info(json.dumps(data))

    def submit(self, req, res):
        if (
            not self.ready
            or req.pickup not in self.cfg["pickups"]
            or req.dropoff not in self.cfg["dropoffs"]
        ):
            res.message = "Fleet starting or unknown pickup/drop-off"
            return res
        self.seq += 1
        o = dict(
            id=f"O{self.seq:04d}",
            pickup=req.pickup,
            dropoff=req.dropoff,
            priority=req.priority,
            start=self.now_s(),
            wait=0.0,
        )
        heapq.heappush(self.queue, (-req.priority, self.seq, o))
        self.event(
            "SUBMITTED",
            order=o,
            pickup=req.pickup,
            dropoff=req.dropoff,
            priority=req.priority,
        )
        res.accepted, res.order_id, res.message = True, o["id"], "Queued"
        return res

    def position(self, r):
        try:
            t = self.tf.lookup_transform(
                "map", r.name + "/base_footprint", rclpy.time.Time()
            )
            if (
                self.now_s()
                - rclpy.time.Time.from_msg(t.header.stamp).nanoseconds * 1e-9
                > 2
            ):
                return None
            return t.transform.translation.x, t.transform.translation.y
        except TransformException:
            return None

    def release(self, r):
        if r.zone:
            del self.owners[r.zone]
            self.event("RELEASED", r, zone=r.zone)
            r.zone = ""

    def finish(self, r, result, reason=""):
        o = r.order
        self.release(r)
        elapsed = round(self.now_s() - o["start"], 3)
        self.event(
            result,
            r,
            reason=reason,
            elapsed_sim_s=elapsed,
            wait_sim_s=round(o["wait"], 3),
        )
        self.csv.writerow(
            [o["id"], r.name, result, elapsed, round(o["wait"], 3), reason]
        )
        r.latest = dict(order=o["id"], result=result, reason=reason)
        r.order, r.state, r.future, r.handle = None, "IDLE", None, None

    def navigate(self, r, leg):
        station = r.order[leg]
        zone = self.zones.get(station)
        if zone and self.owners.get(zone, r.name) != r.name:
            if not r.state.startswith("WAIT_"):
                r.wait_start = self.now_s()
                self.event("WAITING", r, zone=zone)
            r.state = "WAIT_" + leg
            return
        if r.state.startswith("WAIT_"):
            r.order["wait"] += self.now_s() - r.wait_start
            self.event("RESUMED", r, zone=zone)
        if zone:
            self.owners[zone] = r.name
            r.zone = zone
            self.event("RESERVED", r, zone=zone)
        x, y, yaw = self.cfg[leg + "s"][station]
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.header.stamp = self.get_clock().now().to_msg()
        p = goal.pose.pose
        p.position.x, p.position.y = x, y
        p.orientation.z, p.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        r.future = r.action.send_goal_async(goal)
        r.handle = None
        r.deadline = self.now_s() + self.timeout
        r.state = "NAV_" + leg
        self.event("GOAL_SENT", r, station=station)

    def advance(self, r):
        now = self.now_s()
        if r.state.startswith("WAIT_"):
            self.navigate(r, r.state[5:])
        elif r.state.startswith("NAV_"):
            if r.future.done():
                value = r.future.result()
                if r.handle is None:
                    if not value.accepted:
                        return self.finish(r, "FAILED", "goal rejected")
                    r.handle = value
                    r.future = value.get_result_async()
                elif r.state.endswith("_TIMEOUT"):
                    return self.finish(r, "FAILED", "navigation timeout")
                elif value.status != GoalStatus.STATUS_SUCCEEDED:
                    return self.finish(
                        r,
                        "FAILED",
                        f"Nav2 status {value.status}, error {value.result.error_code}",
                    )
                else:
                    pickup = r.state == "NAV_pickup"
                    self.event(
                        "PICKUP_ARRIVAL" if pickup else "DROPOFF_ARRIVAL",
                        r,
                        action_status=value.status,
                    )
                    r.state = "LOADING" if pickup else "UNLOADING"
                    r.deadline = now + self.cfg["service_seconds"]
                    return
            if now >= r.deadline:
                if r.handle is None or r.state.endswith("_TIMEOUT"):
                    if r.handle is None:

                        def cancel_late(future):
                            if not future.exception() and future.result().accepted:
                                future.result().cancel_goal_async()

                        r.future.add_done_callback(cancel_late)
                    self.finish(r, "FAILED", "navigation timeout, stop unconfirmed")
                    r.state = "UNAVAILABLE"
                else:
                    r.handle.cancel_goal_async()
                    r.state += "_TIMEOUT"
                    r.deadline = now + 5.0
                    self.event("NAVIGATION_TIMEOUT", r)
        elif now >= r.deadline:
            if r.state == "LOADING":
                self.release(r)
                self.navigate(r, "dropoff")
            elif r.state == "UNLOADING":
                self.finish(r, "COMPLETED")

    def step(self):
        for r in self.robots:
            r.pose = self.position(r)
            if not r.active:
                if r.poll and r.poll.done():
                    r.active = r.poll.result().current_state.label == "active"
                    r.poll = None
                if not r.active and not r.poll and r.lifecycle.service_is_ready():
                    r.poll = r.lifecycle.call_async(GetState.Request())
            if (
                r.state == "STARTING"
                and r.active
                and r.pose
                and r.action.server_is_ready()
            ):
                r.state = "IDLE"
        ready = all(
            r.active
            and r.pose
            and r.state != "UNAVAILABLE"
            and r.action.server_is_ready()
            for r in self.robots
        )
        if ready and not self.ready:
            self.event("FLEET_READY")
        self.ready = bool(ready)
        idle = [
            r
            for r in self.robots
            if r.state == "IDLE" and r.pose and r.action.server_is_ready()
        ]
        while self.queue and idle:
            _, _, o = heapq.heappop(self.queue)
            pickup = self.cfg["pickups"][o["pickup"]][:2]
            r = min(idle, key=lambda r: (math.dist(r.pose, pickup), r.name))
            idle.remove(r)
            r.order = o
            self.event("ASSIGNED", r)
            self.navigate(r, "pickup")
        for r in self.robots:
            if r.order:
                self.advance(r)
        self.pub.publish(
            String(
                data=json.dumps(
                    dict(
                        ready=self.ready,
                        queued=len(self.queue),
                        robots={
                            r.name: dict(
                                state=r.state,
                                order=r.order["id"] if r.order else None,
                                latest=r.latest,
                                xy=r.pose,
                            )
                            for r in self.robots
                        },
                    )
                )
            )
        )


if __name__ == "__main__":
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    fleet = Fleet()
    try:
        rclpy.spin(fleet)
    except KeyboardInterrupt:
        pass
    finally:
        fleet.events.close()
        fleet.results.close()
        fleet.destroy_node()
        rclpy.try_shutdown()
