#!/usr/bin/env python3
"""Check baseline evidence including independent Gazebo poses and action results."""

import argparse
import csv
import json
import math
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("directory", type=Path)
args = parser.parse_args()
run = args.directory
logs = list(run.glob("*/events.jsonl"))
assert len(logs) == 1, "Expected a single launch"
events = [json.loads(line) for line in logs[0].read_text().splitlines()]
with (logs[0].parent / "missions.csv").open() as f:
    missions = list(csv.DictReader(f))
assert len(missions) == 2 and {r["robot_id"] for r in missions} == {"robot1", "robot2"}
with (run / "poses.csv").open() as f:
    poses = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(f)]
assignments = []
finishes = []
for mission in missions:
    sequence = [e for e in events if e["order"] == mission["order_id"]]
    assert [e["event"] for e in sequence] == [
        "SUBMITTED",
        "ASSIGNED",
        "GOAL_SENT",
        "PICKUP_ARRIVAL",
        "GOAL_SENT",
        "DROPOFF_ARRIVAL",
        "COMPLETED",
    ]
    assert mission["result"] == "COMPLETED"
    robot = mission["robot_id"]
    number = robot[-1]
    assert (
        sequence[2]["station"] == "P" + number
        and sequence[4]["station"] == "D" + number
    )
    for index, target_x in [(3, -1.8), (5, 2.6)]:
        arrival = sequence[index]
        assert arrival["action_status"] == 4
        pose = min(poses, key=lambda row: abs(row["sim_s"] - arrival["sim_s"]))
        assert abs(pose["sim_s"] - arrival["sim_s"]) < 0.3
        y = -1.55 if number == "1" else 1.55
        assert math.hypot(pose[robot + "_x"] - target_x, pose[robot + "_y"] - y) < 0.45
    assignments.append(sequence[1]["sim_s"])
    finishes.append(sequence[-1]["sim_s"])
assert max(assignments) < min(finishes)
assert poses[0]["sim_s"] <= min(assignments) and poses[-1]["sim_s"] >= max(finishes)
gap = max(b["sim_s"] - a["sim_s"] for a, b in zip(poses, poses[1:]))
separation = min(p["separation_m"] for p in poses)
assert gap < 0.4 and separation > 1.0
print(
    f"PASS · 2 completed orders · 4 successful Nav2 goals · {len(poses)} Gazebo samples"
)
print(
    f"Minimum center separation {separation:.3f} m · maximum sample interval {gap:.3f} s"
)
