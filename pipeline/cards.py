"""cards: for shown items only, read the key text and write the card (headline, summary, kind, type,
topic, minutes, why). Today's picks get full text; other shown items use the abstract or feed text.
Cards are cached in me/cache/cards.json, so an item shown on several days is written once.
"""
from __future__ import annotations

import json

from . import fulltext, topics as topics_mod
from .common import Ctx, log, read_json, trim_words, write_json
from .llm import BudgetExceeded, LLMError
from .triage import profile_text

TYPES = ["paper", "report", "post", "essay", "roundup", "talk", "video", "podcast", "news"]
KIND_OF = {"paper": "Paper", "report": "Report", "post": "Post", "essay": "Essay", "roundup": "Roundup",
           "talk": "Talk", "video": "Video", "podcast": "Podcast", "news": "News"}


def guess_type(it) -> str:
    h = it.get("type_hint")
    if h in TYPES:
        return h
    m = it.get("media")
    if m == "papers":
        return "paper"
    if m == "research_orgs":
        return "report"
    if m == "news":
        return "news"
    if it.get("backlog"):
        return "essay"
    if any(w in (it.get("title") or "").lower() for w in ("roundup", "links", "#", "weekly", "digest")):
        return "roundup"
    return "post"


def minutes_of(it, n_words=None) -> int:
    ex = it.get("extra") or {}
    if ex.get("minutes"):
        return int(ex["minutes"])
    if it.get("media") == "youtube":
        return 15
    w = n_words or fulltext.total_words(it) or it.get("words") or 0
    if it.get("media") == "papers" and w < 1000:
        return 30
    return max(2, round(w / 230))


def heuristic_card(it, why, topic) -> dict:
    t = guess_type(it)
    title = it.get("title") or ""
    return {"headline": trim_words(title, 12), "summary": trim_words(it.get("summary") or "", 80),
            "kind": KIND_OF[t] if not it.get("backlog") else "Essay", "type": t, "topic": topic,
            "minutes": minutes_of(it), "why": why or "", "basis": "abstract" if it.get("media") == "papers" else "feed",
            "by": "heuristic"}


def _validate(ids, topic_ids):
    def v(d):
        rows = d.get("items") if isinstance(d, dict) else d
        out = {}
        for r in rows or []:
            if not isinstance(r, dict) or r.get("id") not in ids or not r.get("headline") or not r.get("summary"):
                continue
            t = r.get("type") if r.get("type") in TYPES else "post"
            out[r["id"]] = {"headline": str(r["headline"]).strip().rstrip(".")[:90], "summary": str(r["summary"]).strip()[:900],
                            "kind": str(r.get("kind") or KIND_OF[t])[:32], "type": t,
                            "topic": r.get("topic") if r.get("topic") in topic_ids else "other",
                            "minutes": int(r.get("minutes") or 0) or None, "why": str(r.get("why") or "")[:160],
                            "basis": r.get("basis") if r.get("basis") in ("full text", "abstract", "feed") else "abstract",
                            "by": "llm"}
        if len(out) < max(1, 0.6 * len(ids)):
            raise ValueError(f"only {len(out)}/{len(ids)} cards")
        return out
    return v


def run(items, prof, runner, judged: dict, today: list[str], per_section=8):
    by_id = {it["id"]: it for it in items}
    tops = topics_mod.ensure(prof, runner)
    shown = list(today)
    for s in prof["sections"]:
        sec = sorted([i for i in judged if by_id.get(i, {}).get("section") == s["id"] and not judged[i].get("avoid")],
                     key=lambda i: -judged[i].get("score", 0))
        shown += [i for i in sec[:per_section] if i not in shown]
    shown = [i for i in shown if i in by_id]
    cache = read_json(Ctx.cache("cards.json"), {}) or {}
    near = topics_mod.nearest([by_id[i] for i in shown], tops)
    use_llm = bool(runner and runner.enabled)
    todo_full = [i for i in today if i in by_id and (cache.get(i, {}).get("by") != "llm" or not cache[i].get("full_tried"))]
    todo_short = [i for i in shown if i not in today and (i not in cache or (use_llm and cache[i].get("by") != "llm"))]
    if use_llm:
        ptxt = profile_text(prof, short=True)
        tlist = ", ".join(f"{k} ({v['label']})" for k, v in tops.items())
        full_words = int((prof.get("cards") or {}).get("full_words", 2000))
        jobs = [(todo_full[k:k + 3], True) for k in range(0, len(todo_full), 3)] + \
               [(todo_short[k:k + 10], False) for k in range(0, len(todo_short), 10)]
        for ids, full in jobs:
            blocks = []
            for i in ids:
                it = by_id[i]
                text, basis = fulltext.get_text(it, full=full)
                words = text.split()
                lim = full_words if full else 220
                blocks.append(json.dumps({"id": i, "source": it.get("source"), "title": it["title"],
                                          "authors": ", ".join((it.get("authors") or [])[:4]),
                                          "length_hint": f"{fulltext.total_words(it) or it.get('words') or len(words)} words"
                                          + (f", {(it.get('extra') or {}).get('minutes')} min audio" if (it.get('extra') or {}).get('minutes') else ""),
                                          "basis_given": basis, "why_hint": judged.get(i, {}).get("why", ""),
                                          "text": " ".join(words[:lim])}, ensure_ascii=False))
            try:
                got = runner.json("cards", "cards", {"profile": ptxt, "topics": tlist, "items": "\n\n".join(blocks)},
                                  max_tokens=260 * len(ids) + 300, validate=_validate(set(ids), set(tops)), effort="low")
                for i, c in got.items():
                    c["minutes"] = c["minutes"] or minutes_of(by_id[i])
                    c["full_tried"] = full
                    cache[i] = c
            except (BudgetExceeded, LLMError) as ex:
                log(f"cards: {ex}; plain cards for {len(ids)} items")
                if isinstance(ex, BudgetExceeded):
                    use_llm = False
                    break
    for i in shown:
        if i not in cache:
            cache[i] = heuristic_card(by_id[i], judged.get(i, {}).get("why"), near.get(i, "other"))
        if cache[i].get("topic") not in tops:
            cache[i]["topic"] = near.get(i, "other")
    write_json(Ctx.cache("cards.json"), cache)
    log(f"cards: {len(shown)} shown, {sum(cache[i].get('by') == 'llm' for i in shown)} written by model")
    return {i: cache[i] for i in shown}, tops


def main(a):
    from .config import load_profile
    from .enrich import apply, cache as ecache, load_items
    from .llm import Runner
    prof = load_profile()
    runner = Runner(prof, enabled=not a.no_llm)
    j = read_json(Ctx.file("judge.json"), {}) or {}
    if not j:
        log("run judge first")
        return 1
    items = load_items()
    c = ecache()
    for it in items:
        apply(it, c.get(it["id"], {}))
    run(items, prof, runner, j["items"], j["today"])
    if runner.calls:
        log(runner.summary())
    return 0
