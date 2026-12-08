"""One searchable list of crafts: bench and essences from the game files, the game's own currency
texts, and the hand-kept Harvest and beast lists (craft_catalogue.json)."""
from __future__ import annotations

import json
from pathlib import Path

from ..engine.actions import ACTIONS, INFLUENCES
from .gamedata import GameData

LISTS = json.loads(Path(__file__).with_name("craft_catalogue.json").read_text(encoding="utf-8"))


def _bench_text(gd: GameData, actions: dict) -> tuple[str, str | None]:
    """(what the bench option does, engine action id if the simulator can do it)"""
    kind, value = next((k, v) for k, v in actions.items() if v)
    if kind in ("add_explicit_mod", "add_enchant_mod"):
        text = gd.mods[value].text if value in gd.mods else value
        return (text, "bench_craft") if kind == "add_explicit_mod" else (f"Enchant: {text}", None)
    if kind == "color_sockets":
        return ("All sockets white" if value == "w" else f"At least {len(value)} sockets that are not white"), None
    return {"change_socket_count": f"Set the number of sockets to {value}", "link_sockets": f"Link {value} sockets",
            "reroll_rare_mods": f"Reroll {value} random modifier{'s' if value != 1 else ''} on a rare item", "reroll_rarity": "Upgrade to a random rarity",
            "remove_crafted_mods": "Remove crafted modifiers", "remove_enchantments": "Remove enchantments"}.get(kind, f"{kind}: {value}"), \
        "remove_crafted" if kind == "remove_crafted_mods" else None


def rows(gd: GameData, item_class: str = "") -> list[dict]:
    """Every craft as {group, text, cost, detail, modelled, unlock, affix}; `item_class` limits bench and essences."""
    out: list[dict] = []

    def add(group: str, text: str, cost: dict | None = None, detail: str = "", modelled: bool = False, unlock: str = "", affix: str = "") -> None:
        out.append({"group": group, "text": text, "cost": cost or {}, "detail": detail, "modelled": modelled, "unlock": unlock, "affix": affix})

    craftable = {b.item_class for b in gd.craftable_bases}
    for o in gd.bench_options:
        classes = o.get("item_classes") or []
        if not item_class or item_class in classes:
            text, engine = _bench_text(gd, o["actions"])
            kind, value = next((k, v) for k, v in o["actions"].items() if v)
            mod = gd.mods.get(value) if kind == "add_explicit_mod" else None
            add("Bench", text, {gd.bases[k].name if k in gd.bases else k: v for k, v in (o.get("cost") or {}).items()},
                ", ".join(classes), engine is not None and bool(craftable & set(classes)),
                LISTS["bench_unlocks"].get(value if value in gd.mods else f"{kind}:{value}", ""), mod.generation_type if mod else "")
    for m in LISTS["maps"]:
        add("Map", m["text"], m["cost"], "", False, m["unlock"])
    for h in LISTS["harvest"]:
        add("Harvest", h["text"], h["cost"], "", h["engine"] is not None)
    for b in LISTS["beasts"]:
        add("Beast", b["text"], {n: 1 for n in b["beasts"]},
            f"plus {4 - len(b['beasts'])} other beasts" if b["beasts"] else "the source names no beast", b["engine"] is not None)
    for e in gd.essences.values():
        mods = {c: gd.mods[m].text for c, m in (e.get("mods") or {}).items() if m in gd.mods and item_class in ("", c)}
        if mods:
            add("Essence", mods[item_class] if item_class else "Guarantees one modifier (choose an item type to see it)",
                {e["name"]: 1}, "", True)
    modelled = {a.currency for a in ACTIONS.values()} | {f"{i.title()}'s Exalted Orb" for i in INFLUENCES} | set(gd.fossils_by_name)
    for name, text in sorted({(b.name, b.description) for b in gd.bases.values() if b.release_state == "released"
                              and b.item_class in ("StackableCurrency", "DelveSocketableCurrency") and " Essence of " not in b.name}):
        if name.endswith(" Rune"):
            add("Rune", LISTS["runes_note"], {name: 1})
        elif text:
            add("Fossil" if name in gd.fossils_by_name else "Currency", text, {name: 1}, "",
                name in modelled or "Eldritch Ember" in name or "Eldritch Ichor" in name)
    return out
