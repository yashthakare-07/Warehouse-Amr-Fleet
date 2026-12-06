#!/usr/bin/env python3
"""Exercise both HTML form submissions in a temporary headless Firefox session."""

import base64
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = str(sock.getsockname()[1])
endpoint = "http://127.0.0.1:" + port


def call(method, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(
        endpoint + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=45) as response:
        result = json.load(response)["value"]
    return result


def wait(query, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if query():
            return
        time.sleep(0.5)
    raise RuntimeError("Timed out waiting for browser state")


with (out / "webdriver.log").open("w") as log, subprocess.Popen(
    [
        "/snap/firefox/current/usr/lib/firefox/geckodriver",
        "--profile-root",
        str(Path.home() / "snap/firefox/common"),
        "--port",
        port,
    ],
    stdout=log,
    stderr=subprocess.STDOUT,
) as driver:
    session = None
    try:
        for _ in range(30):
            try:
                if call("GET", "/status")["ready"]:
                    break
            except OSError:
                time.sleep(0.3)
        caps = {
            "capabilities": {
                "alwaysMatch": {
                    "browserName": "firefox",
                    "moz:firefoxOptions": {"args": ["-headless"]},
                }
            }
        }
        session = "/session/" + call("POST", "/session", caps)["sessionId"]
        call("POST", session + "/url", {"url": "http://127.0.0.1:5050"})

        def js(script):
            return call("POST", session + "/execute/sync", dict(script=script, args=[]))

        wait(
            lambda: js("return document.querySelector('button')?.disabled===false"), 120
        )
        for i in (1, 2):
            js(
                f"document.querySelector('[name=pickup]').value='P{i}';document.querySelector('[name=dropoff]').value='D{i}';document.querySelector('button').click()"
            )
            wait(
                lambda: js(
                    f"return document.querySelector('output').textContent.includes('O000{i}')"
                ),
                10,
            )

        def screenshot(name):
            (out / name).write_bytes(
                base64.b64decode(call("GET", session + "/screenshot"))
            )

        wait(
            lambda: js(
                "return document.querySelector('tbody').innerText.includes('NAV_')"
            ),
            10,
        )
        screenshot("dashboard-active.png")
        wait(
            lambda: js(
                "return document.querySelector('tbody').innerText.split('COMPLETED').length===3"
            ),
            180,
        )
        screenshot("dashboard-completed.png")
        print(js("return document.querySelector('tbody').innerText"))
    finally:
        try:
            if session:
                call("DELETE", session)
        finally:
            driver.terminate()
