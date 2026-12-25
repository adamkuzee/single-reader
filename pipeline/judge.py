"""judge: a stronger model scores the shortlist on fit and quality (relative to the batch), picks special
slots, then picks.py chooses Today's items under the profile's rules.

Writes me/judge.json {date, items: {id: {fit, quality, score, why, special, occasional, avoid}}, today: [ids]}
and appends today's picks to me/history.jsonl.
"""
from __future__ import annotations

import json
import math

from . import picks
from .common import Ctx, age_days, log, read_jsonl, trim_words, write_json, write_jsonl
from .describe import affiliation, byline, signals
from .llm import BudgetExceeded, LLMError
from .triage import profile_text

SPECIALS = {"judges_pick", "catching_up", "tangential"}


def item_line(it, tri) -> str:
    oa = (it.get("extra") or {}).get("oa") or {}
    d = {"id": it["id"], "section": it.get("section"), "source": it.get("source"), "title": it["title"],
         "date": it.get("date"), "backlog": bool(it.get("backlog")), "authors": byline(it, 4),
         "affiliation": affiliation(it), "signals": signals(it), "words": it.get("words") or None,
         "triage": tri.get("reason"), "text": trim_words(it.get("summary", ""), 110)}
    if not oa:
        d.pop("affiliation")
    return json.dumps({k: v for k, v in d.items() if v not in (None, "", [])}, ensure_ascii=False)


def _validate(ids):
    def v(d):
        rows = d.get("items") if isinstance(d, dict) else d
        out = {}
        for r in rows or []:
            if not isinstance(r, dict) or r.get("id") not in ids:
                continue
            sp = r.get("special")
            out[r["id"]] = {"fit": max(1.0, min(10.0, float(r.get("fit", 5)))),
                            "quality": max(1.0, min(10.0, float(r.get("quality", 5)))),
                            "why": str(r.get("why") or "")[:160], "avoid": bool(r.get("avoid")),
                            "occasional": r.get("occasional") or None,
                            "special": sp if sp in SPECIALS else None, "by": "llm"}
        if len(out) < 0.7 * len(ids):
            raise ValueError(f"only {len(out)}/{len(ids)} ids")
        return out
    return v


def heuristic(it, tri) -> dict:
    """No-model judge: fit from triage; quality from uptake and author signals."""
    ex = it.get("extra") or {}
    q = 5.0
    oa = ex.get("oa") or {}
    hs = [a.get("h") or 0 for a in oa.get("authors") or []]
    if hs:
        q += min(2.0, math.log1p(max(hs)) / 2.2)
    q += 0.6 * min(3, len(ex.get("curators") or []))
    re_ = (ex.get("ss") or {}).get("reactions") or ex.get("reactions") or 0
    if re_:
        q += min(1.5, math.log10(1 + re_) / 2)
    w = it.get("words") or 0
    if 0 < w < 120 and it.get("media") not in ("papers", "youtube", "podcasts"):
        q -= 1.0
    return {"fit": float(tri.get("fit", 5)), "quality": round(min(10.0, q), 2), "why": tri.get("reason", ""),
            "avoid": bool(tri.get("avoid")), "occasional": tri.get("occasional"), "special": None, "by": "heuristic"}


def run(items, prof, runner, tri: dict, shortlist: list[str]):
    by_id = {it["id"]: it for it in items}
    sl = [i for i in shortlist if i in by_id]
    res = {i: heuristic(by_id[i], tri.get(i, {})) for i in sl}
    if runner and runner.enabled and sl:
        lines = "\n".join(item_line(by_id[i], tri.get(i, {})) for i in sl)
        try:
            got = runner.json("judge", "judge", {"profile": profile_text(prof), "today": Ctx.today.isoformat(),
                                                 "items": lines},
                              max_tokens=90 * len(sl) + 600, validate=_validate(set(sl)), effort="medium")
            for i, v in got.items():
                res[i] = v
        except (BudgetExceeded, LLMError) as ex:
            log(f"judge: {ex}; using heuristic scores")
    else:
        # heuristic specials: best quality among fresh as judges_pick; best old item as catching_up
        if sl:
            jp = max(sl, key=lambda i: res[i]["quality"] + 0.3 * res[i]["fit"])
            res[jp]["special"] = "judges_pick"
            old = [i for i in sl if not by_id[i].get("backlog") and (age_days(by_id[i].get("date")) or 0) > 7 and i != jp]
            if old:
                res[max(old, key=lambda i: picks.combine(res[i]["fit"], res[i]["quality"]))]["special"] = "catching_up"
    # one of each special at most
    seen = set()
    for i in sorted(res, key=lambda i: -picks.combine(res[i]["fit"], res[i]["quality"])):
        sp = res[i].get("special")
        if sp in seen:
            res[i]["special"] = None
        elif sp:
            seen.add(sp)
    scores = picks.calibrate({i: picks.combine(v["fit"], v["quality"]) for i, v in res.items()})
    for i, s in scores.items():
        res[i]["score"] = s
    cands = [{"id": i, "section": by_id[i].get("section"), "score": res[i]["score"], "date": by_id[i].get("date"),
              "backlog": bool(by_id[i].get("backlog")), "avoid": res[i].get("avoid"),
              "occasional": res[i].get("occasional"), "special": res[i].get("special")} for i in sl]
    hist = read_jsonl(Ctx.file("history.jsonl"))
    today = picks.pick_today(cands, prof, Ctx.today, hist)
    occ = [res[i]["occasional"] for i in today if res[i].get("occasional")]
    hist = [h for h in hist if h.get("date") != Ctx.today.isoformat()]
    hist.append({"date": Ctx.today.isoformat(), "today": today, "occasional": occ})
    write_jsonl(Ctx.file("history.jsonl"), hist[-120:])
    write_json(Ctx.file("judge.json"), {"date": Ctx.today.isoformat(), "items": res, "today": today})
    log(f"judge: {len(sl)} scored ({sum(v['by'] == 'llm' for v in res.values())} by model); today: {len(today)} picks")
    return res, today


def main(a):
    from .common import read_json
    from .config import load_profile
    from .enrich import load_items
    from .llm import Runner
    prof = load_profile()
    runner = Runner(prof, enabled=not a.no_llm)
    t = read_json(Ctx.file("triage.json"), {}) or {}
    if not t:
        log("run triage first")
        return 1
    items = load_items()
    from .enrich import apply, cache
    c = cache()
    for it in items:
        apply(it, c.get(it["id"], {}))
    run(items, prof, runner, t["items"], t["shortlist"])
    if runner.calls:
        log(runner.summary())
    return 0
