"""Is a strategy or craft from a video, post or guide still right for today's patch?

Two parts:
  * patch_of_source: which patch the source was made for (an explicit "3.xx" wins, else the
    upload date against the official patch-notes list).
  * check: viable / needs_review / outdated, with the reasons and the known changes since
    then (patch_changes.json, hand-checked from the official patch notes).
Only known removals make something "outdated"; anything else unclear is "needs_review".
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

from .gamedata import GameData
from .patchnotes import patch_of

CHANGES = Path(__file__).parent / "patch_changes.json"
_VERSION = re.compile(r"\b(3\.(\d{1,2}))(?:\.\d+)?\b")
# item kinds a farming or crafting text talks about (classes of today's game data)
ITEM_CLASSES = {"StackableCurrency", "MapFragment", "IncubatorStackable", "Map", "MapKey", "ExpeditionLogbook", "MiscMapItem", "NecropolisPack"}


def ptuple(p: str) -> tuple[int, ...]:
    return tuple(int(x) for x in p.split("."))


def _date(text: str) -> date | None:
    for fmt in ("%b %d, %Y", "%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text.strip(" ,"), fmt).date()
        except ValueError:
            pass
    return None


def patch_of_source(title: str, text: str, when: str, notes: list[dict]) -> tuple[str | None, str]:
    """(patch like '3.29', how it was found). `notes` = cached official patch-notes list (title, date)."""
    for where, s in (("title", title), ("text", text[:4000])):
        found = [m.group(1) for m in _VERSION.finditer(s or "") if 20 <= int(m.group(2)) <= 40]
        if found:
            p = max(found, key=ptuple)
            return p, f"'{p}' is named in the {where}"
    day = _date(when or "")
    if day is None:
        return None, "no patch named and no date known"
    starts: dict[str, date] = {}
    for n in notes:
        if (p := patch_of(n.get("title", ""))) and (d := _date(n.get("date", ""))):
            starts[p] = min(d, starts.get(p, d))
    before = [p for p, d in starts.items() if d <= day]
    if before:
        p = max(before, key=ptuple)
        return p, f"published {day.isoformat()}, during patch {p} (official patch-notes dates)"
    if starts:
        oldest = min(starts, key=ptuple)
        return None, f"published {day.isoformat()}, before patch {oldest} (older patches are not in the patch-notes list)"
    return None, f"published {day.isoformat()}; the patch-notes list is not loaded yet (run Update in the app)"


def items_in(gd: GameData, text: str) -> list[str]:
    """Names of today's released items (currency, fragments, scarabs, maps ...) that the text mentions."""
    cache = gd.__dict__.setdefault("_item_regex", {})
    if "re" not in cache:
        names = sorted({b.name for b in gd.bases.values() if b.release_state == "released" and b.item_class in ITEM_CLASSES
                        and len(b.name) > 4}, key=len, reverse=True)
        cache["names"] = {n.lower(): n for n in names}
        cache["re"] = re.compile(r"\b(" + "|".join(re.escape(n.lower()) for n in names) + r")s?\b") if names else None
    seen: dict[str, None] = {}
    for m in cache["re"].finditer((text or "").lower()) if cache["re"] else ():
        seen.setdefault(cache["names"][m.group(1)])
    return list(seen)


_FILLER = {"and", "then", "too", "with", "for", "to", "or", "on", "in", "a", "is", "it", "that", "so", "but", "are", "you", "we"}
_SCARAB = re.compile(r"\b((?:[a-z']+ )?scarab of (?:the )?[a-z']+(?: [a-z']+)?)\b")


def unknown_scarabs(gd: GameData, text: str) -> list[str]:
    """'X Scarab of Y' names in the text that today's game data does not have (removed or renamed, or a
    caption typo). Only scarabs: they were renamed and removed often, and their names are distinctive."""
    items_in(gd, "")  # builds the name cache
    names = gd.__dict__["_item_regex"]["names"]
    out: dict[str, None] = {}
    for m in _SCARAB.finditer((text or "").lower()):
        words = m.group(1).split()
        while words[-1] in _FILLER:
            words.pop()
        # the phrase may carry an extra word on either side: known if any slice of it is a real name
        known = any(" ".join(words[i:j]) in names for i in range(len(words)) for j in range(i + 3, len(words) + 1))
        if not known:
            out.setdefault(" ".join(words).title().replace(" Of ", " of ").replace(" The ", " the "))
    return list(out)


def check(text: str, patch: str | None, current: str) -> dict:
    """viable / needs_review / outdated for a text made for `patch` (None = unknown), today `current`."""
    reasons, changes, outdated = [], [], False
    low = (text or "").lower()
    if patch is None:
        reasons.append(f"The patch it was made for is unknown: check it against {current}.")
    elif ptuple(patch) < ptuple(current):
        reasons.append(f"Made for patch {patch}; the game is now {current}.")
    if patch is None or ptuple(patch) < ptuple(current):
        data = json.loads(CHANGES.read_text(encoding="utf-8"))["patches"]
        for p in sorted(data, key=ptuple):
            if patch is not None and ptuple(p) <= ptuple(patch):
                continue
            for c in data[p]["changes"]:
                hit = next((k for k in c["keywords"] if re.search(r"\b" + re.escape(k) + r"\b", low)), None)
                if hit:
                    changes.append({"patch": p, "keyword": hit, "change": c["change"], "effect": c["effect"], "source": data[p]["notes_url"]})
                    outdated |= c["effect"] == "outdated"
    if outdated:
        reasons.insert(0, "It relies on something that was removed: " + "; ".join(c["change"] for c in changes if c["effect"] == "outdated"))
    status = "outdated" if outdated else "needs_review" if reasons else "viable"
    return {"status": status, "reasons": reasons, "changes": changes}
