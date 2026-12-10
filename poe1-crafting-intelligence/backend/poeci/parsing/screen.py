"""Read an item from a picture: Windows' own text recognition, then each line is matched to a game mod.

Used by the screenshot import (Recipes) and the live overlay. Exact matches come from the same
template check as the clipboard parser; lines that only look similar are returned as uncertain,
so the user can correct them."""
from __future__ import annotations

import difflib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from ..engine.item import spawn_weight, tier_index
from ..knowledge.gamedata import GameData
from .clipboard import _match_lines

SURE, MAYBE = 1.0, 0.72  # similarity needed to suggest a mod for a line that does not match exactly

# Windows.Media.Ocr through Windows PowerShell 5.1 (WinRT); prints one recognised line per output line
_OCR = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Async($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$file = Wait-Async ([Windows.Storage.StorageFile]::GetFileFromPathAsync($args[0])) ([Windows.Storage.StorageFile])
$stream = Wait-Async ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Wait-Async ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Wait-Async ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US'))
if ($null -eq $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
$result = Wait-Async ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$result.Lines | ForEach-Object { $_.Text }
"""


class ScreenError(Exception):
    pass


def read_text(image: bytes) -> list[str]:
    """Text lines in a PNG/JPEG/BMP picture."""
    if sys.platform != "win32":
        raise ScreenError("reading pictures needs Windows' built-in text recognition")
    with tempfile.TemporaryDirectory() as d:
        pic, script = Path(d, "item.png"), Path(d, "ocr.ps1")
        pic.write_bytes(image)
        script.write_text(_OCR, encoding="utf-8-sig")
        run = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), str(pic)],
                             capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if run.returncode:
        raise ScreenError("the picture could not be read: " + run.stderr.decode("utf-8", "replace").strip()[-300:])
    return [ln.strip() for ln in run.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]


def _shape(text: str) -> str:
    """Numbers and ranges become '#', so '+(100-114) to maximum Life' and '+11O to maximum Life' compare alike."""
    text = re.sub(r"\(-?[\d.]+-+-?[\d.]+\)", "#", text.lower())
    text = re.sub(r"[\dOoIl]*\d[\dOoIl.]*", "#", text)
    return re.sub(r"[^a-z#%+ ]", "", text).strip()


def _fix_digits(line: str) -> str:
    """Typical recognition slips inside numbers: O->0, I/l->1, a space or comma inside a number."""
    digits = str.maketrans("OoIl", "0011")
    return re.sub(r"(?<![A-Za-z])[\dOoIl.,]*\d[\dOoIl.,]*(?![A-Za-z])", lambda m: m.group().translate(digits).replace(",", ""), line)


def read_mods(gd: GameData, lines: list[str], base_name: str | None = None) -> dict:
    """Base, item level and one row per mod line: {line, mod_type, text, tier, of, sure, score}.

    sure: the line matched a mod's text and value range exactly. Otherwise the closest-looking
    mod is suggested (score = similarity) and the user should check it."""
    names = {n: b for n, b in gd.bases_by_name.items() if n}
    base = names.get(base_name or "")
    if base is None:  # the base name is its own line, or ends the name line of a magic item
        for ln in lines:
            base = names.get(ln) or next((b for n, b in names.items() if len(n) > 5 and ln.endswith(" " + n)), None)
            if base:
                break
    found = re.search(r"item level:?\s*(\d{1,3})", "\n".join(lines), re.I)  # the number can land on the next line
    ilvl = int(found.group(1)) if found else None
    if base is not None:
        tags = set(base.tags) | base.influence_tags | {t for i in ("shaper", "elder", "crusader", "hunter", "redeemer", "warlord") if (t := gd.influence_tag(base, i))}
        pool = [m for m in gd.affix_mods_by_domain.get(base.domain, []) if m.is_essence_only or spawn_weight(m, tags) > 0]
    else:
        pool = gd.affix_mods_by_domain.get("item", [])
    shapes = {}
    for m in sorted(pool, key=lambda m: m.type.endswith("Old")):  # suggest the current version of a mod first
        for part in m.text.split("\n"):
            shapes.setdefault(_shape(part), []).append(m)
    rows = []
    for raw in lines:
        line = _fix_digits(raw.strip())
        if len(line) < 6 or re.match(r"^[A-Za-z ]+:", line):  # 'Evasion Rating: 268', 'Item Level: 86': properties, not mods
            continue
        hits = [m for m in pool if "\n" not in m.text and _match_lines(m, [line]) is not None]
        if hits:
            m = hits[0]
            tier, of = tier_index(gd, base, m) if base else (0, 0)
            rows.append({"line": raw, "mod_type": m.type, "text": m.text, "tier": tier or None, "of": of or None,
                         "sure": len({h.type for h in hits}) == 1, "score": SURE})
            continue
        best = difflib.get_close_matches(_shape(line), shapes, n=1, cutoff=MAYBE)
        if best:
            m = shapes[best[0]][0]
            rows.append({"line": raw, "mod_type": m.type, "text": m.text, "tier": None, "of": None, "sure": False,
                         "score": round(difflib.SequenceMatcher(None, _shape(line), best[0]).ratio(), 2)})
    return {"base": base.name if base else None, "item_level": ilvl, "mods": rows}
