"""reading: how much you read at each depth, week by week, from the feedback events (Contract 4).

Depths: an *abstract* is opening an item's pane in the reader (its summary); a *light skim* and a *deep skim*
are `session` events, which the reader records with the minutes you were away on the original (or that you
typed). Several deep skims of one item are how a paper becomes a reference, so they are counted, not ranked.

`summary()` gives the last few weeks next to weekly targets derived from the profile's `reading.hours`, and the
shares of items that went on to the next depth, measured only on items old enough to have had the chance.
`pipeline build` puts it in data.json as `reading`; the reader shows it on the Tune page.
"""
from __future__ import annotations

import datetime as dt

from .common import Ctx, read_jsonl

ABSTRACT_MIN = 0.75                      # assumed; abstracts are not timed
TYPICAL = {"light": 8, "deep": 40}       # minutes, used for targets until your own averages replace them
SHARES = {"abstract": 0.125, "light": 0.33, "deep": 0.45, "slack": 0.095}   # of the weekly hours
DEPTHS = ("light", "deep")
MIN_AGE_DAYS = 28                        # an item must be this old before it counts in the "went on to" shares
PAPER_MEDIA = {"papers", "research_orgs"}


def _date(ts) -> dt.date | None:
    try:
        return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _week(d: dt.date) -> str:
    return (d - dt.timedelta(days=d.weekday())).isoformat()   # the Monday


def sessions(events: list[dict]) -> list[dict]:
    """`session` events as {item_id, date, depth, minutes}, without the ones a later event undid."""
    undone = {e.get("undo") for e in events if e.get("action") == "session" and e.get("undo")}
    out = []
    for e in events:
        if e.get("action") != "session" or e.get("undo") or e.get("eid") in undone:
            continue
        d = _date(e.get("ts"))
        try:
            m = float(e.get("minutes") or 0)
        except (TypeError, ValueError):
            m = 0.0
        if d and e.get("item_id") and e.get("depth") in DEPTHS and 0 < m <= 600:
            out.append({"item_id": e["item_id"], "date": d, "depth": e["depth"], "minutes": m})
    return out


def abstracts(events: list[dict]) -> dict[str, dt.date]:
    """First day each item's pane was opened (or it was read deeper, which implies it)."""
    first: dict[str, dt.date] = {}
    for e in events:
        if e.get("item_id") and (e.get("action") == "session" or (e.get("action") == "open" and e.get("note") == "reader")):
            d = _date(e.get("ts"))
            if d and (e["item_id"] not in first or d < first[e["item_id"]]):
                first[e["item_id"]] = d
    return first


def targets(prof: dict | None, avg: dict | None = None) -> dict:
    """Weekly targets from reading.hours (default 6), split by SHARES; reading.targets overrides any of them."""
    r = (prof or {}).get("reading") or {}
    try:
        hours = max(0.5, float(r.get("hours", 6)))
    except (TypeError, ValueError):
        hours = 6.0
    per = {**TYPICAL, **{k: v for k, v in (avg or {}).items() if v}}
    mins = hours * 60
    t = {"hours": hours, "abstracts": round(mins * SHARES["abstract"] / ABSTRACT_MIN),
         "light": round(mins * SHARES["light"] / per["light"]), "deep": round(mins * SHARES["deep"] / per["deep"]),
         "slack_minutes": round(mins * SHARES["slack"])}
    for k, v in (r.get("targets") or {}).items() if isinstance(r.get("targets"), dict) else []:
        if k in t and isinstance(v, (int, float)):
            t[k] = v
    return t


def summary(prof: dict | None = None, events: list[dict] | None = None, sections: dict[str, str] | None = None,
            weeks: int = 8) -> dict:
    """{weeks: [{week, abstracts, light, deep, minutes, minutes_papers, minutes_field}], targets, avg_minutes,
    went_on: {n, light, deep, again, reference}}. `sections` maps item id -> section id (for papers vs field)."""
    if events is None:
        events = read_jsonl(Ctx.file("feedback.jsonl"))
    if sections is None:
        from .notes import item_details
        sections = {i: d.get("section") for i, d in item_details().items()}
    paper_secs = {s["id"] for s in (prof or {}).get("sections") or [] if PAPER_MEDIA & set(s.get("media") or [])}
    ss, first = sessions(events), abstracts(events)
    this = dt.date.fromisoformat(_week(Ctx.today))
    keys = [(this - dt.timedelta(weeks=k)).isoformat() for k in range(weeks - 1, -1, -1)]
    rows = {k: {"week": k, "abstracts": 0, "light": 0, "deep": 0, "minutes": 0.0, "minutes_papers": 0.0,
                "minutes_field": 0.0} for k in keys}
    kind = lambda i: "papers" if sections.get(i) in paper_secs else "field"
    for i, d in first.items():
        if _week(d) in rows:
            rows[_week(d)]["abstracts"] += 1
            rows[_week(d)]["minutes"] += ABSTRACT_MIN
            rows[_week(d)]["minutes_" + kind(i)] += ABSTRACT_MIN
    tot = {d: [0, 0.0] for d in DEPTHS}
    for s in ss:
        tot[s["depth"]][0] += 1
        tot[s["depth"]][1] += s["minutes"]
        if _week(s["date"]) in rows:
            r = rows[_week(s["date"])]
            r[s["depth"]] += 1
            r["minutes"] += s["minutes"]
            r["minutes_" + kind(s["item_id"])] += s["minutes"]
    for r in rows.values():
        for k in ("minutes", "minutes_papers", "minutes_field"):
            r[k] = round(r[k])
    avg = {d: round(tot[d][1] / tot[d][0], 1) if tot[d][0] >= 5 else None for d in DEPTHS}   # your own, once there are a few
    # of the items first seen at least MIN_AGE_DAYS ago: how many went on to each depth
    old = {i for i, d in first.items() if (Ctx.today - d).days >= MIN_AGE_DAYS}
    deep_n: dict[str, int] = {}
    any_s = set()
    for s in ss:
        if s["item_id"] in old:
            any_s.add(s["item_id"])
            if s["depth"] == "deep":
                deep_n[s["item_id"]] = deep_n.get(s["item_id"], 0) + 1
    went = {"n": len(old), "light": len(any_s), "deep": len(deep_n),
            "again": sum(1 for v in deep_n.values() if v >= 2), "reference": sum(1 for v in deep_n.values() if v >= 3),
            "min_age_days": MIN_AGE_DAYS}
    return {"weeks": [rows[k] for k in keys], "targets": targets(prof, avg), "avg_minutes": avg, "went_on": went,
            "sessions": len(ss)}
