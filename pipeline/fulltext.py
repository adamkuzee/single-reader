"""Key text for items that will be shown. Cached in me/cache/fulltext/<id>.json.

Order: arXiv HTML (full paper) -> podcast transcript -> the page via trafilatura -> feed/abstract text.
Returns (text, basis) where basis is 'full text' | 'abstract' | 'feed'.
"""
from __future__ import annotations

import re

from .common import Ctx, get, log, read_json, words, write_json

MAX_WORDS = 3000


def _vtt_to_text(v: str) -> str:
    lines = [l for l in v.splitlines() if l and "-->" not in l and not l.startswith(("WEBVTT", "NOTE")) and not l.strip().isdigit()]
    return re.sub(r"\s+", " ", " ".join(lines))


def _extract(html_text: str, url: str) -> str:
    try:
        import trafilatura
        return trafilatura.extract(html_text, url=url, include_comments=False, include_tables=False,
                                   favor_precision=True) or ""
    except Exception:
        return ""


def get_text(it: dict, full=True) -> tuple[str, str]:
    p = Ctx.cache("fulltext", f"{it['id']}.json")
    c = read_json(p)
    if c and (c["basis"] == "full text" or not full):
        return c["text"], c["basis"]
    ex = it.get("extra") or {}
    feed_text = it.get("summary") or ""
    basis = "abstract" if it.get("media") == "papers" else "feed"
    text = ""
    if full:
        try:
            if ex.get("arxiv_id"):
                r = get(f"https://arxiv.org/html/{ex['arxiv_id']}", timeout=40, min_gap=1.0)
                text = _extract(r.text, r.url)
            elif ex.get("transcript_url"):
                text = _vtt_to_text(get(ex["transcript_url"], timeout=40).text)
            elif it.get("media") not in ("youtube",) and it.get("url") and not it["url"].endswith(".pdf"):
                r = get(it["url"], timeout=40)
                if "html" in (r.headers.get("content-type") or ""):
                    text = _extract(r.text, r.url)
        except Exception as e:
            log(f"  fulltext {it['id']}: {str(e)[:80]}")
    if words(text) > max(250, words(feed_text) + 80):
        basis = "full text"
    else:
        text = feed_text
    w = text.split()
    out = " ".join(w[:MAX_WORDS])
    write_json(p, {"text": out, "basis": basis, "words": len(w)})
    return out, basis


def total_words(it) -> int | None:
    c = read_json(Ctx.cache("fulltext", f"{it['id']}.json"))
    return c.get("words") if c and c.get("basis") == "full text" else None
