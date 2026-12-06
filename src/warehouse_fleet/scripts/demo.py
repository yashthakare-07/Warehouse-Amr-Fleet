#!/usr/bin/env python3
"""Submit one order per aisle, then wait for both terminal results."""

import json
import time
import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from warehouse_fleet.srv import SubmitOrder


def main():
    rclpy.init()
    node = Node("warehouse_demo")
    state = {}

    def update(msg):
        state.update(json.loads(msg.data))

    node.create_subscription(String, "/fleet/status", update, 5)
    service = node.create_client(SubmitOrder, "/fleet/submit")

    def wait(predicate, seconds):
        end = time.monotonic() + seconds
        while not predicate():
            if time.monotonic() > end:
                raise SystemExit("Timed out waiting for fleet")
            rclpy.spin_once(node, timeout_sec=0.25)

    wait(lambda: state.get("ready") and service.service_is_ready(), 180)
    ids = set()
    for i in (1, 2):
        f = service.call_async(
            SubmitOrder.Request(pickup=f"P{i}", dropoff=f"D{i}", priority=1)
        )
        wait(f.done, 10)
        res = f.result()
        if not res.accepted:
            raise SystemExit(res.message)
        ids.add(res.order_id)
        print("Submitted", res.order_id, flush=True)

    def outcomes():
        return {
            r["latest"]["order"]: r["latest"]["result"]
            for r in state["robots"].values()
            if r["latest"]
        }

    wait(lambda: ids <= outcomes().keys(), 300)
    print(outcomes(), flush=True)
    return int(any(outcomes()[i] != "COMPLETED" for i in ids))


if __name__ == "__main__":
    raise SystemExit(main())
