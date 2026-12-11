"""Strategies from a video or post: reading the source, finding its patch, and the still-viable check."""
import pytest
from fastapi.testclient import TestClient

from poeci.api.app import create_app
from poeci.knowledge import patch_check, sources
from poeci.storage import db

NOTES = [{"title": "3.30.0 Patch Notes", "date": "Nov 10, 2026"}, {"title": "3.30.0b Hotfix", "date": "Nov 12, 2026"},
         {"title": "3.29.0 Patch Notes", "date": "Jul 3, 2026"}]


@pytest.fixture()
def client(gd, tmp_path):
    return TestClient(create_app(game_data=gd, conn=db.connect(tmp_path / "t.sqlite3")))


def test_captions_become_timestamped_lines_without_repeats():
    vtt = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000
run <c>harvest</c> in every map

00:00:03.000 --> 00:00:05.000
run harvest in every map

01:02:07.500 --> 01:02:09.000
then sell the lifeforce &amp; profit
"""
    assert sources.parse_vtt(vtt) == "[0:01] run harvest in every map\n[62:07] then sell the lifeforce & profit"


def test_reddit_post_keeps_text_and_best_comments_first():
    data = [{"data": {"children": [{"data": {"title": "Legion farm", "author": "a", "created_utc": 1786000000, "selftext": "8 Legion Threads"}}]}},
            {"data": {"children": [{"kind": "t1", "data": {"author": "b", "score": 2, "body": "meh"}},
                                   {"kind": "t1", "data": {"author": "c", "score": 50, "body": "works in 3.30"}},
                                   {"kind": "more", "data": {}}]}}]
    r = sources.parse_reddit(data)
    assert (r["title"], r["author"], r["date"]) == ("Legion farm", "a", "2026-08-06")
    assert r["text"].index("works in 3.30") < r["text"].index("meh")


def test_only_youtube_and_reddit_links_are_read():
    assert sources.kind_of("https://youtu.be/abc") == "youtube" and sources.kind_of("https://www.reddit.com/r/pathofexile/comments/x1/y/") == "reddit"
    with pytest.raises(sources.SourceError):
        sources.kind_of("https://example.com/video")


def test_patch_of_a_source_from_its_text_or_upload_date():
    assert patch_check.patch_of_source("Mageblood in 3.30", "", "", [])[0] == "3.30"
    assert patch_check.patch_of_source("x", "since 3.25 and 3.28.1", "", [])[0] == "3.28"
    assert patch_check.patch_of_source("x", "", "2026-11-11", NOTES)[0] == "3.30"
    assert patch_check.patch_of_source("x", "", "20260901", NOTES)[0] == "3.29"
    p, why = patch_check.patch_of_source("x", "", "2025-01-01", NOTES)
    assert p is None and "before patch 3.29" in why


def test_old_strategy_lists_changes_and_removed_items_make_it_outdated():
    c = patch_check.check("Harvest every map", "3.29", "3.30")
    assert c["status"] == "needs_review" and [x["keyword"] for x in c["changes"]] == ["harvest"]
    c = patch_check.check("Use Orbs of Binding", "3.28", "3.30")
    assert c["status"] == "outdated" and "Orbs of Binding" in c["reasons"][0]
    assert patch_check.check("Harvest every map", "3.30", "3.30") == {"status": "viable", "reasons": [], "changes": []}
    assert patch_check.check("Legion", None, "3.30")["status"] == "needs_review"


def test_saved_strategies_carry_their_patch_check(client):
    client.post("/api/strategies", json={"category": "farming", "name": "Old Binding farm", "patch": "3.28", "notes": "Orb of Binding on maps"})
    client.post("/api/strategies", json={"category": "farming", "name": "No patch given"})
    saved = {s["name"]: s for s in client.get("/api/strategies").json()["saved"]}
    assert saved["Old Binding farm"]["status"] == "outdated" and saved["No patch given"]["status"] is None
    assert any("no longer work" in w for w in client.get("/api/status").json()["warnings"])


def test_fetch_endpoint_checks_the_video(client, monkeypatch):
    monkeypatch.setattr(sources, "fetch_youtube", lambda url: {"title": "Harvest farm 3.29", "author": "x", "date": "2026-08-01",
                                                               "description": "", "text": "[0:01] do harvest", "captions": True, "minutes": 5})
    r = client.post("/api/sources/fetch", json={"url": "https://www.youtube.com/watch?v=abc"}).json()
    assert (r["patch"], r["check"]["status"], r["check"]["changes"][0]["keyword"]) == ("3.29", "needs_review", "harvest")
    assert client.post("/api/sources/fetch", json={"url": "https://example.com/abc"}).status_code == 422


def test_pasted_text_gets_the_same_check(client):
    r = client.post("/api/sources/check", json={"title": "Beast farm", "text": "use einhar beasts", "patch": "3.29"}).json()
    assert (r["patch"], r["check"]["status"]) == ("3.29", "needs_review") and r["check"]["changes"][0]["keyword"] == "einhar"
    assert client.post("/api/sources/check", json={"text": ""}).status_code == 422


def test_local_ai_draft_is_labelled_and_checked_again(client, monkeypatch):
    from poeci.knowledge import ai_reader
    monkeypatch.setattr(ai_reader, "status", lambda: {"ready": False, "model": "m", "why": "Ollama is not running."})
    assert client.post("/api/sources/ai", json={"text": "x"}).status_code == 503
    monkeypatch.setattr(ai_reader, "status", lambda: {"ready": True, "model": "m", "why": ""})
    monkeypatch.setattr(ai_reader.httpx, "post", lambda *a, **k: type("R", (), {"raise_for_status": lambda s: None, "json": lambda s: {"message": {"content":
        '{"name": "N", "kind": "farming", "for_build": "any", "setup": "8 Legion Threads", "steps": ["[0:05] use an Orb of Binding"], '
        '"why_it_works": "w", "cost_per_map_chaos": 50, "return_per_map_chaos": null, "minutes_per_map": null, "warnings": []}'}}})())
    r = client.post("/api/sources/ai", json={"title": "Legion", "text": "run legion", "patch": "3.30"}).json()
    assert r["notes"].startswith("AI suggestion (") and "1. [0:05] use an Orb of Binding" in r["notes"] and "cost per map (chaos): 50" in r["notes"]
    assert r["check"]["status"] == "viable"  # same patch as today: what the AI wrote does not invent an old-patch warning
