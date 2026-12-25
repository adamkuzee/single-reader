"""fetch: read every source in me/sources.yaml and write me/items.jsonl.

- arXiv uses the API with a submittedDate window (the RSS feed only shows today's listing).
- RePEc NEP feeds are RSS 1.0; their dc:date is the paper's date, so the listing date is the issue date.
- NBER's feed has no dates; enrich reads the date from each paper page (cached).
- YouTube channel feeds and podcast RSS are handled like any feed, with extras (duration, transcript, thumbnail).
- Items are deduped by normalised title. me/cache/seen.json remembers when each id was first seen.
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import urllib.parse

import feedparser

from . import marks
from .common import Ctx, clean, get, item_id, log, norm_title, read_json, words, write_json, write_jsonl
from .config import load_profile, load_sources, short_source

TYPE_HINT = {"arxiv_api": "paper", "nber": "paper", "repec_nep": "paper", "youtube": "video", "podcast": "podcast"}


def when(e) -> dt.datetime | None:
    for k in ("published_parsed", "updated_parsed"):
        if e.get(k):
            try:
                return dt.datetime(*e[k][:6], tzinfo=dt.timezone.utc)
            except (TypeError, ValueError):
                pass
    return None


def duration_min(s) -> int | None:
    """itunes:duration as seconds or H:MM:SS -> minutes."""
    if not s:
        return None
    s = str(s).strip()
    try:
        if ":" in s:
            parts = [int(float(x)) for x in s.split(":")]
            sec = 0
            for p in parts:
                sec = sec * 60 + p
        else:
            sec = int(float(s))
    except ValueError:
        return None
    return max(1, round(sec / 60))


def entry_body(e) -> str:
    body = e.get("summary") or ""
    if e.get("content"):
        body = max((c.get("value") or "" for c in e.content), key=len) or body
    return body


def authors_of(e) -> list[str]:
    a = [x.get("name") for x in e.get("authors", []) if x.get("name")]
    if not a and e.get("author"):
        a = [e.author]
    seen, out = set(), []
    for x in a:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out[:8]


def parse_feed(content: bytes, src: dict, cutoff: dt.datetime, today: dt.date) -> tuple[list[dict], dict]:
    f = feedparser.parse(content)
    t = src["type"]
    meta = {"title": f.feed.get("title"), "home": f.feed.get("link"),
            "image": (f.feed.get("image") or {}).get("href")}
    issue = None
    if t in ("repec_nep", "rss1"):
        issue = (f.feed.get("updated") or f.feed.get("dc_date") or "")[:10] or None
    out = []
    for e in f.entries:
        link = (e.get("link") or "").split("#fromrss")[0]
        title = clean(e.get("title"), 300)
        if not title:
            continue
        pub = when(e)
        ex: dict = {}
        authors = authors_of(e)
        date = pub.date().isoformat() if pub else None
        if t in ("repec_nep", "rss1"):
            ex["paper_date"] = date
            ex["nep"] = marks.nep_code(src["url"])
            ex["nep_name"] = meta["title"]
            date = issue  # listing date; first-seen fills in if missing
            aid = marks.arxiv_id(link)
            if aid:
                ex["arxiv_id"] = aid
        elif t == "nber":
            m = re.match(r"(.*?)\s+--\s+by\s+(.*)$", title)
            if m:
                title, authors = m.group(1), [a.strip() for a in re.split(r",\s*|\s+and\s+", m.group(2)) if a.strip()]
            ex["nber_w"] = marks.nber_w(link)
            date = None  # filled from the paper page in enrich, else first-seen
        elif t == "arxiv_api":
            link = re.sub(r"v\d+$", "", link.replace("http://", "https://"))
            ex["arxiv_id"] = marks.arxiv_id(link)
            pc = (e.get("arxiv_primary_category") or {}).get("term")
            if pc:
                ex["arxiv_cat"] = pc
                ex["arxiv_name"] = marks.ARXIV_NAMES.get(pc, pc)
            title = re.sub(r"\s+", " ", title)
        elif t == "youtube":
            if "/shorts/" in link and not src.get("shorts"):
                continue
            ex["video_id"] = e.get("yt_videoid")
            th = e.get("media_thumbnail") or []
            if th:
                ex["thumb"] = th[0].get("url")
        if t == "podcast" or e.get("itunes_duration") or e.get("podcast_transcript"):
            mins = duration_min(e.get("itunes_duration"))
            if mins:
                ex["minutes"] = mins
            tr = e.get("podcast_transcript")
            if isinstance(tr, dict) and tr.get("url"):
                ex["transcript_url"] = tr["url"]
            for l in e.get("links", []):
                if (l.get("type") or "").startswith("audio/"):
                    ex["audio"] = l.get("href")
        if t not in ("repec_nep", "rss1", "nber") and pub and pub < cutoff:
            continue
        body = entry_body(e)
        out.append({
            "id": item_id(link, title), "source": src["name"], "feed_url": src.get("url"),
            "stype": t, "media": src["media"], "section": src["section"], "group": src["group"],
            "type_hint": src.get("type_hint") or TYPE_HINT.get(t), "title": title, "url": link,
            "authors": authors, "published": pub.isoformat() if pub else None, "date": date,
            "summary": clean(body, 1500), "words": words(clean(body, 10**7)), "extra": ex,
        })
    return out, meta


def arxiv_url(src: dict, cutoff: dt.datetime, limit: int) -> str:
    """Build an arXiv API query with a submittedDate window from categories (+ optional query) or an RSS url."""
    u = src.get("url") or ""
    if "export.arxiv.org/api/query" in u:
        return u
    cats = src.get("categories") or []
    m = re.search(r"rss\.arxiv\.org/(?:rss|atom)/([\w.\-+]+)", u)
    if m and not cats:
        cats = m.group(1).split("+")
    if isinstance(cats, str):
        cats = [cats]
    q = "(" + "+OR+".join(f"cat:{c}" for c in cats) + ")"
    if src.get("query"):
        q += "+AND+(" + urllib.parse.quote(src["query"], safe=":+()\"") + ")"
    start = cutoff.strftime("%Y%m%d0000")
    end = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).strftime("%Y%m%d2359")
    return (f"https://export.arxiv.org/api/query?search_query={q}+AND+submittedDate:[{start}+TO+{end}]"
            f"&sortBy=submittedDate&sortOrder=descending&max_results={limit}")


def dedupe(items: list[dict]) -> list[dict]:
    """Keep the first item per normalised title (and per id). Order sources so the best home comes first."""
    seen, ids, out = set(), set(), []
    for it in items:
        k = norm_title(it.get("title", ""))
        if not k or k in seen or it["id"] in ids:
            continue
        seen.add(k)
        ids.add(it["id"])
        out.append(it)
    return out


def fetch_all(days=14, limit=None, only=None, quiet=False) -> list[dict]:
    prof = load_profile()
    today = Ctx.today
    cutoff = dt.datetime.combine(today - dt.timedelta(days=days), dt.time(), tzinfo=dt.timezone.utc)
    srcs = [s for s in load_sources(prof) if s["role"] == "item"]
    if only:
        srcs = [s for s in srcs if only.lower() in s["name"].lower()]
    feeds = read_json(Ctx.cache("feeds.json"), {}) or {}
    items, errors = [], []
    for s in srcs:
        s["name"] = short_source(s["name"])
        try:
            if s["type"] == "arxiv_api":
                url = arxiv_url(s, cutoff, int(limit or s.get("limit") or 300))
                content = get(url, timeout=60, min_gap=3.1).content
            else:
                content = get(s["url"], timeout=40).content
            got, meta = parse_feed(content, s, cutoff, today)
            lim = limit or s.get("limit")
            if lim:
                got = got[:int(lim)]
            feeds[s["name"]] = {**feeds.get(s["name"], {}), **{k: v for k, v in meta.items() if v},
                                "url": s.get("url"), "type": s["type"], "checked": today.isoformat()}
            items += got
            log(f"{len(got):4}  {s['name']}")
        except Exception as ex:  # one bad feed never stops the run
            errors.append({"source": s["name"], "error": str(ex)[:160]})
            log(f"ERR   {s['name']}: {str(ex)[:120]}")
    write_json(Ctx.cache("feeds.json"), feeds)
    uniq = dedupe(items)
    seen = read_json(Ctx.cache("seen.json"), {}) or {}
    tstr = today.isoformat()
    kept = []
    for it in uniq:
        first = seen.setdefault(it["id"], tstr)
        if not it.get("date"):
            it["date"] = first
        it["seen"] = first
        # undated listings (NEP, NBER) leave the window once first seen long ago
        if it["date"] < (today - dt.timedelta(days=days)).isoformat() and it["stype"] in ("repec_nep", "rss1", "nber"):
            continue
        kept.append(it)
    # forget ids not seen for 120 days
    write_json(Ctx.cache("seen.json"), {k: v for k, v in seen.items() if v >= (today - dt.timedelta(days=120)).isoformat()})
    write_jsonl(Ctx.file("items.jsonl"), kept)
    write_json(Ctx.cache("fetch-errors.json"), errors)
    log(f"\n{len(kept)} items kept ({len(items)} raw, {len(uniq)} unique), {len(errors)} feed errors -> me/items.jsonl")
    return kept


def main(a):
    fetch_all(days=a.days, limit=a.limit, only=a.only)
    if not a.no_backlog:
        from . import backlog
        backlog.refresh(limit=a.limit)
    return 0


if __name__ == "__main__":
    sys.exit(main(None))
