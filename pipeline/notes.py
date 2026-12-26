"""notes: export the notes you wrote in the reader as Markdown files, one per item.

Where notes come from:
- me/notes.jsonl: `pipeline sync` pulls the Worker's /api/notes here (one row per item, the latest);
- `note` events in me/feedback.jsonl (Contract 4), which also cover static mode, where the reader's
  Sync JSONL is the only way notes leave the browser. An event with no note text means "deleted".
The newest version of each item's note wins.

Where they go: profile `notes: {export_dir: …}` (default me/notes/). Any folder works, e.g. an Obsidian
vault. Each file has YAML frontmatter (title, url, source, authors, date, section, topic, score, noted,
tags) and a body: your note, then the item's summary under a heading.

Files you edit outside the app are never overwritten. me/cache/notes_index.json keeps a hash of the
body this command last wrote; if the body on disk differs, the new version goes to
"<name> (daily-reads).md" instead, and the run logs it.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

import yaml

from .common import APP, SITE_PUBLIC, Ctx, log, read_json, read_jsonl, write_json, write_jsonl
from .config import load_profile

ALT = " (daily-reads)"
SUMMARY_H = "## Summary"


# ---------- note rows ----------

def _when(r: dict) -> str:
    return str(r.get("updated") or r.get("ts") or "")


def latest(rows) -> dict[str, dict]:
    """Latest row per item_id, by `updated` (ISO time; ties keep the later row)."""
    out: dict[str, dict] = {}
    for r in rows:
        if isinstance(r, dict) and r.get("item_id") and _when(r) >= _when(out.get(r["item_id"], {})):
            out[r["item_id"]] = r
    return out


def store_pulled(rows: list[dict]) -> int:
    """Save the Worker's notes as me/notes.jsonl. The Worker holds one note per item and drops deleted
    ones, so its list replaces the file (keeping the latest per item)."""
    keep = ("item_id", "text", "title", "headline", "url", "source", "section", "updated")
    cur = latest({k: r.get(k) for k in keep if r.get(k) is not None} for r in rows if (r or {}).get("text"))
    write_jsonl(Ctx.file("notes.jsonl"), sorted(cur.values(), key=_when))
    return len(cur)


def collect() -> dict[str, dict]:
    """Every current note, {item_id: row}. Rows with empty text (deletions) are dropped at the end."""
    rows = list(read_jsonl(Ctx.file("notes.jsonl")))
    for e in read_jsonl(Ctx.file("feedback.jsonl")):
        if e.get("action") == "note" and e.get("item_id"):
            rows.append({"item_id": e["item_id"], "text": e.get("note") or "", "updated": e.get("ts") or ""})
    have = latest(rows)
    # an event carries only the text: fill title/url from an older row for the same item
    for r in rows:
        cur = have[r["item_id"]]
        for k in ("title", "headline", "url", "source", "section"):
            if r.get(k) and not cur.get(k):
                cur[k] = r[k]
    return {i: r for i, r in have.items() if (r.get("text") or "").strip()}


# ---------- item details ----------

def item_details() -> dict[str, dict]:
    """What we know about each item: the built page first, then fetched items, cards and judge scores."""
    out: dict[str, dict] = {}
    data = read_json(SITE_PUBLIC / "data.json", {}) or {}
    tops = data.get("topics") or {}
    if not data.get("sample"):
        for it in (data.get("items") or []) + ((data.get("backlog") or {}).get("classics") or []):
            if it.get("id"):
                t = it.get("topic")
                out[it["id"]] = {**it, "topic": (tops.get(t) or {}).get("label") or t}
    cards = read_json(Ctx.cache("cards.json"), {}) or {}
    judged = (read_json(Ctx.file("judge.json"), {}) or {}).get("items") or {}
    ttops = (read_json(Ctx.cache("topics.json"), {}) or {}).get("topics") or {}
    for it in read_jsonl(Ctx.file("items.jsonl")) + read_jsonl(Ctx.file("backlog.jsonl")):
        i = it.get("id")
        if not i or i in out:
            continue
        c, j = cards.get(i) or {}, judged.get(i) or {}
        t = c.get("topic")
        out[i] = {"headline": c.get("headline"), "title": it.get("title"), "url": it.get("url"), "source": it.get("source"),
                  "authors": it.get("authors"), "date": it.get("date"), "section": it.get("section"),
                  "topic": (ttops.get(t) or {}).get("label") or t, "score": j.get("score"),
                  "summary": c.get("summary") or it.get("summary")}
    return out


# ---------- files ----------

def slugify(s: str, n: int = 80) -> str:
    """Filename stem from a headline: ASCII, lowercase, hyphens, at most n chars, cut at a word."""
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    if len(s) > n:
        s = s[:n].rsplit("-", 1)[0] if "-" in s[:n] else s[:n]
    return s or "note"


def _authors(a):
    if isinstance(a, list):
        return ", ".join(str(x) for x in a if x)
    return a or None


def render(note: dict, meta: dict) -> tuple[str, str]:
    """(frontmatter, body) for one note."""
    fm = {"title": meta.get("headline") or meta.get("title") or note.get("headline") or note.get("title") or "Untitled",
          "url": meta.get("url") or note.get("url"), "source": meta.get("source") or note.get("source"),
          "authors": _authors(meta.get("authors")), "date": str(meta["date"]) if meta.get("date") else None,
          "section": meta.get("section") or note.get("section"), "topic": meta.get("topic"),
          "score": meta.get("score"), "noted": _when(note)[:10] or None, "tags": ["daily-reads"]}
    orig = meta.get("title") or note.get("title")
    if orig and orig != fm["title"]:
        fm = {"title": fm["title"], "original_title": orig, **{k: v for k, v in fm.items() if k != "title"}}
    fm = {k: v for k, v in fm.items() if v not in (None, "")}
    front = "---\n" + yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=1000) + "---\n"
    body = (note.get("text") or "").strip() + "\n"
    if meta.get("summary"):
        body += f"\n{SUMMARY_H}\n\n{str(meta['summary']).strip()}\n"
    return front, body


def split_body(text: str) -> str:
    """The part of a Markdown file after its YAML frontmatter."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end >= 0:
            return text[end + 5:]
    return text


def body_hash(body: str) -> str:
    return hashlib.sha256(body.replace("\r\n", "\n").strip().encode()).hexdigest()[:16]


def export_dir(prof: dict | None = None) -> Path:
    prof = prof if prof is not None else load_profile()
    d = ((prof.get("notes") or {}).get("export_dir") or "").strip()
    if not d:
        return Ctx.me / "notes"
    p = Path(d).expanduser()
    return p if p.is_absolute() else (APP / p)


def export(out: Path | None = None, notes: dict | None = None, details: dict | None = None) -> dict:
    """Write one Markdown file per note into `out`. Returns counts {written, unchanged, alt, kept, removed}."""
    out = Path(out) if out else export_dir()
    out.mkdir(parents=True, exist_ok=True)
    notes = collect() if notes is None else notes
    details = item_details() if details is None else details
    ipath = Ctx.cache("notes_index.json")
    index = read_json(ipath, {}) or {}
    taken = {v.get("name") for k, v in index.items() if k not in notes}
    n = {"written": 0, "unchanged": 0, "alt": 0, "kept": 0, "removed": 0}

    for iid, note in sorted(notes.items(), key=lambda kv: _when(kv[1])):
        meta = {**(index.get(iid, {}).get("meta") or {}), **{k: v for k, v in (details.get(iid) or {}).items() if v not in (None, "")}}
        front, body = render(note, meta)
        ent = index.get(iid) or {}
        name = ent.get("name")
        if not name:
            name = slugify(meta.get("headline") or meta.get("title") or note.get("headline") or note.get("title") or iid)
            if name in taken or (out / f"{name}.md").exists():
                name = f"{name}-{iid[:6]}"
        taken.add(name)
        h = body_hash(body)
        main, alt = out / f"{name}.md", out / f"{name}{ALT}.md"
        target, key = main, "hash"
        if main.exists() and body_hash(split_body(main.read_text())) != ent.get("hash"):
            target, key = alt, "alt_hash"     # edited outside the app (or not ours): leave it alone
            if alt.exists() and body_hash(split_body(alt.read_text())) != ent.get("alt_hash"):
                log(f"notes: {alt.name} was edited too; left both files as they are")
                n["kept"] += 1
                index[iid] = {**ent, "name": name, "meta": _slim(meta)}
                continue
            log(f"notes: {main.name} was edited outside the app; wrote {alt.name} instead")
        text = front + "\n" + body
        if target.exists() and target.read_text() == text:
            n["unchanged"] += 1
        else:
            target.write_text(text)
            n["alt" if target == alt else "written"] += 1
        index[iid] = {**ent, "name": name, key: h, "updated": _when(note), "meta": _slim(meta)}

    # notes deleted in the reader: remove our file only if nobody edited it
    for iid in [k for k in index if k not in notes]:
        ent = index[iid]
        for suffix, key in (("", "hash"), (ALT, "alt_hash")):
            p = out / f"{ent.get('name')}{suffix}.md"
            if p.exists() and ent.get(key) and body_hash(split_body(p.read_text())) == ent[key]:
                p.unlink()
                n["removed"] += 1
            elif p.exists():
                log(f"notes: the note for {p.name} was deleted in the reader; kept the file because it was edited")
        del index[iid]

    write_json(ipath, index)
    log(f"notes: {len(notes)} notes -> {out}  " + ", ".join(f"{v} {k}" for k, v in n.items() if v))
    return n


def _slim(meta: dict) -> dict:
    keep = ("headline", "title", "url", "source", "authors", "date", "section", "topic", "score", "summary")
    return {k: meta[k] for k in keep if meta.get(k) not in (None, "")}


def main(a):
    export(Path(a.out).expanduser() if getattr(a, "out", None) else None)
    return 0
