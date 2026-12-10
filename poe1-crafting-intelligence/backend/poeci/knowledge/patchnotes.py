"""New official patch notes: reads the list on GGG's public Patch Notes forum board (allowed by its robots.txt).

Only titles, dates and links are kept; the notes themselves stay on the forum."""
from __future__ import annotations

import html
import re

import httpx

from .. import config

BOARD = "https://www.pathofexile.com/forum/view-forum/patch-notes"
_ROW = re.compile(r'<div class="title">\s*<a href="(/forum/view-thread/(\d+))"[^>]*>(.*?)</a>.*?<span class="post_date">(.*?)</span>', re.S)


def parse(page: str) -> list[dict]:
    """Threads on the board page, newest first."""
    return [{"id": int(tid), "title": html.unescape(re.sub(r"<.*?>", "", title)).strip(),
             "date": html.unescape(re.sub(r"<.*?>", "", date)).strip(" ,"), "url": "https://www.pathofexile.com" + path}
            for path, tid, title, date in _ROW.findall(page)]


def fetch() -> list[dict]:
    r = httpx.get(BOARD, timeout=20, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    notes = parse(r.text)
    if not notes:
        raise ValueError("the patch notes page has a new layout")
    return notes


def patch_of(title: str) -> str | None:
    """'3.31.0 Patch Notes' -> '3.31'."""
    m = re.match(r"\s*(\d+\.\d+)\.\d+", title)
    return m.group(1) if m else None
