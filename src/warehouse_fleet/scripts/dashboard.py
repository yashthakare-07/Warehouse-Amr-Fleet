#!/usr/bin/env python3
import json
import threading
from pathlib import Path
import yaml
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.signals import SignalHandlerOptions
from rclpy.node import Node
from std_msgs.msg import String
from warehouse_fleet.srv import SubmitOrder
from flask import Flask, jsonify, render_template_string, request

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Warehouse dispatch</title><style>
body{font:16px system-ui;color:#182e34;background:#edf1ef;max-width:850px;margin:6vh auto;padding:20px}
section,form{background:white;border-radius:8px;padding:20px;margin:15px 0}label{display:inline-grid;gap:5px;margin:6px}
button,select,input{font:inherit;padding:8px}table{width:100%;text-align:left;border-collapse:collapse}
td,th{padding:10px 4px;border-bottom:1px solid #ddd}output{display:block;margin:8px}
</style><h1>Warehouse dispatch</h1><section><h2>Fleet</h2><p id="health">Connecting…</p>
<table><thead><tr><th>Robot</th><th>State</th><th>Order</th><th>Latest outcome</th></tr></thead><tbody></tbody></table></section>
<form><h2>Transport order</h2>{% for key in ['pickup','dropoff'] %}<label>{{ key|capitalize }}<select name="{{key}}">
{% for station in config[key+'s'] %}<option>{{station}}</option>{% endfor %}</select></label>{% endfor %}
<label>Priority<input name="priority" type="number" value="1" required min="-2147483648" max="2147483647"></label>
<button disabled>Submit order</button><output></output></form><script>
const form=document.querySelector('form'),button=document.querySelector('button'),health=document.getElementById('health');
async function refresh(){try{const s=await (await fetch('/api/status')).json();
health.textContent=(s.ready?'Ready':'Waiting for navigation')+' · '+s.queued+' queued';button.disabled=!s.ready;
const body=document.querySelector('tbody');body.replaceChildren();
for(const [id,r] of Object.entries(s.robots)){let row=body.insertRow();for(let v of [id,r.state,r.order||'—',
r.latest?[r.latest.order,r.latest.result,r.latest.reason].filter(Boolean).join(' · '):'—'])row.insertCell().textContent=v}}
catch{health.textContent='Connection lost';button.disabled=true}}
form.onsubmit=async e=>{e.preventDefault();button.disabled=true;try{const p=Object.fromEntries(new FormData(form));
p.priority=Number(p.priority);let r=await (await fetch('/api/orders',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify(p)})).json();document.querySelector('output').textContent=[r.order_id,r.message].filter(Boolean).join(' · ')}
catch{document.querySelector('output').textContent='Request failed'}await refresh()};refresh();setInterval(refresh,750)
</script></html>"""


def main():
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = Node("dashboard")
    cfg = yaml.safe_load(Path(node.declare_parameter("scenario", "").value).read_text())
    state = dict(ready=False, queued=0, robots={})

    def update(msg):
        nonlocal state
        state = json.loads(msg.data)

    node.create_subscription(String, "/fleet/status", update, 5)
    client = node.create_client(SubmitOrder, "/fleet/submit")
    app = Flask(__name__)

    @app.get("/")
    def index():
        return render_template_string(PAGE, config=cfg)

    @app.get("/api/status")
    def status():
        return jsonify({**state, "ready": state["ready"] and client.service_is_ready()})

    @app.post("/api/orders")
    def order():
        p = request.get_json(silent=True)
        if (
            not isinstance(p, dict)
            or not isinstance(p.get("pickup"), str)
            or not isinstance(p.get("dropoff"), str)
            or type(p.get("priority")) != int
            or not -(2**31) <= p["priority"] < 2**31
        ):
            return jsonify(message="Expected pickup, dropoff and integer priority"), 400
        if not client.service_is_ready():
            return jsonify(message="Fleet unavailable"), 503
        future = client.call_async(
            SubmitOrder.Request(
                pickup=p["pickup"], dropoff=p["dropoff"], priority=p["priority"]
            )
        )
        done = threading.Event()
        future.add_done_callback(lambda _: done.set())
        if not done.wait(5):
            return (
                jsonify(
                    message="Submission unconfirmed. Check fleet status before retrying."
                ),
                504,
            )
        r = future.result()
        return jsonify(accepted=r.accepted, order_id=r.order_id, message=r.message), (
            201 if r.accepted else 409
        )

    executor = SingleThreadedExecutor()
    executor.add_node(node)
    worker = threading.Thread(target=executor.spin)
    worker.start()
    try:
        app.run(host="127.0.0.1", port=5050, threaded=True)
    finally:
        executor.shutdown()
        worker.join()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
