"""Atlas passive tree from GGG's official export: node positions for drawing, and the official link format."""
from __future__ import annotations

import base64
import binascii
import math
import re
import struct

from .gamedata import GameData

LINK = "https://www.pathofexile.com/fullscreen-atlas-skill-tree/"
LINK_VERSION = 6
# The game does not space these two orbits evenly (degrees within a quarter turn).
QUARTER = {16: (0, 30, 45, 60), 40: (0, 10, 20, 30, 40, 45, 50, 60, 70, 80)}


MARKUP = re.compile(r"\[(?:[^\]|]*\|)?([^\]]*)\]")  # "[Thread|Threads]" is shown as "Threads"


class BadLink(ValueError):
    pass


def _angle(slots: int, index: int) -> float:
    if slots in QUARTER:
        q = QUARTER[slots]
        return math.radians(90 * (index // len(q)) + q[index % len(q)])
    return 2 * math.pi * index / slots


def layout(gd: GameData) -> dict:
    """Nodes with position and neighbours. `start` is free and always allocated."""
    raw = gd.atlas_tree
    if not raw:
        return {"points": 0, "start": None, "nodes": [], "labels": []}
    slots, radii = raw["constants"]["skillsPerOrbit"], raw["constants"]["orbitRadii"]
    start = raw["nodes"]["root"]["out"][0]
    nodes, labels, gateways = {}, [], {}
    for nid, n in raw["nodes"].items():
        if nid == "root" or str(n.get("group")) not in raw["groups"]:
            continue
        group, a = raw["groups"][str(n["group"])], _angle(slots[n["orbit"]], n["orbitIndex"])
        x, y = round(group["x"] + radii[n["orbit"]] * math.sin(a)), round(group["y"] - radii[n["orbit"]] * math.cos(a))
        if n.get("isMastery"):  # only a picture in the middle of a cluster
            labels.append({"x": x, "y": y, "name": n["name"], "icon": n.get("icon")})
            continue
        kind = next((k for k, flag in (("keystone", "isKeystone"), ("gateway", "isWormhole"), ("notable", "isNotable")) if n.get(flag)), "small")
        stats = list(n.get("stats") or [])
        if n.get("variantEffects"):
            stats.append("Choose one: " + " / ".join(" ".join(v["stats"]) for v in n["variantEffects"]))
        nodes[nid] = {"id": nid, "name": n["name"], "kind": kind, "stats": [MARKUP.sub(r"\1", s.replace("\n", " ")) for s in stats], "x": x, "y": y, "links": set(),
                      "icon": n.get("icon"), "orbit": [n["group"], n["orbit"], round(group["x"]), round(group["y"]), radii[n["orbit"]]]}
        if kind == "gateway":
            gateways.setdefault(n["name"], []).append(nid)
    pairs = [(nid, o) for nid in nodes for o in raw["nodes"][nid].get("out", [])] + [tuple(g) for g in gateways.values() if len(g) == 2]
    for a_, b in pairs:
        if a_ in nodes and b in nodes:
            nodes[a_]["links"].add(b)
            nodes[b]["links"].add(a_)
    backs = [{"x": round(g["x"]) + g["background"].get("offsetX", 0), "y": round(g["y"]) + g["background"].get("offsetY", 0), "image": g["background"]["image"]}
             for g in raw["groups"].values() if "background" in g]
    return {"points": raw["points"]["totalPoints"], "start": start, "labels": labels, "backgrounds": backs, "art": _art(raw),
            "nodes": [{**n, "links": sorted(n["links"])} for n in nodes.values()]}


ART = ("normalActive", "normalInactive", "notableActive", "notableInactive", "keystoneActive", "keystoneInactive",
       "wormholeActive", "wormholeInactive", "mastery", "groupBackground", "startNode", "frame", "atlasBackground", "background")


def _art(raw: dict) -> dict:
    """GGG's picture sheets for the tree (served by their image server), at the sharpest size: {key: {zoom, filename, w, h, coords}}."""
    out = {}
    for key in ART:
        levels = raw.get("sprites", {}).get(key) or {}
        if levels:
            zoom = max(levels, key=float)
            out[key] = {"zoom": float(zoom), **levels[zoom]}
    return out


def decode(gd: GameData, link: str) -> dict:
    """Official atlas tree link (or only its code) -> node ids. Nodes of older trees are counted, not kept."""
    code = re.split(r"[?#]", link.strip())[0].rstrip("/").rsplit("/", 1)[-1]
    try:
        data = base64.b64decode(code.replace("-", "+").replace("_", "/") + "=" * (-len(code) % 4), validate=True)
        version = struct.unpack(">I", data[:4])[0]
        if version not in (4, 5, 6):
            raise BadLink("this is not an official atlas tree link")
        if version == 4:
            body = data[7:]
            count = len(body) // 2
        else:
            count, body = data[6], data[7:]
        ids = [str(i) for i in struct.unpack(f">{count}H", body[:2 * count])]
    except (binascii.Error, struct.error, IndexError, ValueError) as e:
        raise BadLink("this is not an official atlas tree link (pathofexile.com/fullscreen-atlas-skill-tree/...)") from e
    tree = layout(gd)
    known = {n["id"] for n in tree["nodes"]} - {tree["start"]}
    return {"nodes": [i for i in ids if i in known], "unknown": sum(i not in known and i != tree["start"] for i in ids)}


def encode(gd: GameData, nodes: list[str]) -> str:
    known = {n["id"] for n in layout(gd)["nodes"]}
    ids = sorted({int(i) for i in nodes if i in known})
    if len(ids) > 255:
        raise BadLink("too many passives")
    data = struct.pack(">IBBB", LINK_VERSION, 0, 0, len(ids)) + struct.pack(f">{len(ids)}H", *ids) + b"\0\0"
    return LINK + base64.urlsafe_b64encode(data).decode()
