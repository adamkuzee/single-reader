"""Backlog: classics (archive-top posts from chosen writers) and reading lists.

Profile `backlogs` entries:
  {id, name, kind: archive_top, from: [source names or Substack URLs]}   empty from = Substack sources in
                                                                           mixed/timeless sections + the
                                                                           sources.yaml `backlog` group
  {id, name, kind: list,   from: [{title, authors, year, url} | "title" | path-or-URL to a .txt/.json/.yaml]}
  {id, name, kind: zotero, from: [path to a Zotero CSL-JSON export | public Zotero API URL]}
  {id, name, kind: url,    from: [page URL that links to readings]}

Writes me/backlog.jsonl (classics candidates, also judged for mixed/timeless sections)
and me/cache/lists.json (reading lists). Archive lookups are cached for 7 days.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

import yaml

from .common import Ctx, clean, get, host_of, item_id, log, read_json, read_jsonl, write_json, write_jsonl
from .config import load_profile, load_sources, short_source


def substack_host(src: dict) -> str | None:
    u = src.get("url") or src.get("home") or ""
    if src.get("type") == "substack" or "substack" in u or "/feed" in u:
        h = host_of(u)
        if h and h != "api.substack.com":
            return h
    return None


def archive_top(host: str, n=12) -> list[dict]:
    cp = Ctx.cache("backlog", f"{host}.json")
    c = read_json(cp)
    if c and c.get("at", "") >= (Ctx.today - dt.timedelta(days=7)).isoformat():
        return c["posts"]
    posts = []
    for h in ([f"www.{host}", host] if not host.endswith("substack.com") else [host]):
        try:
            d = get(f"https://{h}/api/v1/archive?sort=top&limit={n}", timeout=30).json()
            posts = d.get("posts", d) if isinstance(d, dict) else d
            if posts:
                break
        except Exception as ex:
            log(f"  archive {h}: {str(ex)[:80]}")
    slim = [{"title": p.get("title"), "url": p.get("canonical_url"), "date": (p.get("post_date") or "")[:10],
             "subtitle": p.get("subtitle") or p.get("description") or "", "reactions": p.get("reaction_count") or 0,
             "comments": p.get("comment_count") or 0, "words": p.get("wordcount") or 0,
             "audience": p.get("audience"), "type": p.get("type"),
             "authors": [b.get("name") for b in (p.get("publishedBylines") or []) if b.get("name")]}
            for p in posts if isinstance(p, dict) and p.get("canonical_url")]
    write_json(cp, {"at": Ctx.today.isoformat(), "posts": slim})
    return slim


def classics_writers(prof, bl, srcs) -> list[dict]:
    want = bl.get("from") or []
    by_name = {short_source(s["name"]).lower(): s for s in srcs}
    out = []
    if want:
        for w in want:
            if isinstance(w, dict):
                out.append(w)
            elif str(w).startswith("http"):
                out.append({"name": host_of(w), "url": w, "type": "substack"})
            elif str(w).lower() in by_name:
                out.append(by_name[str(w).lower()])
            else:
                log(f"  backlog '{bl.get('id')}': no source named {w!r}")
        return out
    slow = {s["id"] for s in prof["sections"] if s.get("freshness") in ("mixed", "timeless")}
    hosts = set()
    for s in sorted(srcs, key=lambda s: s["role"] != "item"):  # item sources first: they carry the section
        if s["role"] == "backlog" or (s["role"] == "item" and s.get("section") in slow and s["type"] == "substack"):
            h = substack_host(s)
            if h and h not in hosts:
                hosts.add(h)
                out.append(s)
    return out


def load_list(spec, kind) -> list[dict]:
    """A reading list from inline entries, a local file or a URL."""
    rows = []
    if isinstance(spec, dict):
        return [spec]
    s = str(spec)
    text = None
    if s.startswith("http"):
        try:
            hdr = {}
            if "api.zotero.org" in s and os.environ.get("ZOTERO_API_KEY"):
                hdr["Zotero-API-Key"] = os.environ["ZOTERO_API_KEY"]
            text = get(s, timeout=30, headers=hdr).text
        except Exception as ex:
            log(f"  list {s}: {str(ex)[:80]}")
            return []
    elif Path(s).expanduser().exists() or (Ctx.me / s).exists():
        p = Path(s).expanduser() if Path(s).expanduser().exists() else Ctx.me / s
        text = p.read_text()
    else:
        return [{"title": s}]
    if kind == "url" and text and "<a" in text:
        for href, label in re.findall(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', text, re.S):
            label = clean(label, 200)
            if len(label) > 18 and not re.search(r"(subscribe|sign in|log in|share|comments?)\b", label, re.I):
                rows.append({"title": label, "url": href})
        return rows[:80]
    try:
        data = json.loads(text)
    except Exception:
        try:
            data = yaml.safe_load(text)
        except Exception:
            data = None
    if isinstance(data, dict):
        data = data.get("items") or data.get("data") or list(data.values())
    if isinstance(data, list):
        for d in data:
            if isinstance(d, str):
                rows.append({"title": d})
                continue
            d = d.get("data", d) if isinstance(d, dict) else {}
            title = d.get("title")
            if not title:
                continue
            au = d.get("authors") or d.get("author") or d.get("creators") or []
            if isinstance(au, list):
                au = [a.get("family") or a.get("lastName") or a.get("name") or a.get("literal") or ""
                      if isinstance(a, dict) else str(a) for a in au]
            year = d.get("year") or ""
            if not year:
                iss = d.get("issued") or {}
                dp = (iss.get("date-parts") or [[None]])[0] if isinstance(iss, dict) else [None]
                year = str(dp[0] or "") or str(d.get("date") or "")[:4]
            rows.append({"title": title, "authors": au if isinstance(au, list) else [str(au)],
                         "year": str(year), "url": d.get("url") or (f"https://doi.org/{d['DOI']}" if d.get("DOI") else "")})
        return rows
    if text:
        for line in text.splitlines():
            line = line.strip(" -*\t")
            if line and not line.startswith("#"):
                m = re.search(r"(https?://\S+)", line)
                rows.append({"title": line.replace(m.group(1), "").strip(" |-") if m else line,
                             "url": m.group(1) if m else ""})
    return rows


def refresh(limit=None):
    prof = load_profile()
    srcs = load_sources(prof, include_off=True)
    classics, lists = [], []
    for bl in prof.get("backlogs") or []:
        kind = bl.get("kind", "archive_top")
        saved = Ctx.me / "backlogs" / f"{bl.get('id')}.yaml"   # written by the user's agent (onboarding task)
        if kind == "archive_top" and not saved.exists():
            writers = classics_writers(prof, bl, srcs)
            for w in writers[: (limit or 50)]:
                h = substack_host(w)
                if not h:
                    log(f"  backlog: {w.get('name')} is not a Substack; archive-top needs one")
                    continue
                posts = archive_top(h)
                name = short_source(w.get("name") or h)
                sec = w.get("section") or next((s["id"] for s in prof["sections"] if s.get("freshness") in ("mixed", "timeless")), prof["sections"][-1]["id"])
                n = 0
                for rank, p in enumerate(sorted(posts, key=lambda p: -p["reactions"])):
                    if p.get("audience") not in (None, "everyone") or p.get("type") not in (None, "newsletter"):
                        continue
                    classics.append({
                        "id": item_id(p["url"]), "source": name, "writer": name, "feed_url": w.get("url"),
                        "stype": "substack", "media": "substack", "section": sec, "group": "backlog",
                        "type_hint": "essay", "title": p["title"], "url": p["url"], "authors": p["authors"],
                        "published": p["date"], "date": p["date"], "summary": clean(p["subtitle"], 600),
                        "words": p["words"], "backlog": True, "backlog_id": bl.get("id"), "rank": n,
                        "extra": {"reactions": p["reactions"], "comments": p["comments"]}})
                    n += 1
                    if n >= 6:
                        break
                log(f"{n:4}  classics: {name}")
        else:
            rows = []  # a saved list wins, also for archive_top sites that aren't Substacks (paulgraham.com …)
            specs = [str(saved)] if saved.exists() else (bl.get("from") or [])
            for spec in specs:
                rows += load_list(spec, "list" if spec == str(saved) else kind)
            for r in rows:
                r["id"] = item_id(r.get("url") or "", r.get("title", ""))
                r.setdefault("authors", [])
                r.setdefault("year", "")
                r.setdefault("url", "")
            lists.append({"id": bl.get("id") or "list", "name": bl.get("name") or "Reading list",
                          "source": {"zotero": "Zotero", "url": "Web page"}.get(kind, "List"), "items": rows})
            log(f"{len(rows):4}  list: {bl.get('name')}")
    write_jsonl(Ctx.file("backlog.jsonl"), classics)
    write_json(Ctx.cache("lists.json"), lists)
    return classics, lists


def load():
    return read_jsonl(Ctx.file("backlog.jsonl")), read_json(Ctx.cache("lists.json"), []) or []
