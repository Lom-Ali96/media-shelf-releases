"""Optional local AI (Ollama on this PC, free, no internet needed): writes a strategy draft from a video
transcript or a post. Its text is only a suggestion: numbers in the app stay rule-based, the draft is
labelled as AI, and the patch check runs again on what it wrote (docs/LOCAL_AI.md)."""
from __future__ import annotations

import json
import os
import re

import httpx

URL = os.environ.get("POECI_OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("POECI_AI_MODEL", "ministral-3:8b")
MAX_TEXT = 60_000  # characters of transcript, about 15k tokens


def context_size(user: str) -> int:
    """Memory the model reserves for reading: just enough for this text plus the answer, in 4k steps.
    A fixed 32k window filled a 12 GB graphics card and made it 50x slower when other programs used it too."""
    need = len(SYSTEM + user) // 3 + 2500  # about 3 characters per token is a safe overestimate for English
    return min(32768, -(-need // 4096) * 4096)

SCHEMA = {"type": "object", "required": ["name", "kind", "for_build", "setup", "steps", "why_it_works", "warnings"],
          "properties": {
              "name": {"type": "string"}, "kind": {"type": "string", "enum": ["farming", "crafting", "bossing", "other"]},
              "for_build": {"type": "string"}, "setup": {"type": "string"},
              "steps": {"type": "array", "items": {"type": "string"}},
              "why_it_works": {"type": "string"},
              "cost_per_map_chaos": {"type": ["number", "null"]}, "return_per_map_chaos": {"type": ["number", "null"]},
              "minutes_per_map": {"type": ["number", "null"]},
              "warnings": {"type": "array", "items": {"type": "string"}}}}

SYSTEM = """You turn a Path of Exile 1 video transcript or forum post into a strategy card for the player's own notes.
Rules:
- Use only what the source says. Never add mechanics, numbers, prices or items it does not state. If something is unclear, say so in warnings.
- Write in your own plain words; do not copy long passages.
- steps: short imperative steps in the order the source does them; start each with the [m:ss] time mark of the transcript line it comes from, when there is one.
- For crafting, each step names the currency or bench craft and when to stop or start over.
- cost/return/minutes: only if the source says them (convert divines to chaos only if the source gives the rate), else null.
- Plain text only: no markdown, no ** or #, no bullet symbols. At most 25 steps; put a list of targets or tiers into one step.
- Automatic captions mishear words (e.g. "good" for "gold", odd item names). Fix a word only when the PoE meaning is certain; otherwise leave it and mention it in warnings.
- warnings: things that may have changed since the source's patch (use the CHANGES list you are given), risky or unclear parts.
Answer with JSON only."""


class AIError(Exception):
    """Shown to the user as is."""


def status() -> dict:
    """Is the local AI there, and is the model downloaded?"""
    try:
        tags = httpx.get(f"{URL}/api/tags", timeout=3).json().get("models", [])
    except Exception:  # noqa: BLE001 - not installed or not running
        return {"ready": False, "model": MODEL, "why": "Ollama is not running. Start it from the Start menu (it is free)."}
    names = {m.get("name", "") for m in tags}
    if MODEL not in names and f"{MODEL}:latest" not in names:
        return {"ready": False, "model": MODEL, "why": f"The model {MODEL} is not downloaded. In PowerShell: ollama pull {MODEL}"}
    return {"ready": True, "model": MODEL, "why": ""}


def prompt(title: str, text: str, review: dict) -> str:
    """The source plus what the app already knows: patch, today's changes and today's prices."""
    changes = "\n".join(f"- {c['patch']}: {c['change']}" for c in review["check"]["changes"]) or "- none known"
    prices = ", ".join(f"{i['name']} = {i['chaos']:g} chaos" for i in review["items"] if i.get("chaos") is not None) or "none"
    return (f"TITLE: {title}\nPATCH OF SOURCE: {review['patch'] or 'unknown'} (today: {review['current_patch']})\n"
            f"CHANGES SINCE THEN:\n{changes}\nTODAY'S PRICES (for reference, do not put them in steps): {prices}\n\n"
            f"SOURCE:\n{text[:MAX_TEXT]}")


def write_strategy(title: str, text: str, review: dict) -> dict:
    st = status()
    if not st["ready"]:
        raise AIError(st["why"])
    user = prompt(title, text, review)
    try:
        r = httpx.post(f"{URL}/api/chat", timeout=600, json={
            "model": MODEL, "stream": False, "format": SCHEMA,
            "options": {"temperature": 0.2, "num_ctx": context_size(user)},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]})
        r.raise_for_status()
        out = json.loads(r.json()["message"]["content"])
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise AIError(f"The local AI did not answer properly: {e}") from e
    out["steps"] = [t for t in (_plain(x) for x in out.get("steps", [])) if t][:25]
    out["warnings"] = [t for t in (_plain(x) for x in out.get("warnings", [])) if t]
    for k in ("name", "for_build", "setup", "why_it_works"):
        out[k] = _plain(out.get(k, ""))
    out["model"] = MODEL
    return out


def _plain(x) -> str:
    """Small models still add markdown now and then: strip bold marks, headings and bullet symbols."""
    return re.sub(r"^[\s#•*\-]+", "", str(x).replace("**", "")).strip()


def as_text(d: dict) -> str:
    """The draft as plain notes, labelled as AI."""
    money = [f"{k} {d[v]:g}" for k, v in (("cost per map (chaos):", "cost_per_map_chaos"), ("return per map (chaos):", "return_per_map_chaos"),
                                          ("minutes per map:", "minutes_per_map")) if isinstance(d.get(v), (int, float))]
    return "\n".join([f"AI suggestion ({d['model']}, local) - check it against the source before you rely on it.",
                      f"For: {d.get('for_build') or 'not stated'}", f"Setup: {d.get('setup') or 'not stated'}", "Steps:",
                      *[f"{n}. {s}" for n, s in enumerate(d["steps"], 1)],
                      f"Why it works: {d.get('why_it_works') or 'not stated'}",
                      *([("Numbers from the source: " + ", ".join(money))] if money else []),
                      *([("Warnings:\n" + "\n".join(f"- {w}" for w in d.get("warnings", [])))] if d.get("warnings") else [])])
