#!/usr/bin/env python3
"""Regenerate the saved floor plan and world from identical rectangles."""

from pathlib import Path
import xml.etree.ElementTree as E
import yaml
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[1]
scenario = yaml.safe_load((root / "config/scenario.yaml").read_text())
sdf = E.Element("sdf", version="1.9")
world = E.SubElement(sdf, "world", name="warehouse")
for lib, name in [
    ("physics", "Physics"),
    ("user-commands", "UserCommands"),
    ("scene-broadcaster", "SceneBroadcaster"),
    ("sensors", "Sensors"),
]:
    p = E.SubElement(
        world,
        "plugin",
        filename=f"gz-sim-{lib}-system",
        name=f"gz::sim::systems::{name}",
    )
    if name == "Sensors":
        E.SubElement(p, "render_engine").text = "ogre2"
physics = E.SubElement(world, "physics", name="step", type="ignored")
E.SubElement(physics, "max_step_size").text = "0.002"
E.SubElement(physics, "real_time_factor").text = "1"
sun = E.SubElement(world, "light", name="sun", type="directional")
E.SubElement(sun, "direction").text = "-0.3 0.4 -1"
E.SubElement(sun, "diffuse").text = "0.9 0.9 0.9 1"
img = Image.new("L", (200, 160), 254)
draw = ImageDraw.Draw(img)


def box(name, x, y, z, l, w, h, color, solid=True, obstacle=False):
    model = E.SubElement(world, "model", name=name)
    E.SubElement(model, "static").text = "true"
    E.SubElement(model, "pose").text = f"{x} {y} {z} 0 0 0"
    link = E.SubElement(model, "link", name="body")
    for kind in (["collision", "visual"] if solid else ["visual"]):
        part = E.SubElement(link, kind, name=kind)
        E.SubElement(
            E.SubElement(E.SubElement(part, "geometry"), "box"), "size"
        ).text = f"{l} {w} {h}"
        if kind == "visual":
            material = E.SubElement(part, "material")
            for key in ["ambient", "diffuse"]:
                E.SubElement(material, key).text = color
    if obstacle:
        left, right = [round((v + 5) * 20) for v in (x - l / 2, x + l / 2)]
        top, bottom = [round((4 - v) * 20) for v in (y + w / 2, y - w / 2)]
        draw.rectangle((left, top, right - 1, bottom - 1), fill=0)


box("floor", 0, 0, -0.05, 10, 8, 0.1, "0.65 0.65 0.65 1")
for i, y in enumerate([-3.6, 3.6]):
    box(f"end_{i}", 0, y, 0.5, 9.2, 0.1, 1, "0.6 0.6 0.6 1", obstacle=True)
for i, x in enumerate([-4.55, 4.55]):
    box(f"side_{i}", x, 0, 0.5, 0.1, 7.2, 1, "0.6 0.6 0.6 1", obstacle=True)
for i, y in enumerate([-2.9, 0, 2.9]):
    for j, x in enumerate([-2.25, 2.25]):
        box(
            f"rack_{i}_{j}", x, y, 0.6, 2.7, 0.6, 1.2, "0.32 0.45 0.60 1", obstacle=True
        )
for group, color in [("pickups", "0.15 0.65 0.35 1"), ("dropoffs", "0.85 0.45 0.12 1")]:
    for name, (x, y, _) in scenario[group].items():
        box(name, x, y, 0.002, 0.6, 0.6, 0.004, color, solid=False)
E.indent(sdf)
E.ElementTree(sdf).write(root / "worlds/warehouse.sdf", encoding="unicode")
img.save(root / "maps/warehouse.pgm")
(root / "maps/warehouse.yaml").write_text(
    yaml.safe_dump(
        dict(
            image="warehouse.pgm",
            mode="trinary",
            resolution=0.05,
            origin=[-5.0, -4.0, 0.0],
            negate=0,
            occupied_thresh=0.65,
            free_thresh=0.196,
        )
    )
)
