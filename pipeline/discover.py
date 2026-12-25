"""discover: turn candidate URLs into verified feeds in me/sources.yaml, or suggest candidates.

Verify mode (for the user's agent, which finds candidates with web search):
  python -m pipeline discover --urls https://example.substack.com https://www.youtube.com/@channel \
      arxiv:cs.AI nep:ain https://podcasts.apple.com/us/podcast/x/id123 --section papers --add
  python -m pipeline discover --file candidates.txt --add        # one per line: url [| section] [| note]

Each candidate is normalised (Substack -> /feed, YouTube handle/channel -> channel feed, Apple Podcasts ->
RSS via the iTunes lookup, arXiv category -> API source, NEP list -> RSS 1.0, any page -> its
<link rel=alternate> feed or a common feed path), fetched, parsed and only kept if it has entries.
Prints a JSON report; --add appends the verified ones to me/sources.yaml (deduped by URL).

Suggest mode (no web search needed):
  python -m pipeline discover --suggest [--add]
  ranks config/sources.example.yaml against the profile's interests and media, plus Substack
  publications from imports, and prints candidates for the agent to review.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import urllib.parse

import feedparser

from .common import CONFIG, Ctx, get, host_of, log, read_yaml, write_yaml
from .config import infer_media, infer_type, load_profile, sources_file

FEED_PATHS = ["/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/feed/", "/blog/rss.xml", "/blog/feed"]


def _parse(url: str):
    r = get(url, timeout=30)
    f = feedparser.parse(r.content)
    return r, f


def _feed_ok(f) -> bool:
    return bool(f.entries) and not (f.bozo and not f.entries)


def _latest(f) -> str | None:
    for e in f.entries[:5]:
        for k in ("published_parsed", "updated_parsed"):
            if e.get(k):
                return dt.date(*e[k][:3]).isoformat()
    return None


def youtube_feed(url: str) -> str | None:
    m = re.search(r"channel/(UC[\w-]{20,})", url)
    if m:
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}"
    try:
        page = get(url, timeout=30).text
    except Exception:
        return None
    m = (re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{20,})"', page)
         or re.search(r'"externalId":"(UC[\w-]{20,})"', page)
         or re.search(r'<meta itemprop="(?:channelId|identifier)" content="(UC[\w-]{20,})"', page)
         or re.search(r'"channelId":"(UC[\w-]{20,})"', page))
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}" if m else None


def apple_feed(url: str) -> str | None:
    m = re.search(r"/id(\d+)", url)
    if not m:
        return None
    d = get(f"https://itunes.apple.com/lookup?id={m.group(1)}&entity=podcast", timeout=30).json()
    for r in d.get("results", []):
        if r.get("feedUrl"):
            return r["feedUrl"]
    return None


def normalise(cand: str) -> dict:
    """One candidate -> {name, url, type, media, ok, latest, entries, note} (ok False with a reason if not)."""
    c = cand.strip()
    out = {"input": c, "ok": False}
    try:
        m = re.fullmatch(r"arxiv:([\w.\-+,]+)", c, re.I)
        if m:
            cats = m.group(1).replace("+", ",").split(",")
            src = {"name": "arXiv " + "+".join(cats), "type": "arxiv_api", "categories": cats}
            from .fetch import arxiv_url
            r, f = _parse(arxiv_url(src, dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7), 5))
            return {**out, **src, "url": f"https://rss.arxiv.org/rss/{'+'.join(cats)}", "media": "papers",
                    "ok": bool(f.entries), "entries": len(f.entries), "latest": _latest(f)}
        m = re.fullmatch(r"nep[:\-]([a-z]{3})", c, re.I)
        if m:
            c = f"https://nep.repec.org/rss/nep-{m.group(1).lower()}.rss.xml"
        if not c.startswith("http"):
            c = "https://" + c
        h = host_of(c)
        url = None
        if "youtube.com" in h or "youtu.be" in h:
            url = youtube_feed(c)
            if not url:
                return {**out, "error": "could not find the YouTube channel id"}
        elif "podcasts.apple.com" in h:
            url = apple_feed(c)
            if not url:
                return {**out, "error": "no feed in the iTunes lookup"}
        elif h.endswith("substack.com") and not c.rstrip("/").endswith("/feed"):
            p = urllib.parse.urlparse(c)
            if p.path.startswith("/@") or h == "substack.com":
                return {**out, "error": "a Substack profile, not a publication: use import_follows --substack"}
            url = f"https://{p.netloc}/feed"
        else:
            url = c
        r, f = _parse(url)
        if not _feed_ok(f):
            page = r.text if "html" in (r.headers.get("content-type") or "") else ""
            links = re.findall(r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*>', page, re.I)
            hrefs = [re.search(r'href=["\']([^"\']+)', l).group(1) for l in links if re.search(r'href=["\']([^"\']+)', l)]
            base = f"{urllib.parse.urlparse(url).scheme}://{urllib.parse.urlparse(url).netloc}"
            tried = [urllib.parse.urljoin(url, x) for x in hrefs] + [base + p for p in FEED_PATHS]
            if "substackcdn.com" in page or "substack" in page[:5000]:
                tried.insert(0, base + "/feed")
            for t in dict.fromkeys(tried):
                try:
                    r, f = _parse(t)
                except Exception:
                    continue
                if _feed_ok(f):
                    url = t
                    break
            else:
                return {**out, "error": "no parseable feed found"}
        gen = (f.feed.get("generator") or "").lower()
        ents = f.entries[:10]
        audio = sum(any((l.get("type") or "").startswith("audio/") for l in e.get("links", [])) for e in ents)
        substack = "substack" in gen or host_of(url).endswith("substack.com") or "substackcdn" in str(f.feed.get("image", ""))
        src = {"name": (f.feed.get("title") or host_of(url)).strip()[:60], "url": url}
        if "youtube.com/feeds" in url:
            src["type"] = "youtube"
        elif "/podcast" in url or (audio >= 0.6 * max(1, len(ents)) and not (substack and audio < len(ents))):
            src["type"] = "podcast"
        elif substack:
            src["type"] = "substack"
        else:
            src["type"] = infer_type({"url": url})
        if src["type"] == "repec_nep":
            from .marks import nep_code
            src["name"] = f"RePEc {nep_code(url)}"
        src["media"] = infer_media(src, "")
        return {**out, **src, "ok": True, "entries": len(f.entries), "latest": _latest(f)}
    except Exception as ex:
        return {**out, "error": str(ex)[:160]}


def add_sources(rows: list[dict], group: str | None = None, section: str | None = None) -> int:
    p = Ctx.me / "sources.yaml"
    if not p.exists():
        base = sources_file()
        cfg = read_yaml(base, {}) if base and base.name != "sources.example.yaml" else {}
    else:
        cfg = read_yaml(p, {}) or {}
    have = {s.get("url") for rows_ in cfg.values() if isinstance(rows_, list) for s in rows_ if isinstance(s, dict)}
    n = 0
    for r in rows:
        if not r.get("ok") or r["url"] in have:
            continue
        g = group or r.get("group") or r["media"]
        e = {"name": r["name"], "url": r["url"], "type": r["type"]}
        for k in ("categories", "query", "limit", "role", "media"):
            if r.get(k) and not (k == "media" and r[k] == g):
                e[k] = r[k]
        if section or r.get("section"):
            e["section"] = section or r.get("section")
        if r.get("note"):
            e["note"] = r["note"]
        cfg.setdefault(g, []).append(e)
        have.add(r["url"])
        n += 1
    if n:
        write_yaml(p, cfg)
    return n


def suggest(prof) -> list[dict]:
    """Starter-set sources ranked by overlap with the profile's interests, filtered by media."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    ex = read_yaml(CONFIG / "sources.example.yaml", {}) or {}
    rows = []
    for g, srcs in ex.items():
        for s in srcs or []:
            if isinstance(s, dict) and not s.get("url") and s.get("categories"):
                # arXiv API sources have categories, not a URL; the rss URL is their dedupe key
                s = {**s, "url": f"https://rss.arxiv.org/rss/{'+'.join(s['categories'])}"}
            if isinstance(s, dict) and s.get("url"):
                s = {**s, "group": g, "type": infer_type(s)}
                s["media"] = infer_media(s, g)
                if s["media"] in prof["media"] or g == "curators":
                    rows.append(s)
    q = " ".join(str(x) for x in prof["interests"]["core"] + prof["interests"]["recent"]) or prof.get("persona", "")
    if rows:
        docs = [f"{s['name']} {s.get('note', '')} {s.get('about', '')}" for s in rows]
        X = TfidfVectorizer(stop_words="english").fit_transform(docs + [q])
        sim = cosine_similarity(X[:-1], X[-1]).ravel()
        for s, v in zip(rows, sim):
            s["match"] = round(float(v), 3)
        rows.sort(key=lambda s: -s["match"])
    return rows


def main(a):
    prof = load_profile()
    if a.suggest:
        rows = suggest(prof)
        print(json.dumps([{k: s.get(k) for k in ("name", "url", "type", "media", "group", "match", "note")} for s in rows], indent=1))
        if a.add:
            n = add_sources([{**s, "ok": True} for s in rows], None, a.section)
            log(f"discover: added {n} starter sources to me/sources.yaml")
        return 0
    cands = list(a.urls or [])
    meta = {}
    if a.file:
        for line in open(a.file):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [x.strip() for x in line.split("|")]
            cands.append(parts[0])
            meta[parts[0]] = {"section": parts[1] if len(parts) > 1 and parts[1] else None,
                              "note": parts[2] if len(parts) > 2 else None}
    if not cands:
        log("discover: give --urls, --file or --suggest")
        return 1
    res = []
    for c in cands:
        r = normalise(c)
        r.update({k: v for k, v in (meta.get(c) or {}).items() if v})
        res.append(r)
        log(("ok   " if r["ok"] else "FAIL ") + f"{c} -> {r.get('url', '')} {r.get('type', '')} {r.get('error', '')}")
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if a.add:
        n = add_sources(res, a.group, a.section)
        log(f"discover: added {n} verified sources to me/sources.yaml")
    return 0 if all(r["ok"] for r in res) else 2


if __name__ == "__main__":
    sys.exit(main(None))
