"""build: write site/public/data.json (Contract 3) and copy the logos it uses to site/public/logos/."""
from __future__ import annotations

import datetime as dt
import re
import shutil

from . import backlog as backlog_mod, links as links_mod, logos, marks
from .common import SITE_PUBLIC, Ctx, age_days, log, read_json, read_jsonl, slug, write_json
from .describe import affiliation, byline, signals
from .feedback import rating_scales
from .reading import summary as reading_summary
from .picks import FRESH_DAYS


def short_label(label: str) -> str:
    """Tab label for narrow screens: 'Papers & research' -> 'Papers', 'Analysis & commentary' -> 'Analysis'."""
    first = re.split(r"\s*(?:&|,|\band\b)\s*", label or "")[0].strip()
    return first if 0 < len(first) <= 14 else (label or "")[:14].strip()


def card_item(it, card, j, today_ids, logo_rel) -> dict:
    a = age_days(it.get("date"))
    return {
        "id": it["id"], "section": it.get("section"), "headline": card.get("headline") or it["title"],
        "title": it["title"], "url": it.get("url"), "source": it.get("source"),
        "mark": marks.make_mark(it, logo_rel), "authors": byline(it), "affiliation": affiliation(it),
        "kind": card.get("kind"), "type": card.get("type"), "topic": card.get("topic") or "other",
        "date": (it.get("date") or "")[:10] or None, "minutes": card.get("minutes"),
        "summary": card.get("summary") or "", "summary_basis": card.get("basis") or "feed",
        "why": card.get("why") or j.get("why") or "", "signals": signals(it, compact=True),
        "score": int(j.get("score") or 5), "today": it["id"] in today_ids,
        "fresh": bool(not it.get("backlog") and a is not None and a <= FRESH_DAYS),
        "backlog": bool(it.get("backlog")), "special": j.get("special"),
        **({"writer": it.get("writer")} if it.get("backlog") else {}),
        **({"thumb": it["extra"]["thumb"]} if (it.get("extra") or {}).get("thumb") else {}),
    }


def build(items, prof, judged, today, cards, tops, out=None, stats=None, remote_logos=False, sample=False, links=None):
    out = out or SITE_PUBLIC / "data.json"
    by_id = {it["id"]: it for it in items}
    names = {by_id[i]["source"] for i in cards if i in by_id}
    classics, lists = backlog_mod.load()
    names |= {c["source"] for c in classics}
    logos.ensure(names, prof)
    used = {}

    def logo_rel(name):
        if remote_logos:
            return logos.remote_for(name)
        fn = logos.logo_for(name)
        if not fn:
            return None
        used[fn] = True
        return f"logos/{fn}"

    rows = []
    for i, card in cards.items():
        if i in by_id:
            rows.append(card_item(by_id[i], card, judged.get(i, {}), set(today), logo_rel(by_id[i]["source"])))
    order = {s["id"]: k for k, s in enumerate(prof["sections"])}
    rows.sort(key=lambda r: (not r["today"], order.get(r["section"], 99), -r["score"]))

    # backlog: classics (top archive posts per writer) and reading lists, with done counts from feedback
    fb = read_jsonl(Ctx.file("feedback.jsonl"))
    done_ids = {e.get("item_id") for e in fb if e.get("action") in ("read", "open")}
    shown = {r["id"] for r in rows}
    cl = []
    for c in classics:
        if c["id"] in shown:
            continue
        j = judged.get(c["id"], {})
        score = j.get("score") or max(4, min(8, 5 + round((c.get("extra") or {}).get("reactions", 0) / 800)))
        card = cards.get(c["id"]) or {"headline": c["title"], "summary": c.get("summary") or "", "kind": "Essay",
                                      "type": "essay", "topic": "other",
                                      "minutes": max(3, round((c.get("words") or 1500) / 230)), "basis": "feed"}
        r = card_item(c, card, {**j, "score": score}, set(), logo_rel(c["source"]))
        r["rank"] = c.get("rank", 0)
        r["reactions"] = (c.get("extra") or {}).get("reactions", 0)
        cl.append(r)
    blists = []
    for L in lists:
        its = [{"id": x["id"], "title": x.get("title"), "authors": ", ".join(x.get("authors") or []) if isinstance(x.get("authors"), list) else x.get("authors", ""),
                "year": x.get("year", ""), "url": x.get("url", "")} for x in L["items"]]
        blists.append({"id": L["id"], "name": L["name"], "source": L.get("source", "List"), "items": its,
                       "done": sum(1 for x in its if x["id"] in done_ids)})

    all_items = read_jsonl(Ctx.file("items.jsonl")) or items
    week = (Ctx.today - dt.timedelta(days=7)).isoformat()
    data = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": Ctx.today.isoformat(), "sample": sample,
        "sections": [{"id": s["id"], "label": s["label"], "short": s.get("short") or short_label(s["label"]),
                      "color": s["color"], "per_day": s.get("per_day"), "freshness": s.get("freshness")}
                     for s in prof["sections"]],
        "topics": {k: {"label": v["label"], "glyph": v.get("glyph", "craft")} for k, v in tops.items()},
        "items": rows,
        "backlog": {"lists": blists, "classics": cl,
                    "links": links if links is not None else ([] if sample else links_mod.build_rows(prof=prof))},
        "stats": {"scanned": len(all_items), "new_week": sum(1 for x in all_items if (x.get("date") or "") >= week),
                  "shortlisted": len(judged), **(stats or {})},
        "profile": {"persona": prof.get("persona"), "per_day": prof.get("per_day"), "fresh_min": prof.get("fresh_min"),
                    "interests": {k: prof["interests"].get(k) for k in ("core", "recent", "occasional", "avoid")},
                    "steer_log": prof.get("steer_log") or []},
        "steer_log": prof.get("steer_log") or [],
        "ratings": {"scales": rating_scales(prof)},
        "reading": None if sample else reading_summary(prof, fb),
    }
    write_json(out, data, indent=None)
    ldir = out.parent / "logos"
    ldir.mkdir(parents=True, exist_ok=True)
    for fn in used:
        src = Ctx.cache("logos", fn)
        if src.exists():
            shutil.copy2(src, ldir / fn)
    log(f"build: {len(rows)} items ({len(today)} today), {len(cl)} classics, {len(blists)} lists, "
        f"{len(data['backlog']['links'])} saved links, "
        f"{len(used)} logos -> {out}")
    return data


def main(a):
    from .cards import run as run_cards
    from .config import load_profile
    from .enrich import apply, cache as ecache, load_items
    from .llm import Runner
    from . import topics as topics_mod
    prof = load_profile()
    j = read_json(Ctx.file("judge.json"), {}) or {}
    if not j:
        log("run judge first")
        return 1
    items = load_items()
    c = ecache()
    for it in items:
        apply(it, c.get(it["id"], {}))
    cache = read_json(Ctx.cache("cards.json"), {}) or {}
    cards = {i: cache[i] for i in cache if i in j["items"] or i in j["today"]}
    if not cards:
        cards, tops = run_cards(items, prof, Runner(prof, enabled=False), j["items"], j["today"])
    else:
        tops = topics_mod.ensure(prof, None)
    shown = set(j["today"]) | set(sorted(cards, key=lambda i: -j["items"].get(i, {}).get("score", 0)))
    build(items, prof, j["items"], j["today"], {i: cards[i] for i in shown if i in cards}, tops,
          out=a.out and __import__("pathlib").Path(a.out), remote_logos=a.remote_logos, sample=a.sample)
    return 0
