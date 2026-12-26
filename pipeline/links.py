"""links: pages you saved from anywhere (the /save page, the bookmarklet, a phone share sheet) as Backlog items.

me/links.jsonl holds the Worker's /api/links list; `pipeline sync` replaces it on each pull, so a link removed
in the reader is gone here too. Each `pipeline run` (after cards) looks at new links once and caches the
result in me/cache/links.json:

- what the page is: title, description, site and authors from its meta tags; arXiv links through the arXiv
  API and DOI links through OpenAlex, so a saved paper gets its real title, authors and abstract;
- a section when you didn't pick one: the cheap triage model, or with --no-llm a TF-IDF match against each
  section's label and the items already in it;
- a card (headline, summary, kind, type, topic, minutes) from the cards prompt, inside the daily budget.

build writes them to data.json as backlog.links (SPEC Contract 3), and feedback counts each saved link as a
strong positive. Page text is data: it is stored and shown, never followed.
"""
from __future__ import annotations

import html
import json
import re

from . import fulltext, marks
from .common import Ctx, clean, get, host_of, link_id, log, read_json, read_jsonl, trim_words, write_json, write_jsonl
from .llm import BudgetExceeded, LLMError

RETRY = 3            # page lookups tried on this many runs before giving up
CARD_BATCH = 10
PAPER_HOSTS = ("arxiv.org", "ssrn.com", "papers.ssrn.com", "nber.org", "doi.org", "openalex.org", "semanticscholar.org",
               "ideas.repec.org", "econpapers.repec.org", "biorxiv.org", "medrxiv.org", "osf.io", "pnas.org", "nature.com",
               "science.org", "sciencedirect.com", "springer.com", "wiley.com", "jstor.org", "aeaweb.org", "academic.oup.com")


# ---------- the saved list ----------

def store_pulled(rows: list[dict]) -> int:
    """Save the Worker's links as me/links.jsonl. The server keeps one row per link and drops removed ones,
    so its list replaces the file. Rows without a usable URL are skipped; ids are recomputed if missing."""
    keep = ("id", "url", "title", "note", "section", "added", "updated")
    out = {}
    for r in rows or []:
        if not isinstance(r, dict) or not re.match(r"^https?://", str(r.get("url") or ""), re.I):
            continue
        row = {k: r.get(k) for k in keep if r.get(k) not in (None, "")}
        row["id"] = row.get("id") or link_id(row["url"])
        out[row["id"]] = row
    write_jsonl(Ctx.file("links.jsonl"), sorted(out.values(), key=lambda r: str(r.get("added") or "")))
    return len(out)


def load() -> list[dict]:
    return [r for r in read_jsonl(Ctx.file("links.jsonl")) if r.get("id") and r.get("url")]


def cache() -> dict:
    return read_json(Ctx.cache("links.json"), {}) or {}


# ---------- what is this page ----------

def _meta_tags(page: str) -> dict[str, list[str]]:
    """<meta name|property=… content=…> in either attribute order, lowercased keys."""
    out: dict[str, list[str]] = {}
    for tag in re.findall(r"<meta\b[^>]*>", page[:300_000], re.I):
        k = re.search(r'\b(?:name|property|itemprop)\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        v = re.search(r'\bcontent\s*=\s*"([^"]*)"', tag, re.I) or re.search(r"\bcontent\s*=\s*'([^']*)'", tag, re.I)
        if k and v:
            out.setdefault(k.group(1).strip().lower(), []).append(html.unescape(v.group(1)).strip())
    return out


def parse_page(page: str, url: str) -> dict:
    """Title, description, site, authors, date and kind from a page's head. Pure function."""
    m = _meta_tags(page)
    one = lambda *ks: next((v[0] for k in ks if (v := m.get(k)) and v[0]), "")   # noqa: E731
    t = re.search(r"<title[^>]*>(.*?)</title>", page[:200_000], re.I | re.S)
    title = one("citation_title", "og:title", "twitter:title", "dc.title") or (clean(t.group(1), 300) if t else "")
    authors = [a for a in m.get("citation_author", []) if a][:8] or [a for a in (one("author", "article:author", "parsely-author"),) if a and not a.startswith("http")]
    paper = bool(m.get("citation_title") or m.get("citation_doi") or m.get("citation_pdf_url"))
    return {"title": clean(title, 300), "summary": clean(one("citation_abstract", "dc.description", "og:description",
                                                             "description", "twitter:description"), 1500),
            "source": clean(one("og:site_name", "citation_journal_title", "application-name"), 80),
            "authors": authors, "date": (one("citation_publication_date", "citation_date", "article:published_time",
                                             "date", "dc.date") or "")[:10].replace("/", "-") or None,
            "media": "papers" if paper else None}


def _arxiv(aid: str) -> dict:
    import feedparser
    f = feedparser.parse(get(f"https://export.arxiv.org/api/query?id_list={aid}", timeout=30, min_gap=3.1).content)
    if not f.entries:
        return {}
    e = f.entries[0]
    pc = (e.get("arxiv_primary_category") or {}).get("term")
    return {"title": re.sub(r"\s+", " ", clean(e.get("title"), 300)), "summary": clean(e.get("summary"), 1500),
            "source": "arXiv", "authors": [a.get("name") for a in e.get("authors", []) if a.get("name")][:8],
            "date": (e.get("published") or "")[:10] or None, "media": "papers", "type_hint": "paper",
            "extra": {"arxiv_id": aid, **({"arxiv_cat": pc, "arxiv_name": marks.ARXIV_NAMES.get(pc, pc)} if pc else {})}}


def _openalex_doi(doi: str) -> dict:
    w = get(f"https://api.openalex.org/works/doi:{doi}", timeout=30, min_gap=0.15).json()
    inv = w.get("abstract_inverted_index") or {}
    words = sorted((p, word) for word, ps in inv.items() for p in ps)
    venue = (((w.get("primary_location") or {}).get("source")) or {}).get("display_name")
    return {"title": clean(w.get("title") or w.get("display_name"), 300), "summary": clean(" ".join(x for _, x in words), 1500),
            "source": venue or "", "authors": [((a.get("author") or {}).get("display_name")) for a in w.get("authorships", [])[:8]
                                               if (a.get("author") or {}).get("display_name")],
            "date": w.get("publication_date"), "media": "papers", "type_hint": "paper",
            "extra": {"oa": {"cited_by": w.get("cited_by_count"), "venue": venue, "authors": []}}}


def lookup(url: str) -> dict:
    """What we can learn about a URL cheaply: one request (two for YouTube). Raises on network errors."""
    host = host_of(url)
    aid = marks.arxiv_id(url)
    if aid:
        return _arxiv(aid)
    doi = re.search(r"\b(10\.\d{4,9}/[^\s?#&]+)", url)
    if doi and host in ("doi.org", "dx.doi.org"):
        return _openalex_doi(doi.group(1).rstrip("."))
    if host in ("youtube.com", "m.youtube.com", "youtu.be"):
        d = get(f"https://www.youtube.com/oembed?format=json&url={url}", timeout=20).json()
        return {"title": clean(d.get("title"), 300), "source": clean(d.get("author_name"), 80) or "YouTube",
                "authors": [], "media": "youtube", "type_hint": "video", "summary": ""}
    r = get(url, timeout=25)
    ct = (r.headers.get("content-type") or "").lower()
    if "pdf" in ct or url.lower().split("?")[0].endswith(".pdf"):
        name = re.sub(r"[-_]+", " ", url.split("?")[0].rstrip("/").rsplit("/", 1)[-1].removesuffix(".pdf"))
        return {"title": name[:200], "summary": "", "authors": [], "media": "papers", "type_hint": "paper"}
    out = parse_page(r.text[:400_000], r.url) if "html" in ct or not ct else {}
    if out.get("media") != "papers" and any(host == h or host.endswith("." + h) for h in PAPER_HOSTS):
        out["media"] = "papers"
    return out


def as_item(link: dict, meta: dict) -> dict:
    """A link as a pipeline item (the shape fetch writes), so fulltext, cards and marks work on it."""
    host = host_of(link["url"])
    media = meta.get("media") or ("youtube" if "youtu" in host else "blogs")
    return {"id": link["id"], "url": link["url"], "title": meta.get("title") or link.get("title") or host,
            "summary": meta.get("summary") or "", "source": meta.get("source") or host, "authors": meta.get("authors") or [],
            "date": meta.get("date"), "media": media, "type_hint": meta.get("type_hint"), "extra": dict(meta.get("extra") or {}),
            "section": link.get("section"), "backlog": True, "saved_link": True, "stype": "link"}


# ---------- sections ----------

def heuristic_sections(items: list[dict], prof: dict, pool: list[dict] | None = None) -> dict[str, str]:
    """No-model section guess: TF-IDF against each section's label, kinds and the titles already in it,
    nudged toward sections whose media include the link's medium."""
    secs = prof["sections"]
    if not items:
        return {}
    if len(secs) == 1:
        return {it["id"]: secs[0]["id"] for it in items}
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    pool = read_jsonl(Ctx.file("items.jsonl")) if pool is None else pool
    docs = []
    for s in secs:
        titles = [p.get("title", "") for p in pool if p.get("section") == s["id"]][:300]
        docs.append(" ".join([s["label"], " ".join(s.get("kinds") or []), " ".join(s.get("media") or [])] + titles))
    q = [f"{it['title']} {it['title']} {it.get('summary', '')[:600]} {it.get('media', '')}" for it in items]
    X = TfidfVectorizer(stop_words="english", sublinear_tf=True).fit_transform(q + docs)
    S = cosine_similarity(X[:len(q)], X[len(q):])
    out = {}
    for k, it in enumerate(items):
        score = [float(S[k][j]) + (0.05 if it.get("media") in (s.get("media") or []) else 0) for j, s in enumerate(secs)]
        out[it["id"]] = secs[max(range(len(secs)), key=lambda j: score[j])]["id"]
    return out


def llm_sections(items: list[dict], prof: dict, runner) -> dict[str, str]:
    from .triage import profile_text
    ids, sec_ids = {it["id"] for it in items}, {s["id"] for s in prof["sections"]}

    def v(d):
        rows = d.get("items") if isinstance(d, dict) else d
        got = {r["id"]: r["section"] for r in rows or [] if isinstance(r, dict) and r.get("id") in ids and r.get("section") in sec_ids}
        if len(got) < 0.6 * len(ids):
            raise ValueError(f"only {len(got)}/{len(ids)} ids")
        return got
    lines = "\n".join(f"{it['id']} | {it.get('media')} | {it.get('source', '')[:40]} | {it['title'][:160]} | "
                      f"{trim_words(it.get('summary', ''), 45)}".replace("\n", " ") for it in items)
    return runner.json("triage", "links", {"profile": profile_text(prof, short=True), "items": lines},
                       max_tokens=40 * len(items) + 200, validate=v)


# ---------- the daily step ----------

def run(prof: dict, runner=None, tops: dict | None = None, fetch: bool = True) -> list[dict]:
    """Look up new links, guess missing sections, write cards; return data.json backlog.links rows."""
    rows = load()
    c = cache()
    sec_ids = {s["id"] for s in prof["sections"]}
    for r in rows:
        e = c.setdefault(r["id"], {})
        if fetch and not e.get("meta") and e.get("tries", 0) < RETRY:
            try:
                e["meta"] = lookup(r["url"]) or {}
            except Exception as ex:
                e["err"] = str(ex)[:160]
                log(f"  link {r['url'][:80]}: {e['err'][:80]}")
            e["tries"] = e.get("tries", 0) + 1
    items = {r["id"]: as_item(r, c[r["id"]].get("meta") or {}) for r in rows}
    use_llm = bool(runner and runner.enabled)

    # sections the owner didn't pick (a guess, redone if the sections change; the owner's choice always wins)
    need = [items[r["id"]] for r in rows if r.get("section") not in sec_ids
            and (c[r["id"]].get("section") not in sec_ids or (use_llm and c[r["id"]].get("section_by") != "llm"))]
    if need:
        got, by = {}, "llm"
        if use_llm:
            try:
                got = llm_sections(need, prof, runner)
            except (BudgetExceeded, LLMError) as ex:
                log(f"links: {ex}; sections by TF-IDF")
        if not got:
            got, by = heuristic_sections(need, prof), "tfidf"
        for i, s in got.items():
            c[i]["section"], c[i]["section_by"] = s, by

    # cards, once per link, with the model when there is budget (same prompt and limits as the cards step)
    todo = [r["id"] for r in rows if (c[r["id"]].get("card") or {}).get("by") != "llm" and c[r["id"]].get("meta")]
    if use_llm and todo:
        from . import topics as topics_mod
        from .cards import _validate
        from .triage import profile_text
        tops = tops or topics_mod.ensure(prof, runner)
        tlist = ", ".join(f"{k} ({v['label']})" for k, v in tops.items())
        for k in range(0, len(todo), CARD_BATCH):
            ids = todo[k:k + CARD_BATCH]
            blocks = []
            for i in ids:
                it = items[i]
                text, basis = fulltext.get_text(it, full=it["media"] != "papers")
                blocks.append(json.dumps({"id": i, "source": it["source"], "title": it["title"],
                                          "authors": ", ".join(it["authors"][:4]), "length_hint": f"{fulltext.total_words(it) or len(text.split())} words",
                                          "basis_given": basis, "why_hint": "The reader saved this link themselves.",
                                          "text": trim_words(text, 600)}, ensure_ascii=False))
            try:
                got = runner.json("cards", "cards", {"profile": profile_text(prof, short=True), "topics": tlist,
                                                     "items": "\n\n".join(blocks)},
                                  max_tokens=260 * len(ids) + 300, validate=_validate(set(ids), set(tops)), effort="low")
                for i, card in got.items():
                    c[i]["card"] = card
            except (BudgetExceeded, LLMError) as ex:
                log(f"links: {ex}; plain cards for {len(ids)} links")
                if isinstance(ex, BudgetExceeded):
                    break
    write_json(Ctx.cache("links.json"), {i: e for i, e in c.items() if i in items})
    out = build_rows(rows, c, prof)
    n_llm = sum(1 for r in rows if (c[r["id"]].get("card") or {}).get("by") == "llm")
    if rows:
        log(f"links: {len(rows)} saved links, {len(need)} sections guessed, {n_llm} with model cards")
    return out


def build_rows(rows=None, c=None, prof=None) -> list[dict]:
    """data.json backlog.links: one row per saved link, newest first."""
    rows = load() if rows is None else rows
    c = cache() if c is None else c
    sec_ids = {s["id"] for s in (prof or {}).get("sections") or []}
    out = []
    for r in rows:
        e = c.get(r["id"]) or {}
        m, card = e.get("meta") or {}, e.get("card") or {}
        it = as_item(r, m)
        picked = r.get("section") if not sec_ids or r.get("section") in sec_ids else None
        guess = e.get("section") if not sec_ids or e.get("section") in sec_ids else None
        mk = marks.make_mark({**it, "stype": "arxiv_api" if (it["extra"] or {}).get("arxiv_cat") else "link"})
        row = {"id": r["id"], "url": r["url"], "title": m.get("title") or r.get("title") or host_of(r["url"]),
               "headline": card.get("headline") or None,
               "summary": card.get("summary") or trim_words(m.get("summary") or "", 80),
               "summary_basis": (card.get("basis") or ("abstract" if it["media"] == "papers" else "feed")) if (card or m.get("summary")) else None,
               "source": it["source"], "authors": ", ".join(it["authors"][:4]) or None, "date": it["date"],
               "section": picked or guess, "section_guessed": True if (not picked and guess) else None,
               "note": r.get("note"), "added": r.get("added"), "type": card.get("type") or it.get("type_hint"),
               "kind": card.get("kind"), "topic": card.get("topic"), "minutes": card.get("minutes"),
               **({"mark": mk} if mk.get("kind") == "badge" else {})}
        out.append({k: v for k, v in row.items() if v not in (None, "", [])})
    out.sort(key=lambda x: str(x.get("added") or ""), reverse=True)
    return out


def liked() -> dict[str, dict]:
    """{id: {title, summary}} for every saved link: feedback counts them as strong positives."""
    c = cache()
    out = {}
    for r in load():
        m = (c.get(r["id"]) or {}).get("meta") or {}
        card = (c.get(r["id"]) or {}).get("card") or {}
        out[r["id"]] = {"title": card.get("headline") or m.get("title") or r.get("title") or r["url"],
                        "summary": (card.get("summary") or m.get("summary") or r.get("note") or "")[:400]}
    return out


def main(a):
    from .config import load_profile
    from .llm import Runner
    prof = load_profile()
    runner = Runner(prof, enabled=not a.no_llm)
    rows = run(prof, runner)
    for r in rows:
        log(f"  {r.get('section') or '-':10} {r.get('headline') or r['title']}")
    if runner.calls:
        log(runner.summary())
    log("links: these show in the reader's Backlog > Saved after the next build (python -m pipeline build)")
    return 0
