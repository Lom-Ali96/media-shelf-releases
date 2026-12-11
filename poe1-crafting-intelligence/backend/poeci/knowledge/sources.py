"""Read a YouTube video's captions or a Reddit post, for turning it into a saved strategy or recipe.

Personal use, at the user's request (docs/API_INTEGRATIONS.md): one link at a time when the user
asks, no login, no downloading of the video itself. YouTube goes through the installed yt-dlp
command (details and caption links only); Reddit through the post's public .json address.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone

import httpx

from .. import config

YOUTUBE = re.compile(r"^https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?|shorts/|live/)|youtu\.be/)\S+$")
REDDIT = re.compile(r"^https?://(?:www\.|old\.|new\.)?reddit\.com/r/\w+/comments/\w+\S*$")
_CUE_TIME = re.compile(r"^(\d+):(\d\d):(\d\d)\.\d+ --> ")


class SourceError(Exception):
    """Shown to the user as is."""


def kind_of(url: str) -> str:
    if YOUTUBE.match(url):
        return "youtube"
    if REDDIT.match(url):
        return "reddit"
    raise SourceError("Paste a YouTube video link or a Reddit post link (reddit.com/r/.../comments/...).")


def parse_vtt(vtt: str) -> str:
    """WebVTT captions -> one line per new caption text with its minute mark, e.g. '[12:05] run the map'.
    YouTube's automatic captions repeat each line while it scrolls; repeats are dropped."""
    out, last, stamp = [], "", "0:00"
    for line in vtt.splitlines():
        if m := _CUE_TIME.match(line):
            h, mnt, sec = map(int, m.groups())
            stamp = f"{h * 60 + mnt}:{sec:02d}"
            continue
        text = html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
        if not text or text == "WEBVTT" or line.startswith(("Kind:", "Language:", "NOTE")) or text == last:
            continue
        last = text
        out.append(f"[{stamp}] {text}")
    return "\n".join(out)


def parse_reddit(data: list) -> dict:
    """Reddit post .json -> title, author, date, post text and the top comments (score order)."""
    post = data[0]["data"]["children"][0]["data"]
    comments = [c["data"] for c in (data[1]["data"]["children"] if len(data) > 1 else []) if c.get("kind") == "t1"]
    comments.sort(key=lambda c: -c.get("score", 0))
    top = [f"Comment by {c.get('author')} ({c.get('score', 0)} points):\n{c.get('body', '').strip()}" for c in comments[:8]]
    text = (post.get("selftext") or "").strip() or f"(link post: {post.get('url', '')})"
    return {"title": post.get("title", ""), "author": post.get("author", ""),
            "date": datetime.fromtimestamp(post.get("created_utc", 0), timezone.utc).strftime("%Y-%m-%d"),
            "text": text + ("\n\n" + "\n\n".join(top) if top else "")}


def fetch_youtube(url: str) -> dict:
    exe = shutil.which("yt-dlp")
    if exe is None:
        raise SourceError("Reading YouTube videos needs the free tool yt-dlp. Install it in PowerShell with: winget install yt-dlp")
    run = subprocess.run([exe, "--skip-download", "--dump-json", "--no-playlist", "--no-warnings", url],
                         capture_output=True, text=True, encoding="utf-8", timeout=90)
    if run.returncode != 0:
        raise SourceError(f"YouTube did not give the video details: {(run.stderr or '').strip()[-300:] or 'unknown error'}")
    info = json.loads(run.stdout)
    captions = None
    for group in ("subtitles", "automatic_captions"):  # captions written by the author first
        tracks = info.get(group) or {}
        lang = next((k for k in tracks if k == "en" or k.startswith("en-")), None) or ("en-orig" if "en-orig" in tracks else None)
        vtt = next((t["url"] for t in tracks.get(lang, []) if t.get("ext") == "vtt"), None) if lang else None
        if vtt:
            r = httpx.get(vtt, timeout=30, headers={"User-Agent": config.USER_AGENT})
            r.raise_for_status()
            captions = parse_vtt(r.text)
            break
    up = info.get("upload_date") or ""
    return {"title": info.get("title", ""), "author": info.get("channel") or info.get("uploader", ""),
            "date": f"{up[:4]}-{up[4:6]}-{up[6:]}" if len(up) == 8 else "",
            "description": (info.get("description") or "").strip(),
            "text": captions or "", "captions": captions is not None,
            "minutes": round((info.get("duration") or 0) / 60)}


def fetch_reddit(url: str) -> dict:
    base = url.split("?")[0].rstrip("/")
    r = httpx.get(base + ".json", timeout=20, headers={"User-Agent": config.USER_AGENT}, follow_redirects=True)
    if r.status_code in (403, 429):
        raise SourceError("Reddit refused the request (it limits tools without a login). Copy the post into Notes and press Check pasted text.")
    r.raise_for_status()
    return parse_reddit(r.json())


def fetch(url: str) -> dict:
    url = url.strip()
    kind = kind_of(url)
    try:
        out = fetch_youtube(url) if kind == "youtube" else fetch_reddit(url)
    except SourceError:
        raise
    except Exception as e:  # noqa: BLE001 - network or format problems, shown to the user
        raise SourceError(f"Could not read the link: {e}") from e
    return {"kind": kind, "url": url, **out}
