import json

import pytest
import yaml

from pipeline import notes as N
from pipeline.common import Ctx


@pytest.fixture
def me(tmp_path, monkeypatch):
    monkeypatch.setattr(Ctx, "me", tmp_path / "me")
    monkeypatch.setattr(Ctx, "verbose", False)
    # never read the real site/public/data.json
    monkeypatch.setattr(N, "SITE_PUBLIC", tmp_path / "public")
    (tmp_path / "me").mkdir()
    return tmp_path


def note(i="abc123def456", text="Worth rereading the model section.", updated="2026-12-20T10:00:00Z", **kw):
    return {"item_id": i, "text": text, "updated": updated, "title": "Original title", "url": "https://example.org/a",
            "source": "Example Blog", "section": "papers", **kw}


META = {"abc123def456": {"headline": "Checkable tasks are where AI replaces work", "title": "Original title",
                         "url": "https://example.org/a", "source": "Example Blog", "authors": ["A. One", "B. Two"],
                         "date": "2026-12-18", "section": "papers", "topic": "Jobs & workers", "score": 9,
                         "summary": "A plain summary."}}


def parse(p):
    t = p.read_text()
    assert t.startswith("---\n")
    fm = yaml.safe_load(t[4:t.index("\n---\n", 4)])
    return fm, N.split_body(t)


def test_slugify():
    assert N.slugify("Checkable tasks are where AI replaces work") == "checkable-tasks-are-where-ai-replaces-work"
    assert N.slugify("Économie: l'IA & le travail?!") == "economie-l-ia-le-travail"
    assert N.slugify("   ") == "note"
    long = N.slugify("word " * 40, n=30)
    assert len(long) <= 30 and not long.endswith("-") and long.endswith("word")


def test_frontmatter_and_body(me):
    out = me / "vault"
    N.export(out, {"abc123def456": note()}, META)
    p = out / "checkable-tasks-are-where-ai-replaces-work.md"
    fm, body = parse(p)
    assert fm["title"] == "Checkable tasks are where AI replaces work"
    assert fm["original_title"] == "Original title"
    assert fm["url"] == "https://example.org/a" and fm["source"] == "Example Blog"
    assert fm["authors"] == "A. One, B. Two" and fm["date"] == "2026-12-18"
    assert fm["section"] == "papers" and fm["topic"] == "Jobs & workers" and fm["score"] == 9
    assert fm["noted"] == "2026-12-20" and fm["tags"] == ["daily-reads"]
    assert body.strip().startswith("Worth rereading the model section.")
    assert "## Summary\n\nA plain summary." in body


def test_update_overwrites_untouched_file(me):
    out = me / "vault"
    N.export(out, {"abc123def456": note()}, META)
    N.export(out, {"abc123def456": note(text="Second thought.", updated="2026-12-21T10:00:00Z")}, META)
    files = sorted(x.name for x in out.iterdir())
    assert files == ["checkable-tasks-are-where-ai-replaces-work.md"]
    assert "Second thought." in (out / files[0]).read_text()


def test_never_clobbers_edited_body(me):
    out = me / "vault"
    N.export(out, {"abc123def456": note()}, META)
    p = out / "checkable-tasks-are-where-ai-replaces-work.md"
    edited = p.read_text().replace("Worth rereading", "My own words. Worth rereading")
    p.write_text(edited)
    r = N.export(out, {"abc123def456": note(text="New text from the app.", updated="2026-12-22T10:00:00Z")}, META)
    assert p.read_text() == edited                      # untouched
    alt = out / "checkable-tasks-are-where-ai-replaces-work (daily-reads).md"
    assert alt.exists() and "New text from the app." in alt.read_text()
    assert r["alt"] == 1
    # the alt file is ours, so later updates go there too
    N.export(out, {"abc123def456": note(text="Newer still.", updated="2026-12-23T10:00:00Z")}, META)
    assert p.read_text() == edited and "Newer still." in alt.read_text()


def test_frontmatter_edits_alone_are_not_body_edits(me):
    out = me / "vault"
    N.export(out, {"abc123def456": note()}, META)
    p = out / "checkable-tasks-are-where-ai-replaces-work.md"
    p.write_text(p.read_text().replace("tags:\n- daily-reads", "tags:\n- daily-reads\n- mine"))
    N.export(out, {"abc123def456": note(text="Changed.", updated="2026-12-22T10:00:00Z")}, META)
    assert not (out / "checkable-tasks-are-where-ai-replaces-work (daily-reads).md").exists()
    assert "Changed." in p.read_text()


def test_existing_foreign_file_with_same_name_is_kept(me):
    out = me / "vault"
    out.mkdir()
    mine = out / "checkable-tasks-are-where-ai-replaces-work.md"
    mine.write_text("my unrelated note\n")
    N.export(out, {"abc123def456": note()}, META)
    assert mine.read_text() == "my unrelated note\n"
    assert (out / "checkable-tasks-are-where-ai-replaces-work-abc123.md").exists()


def test_deleted_note_removes_only_untouched_file(me):
    out = me / "vault"
    two = {"abc123def456": note(), "fff000111222": note("fff000111222", title="Another piece")}
    N.export(out, two, META)
    other = out / "another-piece.md"
    other.write_text(other.read_text() + "\nmy addition\n")
    r = N.export(out, {}, META)
    assert not (out / "checkable-tasks-are-where-ai-replaces-work.md").exists()
    assert other.exists() and r["removed"] == 1


def test_collect_latest_wins_and_events_count(me):
    (me / "me" / "notes.jsonl").write_text("\n".join(json.dumps(r) for r in [
        note(text="old", updated="2026-12-20T10:00:00Z"),
        note("bbb000000000", text="kept", updated="2026-12-20T10:00:00Z")]) + "\n")
    (me / "me" / "feedback.jsonl").write_text("\n".join(json.dumps(e) for e in [
        {"ts": "2026-12-21T10:00:00Z", "item_id": "abc123def456", "action": "note", "note": "newer", "eid": "e1"},
        {"ts": "2026-12-22T10:00:00Z", "item_id": "bbb000000000", "action": "note", "eid": "e2"},   # deleted
        {"ts": "2026-12-22T10:00:00Z", "item_id": "ccc000000000", "action": "note", "note": "static", "eid": "e3"}]) + "\n")
    got = N.collect()
    assert set(got) == {"abc123def456", "ccc000000000"}
    assert got["abc123def456"]["text"] == "newer"
    assert got["abc123def456"]["title"] == "Original title"     # filled from the older row


def test_store_pulled_keeps_latest(me):
    n = N.store_pulled([note(text="a", updated="2026-12-20T10:00:00Z"), note(text="b", updated="2026-12-21T10:00:00Z"),
                        note("ddd000000000", text="")])
    rows = [json.loads(x) for x in (me / "me" / "notes.jsonl").read_text().splitlines()]
    assert n == 1 and len(rows) == 1 and rows[0]["text"] == "b"


def test_export_dir_setting(me, tmp_path):
    assert N.export_dir({}) == Ctx.me / "notes"
    assert N.export_dir({"notes": {"export_dir": str(tmp_path / "Vault")}}) == tmp_path / "Vault"
    assert N.export_dir({"notes": {"export_dir": "~/Obsidian/Reads"}}).is_absolute()
