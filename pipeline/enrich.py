"""enrich: who wrote it, where it sits, and early signs of uptake. All lookups cached in me/cache/enrich.json.

light (every item, cheap):  curator mentions; NBER paper page (programs + date); arXiv ids from RePEc links.
deep (shortlist only):      OpenAlex authors (h-index, affiliation); Substack post stats + author bio;
                            arXiv primary category from the abs page when the feed didn't carry it; logos.

OpenAlex is queried without an API key or email address.
"""
from __future__ import annotations

import re
import time
import urllib.parse

import feedparser

from . import logos, marks
from .common import Ctx, get, log, norm_title, read_json, read_jsonl, write_json, write_jsonl
from .config import load_profile, load_sources, short_source

PAPER_MEDIA = ("papers",)


def cache():
    return read_json(Ctx.cache("enrich.json"), {}) or {}


def save_cache(c):
    write_json(Ctx.cache("enrich.json"), c)


# ---------- lookups ----------

def _norm(t):
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def openalex(title: str):
    title = re.sub(r"\s+--\s+by .*$", "", title)
    q = urllib.parse.quote(re.sub(r"[,:;?!\"]", " ", title)[:200])
    sel = "&select=title,authorships,cited_by_count,primary_location,publication_date"
    w = []
    for url in (f"https://api.openalex.org/works?filter=title.search:{q}&per_page=3{sel}",
                f"https://api.openalex.org/works?search={q}&per_page=5{sel}"):
        w = [x for x in get(url, min_gap=0.15).json().get("results", []) if _norm(x.get("title"))[:50] == _norm(title)[:50]]
        if w:
            break
    if not w:
        return None
    w = w[0]
    ids = [a["author"]["id"].rsplit("/", 1)[1] for a in w.get("authorships", [])[:6] if (a.get("author") or {}).get("id")]
    stats = {}
    if ids:
        for a in get("https://api.openalex.org/authors?filter=id:" + "|".join(ids) +
                     "&select=id,display_name,summary_stats,works_count,cited_by_count", min_gap=0.15).json().get("results", []):
            stats[a["id"].rsplit("/", 1)[1]] = a
    authors = []
    for a in w.get("authorships", [])[:6]:
        aid = ((a.get("author") or {}).get("id") or "").rsplit("/", 1)[-1]
        s = stats.get(aid, {})
        authors.append({"name": (a.get("author") or {}).get("display_name"),
                        "inst": [i.get("display_name") for i in a.get("institutions", [])][:2],
                        "h": (s.get("summary_stats") or {}).get("h_index"), "works": s.get("works_count")})
    venue = (((w.get("primary_location") or {}).get("source")) or {}).get("display_name")
    return {"authors": authors, "cited_by": w.get("cited_by_count"), "venue": venue}


def substack_post(url: str):
    m = re.match(r"https://([^/]+)/p/([^/?#]+)", url or "")
    if not m:
        return None
    d = get(f"https://{m.group(1)}/api/v1/posts/{m.group(2)}", timeout=25).json()
    by = (d.get("publishedBylines") or [{}])[0]
    return {"bio": (by.get("bio") or "")[:240], "reactions": d.get("reaction_count"),
            "comments": d.get("comment_count"), "restacks": d.get("restacks"), "words": d.get("wordcount"),
            "audience": d.get("audience")}


def nber_page(url: str):
    page = get(url.split("#")[0], timeout=30).text
    progs = marks.parse_nber_programs(page)
    date = (marks.parse_meta(page, "citation_publication_date") or [""])[0].replace("/", "-")[:10]
    abstract = (marks.parse_meta(page, "citation_abstract") or marks.parse_meta(page, "description") or [""])[0]
    return {"programs": progs, "date": date or None, "abstract": abstract[:2000]}


def arxiv_abs(aid: str):
    page = get(f"https://arxiv.org/abs/{aid}", timeout=30, min_gap=1.0).text
    pc = marks.parse_arxiv_primary(page)
    return {"cat": pc[0], "name": pc[1]} if pc else None


def curator_feeds(prof) -> list[tuple[str, str, str]]:
    out = []
    for s in load_sources(prof, include_off=True):
        if s["role"] != "curator":
            continue
        try:
            f = feedparser.parse(get(s["url"], timeout=30).content)
        except Exception as ex:
            log(f"  curator {s['name']}: {str(ex)[:80]}")
            continue
        for e in f.entries:
            body = max((c.get("value") or "" for c in e.get("content", [])), key=len, default="") or e.get("summary") or ""
            out.append((short_source(s["name"]), e.get("link", ""), body))
    return out


def mentioned(item, cur) -> list[str]:
    hits = set()
    ex = item.get("extra") or {}
    vid = ex.get("video_id")
    u = "" if vid else (item.get("url") or "").split("?")[0].split("#")[0].rstrip("/")
    if u and len(u.split("/", 3)[-1]) < 6:
        u = ""  # a bare homepage is not a mention
    tail = u.rsplit("/", 1)[-1] if u else ""
    aid = ex.get("arxiv_id")
    t = item.get("title") or ""
    for name, link, body in cur:
        if name.split()[0].lower() in (item.get("source") or "").lower():
            continue  # a curator's own posts are not an endorsement
        if u and link.split("?")[0].rstrip("/") == u:
            continue
        if (u and u in body) or (aid and aid in body) or (vid and vid in body) or (len(tail) > 12 and tail in body) \
                or (len(t) > 25 and t[:60].lower() in body.lower()):
            hits.add(name)
    return sorted(hits)


# ---------- passes ----------

def apply(it: dict, c: dict) -> dict:
    """Fold cached enrichment into an item (in place)."""
    ex = it.setdefault("extra", {})
    if c.get("nber"):
        ex["nber_programs"] = c["nber"].get("programs") or []
        if c["nber"].get("date") and it.get("stype") == "nber":
            it["date"] = c["nber"]["date"]
        if c["nber"].get("abstract") and len(c["nber"]["abstract"]) > len(it.get("summary") or ""):
            it["summary"] = c["nber"]["abstract"]
    if c.get("arxiv") and not ex.get("arxiv_cat"):
        ex["arxiv_cat"], ex["arxiv_name"] = c["arxiv"]["cat"], c["arxiv"]["name"]
    if c.get("oa"):
        ex["oa"] = c["oa"]
    if c.get("ss"):
        ex["ss"] = c["ss"]
    ex["curators"] = c.get("curators") or []
    return it


def light(items, prof, cur=None):
    c = cache()
    cur = curator_feeds(prof) if cur is None else cur
    n_nber = 0
    for it in items:
        e = c.setdefault(it["id"], {})
        e["curators"] = mentioned(it, cur)
        if it.get("stype") == "nber" and "nber" not in e:
            try:
                e["nber"] = nber_page(it["url"])
                n_nber += 1
                time.sleep(0.3)
            except Exception as ex:
                e["nber"] = None
                e["err"] = str(ex)[:120]
        apply(it, e)
    save_cache(c)
    log(f"enrich light: {len(items)} items, {len(cur)} curator posts, {n_nber} NBER pages")
    return items


def deep(items, prof, ids=None):
    c = cache()
    todo = [it for it in items if ids is None or it["id"] in ids]
    n = {"oa": 0, "ss": 0, "arxiv": 0}
    for it in todo:
        e = c.setdefault(it["id"], {})
        ex = it.get("extra") or {}
        try:
            if it.get("media") in PAPER_MEDIA and "oa" not in e:
                e["oa"] = openalex(it["title"])
                n["oa"] += 1
            if "/p/" in (it.get("url") or "") and "ss" not in e:
                e["ss"] = substack_post(it["url"])
                n["ss"] += 1
            if ex.get("arxiv_id") and not ex.get("arxiv_cat") and "arxiv" not in e:
                e["arxiv"] = arxiv_abs(ex["arxiv_id"])
                n["arxiv"] += 1
        except Exception as exn:
            e.setdefault("err", str(exn)[:120])
        apply(it, e)
    save_cache(c)
    logos.ensure({it["source"] for it in todo}, prof)
    log(f"enrich deep: {len(todo)} items (OpenAlex {n['oa']}, Substack {n['ss']}, arXiv abs {n['arxiv']})")
    return items


def load_items():
    items = read_jsonl(Ctx.file("items.jsonl"))
    from . import backlog
    classics, _ = backlog.load()
    have = {norm_title(i["title"]) for i in items}
    items += [b for b in classics if norm_title(b["title"]) not in have]
    return items


def main(a):
    prof = load_profile()
    items = load_items()
    light(items, prof)
    tri = read_json(Ctx.file("triage.json"), {}) or {}
    ids = set(tri.get("shortlist") or [])
    if not ids:
        items_sorted = sorted(items, key=lambda i: i.get("date") or "", reverse=True)
        ids = {i["id"] for i in items_sorted[: (a.limit or 60)]}
    deep(items, prof, ids)
    write_jsonl(Ctx.file("items.jsonl"), [i for i in items if not i.get("backlog")])
    return 0
