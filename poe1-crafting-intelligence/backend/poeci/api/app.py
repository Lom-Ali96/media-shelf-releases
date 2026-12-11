"""HTTP API + single-page UI. Start with:  python -m poeci  (see INSTALLATION.md)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field, StringConstraints

from .. import config
from ..engine import learning, workbench
from ..engine.actions import ACTIONS, ELDRITCH_TIERS, INFLUENCES, apply as apply_action, InvalidAction, dominant_side, eldritch_pool, eldritch_tier
from ..engine.advisor import check_item
from ..engine.item import ItemState, ItemView, tier_index
from ..engine.modpool import eligible_pool
from ..engine.planner import BenchCraft, Want, describe_step, plan_routes, simulate_recipe, worst_accepted_mods
from ..engine.recipe import STATES, Condition, cost_of, recipe_from_json, start_item
from ..engine.simulate import ModRequirement, Target, exact_next_mod_probability, simulate_repeat_until, wilson_interval
from ..knowledge import act_route, ai_reader, atlas, catalogue, importer, parts, patch_check, patchnotes, sheet, sources
from ..knowledge.coverage import coverage_report
from ..knowledge.gamedata import GameData
from ..market import poeninja, trade
from ..parsing import pob, recipe_text, screen
from ..parsing.clipboard import ItemParser
from ..storage import db
from ..updates import versions

WEB = Path(__file__).parents[1] / "web" / "index.html"
IDEAS = Path(__file__).parents[1] / "knowledge" / "craft_ideas.json"
GUIDES = Path(__file__).parents[1] / "knowledge" / "guides.json"
STRATEGIES = Path(__file__).parents[1] / "knowledge" / "strategies.json"
INTERACTIONS = Path(__file__).parents[1] / "knowledge" / "interactions.json"


class SettingsIn(BaseModel):
    league: str

class Window(BaseModel):
    x: int = Field(ge=-20000, le=20000)
    y: int = Field(ge=-20000, le=20000)
    width: int = Field(ge=300, le=20000)
    height: int = Field(ge=200, le=20000)
    maximized: bool = False

class UiIn(BaseModel):
    """Remembered between starts. Only the fields sent are changed."""
    page: str | None = Field(None, pattern=r"^[a-z]{2,20}$")
    theme: Literal["dark", "light", "system", "grey", "blue"] | None = None
    text_size: Literal["normal", "large", "larger"] | None = None
    icon_size: Literal["normal", "large"] | None = None
    language: Literal["en", "de"] | None = None
    window: Window | None = None
    acts: dict[str, bool | str] | None = Field(None, max_length=2000)  # act checklist ticks; kept here so a new window profile keeps them

class ParseIn(BaseModel):
    text: str = Field(max_length=20_000)

class PobIn(BaseModel):
    code: str = Field(max_length=2_000_000)

class JournalIn(BaseModel):
    id: int | None = None
    kind: Literal["build", "farming", "crafting", "other"] = "other"
    title: str = Field(min_length=1, max_length=200)
    body: str = Field("", max_length=100_000)
    league: str = Field("", max_length=60)
    items: list[Annotated[str, StringConstraints(max_length=20_000)]] = Field(default_factory=list, max_length=50)
    pictures: list[Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{24}\.(png|jpg|bmp)$")]] = Field(default_factory=list, max_length=30)
    atlas_nodes: list[Annotated[str, StringConstraints(max_length=20)]] = Field(default_factory=list, max_length=400)
    links: list[Annotated[str, StringConstraints(pattern=r"^https?://", max_length=2000)]] = Field(default_factory=list, max_length=30)

class PobItemIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)

class BuildIn(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1, max_length=120)
    code: str = Field("", max_length=2_000_000)  # the original build, kept with the project (not changed on update)
    items: list[dict] = Field(max_length=300)

class Requirement(BaseModel):
    mod_type: str
    max_tier: int = 99

class ChancesIn(BaseModel):
    item: dict
    wants: list[Requirement] = Field(min_length=1, max_length=12)

class SimStartIn(BaseModel):
    base: str = ""
    item_level: int = Field(84, ge=1, le=100)
    rarity: Literal["normal", "magic", "rare"] = "normal"
    influences: list[str] = Field(default_factory=list)
    item_text: str | None = Field(None, max_length=20_000)  # optional: start from a pasted item instead

class SimIn(SimStartIn):
    action: str
    params: dict = Field(default_factory=dict)
    target: list[Requirement]
    runs: int = Field(500, ge=1, le=20000)
    max_attempts: int = Field(1000, ge=1, le=20000)
    seed: int = 1

class CraftIn(BaseModel):
    """One change to the item in the Craft tab. Without `item`, a new one is made from the base or the pasted text."""
    item: dict | None = None
    item_text: str | None = Field(None, max_length=20_000)
    base: str = ""
    item_level: int = Field(84, ge=1, le=100)
    influences: list[str] = Field(default_factory=list)
    do: str = Field("show", pattern="^(show|action|add|remove|fracture)$")
    action: str = ""
    params: dict = Field(default_factory=dict)
    mod_id: str = ""
    index: int = -1
    wants: list[Requirement] = Field(default_factory=list, max_length=12)
    at_least: int = Field(0, ge=0, le=12)  # repeat until this many wanted mods are there

class WantIn(BaseModel):
    mod_type: str
    max_tier: int = 99
    bench: bool = False
    fractured: bool = False  # recipes only: the base already has this mod, fractured
    implicit: bool = False  # route planner: an Eldritch implicit, max_tier = Ember/Ichor tier 1-4

class PlanIn(BaseModel):
    base: str
    item_level: int = Field(84, ge=1, le=100)
    influences: list[str] = Field(default_factory=list)
    wants: list[WantIn]
    seed: int = 1
    budget_s: float = Field(2.0, ge=0.2, le=3.0)  # simulation seconds per route

class SavePlanIn(PlanIn):
    sale_chaos: float = Field(gt=0)
    best_route: str | None = None
    best_cost_chaos: float | None = Field(None, ge=0)

class SuggestIn(BaseModel):
    text: str = Field(max_length=50_000)
    base: str | None = None

class RecipeStepIn(BaseModel):
    action: str
    params: dict = Field(default_factory=dict)
    repeat: str = "once"  # once | until_wanted | until_mods
    mods: list[str] = Field(default_factory=list)
    check: list[str] = Field(default_factory=list)  # mods that must be present after the step
    on_fail: str = "restart"  # restart | goto:<step number from 1>

class SourceIn(BaseModel):
    kind: Literal["link", "picture"]
    ref: str = Field(max_length=500)  # web address, or the name of a stored screenshot
    note: str = Field("", max_length=2000)

class RecipeIn(BaseModel):
    id: int | None = None  # set: change this saved recipe instead of adding a new one
    name: str = Field("My recipe", max_length=200)
    base: str
    item_level: int = Field(84, ge=1, le=100)
    influences: list[str] = Field(default_factory=list)
    wants: list[WantIn] = Field(min_length=1)
    steps: list[RecipeStepIn] = Field(min_length=1, max_length=40)
    source_url: str | None = Field(None, max_length=500)
    source_text: str | None = Field(None, max_length=50_000)
    notes: str = Field("", max_length=20_000)
    sources: list[SourceIn] = Field(default_factory=list, max_length=30)
    compare: bool = True
    budget_s: float = Field(2.0, ge=0.2, le=3.0)

class CaptureIn(BaseModel):
    text: str = Field(max_length=20_000)
    source: Literal["copy", "screen"] = "copy"

class CaptureStatusIn(BaseModel):
    status: Literal["analysing", "done", "failed"]
    note: str = Field("", max_length=500)

class ScreenIn(BaseModel):
    lines: list[str] | None = Field(None, max_length=400)  # None: read the screen around the mouse now

class OverlayIn(BaseModel):
    name: str = Field("My craft", max_length=200)
    base: str
    item_level: int = Field(84, ge=1, le=100)
    influences: list[str] = Field(default_factory=list)
    wants: list[WantIn] = Field(min_length=1)
    steps: list[RecipeStepIn] = Field(default_factory=list, max_length=40)
    requested_at: str = ""  # set by the server, so that the same goal clicked again still opens the window

class CollectIn(BaseModel):
    text: str = Field(max_length=20_000)
    price_chaos: float | None = Field(None, gt=0)
    name: str | None = Field(None, max_length=200)
    source: str = Field("pasted", pattern="^(pasted|pob|manual)$")

class IdeaResultIn(BaseModel):
    best_route: str | None = None
    best_cost_chaos: float | None = Field(None, ge=0)

class StrategyIn(BaseModel):
    id: int | None = None  # set = change this one
    category: Literal["atlas", "farming", "bosses", "levelling"]
    name: str = Field(min_length=1, max_length=120)
    patch: str = Field("", max_length=20)
    setup: str = Field("", max_length=2000)
    notes: str = Field("", max_length=20_000)
    source_url: str = Field("", max_length=2000, pattern=r"^(https?://\S+)?$")
    nodes: list[str] = Field(default_factory=list, max_length=255)
    cost_chaos: float | None = Field(None, ge=0)
    return_chaos: float | None = Field(None, ge=0)
    minutes: float | None = Field(None, gt=0)
    favourite: bool = False

class CraftResultIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    method: str = Field(min_length=1, max_length=100)
    base: str = Field("", max_length=200)
    recipe_id: int | None = None
    predicted_chaos: float | None = Field(None, gt=0, lt=1e9)
    actual_chaos: float = Field(gt=0, lt=1e9)
    actual_tries: int | None = Field(None, ge=1, le=10_000_000)
    finished: bool = True
    note: str = Field("", max_length=2000)

class LinkIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)

class SourceTextIn(BaseModel):
    title: str = Field("", max_length=300)
    text: str = Field(min_length=1, max_length=50_000)
    patch: str = Field("", max_length=20)

class AtlasLinkIn(BaseModel):
    link: str = Field("", max_length=4000)
    nodes: list[str] = Field(default_factory=list, max_length=2000)

class FetchIn(BaseModel):
    categories: list[str] = Field(default_factory=lambda: list(MARKET_CATEGORIES))
    force: bool = False

class OverrideIn(BaseModel):
    name: str
    chaos_value: float
    note: str | None = None


MARKET_CATEGORIES = ["Currency", "Essence", "Fossil", "Resonator", "Beast", "Thread", "Fragment", "Artifact"]
UPDATE_EVERY_S = 6 * 3600


class State:
    gd: GameData | None = None
    conn = None
    overlay: subprocess.Popen | None = None
    last_update: dict | None = None  # result of the newest automatic or manual update since the app started


def create_app(game_data: GameData | None = None, conn=None, overlay: bool = False, auto_update: bool = False) -> FastAPI:
    app = FastAPI(title="PoE1 Crafting Intelligence", version=versions.ENGINE_VERSION)
    st = app.state.st = State()
    st.conn, st.sim_cache = conn or db.connect(), {}
    st.gd, loading = game_data, threading.Event()
    if game_data is None and (snap := importer.latest_snapshot()):
        def load() -> None:
            try:
                st.gd = GameData.from_dir(snap)
            finally:
                loading.set()
        threading.Thread(target=load, daemon=True).start()  # about 2 s: the app window opens meanwhile
    else:
        loading.set()

    def loaded() -> GameData | None:
        loading.wait(120)
        return st.gd

    def gd() -> GameData:
        if loaded() is None:
            raise HTTPException(503, "No game data imported. Run: python -m poeci.knowledge.importer")
        return st.gd

    def open_overlay(*args: str) -> bool:
        if sys.platform != "win32":
            return False
        if st.overlay is None or st.overlay.poll() is not None:
            st.overlay = subprocess.Popen([sys.executable, "-m", "poeci.overlay", *args], creationflags=subprocess.CREATE_NO_WINDOW)
        return True

    if overlay:
        open_overlay()

    def league() -> str:
        return db.get_setting(st.conn, "league", "") or ""

    def chaos_of(cost: dict[str, float]) -> float | None:
        prices = [poeninja.price_of(st.conn, league(), n) if league() else None for n in cost]
        return sum(p["chaos_value"] * v for p, v in zip(prices, cost.values())) if all(prices) else None

    # ------------------------------------------------------------ system
    @app.get("/", response_class=HTMLResponse)
    def index():
        return WEB.read_text(encoding="utf-8")

    @app.get("/icon.svg")
    def icon():
        return Response(WEB.with_name("icon.svg").read_bytes(), media_type="image/svg+xml")

    @app.get("/api/status")
    def status():
        s = versions.status(st.conn, loaded().version if loaded() else None)
        s["league"] = league() or None
        s["last_update"] = st.last_update
        s["patch_notes"] = patch_notes()
        if s["patch_notes"]["newer_patches"]:
            s["warnings"].append(f"New patch {', '.join(s['patch_notes']['newer_patches'])}: the crafting rules in this app were checked for {versions.load_registry()['verified_for_patch']}. Game data and prices update by themselves; rules and guides need a check.")
        if not s["league"]:
            s["warnings"].append("No league selected (Settings). Market prices are per league.")
        review = Counter(x["status"] for x in saved_strategies() if x["status"] in ("outdated", "needs_review"))
        if review:
            s["warnings"].append(f"Saved strategies: {review['outdated']} no longer work and {review['needs_review']} need a check "
                                 f"for patch {current_patch()} (Farming & Strategies).")
        if st.gd:
            s["game_data"] = st.gd.summary()
        return s

    update_lock = threading.Lock()

    @app.post("/api/updates/run")
    def run_update():
        """Install newer game data if there is any, and refresh the prices. Problems are reported, never fatal."""
        with update_lock:
            done, problems = [], []
            remote = versions.check_remote(st.conn)
            if remote is None:
                problems.append("could not reach the game-data source")
            elif loaded() is None or versions.is_newer(remote, st.gd.version) or (remote == st.gd.version and importer.missing_files(remote)):
                try:
                    st.gd = importer.install_latest()
                    done.append(f"installed game data {st.gd.version}")
                except Exception as e:  # noqa: BLE001 - the old data stays in use
                    problems.append(f"new game data {remote} could not be installed: {e}")
            else:
                done.append("game data is the newest version")
            if league():
                prices = market_fetch(FetchIn())
                done += [f"prices checked: {', '.join(prices['snapshots'])}"] if prices["snapshots"] else []
                problems += [f"{c} prices: {e}" for c, e in prices["errors"].items()]
            else:
                problems.append("no prices: choose a league in Settings")
            try:
                notes = patchnotes.fetch()
                db.set_setting(st.conn, "patch_notes", json.dumps(notes))
                if db.get_setting(st.conn, "patch_notes_seen") is None:  # first run: only the newest one counts as new
                    db.set_setting(st.conn, "patch_notes_seen", str(max(n["id"] for n in notes) - 1))
                done.append("patch notes checked")
            except Exception as e:  # noqa: BLE001 - old list stays
                problems.append(f"patch notes: {e}")
            st.last_update = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "done": done, "problems": problems}
            return st.last_update

    def patch_notes() -> dict:
        notes = json.loads(db.get_setting(st.conn, "patch_notes", "[]"))
        seen = int(db.get_setting(st.conn, "patch_notes_seen", "0"))
        rules = versions.load_registry()["verified_for_patch"]
        newer = sorted({p for n in notes if (p := patchnotes.patch_of(n["title"])) and tuple(map(int, p.split("."))) > tuple(map(int, rules.split(".")))})
        return {"new": [n for n in notes if n["id"] > seen], "latest": notes[:5], "newer_patches": newer}

    @app.post("/api/patch-notes/seen")
    def patch_notes_seen():
        notes = json.loads(db.get_setting(st.conn, "patch_notes", "[]"))
        if notes:
            db.set_setting(st.conn, "patch_notes_seen", str(max(n["id"] for n in notes)))
        return patch_notes()

    def update_loop():
        while True:
            try:
                run_update()
            except Exception as e:  # noqa: BLE001 - the app must keep working without updates
                st.last_update = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "done": [], "problems": [str(e)]}
            time.sleep(UPDATE_EVERY_S)

    @app.post("/api/settings")
    def save_settings(body: SettingsIn):
        db.set_setting(st.conn, "league", body.league.strip())
        return {"league": body.league.strip()}

    @app.get("/api/ui")
    def ui_get():
        return json.loads(db.get_setting(st.conn, "ui") or "{}")

    @app.post("/api/ui")
    def ui_set(body: UiIn):
        ui = ui_get() | body.model_dump(exclude_none=True)
        db.set_setting(st.conn, "ui", json.dumps(ui))
        return ui

    @app.get("/api/i18n/de")
    def german():
        """English text -> German. Game names (items, mods, currencies) stay English like the English game client."""
        return json.loads((Path(atlas.__file__).parent / "i18n_de.json").read_text(encoding="utf-8"))

    @app.get("/api/coverage")
    def coverage():
        return coverage_report(loaded())

    @app.get("/api/mechanics")
    def mechanics():
        """How mechanics affect each other (researched, with sources)."""
        return json.loads(INTERACTIONS.read_text(encoding="utf-8"))

    @app.get("/api/catalogue")
    def craft_catalogue(item_class: str = ""):
        """Every craft the app knows about, priced, and whether the simulator can do it."""
        g, lg = gd(), league()
        rows = catalogue.rows(g, item_class)
        prices = {n: poeninja.price_of(st.conn, lg, n) if lg else None for n in {n for r in rows for n in r["cost"]}}
        for r in rows:
            known = [prices[n] for n in r["cost"]]
            r["chaos"] = sum(p["chaos_value"] * v for p, v in zip(known, r["cost"].values())) if known and all(known) else None
        return {"rows": rows, "item_classes": sorted({c for o in g.bench_options for c in o.get("item_classes") or []}),
                "links": catalogue.LISTS["links"], "read_on": catalogue.LISTS["read_on"],
                "hand_kept_lists_current": versions.major_minor(g.version) == catalogue.LISTS["reviewed_for_patch"]}

    # ------------------------------------------------------------ knowledge
    @app.get("/api/bases")
    def bases(q: str = "", limit: int = 50):
        return [
            {"id": b.id, "name": b.name, "item_class": b.item_class, "domain": b.domain, "drop_level": b.drop_level, "tags": b.tags,
             "icon": b.icon}
            for b in gd().search_bases(q, limit)
        ]

    @app.get("/api/base-reference")
    def base_reference(q: str = "", item_class: str = "", limit: int = 60):
        """Craftable bases with what limits crafting on them: requirements, affix slots, influences,
        blocked modifier types and the item level that unlocks the highest modifier tiers."""
        g, q = gd(), q.lower().strip()
        hits = [b for b in g.craftable_bases if b.item_class != "HiddenItem" and (not item_class or b.item_class == item_class)
                and (not q or q in b.name.lower() or q in b.item_class.lower() or any(q in g.mods[i].text.lower() for i in b.implicits if i in g.mods))]
        hits.sort(key=lambda b: (b.item_class, -b.drop_level, b.name))
        out = []
        for b in hits[:min(limit, 200)]:
            view = ItemView(g, ItemState(b.id, 100, "rare"))
            pool = eligible_pool(g, view.item)
            lvl, st, dx, it = b.requirements
            out.append({
                "name": b.name, "item_class": b.item_class, "icon": b.icon, "drop_level": b.drop_level,
                "requires": {"level": lvl, "strength": st, "dexterity": dx, "intelligence": it},
                "stats": [list(x) for x in b.stats], "implicits": [g.mods[i].text for i in b.implicits if i in g.mods],
                "prefixes": view.max_affixes("prefix"), "suffixes": view.max_affixes("suffix"),
                "influences": [i for i in INFLUENCES if b.influence_tags or g.influence_tag(b, i)],
                "blocked": sorted(b.blocked_tags), "mods": len(pool),
                "top_tier_ilvl": max((e.mod.required_level for e in pool), default=0)})
        return {"classes": sorted({b.item_class for b in g.craftable_bases} - {"HiddenItem"}), "total": len(hits), "bases": out}

    @app.get("/api/mods")
    def mods(q: str = "", limit: int = Query(100, ge=1, le=500)):
        """Modifier search over the whole game data: text, prefix/suffix, group, item level and the base tags it rolls on with their weights."""
        g = gd()
        hits = g.search_mods(q, 100_000) if q.strip() else []
        return {"source": g.manifest.get("source", ""), "game_version": g.version, "imported_at": g.manifest.get("imported_at", ""),
                "total": len(hits), "mods": [
                    {"id": m.id, "name": m.name, "text": m.text, "type": m.type, "affix": m.generation_type, "domain": m.domain,
                     "ilvl": m.required_level, "groups": m.groups, "tags": m.implicit_tags, "essence_only": m.is_essence_only,
                     "rolls_on": [[t, w] for t, w in m.spawn_weights if w > 0]}
                    for m in sorted(hits, key=lambda m: (m.type, m.required_level))[:limit]]}

    @app.get("/api/modpool")
    def modpool(base: str, ilvl: int = 84, rarity: str = "rare", influences: str = ""):
        g = gd()
        b = g.bases_by_name.get(base) or g.bases.get(base)
        if b is None:
            raise HTTPException(404, f"unknown base {base!r}")
        infl = frozenset(i.strip().lower() for i in influences.split(",") if i.strip())
        item = ItemState(b.id, ilvl, rarity, influences=infl)
        tags = ItemView(g, item).tags()
        pool = eligible_pool(g, item)
        out = []
        for e in sorted(pool, key=lambda e: (e.mod.generation_type, e.mod.type, e.mod.required_level)):
            tier, ntiers = tier_index(g, b, e.mod, tags)
            out.append({"id": e.mod.id, "name": e.mod.name, "text": e.mod.text, "type": e.mod.type,
                        "affix": e.mod.generation_type, "tier": tier, "tiers": ntiers, "ilvl": e.mod.required_level,
                        "weight": e.weight, "probability": e.probability, "tags": e.mod.implicit_tags})
        return {"base": b.name, "item_class": b.item_class, "item_level": ilvl, "influences": sorted(infl),
                "tags": sorted(tags), "total_weight": sum(e.weight for e in pool), "mods": out,
                "probability_kind": "exact (normalised spawn weights from game data)"}

    # ------------------------------------------------------------ items
    @app.post("/api/items/parse")
    def parse_item(body: ParseIn):
        g = gd()
        parsed = ItemParser(g).parse(body.text)
        state = parsed.to_item_state()
        resp = asdict(parsed)
        for pm in resp["mods"]:
            if pm["mod_id"]:
                m = g.mods[pm["mod_id"]]
                pm["text"] = m.text
                pm["mod_type"] = m.type
        resp["item_state_complete"] = state is not None
        if state is not None:
            view = ItemView(g, state)
            resp["open_prefixes"] = view.open_slots("prefix")
            resp["open_suffixes"] = view.open_slots("suffix")
            resp["valid_actions"] = workbench.action_states(g, state)
            resp["not_modelled"] = [{"name": n, "why": w} for n, w in NOT_MODELLED]
            resp["eldritch"] = {side: {"text": g.mods[mid].text, "tier": ELDRITCH_TIERS.get(eldritch_tier(mid), "?")}
                                for side, mid in (("exarch", state.exarch), ("eater", state.eater)) if mid}
            resp["eldritch_dominant"] = dominant_side(state)
            bench = next(a for a in resp["valid_actions"] if a["id"] == "bench_craft")
            resp["bench_options"] = [{"text": o["label"], "affix": g.mods[o["params"]["mod_id"]].generation_type, "cost": o["cost"],
                                      "chaos": chaos_of(o["cost"])} for o in bench["options"]]
        return resp

    # ------------------------------------------------------------ Craft tab (engine/workbench.py)
    @app.post("/api/craft")
    def craft(body: CraftIn):
        """Simulated crafting by click. The item lives in the browser; nothing happens in the game."""
        g, rng = gd(), random.Random()
        wants = [ModRequirement(w.mod_type, w.max_tier) for w in body.wants]
        used, uses = {}, 0
        try:
            if body.item is not None:
                item = workbench.from_json(g, body.item)
            elif body.item_text:
                parsed = ItemParser(g).parse(body.item_text)
                item = parsed.to_item_state()
                if item is None:
                    raise InvalidAction("Not every mod could be identified. Copy the item in game with Ctrl+Alt+C (not Ctrl+C). " + " ".join(parsed.warnings))
                item = workbench.from_json(g, workbench.to_json(item))
            else:
                item = workbench.from_json(g, {"base_id": _base(body.base).id, "item_level": body.item_level,
                                               "influences": [i.lower() for i in body.influences]})
            if body.do == "action":
                if body.at_least > len(wants):
                    raise InvalidAction("choose wanted mods first (click tiers in the tables below)")
                item, used, uses = workbench.craft(g, item, body.action, body.params, rng, wants, body.at_least)
            elif body.do == "add":
                item = workbench.add_mod(g, item, body.mod_id, rng)
            elif body.do in ("remove", "fracture"):
                item = workbench.edit_mod(g, item, body.index, body.do)
        except InvalidAction as e:
            raise HTTPException(422, str(e))
        view = workbench.describe(g, item, wants)
        for a in view["actions"]:
            a["chaos"] = chaos_of(a["cost"]) if a["cost"] else None
        return {"item": workbench.to_json(item), "view": view, "used": used, "chaos": chaos_of(used) if used else 0, "uses": uses,
                "reached": not body.at_least or view["wanted_hit"] >= body.at_least}

    @app.post("/api/craft/chances")
    def craft_chances(body: ChancesIn):
        """For each method usable now: the chance that one use gives the item more of the wanted mods.
        Exact for methods that add one mod (from the game's mod weights), otherwise an estimate from tries."""
        g = gd()
        try:
            item = workbench.from_json(g, body.item)
        except InvalidAction as e:
            raise HTTPException(422, str(e))
        wants = [ModRequirement(w.mod_type, w.max_tier) for w in body.wants]
        have = lambda it: sum(Target([w]).met_by(g, it) for w in wants)  # noqa: E731
        now_hits, rng, out = have(item), random.Random(0), {}
        for a in workbench.action_states(g, item):
            if a["state"] != "now":
                continue
            if a["id"] in ("exalted", "augmentation", "regal"):
                start = item.with_(rarity="rare") if a["id"] == "regal" else item
                out[a["id"]] = {"p": exact_next_mod_probability(g, start, Target(wants)), "exact": True}
                continue
            n, hits = 200, 0
            for _ in range(n):
                hits += have(apply_action(g, item, a["id"], rng)) > now_hits
            lo, hi = wilson_interval(hits, n)
            out[a["id"]] = {"p": hits / n, "exact": False, "low": lo, "high": hi, "tries": n}
        return {"have": now_hits, "of": len(wants), "chances": out}

    @app.post("/api/craft/target")
    def craft_target(body: ChancesIn):
        """Can the wanted mods be on this item at all, the chance of each per new random modifier, and which
        methods with a choice (essences, Harvest tags, fossils) raise it. Only game data and virtual tries."""
        g = gd()
        try:
            item = workbench.from_json(g, body.item)
        except InvalidAction as e:
            raise HTTPException(422, str(e))
        wants = [ModRequirement(w.mod_type, w.max_tier) for w in body.wants]
        view, problems, rows = ItemView(g, item), [], []
        tags = view.tags()
        rare = item if item.rarity == "rare" else item.with_(rarity="rare", explicits=tuple(m for m in item.explicits if m.fractured))
        full = [e.mod for e in eligible_pool(g, ItemState(item.base_id, 100, "rare", influences=item.influences))]
        if item.corrupted:
            problems.append("The item is corrupted: crafting methods cannot change it any more.")
        groups: dict[str, str] = {}
        for w in wants:
            family = [m for m in full if m.type == w.mod_type]
            ok = [m for m in family if tier_index(g, view.base, m, tags)[0] <= w.max_tier]
            if not ok:
                problems.append(f"{w.mod_type} tier {w.max_tier} or better cannot roll on {view.base.name}"
                                + (" with these influences" if item.influences else "") + ", even at item level 100.")
                continue
            for grp in ok[0].groups:
                if grp in groups and groups[grp] != w.mod_type:
                    problems.append(f"{groups[grp]} and {w.mod_type} are in the same modifier group: an item holds only one of them.")
                groups[grp] = w.mod_type
            lower = ModRequirement(w.mod_type, w.max_tier + 1) if w.max_tier < tier_index(g, view.base, family[0], tags)[1] else None
            met = Target([w]).met_by(g, item)
            # a worse tier of the same group already on the item blocks new rolls of it until it is gone
            blocker = next((m.text for mi, m in view.mods() if not met and set(m.groups) & set(ok[0].groups)), None)
            rows.append({"mod_type": w.mod_type, "max_tier": w.max_tier, "affix": ok[0].generation_type, "text": ok[0].text,
                         "have": met, "blocked_by": blocker, "need_ilvl": min(m.required_level for m in ok),
                         "p_next": exact_next_mod_probability(g, rare, Target([w])),
                         "p_next_lower_tier": exact_next_mod_probability(g, rare, Target([lower])) if lower else None})
        rv = ItemView(g, rare)
        for side in ("prefix", "suffix"):
            wanted = sum(r["affix"] == side for r in rows)
            room = rv.max_affixes(side) - sum(1 for mi, m in rv.mods() if mi.fractured and m.generation_type == side
                                              and not any(Target([w]).met_by(g, item) and w.mod_type == m.type for w in wants))
            if wanted > room:
                problems.append(f"{wanted} wanted {side}es, but this item has room for {room}.")
        for r in rows:
            if r["need_ilvl"] > item.item_level:
                problems.append(f"{r['mod_type']} tier {r['max_tier']} or better needs item level {r['need_ilvl']}; this item is {item.item_level}.")
        # methods that need a choice: their chance is not on the method buttons
        have = lambda it: sum(Target([w]).met_by(g, it) for w in wants)  # noqa: E731
        now_hits, rng, methods = have(item), random.Random(0), []
        want_tags = {t for m in full for w in wants if m.type == w.mod_type for t in m.implicit_tags}
        states = {a["id"]: a for a in workbench.action_states(g, item)} if not item.corrupted and now_hits < len(wants) else {}
        for aid, n in (("essence", 1), ("harvest_reforge", 200), ("fossil", 100)):
            for o in (states.get(aid) or {}).get("options", []):
                if aid == "harvest_reforge" and o["params"]["tag"] not in want_tags:
                    continue
                if aid == "essence":  # it forces one modifier: that one has to be wanted, luck in the rest does not count
                    forced = g.mods.get(g.essences_by_name[o["params"]["essence_name"]][1]["mods"].get(view.base.item_class))
                    hits = int(bool(forced) and any(forced.type == w.mod_type and not Target([w]).met_by(g, item)
                                                    and tier_index(g, view.base, forced, tags)[0] <= w.max_tier for w in wants))
                elif apply_action(g, item, aid, rng, **o["params"]).corrupted:
                    continue  # e.g. Bloodstained Fossil: a corrupted item cannot be crafted further
                else:
                    hits = sum(have(apply_action(g, item, aid, rng, **o["params"])) > now_hits for _ in range(n))
                if not hits:
                    continue
                lo, hi = wilson_interval(hits, n)
                methods.append({"action": aid, "params": o["params"], "cost": o["cost"],
                                "label": f"Harvest: Reforge with {o['label']}" if aid == "harvest_reforge" else o["label"],
                                "p": hits / n, "exact": aid == "essence", "low": lo, "high": hi, "tries": n})
        methods.sort(key=lambda m: -m["p"])
        return {"possible": not problems, "problems": problems, "wants": rows, "methods": methods[:10],
                "note": "Essences force their modifier, so one use is enough to know. Harvest and fossil chances are estimates from virtual tries."}

    @app.get("/api/item-info")
    def item_info():
        """Name -> the game's own description (currency, essences, fossils, oils, ...), shown when hovering a picture."""
        return {b.name: b.description for b in gd().bases.values() if b.description and b.release_state == "released"}

    @app.get("/api/icons")
    def icons():
        """Currency name -> official picture address (from the stored price lists)."""
        return poeninja.icons(st.conn, league())

    # ------------------------------------------------------------ overlay (poeci/overlay.py)
    def overlay_goal() -> dict | None:
        saved = db.get_setting(st.conn, "overlay_goal")
        return json.loads(saved) if saved else None

    def overlay_parts(goal: dict):
        # the overlay checks prefixes and suffixes; Eldritch implicit wants are only for the route plan
        wants = [Want(w["mod_type"], w["max_tier"], w["bench"]) for w in goal["wants"] if not w.get("implicit")]
        reqs = [ModRequirement(w.mod_type, w.max_tier) for w in wants]
        return wants, recipe_from_json(goal["name"], goal["steps"], reqs) if goal["steps"] else None

    @app.get("/api/overlay")
    def overlay_show():
        goal = overlay_goal()
        if goal is None:
            return {"wants": [], "mods": [], "first_step": ""}
        g, b = gd(), _base(goal["base"])
        wants, recipe = overlay_parts(goal)
        texts = worst_accepted_mods(g, ItemState(b.id, goal["item_level"], influences=frozenset(i.lower() for i in goal["influences"])), wants)
        return {**goal, "mods": [{"state": "bench" if w.bench else "wanted",
                                  "text": (texts[w.mod_type].text if w.mod_type in texts else w.mod_type) + ("" if w.bench else " or better")} for w in wants],
                "first_step": f"Step 1: {describe_step(g, recipe.steps[0])}" if recipe else ""}

    @app.post("/api/overlay")
    def overlay_set(body: OverlayIn):
        """Set the craft the overlay checks copied items against, and open the window."""
        _base(body.base)
        try:
            overlay_parts(body.model_dump())
        except InvalidAction as e:
            raise HTTPException(422, str(e))
        body.requested_at = datetime.now(timezone.utc).isoformat()
        db.set_setting(st.conn, "overlay_goal", body.model_dump_json())
        return {"opened": open_overlay("--show")}

    @app.post("/api/overlay/check")
    def overlay_check(body: ParseIn):
        g = gd()
        goal = overlay_goal()
        if goal is None:
            raise HTTPException(422, "No goal set. In the app, open Route Planner or Recipes and click 'Show in overlay'.")
        parsed = ItemParser(g).parse(body.text)
        if parsed.base_id not in g.bases or not g.bases[parsed.base_id].craftable or parsed.rarity == "Unique":
            raise HTTPException(422, "This item cannot be crafted with currency (or its base is unknown).")
        state = parsed.to_item_state()
        if state is None:
            raise HTTPException(422, "Not every mod could be identified. Copy with Ctrl+Alt+C (not Ctrl+C).")
        wants, recipe = overlay_parts(goal)
        warning = "" if g.bases[state.base_id].name == goal["base"] else f"Your goal is set for {goal['base']}."
        return {"name": goal["name"], "warning": warning, **check_item(g, state, wants, recipe)}

    # ------------------------------------------------------------ item captured in game (overlay -> app window)
    def latest_capture() -> dict | None:
        saved = db.get_setting(st.conn, "capture")
        return json.loads(saved) if saved else None

    def save_capture(text: str, source: str) -> dict:
        """Keep the newest item copied or read in game; the app window analyses it and reports back."""
        g, old = gd(), latest_capture()
        parsed = ItemParser(g).parse(text)
        cap = {"id": (old["id"] + 1) if old else 1, "at": datetime.now(timezone.utc).isoformat(), "source": source, "text": text,
               "name": parsed.name or "", "base": g.bases[parsed.base_id].name if parsed.base_id in g.bases else "",
               "item_level": parsed.item_level, "status": "new", "note": ""}
        db.set_setting(st.conn, "capture", json.dumps(cap))
        return cap

    @app.post("/api/captures")
    def capture_item(body: CaptureIn):
        if not (body.text.startswith("Item Class:") and "Rarity:" in body.text):
            raise HTTPException(422, "This is not a Path of Exile item. In game, hover the item and press Ctrl+Alt+C.")
        return save_capture(body.text, body.source)

    @app.get("/api/captures/latest")
    def capture_latest():
        return latest_capture() or {"id": 0}

    @app.post("/api/captures/{cid}/status")
    def capture_status(cid: int, body: CaptureStatusIn):
        cap = latest_capture()
        if cap is None or cap["id"] != cid:
            raise HTTPException(404, "A newer item was captured in the meantime.")
        cap.update(status=body.status, note=body.note)
        db.set_setting(st.conn, "capture", json.dumps(cap))
        return cap

    @app.post("/api/overlay/screen")
    async def overlay_screen(body: ScreenIn):
        """Live overlay: the item text on screen compared with the goal. Only looks at the screen; never acts in the game.
        'maybe' rows are lines that only look like a wanted mod: the overlay asks the user to confirm them."""
        goal = overlay_goal()
        lines = body.lines
        if lines is None:
            try:
                lines = await asyncio.to_thread(screen.read_text, None)
            except (screen.ScreenError, subprocess.TimeoutExpired) as e:
                raise HTTPException(422, str(e))
        g = gd()
        read = screen.read_mods(g, [ln[:300] for ln in lines], goal["base"] if goal else None)
        captured = None
        if read["base"] and read["mods"]:  # an item tooltip: keep it for the app unless it is the one kept last time
            text = screen.as_item_text(g, lines, read)
            last = latest_capture()
            if not last or last["source"] != "screen" or last["text"] != text:
                captured = save_capture(text, "screen")
        if goal is None:
            return {"name": "", "base": read["base"], "seen": 0, "lines": len(lines), "mods": [], "captured": captured}
        b = _base(goal["base"])
        wants, _ = overlay_parts(goal)
        texts = worst_accepted_mods(g, ItemState(b.id, goal["item_level"], influences=frozenset(i.lower() for i in goal["influences"])), wants)
        rows = []
        for w in wants:
            found = [m for m in read["mods"] if m["mod_type"] == w.mod_type]
            sure = [m for m in found if m["sure"] and m["tier"]]
            state = ("hit" if any(m["tier"] <= w.max_tier for m in sure) else "low tier" if sure
                     else "maybe" if found else "bench" if w.bench else "missing")
            rows.append({"mod_type": w.mod_type, "text": texts[w.mod_type].text if w.mod_type in texts else w.mod_type, "state": state,
                         "line": found[0]["line"] if found else ""})
        return {"name": goal["name"], "base": read["base"], "seen": len(read["mods"]), "lines": len(lines), "mods": rows, "captured": captured}

    @app.post("/api/items/trade_link")
    def item_trade_link(body: ParseIn):
        """Search link for items like this one: same base, its rolled mods at their tier or better."""
        g = gd()
        if not league():
            raise HTTPException(422, "select a league first")
        parsed = ItemParser(g).parse(body.text)
        b = g.bases.get(parsed.base_id or "")
        if b is None:
            raise HTTPException(422, "base type not recognised")
        wants = [Want(g.mods[m.mod_id].type, m.tier or 99, bench=m.crafted) for m in parsed.mods if m.mod_id]
        try:
            filters, notes, min_edps = trade.stat_filters(
                g, ItemState(b.id, parsed.item_level or 1, influences=frozenset(parsed.influences)), wants,
                trade.load_stats(g.version))
        except Exception as e:  # noqa: BLE001 - shown to the user
            raise HTTPException(502, f"No trade link: {e}")
        skipped = sum(1 for m in parsed.mods if not m.mod_id)
        if skipped:
            notes.append(f"{skipped} mod(s) not identified exactly (ambiguous/unmatched) are left out.")
        return {"url": trade.search_url(league(), b.game_name, filters, min_edps), "notes": notes}

    def import_item(g: GameData, parser: ItemParser, e: dict) -> dict:
        """Name, base and the wanted mods for a crafting plan, from an imported item's text.
        Unclear mods are listed, not guessed; an unclear tier means any tier until you set one."""
        if "text" not in e:
            return e
        p = parser.parse(e["text"])
        b = g.bases.get(p.base_id or "")  # tiers depend on the base's tags, not on the other mods
        tags = ItemView(g, ItemState(b.id, p.item_level or 1, influences=frozenset(p.influences))).tags() if b else None
        wants, left_out = [], []
        for m in p.mods:
            types = {g.mods[m.mod_id].type} if m.status == "matched" else {g.mods[c].type for c in m.candidates if c in g.mods}
            if len(types) != 1:
                left_out.append(" / ".join(m.lines))
            elif all(w["mod_type"] not in types for w in wants):  # a hybrid mod can be read twice
                wants.append({"mod_type": types.pop(), "max_tier": (m.tier or (b and tier_index(g, b, g.mods[m.mod_id], tags)[0]) or 99) if m.status == "matched" else 99,
                              "bench": m.crafted, "text": " / ".join(m.lines), "tier_unclear": m.status != "matched"})
        e.update(name=p.name, base=p.base_name if b else None, rarity=p.rarity, item_level=p.item_level or e.get("item_level"),
                 influences=p.influences, wants=wants, left_out=left_out, warnings=p.warnings)
        return e

    @app.post("/api/pob")
    def pob_import(body: PobIn):
        """A build (Path of Building code or file) or pasted item texts: character, item sets with stages,
        and each item with the wanted mods for a crafting plan."""
        g = gd()
        try:
            out = pob.read(body.code)
        except pob.PobError as e:
            raise HTTPException(422, str(e))
        parser = ItemParser(g)
        for e in out["items"]:
            import_item(g, parser, e)
        return {**out, "assumed_item_level": pob.ASSUMED_ITEM_LEVEL}

    @app.post("/api/pob/item")
    def pob_item(body: PobItemIn):
        """One imported item read again after you corrected its text."""
        e = {"text": body.text if pob.SEP in body.text else None, "item_level_assumed": "Item Level:" not in body.text}
        if e["text"] is None:
            try:
                e["text"] = pob.to_clipboard(body.text)
            except pob.PobError as err:
                raise HTTPException(422, f"Cannot read this item text: {err}")
        return import_item(gd(), ItemParser(gd()), e)

    @app.post("/api/builds")
    def save_build(body: BuildIn):
        """A craft project: the original build code plus the reviewed items (stages, edits, removals)."""
        now_ = datetime.now(timezone.utc).isoformat(timespec="seconds")
        items = json.dumps(body.items)
        if body.id:
            cur = st.conn.execute("UPDATE build_projects SET name=?, items=?, updated_at=? WHERE id=?", (body.name, items, now_, body.id))
            if not cur.rowcount:
                raise HTTPException(404, "this craft project no longer exists")
            pid = body.id
        else:
            if not body.code.strip():
                raise HTTPException(422, "the original build code is missing")
            pid = st.conn.execute("INSERT INTO build_projects(name, code, items, created_at, updated_at) VALUES (?,?,?,?,?)",
                                  (body.name, body.code, items, now_, now_)).lastrowid
        st.conn.commit()
        return {"id": pid}

    @app.get("/api/builds")
    def list_builds():
        return [{"id": r["id"], "name": r["name"], "items": len(json.loads(r["items"])), "updated_at": r["updated_at"]}
                for r in st.conn.execute("SELECT * FROM build_projects ORDER BY updated_at DESC, id DESC")]

    @app.get("/api/builds/{pid}")
    def get_build(pid: int):
        r = st.conn.execute("SELECT * FROM build_projects WHERE id=?", (pid,)).fetchone()
        if r is None:
            raise HTTPException(404, "this craft project no longer exists")
        return {**dict(r), "items": json.loads(r["items"])}

    @app.delete("/api/builds/{pid}")
    def delete_build(pid: int):
        st.conn.execute("DELETE FROM build_projects WHERE id=?", (pid,))
        st.conn.commit()
        return {"deleted": pid}

    # ------------------------------------------------------------ simulation
    def sim_start(body: SimStartIn) -> ItemState:
        g = gd()
        if body.item_text:
            parsed = ItemParser(g).parse(body.item_text)
            start = parsed.to_item_state()
            if start is None:
                raise HTTPException(422, "The item could not be fully identified. Copy it in game with Ctrl+Alt+C (not Ctrl+C). " + " ".join(parsed.warnings))
            return start
        b = g.bases_by_name.get(body.base) or g.bases.get(body.base)
        if b is None:
            raise HTTPException(404, f"Unknown base {body.base!r}: pick one from the list.")
        return ItemState(b.id, body.item_level, body.rarity, influences=frozenset(i.lower() for i in body.influences))

    @app.post("/api/simulate/actions")
    def simulate_actions(body: SimStartIn):
        """The start item as the Craft tab shows it, with every crafting method: usable now, or why not."""
        start = sim_start(body)
        return {**workbench.describe(gd(), start), "item": workbench.to_json(start)}

    @app.post("/api/simulate")
    def simulate(body: SimIn):
        g, start = gd(), sim_start(body)
        if not body.target:
            raise HTTPException(422, "Choose at least one wanted modifier (the target).")
        target = Target([ModRequirement(r.mod_type, r.max_tier) for r in body.target])
        if body.runs * body.max_attempts > 5_000_000:
            raise HTTPException(422, "runs x max_attempts too large for an interactive request")
        key = (g.version, body.model_dump_json())
        res = st.sim_cache.get(key)
        if res is None:
            try:
                res = simulate_repeat_until(g, start, body.action, target, runs=body.runs, max_attempts=body.max_attempts,
                                            seed=body.seed, params=body.params)
            except InvalidAction as e:
                raise HTTPException(422, str(e))
            if len(st.sim_cache) > 64:
                st.sim_cache.pop(next(iter(st.sim_cache)))
            st.sim_cache[key] = res
        out = asdict(res)
        info = ACTIONS[body.action]
        try:  # what one attempt uses: currency, essence, fossils + resonator, lifeforce, beast, bench cost
            cost = cost_of(g, body.action, body.params, start)
        except (InvalidAction, KeyError):
            cost = {}
        prices = {n: poeninja.price_of(st.conn, league(), n) for n in cost} if league() else {}
        price = None
        if cost and prices and all(prices.values()):
            price = {"chaos_value": sum(v * prices[n]["chaos_value"] for n, v in cost.items()), "uses": cost}
        out["price_per_attempt"] = price
        if price and res.attempts_mean is not None:
            out["expected_cost_chaos"] = res.attempts_mean * price["chaos_value"]
            out["p95_cost_chaos"] = (res.attempts_p95 or 0) * price["chaos_value"]
        if info.fn.__name__ in ("exalted", "regal", "augmentation"):
            try:
                out["exact_first_attempt_probability"] = exact_next_mod_probability(
                    g, start.with_(rarity="rare") if info.id == "regal" else start, target)
            except Exception:  # noqa: BLE001
                pass
        out["rules_verified_for_current_data"] = versions.status(st.conn, g.version)["rules_verified_for_current_data"]
        out.update(game_data=g.version, rules_patch=versions.load_registry()["verified_for_patch"], action_status=info.status,
                   league=league(), exact=out.get("exact_first_attempt_probability") is not None)
        # what the page shows: the start item, the target in game words and one example run, try by try
        reqs = [ModRequirement(r.mod_type, r.max_tier) for r in body.target]
        out["start"] = workbench.describe(g, start, reqs)
        texts = worst_accepted_mods(g, start, [Want(r.mod_type, r.max_tier) for r in body.target])
        out["target_text"] = [{"mod_type": r.mod_type, "max_tier": r.max_tier, "text": texts[r.mod_type].text if r.mod_type in texts else r.mod_type}
                              for r in body.target]
        rng, item, example = random.Random(body.seed), start, []
        before = workbench.describe(g, item, reqs)["mods"]
        for k in range(1, 9):
            try:
                used = cost_of(g, body.action, body.params, item)
            except (InvalidAction, KeyError):
                used = {}
            item = apply_action(g, item, body.action, rng, **body.params)
            done, view = target.met_by(g, item), workbench.describe(g, item, reqs)
            old, new = {m["text"] for m in before}, {m["text"] for m in view["mods"]}
            example.append({"try": k, "used": used, "rarity": view["rarity"], "done": done,
                            "mods": [{"text": m["text"], "affix": m["affix"], "tier": m["tier"], "wanted": m["wanted"], "new": m["text"] not in old} for m in view["mods"]],
                            "removed": [m["text"] for m in before if m["text"] not in new]})
            before = view["mods"]
            if done:
                break
        out["example"] = example
        return out

    @app.post("/api/plan")
    def plan(body: PlanIn):
        g = gd()
        b = g.bases_by_name.get(body.base) or g.bases.get(body.base)
        if b is None:
            raise HTTPException(404, f"unknown base {body.base!r}")
        wants = [Want(w.mod_type, w.max_tier, w.bench, w.implicit) for w in body.wants]
        infl = frozenset(i.lower() for i in body.influences)
        try:
            routes = plan_routes(g, b.id, body.item_level, wants, influences=infl, seed=body.seed, budget_s=body.budget_s)
        except InvalidAction as e:
            raise HTTPException(422, str(e))
        similar = _similar_recipes(g, b, wants, guides()["recipes"] + recipe_list())
        for r in similar:
            route = _try_recipe(g, ItemState(b.id, body.item_level, influences=infl), wants, r, body.seed, body.budget_s)
            r["tried"] = route is not None
            if route is not None and route.successes:
                routes.append(route)
        lg = league()
        out = _price_routes(st.conn, lg, routes)
        out = _rank(out)
        divine = poeninja.price_of(st.conn, lg, "Divine Orb") if lg else None
        base_price = poeninja.price_of(st.conn, lg, b.game_name) if lg else None
        trade_url, trade_notes = None, []
        if lg:
            try:
                filters, trade_notes, min_edps = trade.stat_filters(
                    g, ItemState(b.id, body.item_level, influences=infl), wants, trade.load_stats(g.version))
                trade_url = trade.search_url(lg, b.game_name, filters, min_edps)
            except Exception as e:  # noqa: BLE001 - the plan is still useful without a link
                trade_notes = [f"No trade link: {e}"]
        worst = worst_accepted_mods(g, ItemState(b.id, body.item_level, influences=infl), wants)
        wants_text = [{"mod_type": w.mod_type, "max_tier": w.max_tier, "bench": w.bench,
                       "text": BenchCraft(g, b.item_class, w).text if w.bench
                       else worst[w.mod_type].text if w.mod_type in worst else w.mod_type} for w in wants]
        key = _plan_key(body)
        saved = st.conn.execute("SELECT sale_chaos FROM saved_plans WHERE league=? AND key=?", (lg, key)).fetchone()
        return {"base": b.name, "routes": out, "similar_recipes": similar, "divine_chaos": divine["chaos_value"] if divine else None,
                "base_price": base_price, "league": lg or None, "key": key, "item_level": body.item_level,
                "influences": sorted(infl), "wants_text": wants_text, "game_version": g.version,
                "prices_as_of": versions.status(st.conn, g.version).get("latest_market_update"),
                "trade_url": trade_url, "trade_notes": trade_notes, "saved_sale_chaos": saved["sale_chaos"] if saved else None,
                "not_modelled": [f"{n} ({why})" for n, why in NOT_MODELLED],
                "rules_verified_for_current_data": versions.status(st.conn, g.version)["rules_verified_for_current_data"]}

    # ------------------------------------------------------------ community / saved recipes
    def _base(name: str):
        b = gd().bases_by_name.get(name) or gd().bases.get(name)
        if b is None:
            raise HTTPException(404, f"unknown base {name!r}")
        return b

    @app.get("/api/guides")
    def guides():
        """Guide library: Craft of Exile's guide index (links) and our recipes/notes from the written guides."""
        out, lg = json.loads(GUIDES.read_text(encoding="utf-8")), league()
        for r in out["recipes"]:
            r["parts"] = parts.recipe_parts(r)
            r["labels"] = parts.labels([k for k, _ in r["parts"]] + (["influenced"] if r["influences"] else []))
        for r in out["notes_only"]:
            r["labels"] = parts.labels([], *r["summary"])
        for c in out["sheet"]["crafts"]:
            c["parts"] = [[parts.kind_of(n), n] for n in c["uses"]]
            c["labels"] = parts.labels([k for k, _ in c["parts"]], *c["summary"])
        prices = {n: poeninja.price_of(st.conn, lg, n) for n in {e["icon"] for e in out["handbook"]["entries"]} - {""}} if lg else {}
        return out | {"league": lg, "prices": {n: p["chaos_value"] for n, p in prices.items() if p}}

    @app.get("/api/sheet")
    def sheet_tabs():
        """The saved og itemcraft spreadsheet: texts and pictures of every tab with their position."""
        return sheet.load()

    @app.post("/api/sheet")
    def sheet_save():
        """Save the newest version of the spreadsheet on this PC."""
        try:
            sheet.save()
        except Exception as e:  # noqa: BLE001 - the saved version stays in use
            raise HTTPException(502, f"the spreadsheet could not be saved: {e}")
        return sheet.load()

    @app.get("/api/sheet/image/{name}")
    def sheet_image(name: str):
        data = sheet.image(name)
        if data is None:
            raise HTTPException(404, "no such picture")
        return Response(data, media_type="image/" + name.rsplit(".", 1)[1].replace("jpg", "jpeg"), headers={"Cache-Control": "no-cache"})

    # ------------------------------------------------------------ screenshots: kept with a recipe, read into mods
    PICTURE_KINDS = {b"\x89PNG": "png", b"\xff\xd8\xff": "jpg", b"BM": "bmp"}

    async def picture_body(request: Request) -> tuple[bytes, str]:
        data = await request.body()
        kind = next((k for magic, k in PICTURE_KINDS.items() if data.startswith(magic)), None)
        if kind is None or len(data) > 15_000_000:
            raise HTTPException(422, "send a PNG, JPEG or BMP picture of at most 15 MB")
        return data, kind

    @app.post("/api/recipes/pictures")
    async def picture_save(request: Request):
        """Stores a screenshot next to the database (never uploaded anywhere); the name is its content hash."""
        data, kind = await picture_body(request)
        name = hashlib.sha256(data).hexdigest()[:24] + "." + kind
        folder = config.DATA_DIR / "recipe_pictures"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        return {"ref": name}

    @app.get("/api/recipes/pictures/{name}")
    def picture_get(name: str):
        if not re.fullmatch(r"[0-9a-f]{24}\.(png|jpg|bmp)", name) or not (path := config.DATA_DIR / "recipe_pictures" / name).is_file():
            raise HTTPException(404, "no such picture")
        return Response(path.read_bytes(), media_type={"png": "image/png", "jpg": "image/jpeg", "bmp": "image/bmp"}[name[-3:]])

    @app.post("/api/screen/read")
    async def screen_read(request: Request, base: str | None = None):
        """Text in a picture and the mods it shows; uncertain lines are marked for the user to check."""
        data, _ = await picture_body(request)
        try:
            lines = await asyncio.to_thread(screen.read_text, data)
        except (screen.ScreenError, subprocess.TimeoutExpired) as e:
            raise HTTPException(422, str(e))
        return {"lines": lines, **screen.read_mods(gd(), lines, base)}

    # ------------------------------------------------------------ my notes (journal)
    JOURNAL_JSON = ("items", "pictures", "atlas_nodes", "links")

    @app.get("/api/journal")
    def journal_list():
        return [{**dict(r), **{k: json.loads(r[k]) for k in JOURNAL_JSON}}
                for r in st.conn.execute("SELECT * FROM journal ORDER BY updated_at DESC, id DESC")]

    @app.post("/api/journal")
    def journal_save(body: JournalIn):
        now_ = datetime.now(timezone.utc).isoformat(timespec="seconds")
        vals = [body.kind, body.title, body.body, body.league, *(json.dumps(getattr(body, k)) for k in JOURNAL_JSON)]
        if body.id:
            cur = st.conn.execute("UPDATE journal SET kind=?, title=?, body=?, league=?, items=?, pictures=?, atlas_nodes=?, links=?, updated_at=? WHERE id=?",
                                  (*vals, now_, body.id))
            if not cur.rowcount:
                raise HTTPException(404, "this note no longer exists")
            nid = body.id
        else:
            nid = st.conn.execute("INSERT INTO journal(kind, title, body, league, items, pictures, atlas_nodes, links, created_at, updated_at) "
                                  "VALUES (?,?,?,?,?,?,?,?,?,?)", (*vals, now_, now_)).lastrowid
        st.conn.commit()
        return {"id": nid}

    @app.delete("/api/journal/{nid}")
    def journal_delete(nid: int):
        st.conn.execute("DELETE FROM journal WHERE id=?", (nid,))
        st.conn.commit()
        return {"deleted": nid}

    # ------------------------------------------------------------ strategies, atlas tree, acts
    def current_patch() -> str:
        """The newest patch: the one the rules were checked for, or a newer one from the official notes."""
        return max([versions.load_registry()["verified_for_patch"], *patch_notes()["newer_patches"]], key=patch_check.ptuple)

    def saved_strategies() -> list[dict]:
        """Saved strategies with their patch check (only those with a patch: without one there is nothing to compare)."""
        out = []
        for r in st.conn.execute("SELECT * FROM strategies ORDER BY favourite DESC, updated_at DESC, id DESC"):
            d = {**dict(r), "nodes": json.loads(r["nodes"]), "favourite": bool(r["favourite"])}
            c = patch_check.check(f"{d['name']}\n{d['setup']}\n{d['notes']}", d["patch"], current_patch()) \
                if re.fullmatch(r"3\.\d+", d["patch"] or "") else {"status": None, "reasons": [], "changes": []}
            out.append({**d, "status": c["status"], "status_reasons": c["reasons"], "changes": c["changes"]})
        return out

    def source_review(title: str, text: str, when: str) -> dict:
        """Patch, named items with today's prices and the still-viable check for a video, post or pasted text."""
        g, lg = gd(), league()
        notes = json.loads(db.get_setting(st.conn, "patch_notes", "[]"))
        patch, how = patch_check.patch_of_source(title, text, when, notes)
        c = patch_check.check(f"{title}\n{text}", patch, current_patch())
        if unknown := patch_check.unknown_scarabs(g, text):
            c["reasons"].append("Not in today's game data (removed, renamed or a caption typo): " + ", ".join(unknown))
            c["status"] = "needs_review" if c["status"] == "viable" else c["status"]
        items = [{"name": n, "chaos": (p or {}).get("chaos_value")} for n in patch_check.items_in(g, f"{title}\n{text}")
                 for p in [poeninja.price_of(st.conn, lg, n) if lg else None]]
        return {"patch": patch, "patch_reason": how, "current_patch": current_patch(), "items": items, "check": c}

    @app.post("/api/sources/fetch")
    def source_fetch(body: LinkIn):
        """Captions of a YouTube video or a Reddit post (one link, when the user asks), checked for today's patch."""
        try:
            src = sources.fetch(body.url)
        except sources.SourceError as e:
            raise HTTPException(422, str(e))
        return {**src, **source_review(src["title"], f"{src['text']}\n{src.get('description', '')}", src["date"])}

    @app.post("/api/sources/check")
    def source_check(body: SourceTextIn):
        """The same check for text you pasted yourself (e.g. a Reddit post Reddit would not give the app)."""
        return source_review(body.title, f"{body.patch}\n{body.text}" if body.patch else body.text, "")

    @app.post("/api/crafts/results")
    def craft_result_add(body: CraftResultIn):
        d = {**body.model_dump(), "finished": int(body.finished), "league": league() or "", "game_version": gd().version}
        cur = st.conn.execute(f"INSERT INTO craft_results({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", tuple(d.values()))
        st.conn.commit()
        return {"id": cur.lastrowid}

    @app.get("/api/crafts/results")
    def craft_results():
        rows = [{**dict(r), "finished": bool(r["finished"])} for r in st.conn.execute("SELECT * FROM craft_results ORDER BY id DESC")]
        return {"results": rows, "learned": learning.learned(rows)}

    @app.delete("/api/crafts/results/{cid}")
    def craft_result_delete(cid: int):
        st.conn.execute("DELETE FROM craft_results WHERE id = ?", (cid,))
        st.conn.commit()
        return {"deleted": cid}

    @app.post("/api/sources/ai")
    def source_ai(body: SourceTextIn):
        """A strategy draft written by the local AI (if installed); labelled as AI, checked again by the rules."""
        text = f"{body.patch}\n{body.text}" if body.patch else body.text
        review = source_review(body.title, text, "")
        try:
            draft = ai_reader.write_strategy(body.title, text, review)
        except ai_reader.AIError as e:
            raise HTTPException(503, str(e))
        notes = ai_reader.as_text(draft)
        # the rules check what the AI wrote too: an item it names that no longer exists still counts
        again = source_review(body.title, f"{text}\n{notes}", "")
        return {"draft": draft, "notes": notes, "patch": review["patch"], "current_patch": review["current_patch"],
                "check": again["check"], "items": again["items"]}

    @app.get("/api/strategies")
    def strategies():
        """Your saved strategies, our starter texts with today's prices, and the Thread and boss tables."""
        saved = saved_strategies()
        info = json.loads(STRATEGIES.read_text(encoding="utf-8"))
        for s in info["starters"]:
            s["chaos"] = chaos_of(s["uses"]) if s["uses"] else None
        prices = {row[k]: chaos_of({row[k]: 1}) for table, k in (("threads", 0), ("bosses", 1)) for row in info[table]["rows"]}
        prices["Divine Orb"] = chaos_of({"Divine Orb": 1})
        return {**info, "saved": saved, "prices": prices}

    @app.post("/api/strategies")
    def strategy_save(body: StrategyIn):
        d = {**body.model_dump(exclude={"id"}), "nodes": json.dumps(body.nodes), "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if body.id is None:
            cur = st.conn.execute(f"INSERT INTO strategies({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", tuple(d.values()))
        else:
            cur = st.conn.execute(f"UPDATE strategies SET {', '.join(f'{k} = ?' for k in d)} WHERE id = ?", (*d.values(), body.id))
            if not cur.rowcount:
                raise HTTPException(404, "this strategy no longer exists")
        st.conn.commit()
        return {"id": body.id or cur.lastrowid}

    @app.put("/api/strategies/{sid}/favourite")
    def strategy_favourite(sid: int, favourite: bool = Body(..., embed=True)):
        if not st.conn.execute("UPDATE strategies SET favourite = ? WHERE id = ?", (int(favourite), sid)).rowcount:
            raise HTTPException(404, "no such strategy")
        st.conn.commit()
        return {"id": sid, "favourite": favourite}

    @app.delete("/api/strategies/{sid}")
    def strategy_delete(sid: int):
        st.conn.execute("DELETE FROM strategies WHERE id = ?", (sid,))
        st.conn.commit()
        return {"deleted": sid}

    @app.get("/api/atlas-tree")
    def atlas_tree():
        return atlas.layout(gd())

    @app.post("/api/atlas-tree/link")
    def atlas_link(body: AtlasLinkIn):
        """An official link -> passives, or passives -> an official link."""
        try:
            return atlas.decode(gd(), body.link) if body.link else {"link": atlas.encode(gd(), body.nodes)}
        except atlas.BadLink as e:
            raise HTTPException(422, str(e))

    @app.get("/api/act-route")
    def acts():
        return act_route.route()

    @app.post("/api/recipes/suggest")
    def recipe_suggest(body: SuggestIn):
        return recipe_text.suggest(gd(), body.text, body.base or None)

    @app.get("/api/eldritch_implicits")
    def eldritch_implicits(base: str):
        """Eldritch implicits a Lesser..Exceptional Ember (exarch) / Ichor (eater) can give this base, with the
        chance per use from the game's spawn weights (boss-presence versions left out)."""
        g, b = gd(), _base(base)
        item, out = ItemState(b.id, 100), {}
        for side in ("exarch", "eater"):
            for tier in (1, 2, 3, 4):
                pool = eldritch_pool(g, item, side, tier)
                total = sum(w for _, w in pool)
                for m, w in pool:
                    d = out.setdefault((side, m.type), {"mod_type": m.type, "side": side, "text": m.text, "chance": {}})
                    d["chance"][tier] = d["chance"].get(tier, 0) + w / total
        return sorted(out.values(), key=lambda d: (d["side"], d["text"]))

    @app.get("/api/bench_options")
    def bench_options(base: str):
        g, b = gd(), _base(base)
        out = []
        for o in g.bench_options:
            mid = (o.get("actions") or {}).get("add_explicit_mod")
            if mid in g.mods and b.item_class in o.get("item_classes", []):
                m = g.mods[mid]
                out.append({"mod_id": mid, "text": m.text, "affix": m.generation_type,
                            "cost": cost_of(g, "bench_craft", {"mod_id": mid}, ItemState(b.id, 1))})
        return sorted(out, key=lambda d: (d["affix"], d["text"]))

    @app.post("/api/recipes/simulate")
    def recipe_simulate(body: RecipeIn):
        """Simulate a pasted/edited recipe and, optionally, the app's own best route for the same target."""
        g, b = gd(), _base(body.base)
        infl = frozenset(i.lower() for i in body.influences)
        reqs = [ModRequirement(w.mod_type, w.max_tier) for w in body.wants]
        try:
            recipe = recipe_from_json(body.name, [s.model_dump() for s in body.steps], reqs)
            start = start_item(g, b.id, body.item_level, infl, [r for r, w in zip(reqs, body.wants) if w.fractured])
            route = simulate_recipe(g, start, recipe, budget_s=body.budget_s)
        except InvalidAction as e:
            raise HTTPException(422, str(e))
        out = {"recipe": _price_routes(st.conn, league(), [route])[0], "app_best": None, "app_routes": 0}
        if body.compare and start.explicits:
            out["compare_error"] = "The app's own routes start from an empty base, so they are not compared with a fractured start item."
        elif body.compare:
            try:
                routes = plan_routes(g, b.id, body.item_level, [Want(w.mod_type, w.max_tier, w.bench, w.implicit) for w in body.wants],
                                     influences=infl, budget_s=body.budget_s)
                priced = _rank(_price_routes(st.conn, league(), routes))
                out.update(app_best=priced[0] if priced else None, app_routes=len(priced))
            except InvalidAction as e:
                out["compare_error"] = str(e)
        divine = poeninja.price_of(st.conn, league(), "Divine Orb") if league() else None
        out["divine_chaos"] = divine["chaos_value"] if divine else None
        out.update(game_data=g.version, rules_patch=versions.load_registry()["verified_for_patch"], league=league())
        return out

    @app.post("/api/recipes")
    def recipe_save(body: RecipeIn):
        _base(body.base)
        values = (body.name, body.source_url, body.source_text, body.base, body.item_level, json.dumps(body.influences),
                  json.dumps([w.model_dump() for w in body.wants]), json.dumps([s.model_dump() for s in body.steps]),
                  body.notes, json.dumps([s.model_dump() for s in body.sources]))
        if body.id is not None:
            row = st.conn.execute("SELECT progress, base, item_level, influences, wants, steps, league, game_version "
                                  "FROM saved_recipes WHERE id = ?", (body.id,)).fetchone()
            if not row:
                raise HTTPException(404, "this recipe no longer exists")
            done = [n for n in json.loads(row["progress"]) if n <= len(body.steps)]  # ticks of removed steps go
            # renaming or adding notes is no review: the recorded patch only moves on when the craft itself changes
            changed = tuple(row[k] for k in ("base", "item_level", "influences", "wants", "steps")) != values[3:8]
            stamp = (league(), gd().version) if changed else (row["league"], row["game_version"])
            st.conn.execute("UPDATE saved_recipes SET name=?, source_url=?, source_text=?, base=?, item_level=?, influences=?, wants=?, "
                            "steps=?, notes=?, sources=?, progress=?, league=?, game_version=? WHERE id=?",
                            (*values, json.dumps(done), *stamp, body.id))
            st.conn.commit()
            return {"id": body.id}
        cur = st.conn.execute(
            "INSERT INTO saved_recipes(name, source_url, source_text, base, item_level, influences, wants, steps, notes, sources, created_at, league, game_version) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (*values, datetime.now(timezone.utc).isoformat(timespec="seconds"), league(), gd().version))
        st.conn.commit()
        return {"id": cur.lastrowid}

    @app.put("/api/recipes/{rid}/progress")
    def recipe_progress(rid: int, done: list[int] = Body(embed=True, max_length=40)):
        """Ticked steps of the craft guide, so a craft can be resumed later."""
        if st.conn.execute("UPDATE saved_recipes SET progress = ? WHERE id = ?", (json.dumps(sorted({n for n in done if 1 <= n <= 40})), rid)).rowcount == 0:
            raise HTTPException(404, "this recipe no longer exists")
        st.conn.commit()
        return {"done": done}

    @app.get("/api/recipes")
    def recipe_list(base: str | None = None):
        rows = st.conn.execute("SELECT * FROM saved_recipes WHERE (? IS NULL OR base = ?) ORDER BY id DESC", (base, base))
        out = []
        for r in rows:
            d = dict(r)
            for k in ("influences", "wants", "steps", "progress", "sources"):
                d[k] = json.loads(d[k])
            d["status"], d["status_reasons"] = recipe_status(d)
            out.append(d)
        return out

    def recipe_status(d: dict) -> tuple[str, list[str]]:
        """viable / needs_review / outdated, checked against today's game data. Saved recipes are never changed or removed."""
        g, out = gd(), []
        b = g.bases_by_name.get(d["base"]) or g.bases.get(d["base"])
        if b is None:
            out.append(f"The base {d['base']} is not in today's game data.")
        types = g.mod_types
        out += [f"The modifier type {w['mod_type']} no longer exists." for w in d["wants"] if w["mod_type"] not in types]
        try:
            recipe_from_json(d["name"], d["steps"], [ModRequirement(w["mod_type"], w["max_tier"]) for w in d["wants"]])
        except InvalidAction as e:
            out.append(f"A step no longer works: {e}")
        if out:
            return "outdated", out
        if d["game_version"] != g.version:
            out.append(f"Saved with game data {d['game_version']}, now {g.version}: check the patch notes for changes to its methods."
                       if d["game_version"] else f"Saved before the app recorded the game version; today's data is {g.version}.")
        out += [f"{ACTIONS[s['action']].name} is modelled as experimental." for s in d["steps"] if ACTIONS[s["action"]].status == "experimental"]
        return ("needs_review" if out else "viable"), out

    @app.delete("/api/recipes/{rid}")
    def recipe_delete(rid: int):
        st.conn.execute("DELETE FROM saved_recipes WHERE id = ?", (rid,))
        st.conn.commit()
        return {"deleted": rid}

    # ------------------------------------------------------------ collected craft ideas
    @app.post("/api/ideas/collect")
    def idea_collect(body: CollectIn):
        """Turn a pasted/imported item into a craft idea: its base, item level and identified mods
        at the item's own tiers (crafted mods become bench crafts)."""
        g = gd()
        if not league():
            raise HTTPException(422, "select a league first")
        parsed = ItemParser(g).parse(body.text)
        b = g.bases.get(parsed.base_id or "")
        if b is None or parsed.rarity == "Unique":
            raise HTTPException(422, "need a magic or rare item with a known base type")
        tags = ItemView(g, ItemState(b.id, parsed.item_level or 1, influences=frozenset(parsed.influences))).tags()
        wants, seen = [], set()
        for m in parsed.mods:
            if not m.mod_id or g.mods[m.mod_id].type in seen:
                continue
            mod = g.mods[m.mod_id]
            seen.add(mod.type)
            tier = m.tier or tier_index(g, b, mod, tags)[0] or 99
            wants.append({"mod_type": mod.type, "max_tier": tier, "bench": m.crafted, "text": mod.text})
        if not wants:
            raise HTTPException(422, "no modifier could be identified exactly (try Ctrl+Alt+C)")
        skipped = sum(1 for m in parsed.mods if not m.mod_id)
        cur = st.conn.execute(
            "INSERT INTO saved_ideas(league, name, base, item_level, influences, wants, price_chaos, source, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (league(), body.name or parsed.name or b.name, b.name, parsed.item_level or 84, json.dumps(parsed.influences),
             json.dumps(wants), body.price_chaos, body.source, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        st.conn.commit()
        return {"id": cur.lastrowid, "wants": len(wants), "skipped_mods": skipped}

    @app.get("/api/ideas/collected")
    def ideas_collected():
        """Collected ideas for the current league in three price groups (by the Divine Orb price)."""
        lg = league()
        divine = poeninja.price_of(st.conn, lg, "Divine Orb") if lg else None
        div = divine["chaos_value"] if divine else None
        groups = {"under_10_div": [], "10_to_100_div": [], "over_100_div": [], "no_price": []}
        for r in st.conn.execute("SELECT * FROM saved_ideas WHERE league = ? ORDER BY id DESC", (lg,)):
            d = dict(r)
            d["influences"], d["wants"] = json.loads(d["influences"]), json.loads(d["wants"])
            cost = d["best_cost_chaos"]
            d["profit_chaos"] = d["price_chaos"] - cost if (d["price_chaos"] and cost is not None) else None
            if not d["price_chaos"] or not div:
                groups["no_price"].append(d)
            else:
                in_div = d["price_chaos"] / div
                groups["under_10_div" if in_div < 10 else "10_to_100_div" if in_div <= 100 else "over_100_div"].append(d)
        for g_ in groups.values():
            g_.sort(key=lambda d: (d["profit_chaos"] is None, -(d["profit_chaos"] or 0)))
        return {"divine_chaos": div, "groups": groups}

    @app.post("/api/ideas/collected/{iid}/result")
    def idea_result(iid: int, body: IdeaResultIn):
        st.conn.execute("UPDATE saved_ideas SET best_route = ?, best_cost_chaos = ? WHERE id = ?",
                        (body.best_route, body.best_cost_chaos, iid))
        st.conn.commit()
        return {"id": iid}

    @app.delete("/api/ideas/collected/{iid}")
    def idea_delete(iid: int):
        st.conn.execute("DELETE FROM saved_ideas WHERE id = ?", (iid,))
        st.conn.commit()
        return {"deleted": iid}

    @app.get("/api/ideas")
    def ideas():
        """Starter craft targets (knowledge/craft_ideas.json), each checked against the game data."""
        g = gd()
        out = []
        for idea in json.loads(IDEAS.read_text(encoding="utf-8"))["ideas"]:
            b = g.bases_by_name.get(idea["base"])
            problem = None if b else f"unknown base {idea['base']!r}"
            if b:
                rollable = {e.mod.type for e in eligible_pool(g, ItemState(b.id, idea["item_level"], "rare"))}
                missing = [w["mod_type"] for w in idea["wants"] if not w.get("bench") and w["mod_type"] not in rollable]
                problem = f"cannot roll on this base: {', '.join(missing)}" if missing else None
            out.append({**idea, "problem": problem})
        return out

    @app.post("/api/plans")
    def save_plan(body: SavePlanIn):
        if not league():
            raise HTTPException(422, "select a league first")
        st.conn.execute(
            "INSERT INTO saved_plans(league, key, base, item_level, influences, wants, sale_chaos, best_route, best_cost_chaos, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(league, key) DO UPDATE SET sale_chaos=excluded.sale_chaos, "
            "best_route=excluded.best_route, best_cost_chaos=excluded.best_cost_chaos, updated_at=excluded.updated_at",
            (league(), _plan_key(body), body.base, body.item_level, json.dumps(body.influences),
             json.dumps([w.model_dump() for w in body.wants]), body.sale_chaos, body.best_route, body.best_cost_chaos,
             datetime.now(timezone.utc).isoformat(timespec="seconds")))
        st.conn.commit()
        return {"key": _plan_key(body)}

    @app.get("/api/plans")
    def list_plans():
        """Saved crafts for the current league, best expected profit first."""
        out = []
        for r in st.conn.execute("SELECT * FROM saved_plans WHERE league=?", (league(),)):
            d = dict(r)
            d["influences"], d["wants"] = json.loads(d["influences"]), json.loads(d["wants"])
            base_price = poeninja.price_of(st.conn, league(), d["base"])
            d["base_price_chaos"] = base_price["chaos_value"] if base_price else None
            cost = d["best_cost_chaos"]
            d["profit_chaos"] = None if cost is None else d["sale_chaos"] - cost - (d["base_price_chaos"] or 0)
            d["roi"] = None if cost is None or cost + (d["base_price_chaos"] or 0) <= 0 else                 d["profit_chaos"] / (cost + (d["base_price_chaos"] or 0))
            out.append(d)
        out.sort(key=lambda d: (d["profit_chaos"] is None, -(d["profit_chaos"] or 0)))
        return out

    @app.delete("/api/plans/{key}")
    def delete_plan(key: str):
        st.conn.execute("DELETE FROM saved_plans WHERE league=? AND key=?", (league(), key))
        st.conn.commit()
        return {"deleted": key}

    @app.get("/api/recipe_states")
    def recipe_states():
        return list(STATES)

    @app.get("/api/actions")
    def actions():
        return [{"id": a.id, "name": a.name, "currency": a.currency, "status": a.status, "assumptions": a.assumptions}
                for a in ACTIONS.values()]

    @app.get("/api/essences")
    def essences(item_class: str | None = None):
        g = gd()
        out = []
        for _, e in g.essences.items():
            mid = (e.get("mods") or {}).get(item_class) if item_class else None
            if item_class and not mid:
                continue
            out.append({"name": e["name"], "level": e.get("level"), "max_item_level": e.get("item_level_restriction"),
                        "mod": g.mods[mid].text if mid and mid in g.mods else None})
        return sorted(out, key=lambda x: x["name"])

    # ------------------------------------------------------------ market
    @app.post("/api/market/fetch")
    def market_fetch(body: FetchIn):
        if not league():
            raise HTTPException(422, "select a league first")
        client = poeninja.PoeNinja(st.conn)
        done, errors = {}, {}
        for c in body.categories:
            try:
                done[c] = client.fetch(league(), c, loaded().version if loaded() else None, force=body.force)
            except Exception as e:  # noqa: BLE001 - reported to the UI
                errors[c] = str(e)
        return {"snapshots": done, "errors": errors}

    @app.post("/api/market/override")
    def market_override(body: OverrideIn):
        if not league():
            raise HTTPException(422, "select a league first")
        poeninja.set_override(st.conn, league(), body.name, body.chaos_value, body.note)
        return poeninja.price_of(st.conn, league(), body.name)

    @app.get("/api/market/price")
    def market_price(name: str):
        p = poeninja.price_of(st.conn, league(), name)
        if p is None:
            raise HTTPException(404, "no price known")
        return p

    if auto_update:
        threading.Thread(target=update_loop, daemon=True).start()
    return app


def _similar_recipes(g: GameData, base, wants: list[Want], recipes: list[dict], limit: int = 4) -> list[dict]:
    """Player recipes for the same item class that aim at one or more of the wanted mods, best match first."""
    types, out = {w.mod_type for w in wants}, []
    for r in recipes:
        rb = g.bases_by_name.get(r["base"]) or g.bases.get(r["base"])
        shared = [w["mod_type"] for w in r["wants"] if w["mod_type"] in types]
        if rb and rb.item_class == base.item_class and shared:
            out.append({"author": "you (saved)", "url": r.get("source_url"), "status": "saved", "notes": [], "patch_note": "",
                        **r, "shared": shared})
    out.sort(key=lambda r: (-len(r["shared"]), r["base"] != base.name, r["status"] != "current"))
    return out[:limit]


def _try_recipe(g: GameData, start: ItemState, wants: list[Want], r: dict, seed: int, budget_s: float):
    """The recipe's steps simulated for the user's own base and wanted mods, or None if they do not carry over
    (a fractured start item, or steps that wait for mods the user does not want)."""
    if any(w.get("fractured") for w in r["wants"]):
        return None
    steps = list(r["steps"])
    for w in wants:
        if w.bench:
            mod_id = BenchCraft(g, g.bases[start.base_id].item_class, w).mod_id
            if not any(s["params"].get("mod_id") == mod_id for s in steps):
                steps.append({"action": "bench_craft", "params": {"mod_id": mod_id}})
    try:
        recipe = recipe_from_json(f"Player recipe: {r['name']} (by {r['author']})", steps,
                                  [ModRequirement(w.mod_type, w.max_tier) for w in wants if not w.bench])
        # The steps wait only for rolled mods; the finished item also needs the bench mod.
        recipe = replace(recipe, target=Condition(all_of=tuple(ModRequirement(w.mod_type, w.max_tier) for w in wants)))
        return simulate_recipe(g, start, recipe, seed=seed, budget_s=budget_s)
    except InvalidAction:
        return None


FEASIBLE_RANK = {"realistic": 0, "rough": 1, "not realistic": 2}


def _rank(priced: list[dict]) -> list[dict]:
    """Realistic routes first, then rough estimates (those from fewer than 5 successes last), then not
    realistic; each group cheapest first."""
    return sorted(priced, key=lambda d: (FEASIBLE_RANK.get(d["feasibility"], 2), d["successes"] < 5, d["expected_chaos"] is None,
                                         d["expected_chaos"] or d["at_least_chaos"] or float("inf")))


def _price_routes(conn, lg: str, routes: list) -> list[dict]:
    """Route dataclasses -> dicts with chaos prices (expected, range, minimum) and missing price names."""
    prices: dict[str, dict | None] = {}

    def chaos_of(units: dict[str, float] | None) -> float | None:
        if not units:
            return None
        for name in units:
            if name not in prices:
                prices[name] = poeninja.price_of(conn, lg, name) if lg else None
        if any(prices[n] is None for n in units):
            return None
        return sum(v * prices[n]["chaos_value"] for n, v in units.items())

    rows = [dict(x) for x in conn.execute("SELECT method, predicted_chaos, actual_chaos FROM craft_results")]
    learn = learning.learned(rows) if rows else None
    out = []
    for r in routes:
        d = asdict(r)
        d["expected_chaos"] = chaos_of(r.expected_units)
        d["range_chaos"] = [chaos_of(u) for u in r.units_range] if r.units_range else None
        d["at_least_chaos"] = chaos_of(r.at_least_units)
        d["missing_prices"] = sorted(n for n in (r.expected_units or r.at_least_units or {}) if prices.get(n) is None)
        units = r.expected_units or r.at_least_units or {}
        # method = the currency most of the cost is in (by chaos when priced, else by count); your record is kept per method
        d["method"] = max(units, key=lambda n: units[n] * (prices[n]["chaos_value"] if prices.get(n) else 1), default="")
        rec = learning.correction(learn, d["method"]) if learn and d["method"] else None
        d["your_record"] = rec and {**rec, "chaos": d["expected_chaos"] * rec["factor"] if d["expected_chaos"] else None}
        out.append(d)
    return out


def _plan_key(body: PlanIn) -> str:
    # implicit wants get an extra marker, so keys of plans saved before stay the same
    wants = sorted((w.mod_type, w.max_tier, w.bench) + (("implicit",) if w.implicit else ()) for w in body.wants)
    raw = json.dumps([body.base, body.item_level, sorted(i.lower() for i in body.influences), wants])
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


# Mechanics that exist in 3.30 but are not modelled yet (shown so nothing looks silently missing).
NOT_MODELLED = [
    ("Eldritch Chaos Orb", "how many mods it rerolls on the dominant side is not documented"),
    ("Orb of Conflict", "upgrade/downgrade odds are only partly documented"),
    ("Awakener's Orb", "combines two items; the engine works on one item at a time"),
    ("Orb of Dominance / elevated mods", "not built yet"),
    ("Veiled Chaos/Exalted Orb, unveiling", "veiled mod pools and unveil choices not built yet"),
    ("Recombinators", "community odds disagree (docs/RESOURCES.md)"),
    ("Beastcrafts: imprint (Craicic Croaker), influence beasts", "outcome rules not built yet"),
    ("Foulborn orbs, Ducats, Memory Strands, Hinekora's Lock, tainted currency, Reflecting Mist", "outcome odds not published; their game texts are in the All Crafts tab"),
    ("Gwennen coin-flip crafting (3.30 league)", "option list not published"),
]
