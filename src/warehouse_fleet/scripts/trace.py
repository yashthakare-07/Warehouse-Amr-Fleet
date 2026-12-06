#!/usr/bin/env python3
"""Record Gazebo world poses independently of AMCL, Nav2 and wheel odometry."""

import argparse
import csv
import math
import time
from gz.transport13 import Node
from gz.msgs10.pose_v_pb2 import Pose_V

parser = argparse.ArgumentParser()
parser.add_argument("output")
args = parser.parse_args()
with open(args.output, "x", buffering=1) as stream:
    writer = csv.writer(stream)
    writer.writerow(
        ["sim_s", "robot1_x", "robot1_y", "robot2_x", "robot2_y", "separation_m"]
    )
    previous = -1.0

    def receive(msg):
        global previous
        stamp = msg.header.stamp.sec + msg.header.stamp.nsec * 1e-9
        if stamp - previous < 0.099:
            return
        xy = {
            p.name: (p.position.x, p.position.y)
            for p in msg.pose
            if p.name in ("robot1", "robot2")
        }
        if len(xy) == 2:
            previous = stamp
            a, b = xy["robot1"], xy["robot2"]
            writer.writerow([round(n, 5) for n in (stamp, *a, *b, math.dist(a, b))])

    node = Node()
    node.subscribe(Pose_V, "/world/warehouse/dynamic_pose/info", receive)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
