#!/usr/bin/env python3
"""Local onboarding server for daily-reads. Standard library only (uses pyyaml if installed).

    cd app && python onboarding/serve.py            # then open http://127.0.0.1:8765/start/
    python onboarding/serve.py --port 8765 --me me --open

It serves site/public/ (reader at /, onboarding at /start/) on 127.0.0.1 and a small JSON API.
The person answers in the browser; after every step this server writes

    me/profile.yaml       Contract 1 (SPEC.md), rewritten after each step
    me/onboarding.jsonl   one line per step: {ts, step, answers, profile}
    me/agent_tasks.jsonl  search tasks for the person's agent, appended as they become known
    me/sources.yaml       only seeded with feeds the person gave directly (feed URLs, OPML), and
                          only while this server is the file's sole writer (see SOURCES_MARK)
    me/imports/           uploaded OPML and X-archive data

and it prints each new task to stdout as `TASK {json}`, so an agent running this in the
background can pick tasks up from the log as well as from the file.

The agent (or `python -m pipeline discover`) reports progress by writing me/agent_status.json:

    {"state": "working",                     # waiting | working | idle | done | error
     "message": "Checking 14 feeds",
     "updated_at": "2026-12-25T07:00:00Z",
     "tasks": {"t-1a2b3c4d": {"status": "done", "note": "added 3 feeds"}}}   # working|done|failed|skipped

API
    GET  /api/ping        {"ok": true, ...}
    GET  /api/state       last saved answers, for resuming
    GET  /api/personas    config/personas.yaml as JSON (needs pyyaml; 404 otherwise)
    POST /api/step        {"step", "answers", "profile", "imports"} -> writes the files above
    POST /api/tuning      {"tuning": {...}} -> profile.tuning
    GET  /api/status      sources found, task progress, first items, whether the first page is ready
    GET  /api/candidates  items for "Tune it": your page, else your fetched items, else the sample
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.server
import json
import os
import re
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

try:
    import yaml  # optional
except Exception:  # pragma: no cover
    yaml = None

APP = Path(__file__).resolve().parent.parent
PUBLIC = APP / "site" / "public"
CONFIG = APP / "config"
EXAMPLES = APP / "examples"
SOURCES_MARK = "# written by onboarding/serve.py"
MAX_BODY = 8 * 1024 * 1024

COLORS = ["blue", "orange", "green", "violet", "red", "teal", "amber", "pink"]
MEDIA = ["papers", "research_orgs", "substack", "blogs", "news", "youtube", "podcasts"]
FRESHNESS = ["fresh", "mixed", "timeless"]
BACKLOG_KINDS = ["archive_top", "list", "zotero", "url"]

LOCK = threading.Lock()


# ---------------------------------------------------------------- small helpers

def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha(obj, n=8) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:n]


def slug(s: str, fallback="section") -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_")
    return s[:32] or fallback


def as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def clean_str(v, n=400) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def clean_strs(v, n=400, cap=60) -> list[str]:
    out, seen = [], set()
    for x in as_list(v):
        s = clean_str(x, n)
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out[:cap]


def clamp_int(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(round(float(v)))))
    except (TypeError, ValueError):
        return default


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def write_atomic(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def append_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path: Path, limit_bytes=20 * 1024 * 1024):
    if not path.exists():
        return []
    out = []
    with path.open() as f:
        data = f.read(limit_bytes)
    for line in data.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def load_yaml(path: Path):
    if not path.exists() or yaml is None:
        return None
    try:
        return yaml.safe_load(path.read_text())
    except Exception:
        return None


# ---------------------------------------------------------------- tiny YAML dumper

_PLAIN = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-/ ()&+',]*$")
_RESERVED = {"y", "n", "yes", "no", "on", "off", "true", "false", "null", "~"}


def _scalar(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v) if isinstance(v, float) else str(v)
    s = str(v)
    if (_PLAIN.match(s) and s.lower() not in _RESERVED and not s.endswith(" ")
            and ": " not in s and " #" not in s and not s.startswith(("- ", "? "))):
        return s
    return json.dumps(s, ensure_ascii=False)


def _is_scalar(v):
    return v is None or isinstance(v, (str, int, float, bool))


def _flow(v) -> str:
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_scalar(k)}: {_flow(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(_flow(x) for x in v) + "]"
    return _scalar(v)


def _flowable(v, width=100) -> bool:
    if _is_scalar(v):
        return True
    if isinstance(v, list):
        return all(_is_scalar(x) for x in v) and len(_flow(v)) <= width
    if isinstance(v, dict):
        return all(_is_scalar(x) or (isinstance(x, list) and all(_is_scalar(y) for y in x))
                   for x in v.values()) and len(_flow(v)) <= width
    return False


def dump_yaml(obj, indent=0) -> str:
    pad = " " * indent
    lines = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = _scalar(k)
            if isinstance(v, (dict, list)) and v and not _flowable(v, 100 - indent):
                lines.append(f"{pad}{key}:")
                lines.append(dump_yaml(v, indent + 2))
            else:
                lines.append(f"{pad}{key}: {_flow(v) if isinstance(v, (dict, list)) else _scalar(v)}")
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, dict) and v and not _flowable(v, 100 - indent):
                body = dump_yaml(v, indent + 2).splitlines()
                lines.append(f"{pad}- {body[0].lstrip()}")
                lines.extend(body[1:])
            elif isinstance(v, list) and v and not _flowable(v, 100 - indent):
                lines.append(f"{pad}-")
                lines.append(dump_yaml(v, indent + 2))
            else:
                lines.append(f"{pad}- {_flow(v) if isinstance(v, (dict, list)) else _scalar(v)}")
    else:
        lines.append(pad + _scalar(obj))
    return "\n".join(lines)


# ---------------------------------------------------------------- profile (Contract 1)

def normalize_profile(p: dict, keep: dict | None = None) -> dict:
    """Coerce whatever the page sent into Contract 1, keeping pipeline-owned fields from `keep`."""
    p = p if isinstance(p, dict) else {}
    keep = keep if isinstance(keep, dict) else {}
    media = [m for m in as_list(p.get("media")) if m in MEDIA] or ["papers", "research_orgs", "substack", "blogs"]

    sections, ids = [], set()
    for s in as_list(p.get("sections"))[:8]:
        if not isinstance(s, dict):
            continue
        label = clean_str(s.get("label"), 40) or "Section"
        sid = slug(s.get("id") or label)
        while sid in ids:
            sid += "_2"
        ids.add(sid)
        sec = {
            "id": sid,
            "label": label,
            "color": s.get("color") if s.get("color") in COLORS else COLORS[len(sections) % len(COLORS)],
            "media": [m for m in as_list(s.get("media")) if m in MEDIA] or media[:1],
        }
        kinds = clean_strs(s.get("kinds"), 40, 12)
        if kinds:
            sec["kinds"] = kinds
        sec["per_day"] = clamp_int(s.get("per_day"), 0, 20, 1)
        sec["freshness"] = s.get("freshness") if s.get("freshness") in FRESHNESS else "fresh"
        sections.append(sec)
    if not sections:
        sections = [{"id": "reads", "label": "Reads", "color": "blue", "media": media, "per_day": 5, "freshness": "mixed"}]

    per_day = clamp_int(p.get("per_day"), 1, 30, sum(s["per_day"] for s in sections) or 5)

    it = p.get("interests") if isinstance(p.get("interests"), dict) else {}
    occasional = []
    for o in as_list(it.get("occasional"))[:12]:
        if isinstance(o, str):
            o = {"topic": o}
        if isinstance(o, dict) and clean_str(o.get("topic"), 80):
            occasional.append({"topic": clean_str(o.get("topic"), 80),
                               "bar": o.get("bar") if o.get("bar") in ("exceptional", "high") else "exceptional",
                               "max_per_week": clamp_int(o.get("max_per_week"), 1, 7, 1)})
    kept_recent = ((keep.get("interests") or {}).get("recent") if isinstance(keep.get("interests"), dict) else None)
    interests = {
        "core": clean_strs(it.get("core"), 200, 20),
        "recent": clean_strs(it.get("recent"), 200, 20) or clean_strs(kept_recent, 200, 20),
        "occasional": occasional,
        "avoid": clean_strs(it.get("avoid"), 120, 30),
    }

    people = []
    for x in as_list(p.get("people"))[:200]:
        if isinstance(x, str):
            x = {"name": x}
        if not isinstance(x, dict):
            continue
        name = clean_str(x.get("name"), 120)
        url = clean_str(x.get("url"), 400)
        if not name and not url:
            continue
        row = {"name": name or url}
        if url:
            row["url"] = url
        if clean_str(x.get("note"), 200):
            row["note"] = clean_str(x.get("note"), 200)
        people.append(row)

    im = p.get("imports") if isinstance(p.get("imports"), dict) else {}
    imports = {
        "substack_handle": clean_str(im.get("substack_handle"), 80).lstrip("@") or None,
        "x_handles": [h.lstrip("@") for h in clean_strs(im.get("x_handles"), 40, 100)],
        "opml": clean_str(im.get("opml"), 200) or None,
    }
    if im.get("x_archive"):
        imports["x_archive"] = clean_str(im.get("x_archive"), 200)

    backlogs, bids = [], set()
    for b in as_list(p.get("backlogs"))[:20]:
        if not isinstance(b, dict) or not clean_str(b.get("name"), 120):
            continue
        bid = slug(b.get("id") or b.get("name"), "list")
        if bid in bids:
            continue
        bids.add(bid)
        row = {"id": bid, "name": clean_str(b.get("name"), 120),
               "kind": b.get("kind") if b.get("kind") in BACKLOG_KINDS else "list",
               "from": clean_strs(b.get("from"), 400, 300)}
        if b.get("suggested"):
            row["suggested"] = True  # proposed by onboarding: the agent finds and verifies it
        backlogs.append(row)

    budget = p.get("budget") if isinstance(p.get("budget"), dict) else {}
    try:
        usd = round(max(0.05, min(5.0, float(budget.get("usd_per_day", 0.5)))), 2)
    except (TypeError, ValueError):
        usd = 0.5

    persona = clean_str(p.get("persona"), 40) or "generalist"
    out = {
        "version": 1,
        "persona": persona,
    }
    personas = [x for x in clean_strs(p.get("personas"), 40, 2) if x]
    if len(personas) > 1:
        out["personas"] = personas
    out.update({
        "per_day": per_day,
        "sections": sections,
        "media": media,
        "interests": interests,
        "people": people,
        "imports": imports,
        "backlogs": backlogs,
        "fresh_min": clamp_int(p.get("fresh_min"), 0, per_day, 2),
        "impact": p.get("impact") if p.get("impact") in ("support", "ignore", "boost") else "support",
        "budget": {"usd_per_day": usd, "runner": budget.get("runner") if budget.get("runner") in ("claude-cli", "api") else "claude-cli"},
        "tuning": p.get("tuning") if isinstance(p.get("tuning"), dict) else (keep.get("tuning") or {"pairs": []}),
        "steer_log": keep.get("steer_log") if isinstance(keep.get("steer_log"), list) else [],
    })
    # keys onboarding doesn't ask about (sync URL, model overrides, hand edits) survive a re-run
    for k, v in keep.items():
        if k not in out and k not in ("personas",):
            out[k] = v
    if isinstance(keep.get("budget"), dict):
        sent = budget.keys()  # what the page sent wins; the rest (runner: api, models) is kept
        out["budget"] = {**out["budget"], **keep["budget"], **{k: v for k, v in out["budget"].items() if k in sent}}
    return out


def profile_yaml(profile: dict) -> str:
    head = ("# Your daily-reads profile (Contract 1 in SPEC.md). Written by onboarding; safe to edit by hand.\n"
            f"# Last written {now()}. Re-run `python onboarding/serve.py` to change answers in the browser.\n")
    return head + dump_yaml(profile) + "\n"


# ---------------------------------------------------------------- sources the person gave directly

def guess_feed(url: str):
    """Return (feed_url, type) if the URL is already a feed or trivially becomes one, else None."""
    u = url.strip()
    if not re.match(r"^https?://", u):
        return None
    host = urlparse(u).netloc.lower()
    path = urlparse(u).path
    if "youtube.com" in host and "/feeds/videos.xml" in u:
        return u, "youtube"
    if host.endswith(".substack.com"):
        return f"https://{host}/feed", "substack"
    if "export.arxiv.org" in host and "/api/" in path:
        return u, "arxiv_api"
    if re.search(r"(/feed/?|/rss/?|\.rss|\.xml|/atom/?|\.atom|feeds?\.)", u, re.I):
        if "nber.org" in host:
            return u, "nber"
        if "nep.repec.org" in host:
            return u, "repec_nep"
        if re.search(r"(anchor\.fm|libsyn|megaphone|simplecast|buzzsprout|transistor|podbean|omny|acast|feeds\.)", u, re.I):
            return u, "podcast"
        return u, "atom" if "atom" in u.lower() else "rss"
    return None


MEDIA_OF_TYPE = {"substack": "substack", "youtube": "youtube", "podcast": "podcasts",
                 "arxiv_api": "papers", "nber": "papers", "repec_nep": "papers", "rss": "blogs", "atom": "blogs"}


def section_for(profile: dict, media: str) -> str:
    for s in profile["sections"]:
        if media in s["media"]:
            return s["id"]
    if media == "substack":
        for s in profile["sections"]:
            if "blogs" in s["media"]:
                return s["id"]
    if media == "blogs":
        for s in profile["sections"]:
            if "substack" in s["media"]:
                return s["id"]
    return profile["sections"][0]["id"]


def direct_sources(profile: dict, imports: dict) -> list[dict]:
    rows, seen = [], set()

    def add(name, url, note):
        g = guess_feed(url or "")
        if not g or g[0] in seen:
            return
        seen.add(g[0])
        rows.append({"name": clean_str(name, 120) or urlparse(g[0]).netloc, "url": g[0], "type": g[1],
                     "section": section_for(profile, MEDIA_OF_TYPE.get(g[1], "blogs")), "note": note})

    for p in profile["people"]:
        add(p["name"], p.get("url") or (p["name"] if p["name"].startswith("http") else ""), "you added this")
    for f in as_list((imports or {}).get("opml_feeds"))[:500]:
        if isinstance(f, dict):
            add(f.get("title"), f.get("url"), "from your OPML")
    return rows


def write_sources(me: Path, rows: list[dict]) -> str:
    """Seed me/sources.yaml while we are its only writer. Returns 'written', 'kept' or 'none'."""
    path, stamp = me / "sources.yaml", me / ".onboarding-sources.sha"
    if path.exists():
        cur = hashlib.sha1(path.read_bytes()).hexdigest()
        if not stamp.exists() or stamp.read_text().strip() != cur:
            return "kept"  # the agent or discover has written it: leave it alone, tasks carry the rest
    if not rows:
        return "none"
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r["section"], []).append({k: r[k] for k in ("name", "url", "type", "section", "note")})
    text = (f"{SOURCES_MARK} from feeds you gave directly. Discovery adds more; once anything else edits\n"
            "# this file, onboarding stops writing it. Shape: groups of {name, url, type, section, note}.\n"
            + dump_yaml(groups) + "\n")
    write_atomic(path, text)
    stamp.write_text(hashlib.sha1(path.read_bytes()).hexdigest())
    return "written"


# ---------------------------------------------------------------- agent tasks

def plan_tasks(profile: dict, imports: dict, me: Path, sources_state: str, direct: list[dict]) -> list[dict]:
    """Concrete search tasks for the person's agent. Stable ids; `key` lets a newer task supersede an older one."""
    T = []
    secs = profile["sections"]
    core = profile["interests"]["core"] + profile["interests"]["recent"]
    about = (f" about {', '.join(core[:2])}" + (f" +{len(core) - 2}" if len(core) > 2 else "")) if core else ""
    avoid = profile["interests"]["avoid"]
    media = profile["media"]

    def task(kind, key, priority, title, inputs, how, write_to="me/sources.yaml"):
        T.append({"kind": kind, "key": key, "priority": priority, "title": title, "inputs": inputs,
                  "how": how, "write_to": write_to})

    personas = profile.get("personas") or [profile["persona"]]
    task("starter_sources", "starter", 1,
         f"Add working starter feeds for: {', '.join(personas)}",
         {"personas": personas, "sections": [{"id": s["id"], "label": s["label"], "media": s["media"]} for s in secs],
          "interests": core[:8]},
         "Use config/sources.example.yaml and well-known feeds that fit the sections and interests. "
         "Fetch each feed once; keep only ones that parse and posted in the last 60 days. 3-6 per section.")

    named = [p for p in profile["people"] if not guess_feed(p.get("url") or (p["name"] if p["name"].startswith("http") else ""))]
    for i in range(0, len(named), 8):
        chunk = named[i:i + 8]
        task("find_feeds", f"people{i // 8}", 1,
             "Find feeds for: " + ", ".join(p["name"] for p in chunk),
             {"people": chunk},
             "For each person or publication find where they publish (Substack, blog, YouTube channel, podcast). "
             "Prefer the RSS/Atom feed; YouTube as feeds/videos.xml?channel_id=...")
    if direct and sources_state != "written":
        task("add_feeds", "direct", 1, f"Add {len(direct)} feeds you gave directly",
             {"feeds": direct[:200]}, "Check each parses, then add to me/sources.yaml under its section.")
    elif direct:
        task("verify_feeds", "direct", 2, f"Check the {len(direct)} feeds onboarding wrote to sources.yaml",
             {"count": len(direct)}, "Fetch each once; drop dead feeds; fix sections if a feed clearly belongs elsewhere.")

    im = profile["imports"]
    if im.get("substack_handle"):
        task("resolve_substack", "substack", 1, f"Import Substack subscriptions of @{im['substack_handle']}",
             {"handle": im["substack_handle"], "profile_url": f"https://substack.com/@{im['substack_handle']}"},
             "Read the public profile's reads/subscriptions; add each publication's /feed with a fitting section.")
    if im.get("x_handles"):
        task("resolve_x_handles", "x_handles", 2, "Find where these X accounts publish: " +
             ", ".join("@" + h for h in im["x_handles"][:10]) + (" …" if len(im["x_handles"]) > 10 else ""),
             {"handles": im["x_handles"]},
             "X itself is not fetched. For each account find their blog, Substack, YouTube or podcast via the bio "
             "link or a web search; skip accounts with none.")
    if im.get("x_archive"):
        n = len(as_list((imports or {}).get("x_following_ids")))
        task("resolve_x_archive", "x_archive", 3, f"Resolve {n} accounts from your X archive",
             {"file": im["x_archive"], "count": n},
             "The archive has account ids only. Resolve ids to handles where possible, then treat like resolve_x_handles; "
             "favour accounts that match the interests.")
    if im.get("opml") and sources_state != "written":
        task("import_opml", "opml", 1, "Import your OPML subscriptions",
             {"file": im["opml"]}, "Add each feed under the best-fitting section; drop dead ones.")

    for s in secs:
        if not s.get("per_day"):
            continue
        kinds = s.get("kinds") or []
        task("section_sources", f"sec:{s['id']}", 2,
             f"Find sources for “{s['label']}”{about}",
             {"section": s["id"], "label": s["label"], "media": s["media"], "kinds": kinds,
              "freshness": s["freshness"], "interests": core[:8], "avoid": avoid},
             "3-6 high-signal feeds for this section. Prefer primary sources and people over aggregators.")
    if "youtube" in media:
        task("youtube_channels", "youtube", 2, f"Find YouTube channels{about}",
             {"interests": core[:8], "avoid": avoid},
             "Up to 5 channels. Use https://www.youtube.com/feeds/videos.xml?channel_id=… as the url, type youtube.")
    if "podcasts" in media:
        task("podcast_feeds", "podcasts", 2, f"Find podcasts{about}",
             {"interests": core[:8], "avoid": avoid},
             "Up to 5 shows with RSS feeds (type podcast). Note whether the feed links transcripts.")

    for b in profile["backlogs"]:
        if b["kind"] == "zotero":
            title, how = "Connect your Zotero collection", "Ask the person for a Zotero API key and collection; never commit it."
        elif b.get("suggested"):
            title = f"Find and verify reading list: {b['name']}"
            how = ("This is a suggestion, not a known URL. Find the canonical list, check it exists, and save items "
                   "as {title, authors, year, url}. If you can't verify it, mark the task skipped.")
        else:
            title, how = f"Load your list: {b['name']}", "Fetch or parse the given URL/paste into {title, authors, year, url} rows."
        task("reading_list", f"bl:{b['id']}", 3, title, {"id": b["id"], "name": b["name"], "kind": b["kind"], "from": b["from"][:50]},
             how, write_to=f"me/backlogs/{b['id']}.yaml")

    task("first_run", "first_run", 1, "Build the first page as soon as there are about 8 working feeds",
         {"min_sources": 8},
         "Run `python -m pipeline run` (or discover, then run). It writes site/public/data.json with \"sample\": false; "
         "the onboarding page then offers “See your first page”.", write_to="site/public/data.json")
    return T


def sync_tasks(me: Path, planned: list[dict]) -> list[dict]:
    """Append tasks that are new or changed. Returns the newly appended rows."""
    path = me / "agent_tasks.jsonl"
    existing = read_jsonl(path)
    latest_by_key = {}
    for r in existing:
        if r.get("key"):
            latest_by_key[r["key"]] = r
    ids = {r.get("id") for r in existing}
    new = []
    for t in planned:
        tid = "t-" + sha([t["kind"], t["inputs"]])
        if tid in ids:
            continue
        row = {"id": tid, "ts": now(), **t, "status": "open"}
        old = latest_by_key.get(t["key"])
        if old:
            row["supersedes"] = old["id"]
            row["how"] = (f"Replaces {old['id']} (the answers changed). If you already finished that one, "
                          "only cover what is new here. " + row["how"])
        new.append(row)
        ids.add(tid)
    if new:
        append_jsonl(path, new)
        for r in new:
            print("TASK " + json.dumps(r, ensure_ascii=False), flush=True)
    return new


def current_tasks(me: Path) -> list[dict]:
    rows = read_jsonl(me / "agent_tasks.jsonl")
    superseded = {r.get("supersedes") for r in rows if r.get("supersedes")}
    status = (read_json(me / "agent_status.json", {}) or {}).get("tasks") or {}
    out = []
    for r in rows:
        if r.get("id") in superseded:
            continue
        st = status.get(r["id"]) or {}
        out.append({"id": r["id"], "kind": r.get("kind"), "title": r.get("title"), "priority": r.get("priority", 2),
                    "status": st.get("status", "open") if isinstance(st, dict) else str(st),
                    "note": st.get("note", "") if isinstance(st, dict) else ""})
    return out


# ---------------------------------------------------------------- status and candidates

def read_sources(me: Path) -> list[dict]:
    path = me / "sources.yaml"
    if not path.exists():
        return []
    rows = []
    data = load_yaml(path)
    if isinstance(data, dict):
        for group, items in data.items():
            for s in as_list(items):
                if isinstance(s, dict) and s.get("url"):
                    rows.append({"name": clean_str(s.get("name"), 120), "url": s["url"], "type": s.get("type") or s.get("format") or "rss",
                                 "section": s.get("section") or group, "note": clean_str(s.get("note"), 160)})
        return rows
    group = None  # no pyyaml: a forgiving line scan
    for line in path.read_text().splitlines():
        m = re.match(r"^([A-Za-z0-9_]+):\s*$", line)
        if m:
            group = m.group(1)
            continue
        url = re.search(r"url:\s*\"?([^\",}]+)", line)
        if url:
            name = re.search(r"name:\s*\"?([^\",}]+)", line)
            sec = re.search(r"section:\s*\"?([^\",}]+)", line)
            rows.append({"name": (name.group(1).strip() if name else url.group(1)), "url": url.group(1).strip(),
                         "type": "rss", "section": sec.group(1).strip() if sec else group, "note": ""})
    return rows


def page_data():
    d = read_json(PUBLIC / "data.json")
    return d if isinstance(d, dict) else None


def first_items(me: Path, n=6):
    path = me / "items.jsonl"
    if not path.exists():
        return 0, []
    rows = read_jsonl(path)
    rows.sort(key=lambda r: r.get("published") or r.get("date") or "", reverse=True)
    out = [{"title": clean_str(r.get("title"), 200), "source": clean_str(r.get("source"), 80),
            "section": r.get("section"), "url": r.get("url"), "date": (r.get("published") or r.get("date") or "")[:10]}
           for r in rows[:n]]
    return len(rows), out


def status(me: Path) -> dict:
    agent = read_json(me / "agent_status.json", None)
    src = read_sources(me)
    n_items, items = first_items(me)
    d = page_data()
    ready = bool(d) and d.get("sample") is False
    tasks = current_tasks(me)
    return {
        "ok": True,
        "agent": agent if isinstance(agent, dict) else None,
        "sources": src[-40:], "n_sources": len(src),
        "tasks": tasks, "n_tasks": len(tasks), "n_done": sum(1 for t in tasks if t["status"] in ("done", "skipped")),
        "n_items": n_items, "items": items,
        "page": {"ready": ready, "url": "/", "generated_at": (d or {}).get("generated_at"),
                 "n_items": len((d or {}).get("items") or [])},
        "profile_written": (me / "profile.yaml").exists(),
    }


TYPE_OF_SECTION_MEDIA = {"papers": "paper", "research_orgs": "report", "youtube": "video", "podcasts": "podcast", "news": "news"}


def candidates(me: Path, limit=60) -> dict:
    d = page_data()
    if d and d.get("sample") is False and d.get("items"):
        return {"basis": "your page", "sections": d.get("sections") or [], "items": d["items"][:limit]}
    rows = read_jsonl(me / "items.jsonl")
    if len(rows) >= 8:
        rows.sort(key=lambda r: r.get("published") or "", reverse=True)
        out = []
        for r in rows[:limit * 3]:
            authors = r.get("authors")
            out.append({"id": r.get("id") or sha(r.get("url") or r.get("title"), 12), "section": r.get("section"),
                        "title": clean_str(r.get("title"), 300), "headline": clean_str(r.get("title"), 140),
                        "url": r.get("url"), "source": clean_str(r.get("source"), 80),
                        "authors": ", ".join(authors) if isinstance(authors, list) else clean_str(authors, 200),
                        "summary": clean_str(r.get("summary"), 700), "summary_basis": "feed",
                        "date": (r.get("published") or "")[:10],
                        "minutes": max(2, round((r.get("words") or 0) / 230)) if r.get("words") else None,
                        "type": r.get("type") or TYPE_OF_SECTION_MEDIA.get(r.get("group"), "post")})
        return {"basis": "your fetched items", "sections": [], "items": out}
    for p in (PUBLIC / "data.json", EXAMPLES / "data.json"):
        s = read_json(p)
        if isinstance(s, dict) and s.get("items"):
            return {"basis": "sample", "sections": s.get("sections") or [], "items": s["items"][:limit]}
    return {"basis": "none", "sections": [], "items": []}


# ---------------------------------------------------------------- state

class State:
    def __init__(self, me: Path):
        self.me = me
        self.last = {}
        rows = read_jsonl(me / "onboarding.jsonl")
        for r in rows:
            if r.get("step") != "tuning":
                self.last = r
        self.tuning = next((r.get("tuning") for r in reversed(rows) if r.get("step") == "tuning"), None)

    def existing_profile(self):
        return load_yaml(self.me / "profile.yaml") or {}

    def save_step(self, body: dict) -> dict:
        me = self.me
        me.mkdir(parents=True, exist_ok=True)
        imports = body.get("imports") if isinstance(body.get("imports"), dict) else {}
        raw = body.get("profile") if isinstance(body.get("profile"), dict) else {}
        raw["imports"] = raw.get("imports") if isinstance(raw.get("imports"), dict) else {}
        # uploads land in me/imports/ once; later steps reuse them, the profile records their paths
        imp = me / "imports"
        if imports.get("opml_text"):
            write_atomic(imp / "subscriptions.opml", str(imports["opml_text"])[:MAX_BODY])
        if imports.get("opml_feeds") is not None:
            write_atomic(imp / "opml_feeds.json", json.dumps(as_list(imports["opml_feeds"])[:2000], ensure_ascii=False))
        if imports.get("x_following_ids") is not None:
            write_atomic(imp / "x_following.json", json.dumps({"account_ids": as_list(imports["x_following_ids"])[:20000]}))
        saved = {"opml_feeds": read_json(imp / "opml_feeds.json", []) or [],
                 "x_following_ids": (read_json(imp / "x_following.json", {}) or {}).get("account_ids") or []}
        if saved["opml_feeds"]:
            raw["imports"]["opml"] = "me/imports/subscriptions.opml" if (imp / "subscriptions.opml").exists() else "me/imports/opml_feeds.json"
        if saved["x_following_ids"]:
            raw["imports"]["x_archive"] = "me/imports/x_following.json"
        if self.tuning and not (isinstance(raw.get("tuning"), dict) and raw["tuning"].get("sets")):
            raw["tuning"] = self.tuning
        profile = normalize_profile(raw, self.existing_profile())
        write_atomic(me / "profile.yaml", profile_yaml(profile))
        entry = {"ts": now(), "step": clean_str(body.get("step"), 40), "answers": body.get("answers") or {},
                 "profile": profile}
        append_jsonl(me / "onboarding.jsonl", [entry])
        self.last = entry
        direct = direct_sources(profile, saved)
        src_state = write_sources(me, direct)
        imports = saved
        new = sync_tasks(me, plan_tasks(profile, imports, me, src_state, direct))
        return {"ok": True, "profile": profile, "new_tasks": len(new), "sources": src_state}

    def save_tuning(self, body: dict) -> dict:
        tuning = body.get("tuning")
        if not isinstance(tuning, dict):
            return {"ok": False, "error": "tuning must be an object"}
        self.tuning = tuning
        append_jsonl(self.me / "onboarding.jsonl", [{"ts": now(), "step": "tuning", "tuning": tuning}])
        base = (self.last.get("profile") or self.existing_profile() or {})
        base = dict(base)
        base["tuning"] = tuning
        profile = normalize_profile(base, self.existing_profile())
        write_atomic(self.me / "profile.yaml", profile_yaml(profile))
        if self.last:
            self.last["profile"] = profile
        return {"ok": True}


# ---------------------------------------------------------------- HTTP

def make_handler(state: State):
    class H(http.server.SimpleHTTPRequestHandler):
        server_version = "daily-reads-onboarding/1"

        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(PUBLIC), **kw)

        def log_message(self, fmt, *args):
            if "/api/status" in (args[0] if args else ""):
                return
            sys.stderr.write("%s\n" % (fmt % args))

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            super().end_headers()

        def send_json(self, obj, code=200):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/" and not (PUBLIC / "index.html").exists():
                return self.redirect("/start/")
            if path == "/start":
                return self.redirect("/start/")
            if not path.startswith("/api/"):
                return super().do_GET()
            with LOCK:
                if path == "/api/ping":
                    return self.send_json({"ok": True, "version": 1, "me": str(state.me), "yaml": yaml is not None,
                                           "has_profile": (state.me / "profile.yaml").exists()})
                if path == "/api/state":
                    return self.send_json({"ok": True, "last": state.last or None, "tuning": state.tuning})
                if path == "/api/personas":
                    data = load_yaml(CONFIG / "personas.yaml")
                    return self.send_json(data) if data else self.send_json({"ok": False}, 404)
                if path == "/api/status":
                    return self.send_json(status(state.me))
                if path == "/api/candidates":
                    return self.send_json(candidates(state.me))
            self.send_json({"ok": False, "error": "not found"}, 404)

        def do_POST(self):
            path = urlparse(self.path).path
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self.send_json({"ok": False, "error": "too large"}, 413)
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
                return self.send_json({"ok": False, "error": "local only"}, 403)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except Exception:
                return self.send_json({"ok": False, "error": "bad json"}, 400)
            with LOCK:
                try:
                    if path == "/api/step":
                        return self.send_json(state.save_step(body))
                    if path == "/api/tuning":
                        return self.send_json(state.save_tuning(body))
                except Exception as e:  # keep the page alive; the error goes to the terminal
                    sys.stderr.write(f"error: {e!r}\n")
                    return self.send_json({"ok": False, "error": str(e)}, 500)
            self.send_json({"ok": False, "error": "not found"}, 404)

        def redirect(self, to):
            self.send_response(302)
            self.send_header("Location", to)
            self.end_headers()

    return H


def plan_only(me: Path) -> int:
    """For profiles made without the server (copied from the static page): write tasks, seed sources."""
    if yaml is None:
        print("--plan needs pyyaml: pip install pyyaml", file=sys.stderr)
        return 2
    raw = load_yaml(me / "profile.yaml")
    if not isinstance(raw, dict):
        print(f"No readable profile at {me / 'profile.yaml'}", file=sys.stderr)
        return 1
    profile = normalize_profile(raw, raw)
    imp = me / "imports"
    saved = {"opml_feeds": read_json(imp / "opml_feeds.json", []) or [],
             "x_following_ids": (read_json(imp / "x_following.json", {}) or {}).get("account_ids") or []}
    direct = direct_sources(profile, saved)
    src_state = write_sources(me, direct)
    new = sync_tasks(me, plan_tasks(profile, saved, me, src_state, direct))
    print(f"{len(new)} new tasks in {me / 'agent_tasks.jsonl'}; sources.yaml: {src_state}", file=sys.stderr)
    return 0


def main(argv=None):
    global PUBLIC
    ap = argparse.ArgumentParser(description="daily-reads onboarding server")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--me", default=os.environ.get("DAILY_READS_ME", str(APP / "me")),
                    help="folder for personal files (default: <repo>/me, gitignored)")
    ap.add_argument("--open", action="store_true", help="open the onboarding page in a browser")
    ap.add_argument("--public", default=str(PUBLIC), help="static site folder to serve (default: site/public)")
    ap.add_argument("--plan", action="store_true",
                    help="no server: turn an existing me/profile.yaml into me/agent_tasks.jsonl and exit")
    a = ap.parse_args(argv)
    PUBLIC = Path(a.public).resolve()
    me = Path(a.me).resolve()
    me.mkdir(parents=True, exist_ok=True)
    if a.plan:
        return plan_only(me)
    state = State(me)
    srv = http.server.ThreadingHTTPServer((a.host, a.port), make_handler(state))
    url = f"http://{a.host}:{a.port}/start/"
    print(f"Onboarding at {url}\nWriting to {me}  (pyyaml: {'yes' if yaml else 'no'})", flush=True)
    if a.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
