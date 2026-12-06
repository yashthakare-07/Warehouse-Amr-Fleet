#!/usr/bin/env python3
import csv
import json
import math
import sys
from pathlib import Path

mode, directory = sys.argv[1:]
logs = [p for p in Path(directory).glob("*/events.jsonl") if p.stat().st_size]
assert len(logs) == 1
events = [json.loads(line) for line in logs[0].read_text().splitlines()]
with (logs[0].parent / "missions.csv").open() as f:
    rows = list(csv.DictReader(f))
assert len(rows) == 2
if mode == "timeout":
    assert all(r["result"] == "FAILED" and "timeout" in r["reason"] for r in rows)
    assert sum(e["event"] == "NAVIGATION_TIMEOUT" for e in events) == 2
    assert not any(e["event"] == "COMPLETED" for e in events)
    print("PASS · two navigation timeouts · two explicit FAILED results")
elif mode == "contention":
    assert all(r["result"] == "COMPLETED" for r in rows)
    owner = None
    waited = None
    for e in events:
        if e["event"] == "RESERVED":
            assert owner is None
            owner = e["robot"]
        elif e["event"] == "RELEASED":
            assert owner == e["robot"]
            owner = None
        elif e["event"] == "WAITING":
            assert owner and owner != e["robot"]
            waited = e["robot"]
        elif e["event"] == "RESUMED":
            assert owner is None and waited == e["robot"]
    assert owner is None and waited
    assert sum(e["event"] == "RESUMED" for e in events) == 1
    delay = float(next(r["wait_sim_s"] for r in rows if r["robot_id"] == waited))
    assert delay > 0
    waiting = next(e for e in events if e["event"] == "WAITING")
    resumed = next(e for e in events if e["event"] == "RESUMED")
    with (Path(directory) / "poses.csv").open() as f:
        poses = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(f)]
    holding = [p for p in poses if waiting["sim_s"] <= p["sim_s"] <= resumed["sim_s"]]
    assert holding and resumed["sim_s"] - holding[-1]["sim_s"] < 0.3

    def xy(p, robot):
        return (p[robot + "_x"], p[robot + "_y"])

    assert max(math.dist(xy(p, waited), xy(holding[0], waited)) for p in holding) < 0.10
    other = next(r["robot_id"] for r in rows if r["robot_id"] != waited)
    assert holding[-1][other + "_x"] > 1.2 and holding[-1][waited + "_x"] < -0.9
    print(
        f"PASS · exclusive cross-aisle reservation · {waited} resumed after {delay:.3f} simulation seconds"
    )
else:
    raise ValueError(mode)
