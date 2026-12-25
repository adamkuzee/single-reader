"""Pick Today's items. Pure functions, no I/O, so they are easy to test.

A candidate is a dict with at least:
  id, section, score (1-10), date (ISO or None), backlog (bool)
and optionally: avoid (bool), occasional (topic or None), special, fit, quality.

Rules, in order:
  1. `avoid` is a hard filter.
  2. `occasional` topics only appear when the score clears their bar and the weekly cap is not used up.
  3. Items already shown in Today on an earlier day are not picked again.
  4. Per-section quotas (`per_day` on each section), by freshness policy:
       fresh    - new items only (not backlog), within FRESH_WINDOW days if any exist.
       mixed    - new items must clear NEW_BAR; they get a small present bias; backlog fills weak days.
       timeless - best score wins; new and backlog are equal.
  5. The total is trimmed or topped up to the profile's `per_day`.
  6. `fresh_min`: at least this many picks from the last 7 days when such candidates exist.
  7. A `judges_pick` takes a slot if it isn't in already (without breaking fresh_min).
"""
from __future__ import annotations

import datetime as dt

FRESH_DAYS = 7          # "fresh" for fresh_min and the reader's fresh flag
FRESH_WINDOW = 14       # what a fresh-policy section will consider at all
NEW_BAR = 7.0           # absolute bar a new item must clear in a mixed section
PRESENT_BIAS = 0.5      # added to new items in mixed sections
FRESH_FLOOR = 5.0       # fresh_min never swaps in an item scoring below this
BARS = {"exceptional": 9.0, "high": 8.0, "good": 7.0, "normal": 7.0, "any": 0.0}


def age(c: dict, today: dt.date) -> int:
    d = c.get("date")
    if not d:
        return 10_000
    try:
        return (today - dt.date.fromisoformat(str(d)[:10])).days
    except ValueError:
        return 10_000


def is_fresh(c, today) -> bool:
    return not c.get("backlog") and age(c, today) <= FRESH_DAYS


def occasional_rules(prof) -> dict[str, dict]:
    out = {}
    for o in (prof.get("interests") or {}).get("occasional") or []:
        if isinstance(o, dict) and o.get("topic"):
            out[str(o["topic"]).lower()] = {"bar": BARS.get(str(o.get("bar", "high")).lower(), 8.0),
                                            "max_per_week": int(o.get("max_per_week", 1))}
        elif isinstance(o, str):
            out[o.lower()] = {"bar": 8.0, "max_per_week": 1}
    return out


def eligible(cands, prof, today, history=()):
    """Apply rules 1-3. history: [{date, today: [ids], occasional: [topics]}]."""
    occ = occasional_rules(prof)
    shown_before = {i for h in history if h.get("date") != today.isoformat() for i in h.get("today", [])}
    week_ago = (today - dt.timedelta(days=7)).isoformat()
    used = {}
    for h in history:
        if h.get("date", "") >= week_ago and h.get("date") != today.isoformat():
            for t in h.get("occasional", []):
                used[t] = used.get(t, 0) + 1
    out = []
    for c in cands:
        if c.get("avoid"):
            continue
        if c["id"] in shown_before:
            continue
        t = (c.get("occasional") or "")
        t = t.lower() if isinstance(t, str) else ""
        if t:
            rule = occ.get(t) or next((v for k, v in occ.items() if k in t or t in k), None)
            if rule:
                if c["score"] < rule["bar"] or used.get(t, 0) >= rule["max_per_week"]:
                    continue
        out.append(c)
    return out


def section_pool(cands, sec, today):
    pol = sec.get("freshness", "fresh")
    mine = [c for c in cands if c.get("section") == sec["id"]]
    if pol == "fresh":
        new = [c for c in mine if not c.get("backlog")]
        recent = [c for c in new if age(c, today) <= FRESH_WINDOW]
        return sorted(recent or new, key=lambda c: -c["score"])
    if pol == "mixed":
        pool = []
        for c in mine:
            if c.get("backlog"):
                pool.append((c["score"], c))
            elif c["score"] >= NEW_BAR:
                pool.append((c["score"] + PRESENT_BIAS, c))
        return [c for _, c in sorted(pool, key=lambda x: -x[0])]
    return sorted(mine, key=lambda c: -c["score"])  # timeless


def pick_today(cands, prof, today: dt.date, history=()) -> list[str]:
    pool = eligible(cands, prof, today, history)
    by_id = {c["id"]: c for c in pool}
    secs = prof["sections"]
    total = int(prof.get("per_day") or sum(int(s.get("per_day", 1)) for s in secs))
    picks: list[str] = []
    pools = {s["id"]: section_pool(pool, s, today) for s in secs}
    for s in secs:
        q = int(s.get("per_day", 1))
        picks += [c["id"] for c in pools[s["id"]] if c["id"] not in picks][:q]

    # 5. fit the total
    if len(picks) > total:
        keep = sorted(picks, key=lambda i: -by_id[i]["score"])[:total]
        picks = [i for i in picks if i in keep]
    if len(picks) < total:
        rest = [c for s in secs for c in pools[s["id"]] if c["id"] not in picks]
        rest.sort(key=lambda c: -c["score"])
        for c in rest:
            if len(picks) >= total:
                break
            if c["id"] not in picks:
                picks.append(c["id"])

    # 6. fresh_min
    need = min(int(prof.get("fresh_min") or 0), total)
    fresh_pool = [c for c in pool if is_fresh(c, today) and c["score"] >= FRESH_FLOOR and c["id"] not in picks]
    fresh_pool.sort(key=lambda c: -c["score"])
    while sum(is_fresh(by_id[i], today) for i in picks) < need and fresh_pool:
        stale = [i for i in picks if not is_fresh(by_id[i], today)]
        if not stale and len(picks) >= total:
            break
        if len(picks) < total:
            picks.append(fresh_pool.pop(0)["id"])
            continue
        # Swap inside one section when possible, so the per-section quotas still hold.
        swap = None
        for out in sorted(stale, key=lambda i: by_id[i]["score"]):
            same = [c for c in fresh_pool if c["section"] == by_id[out]["section"]]
            if same:
                swap = (out, same[0])
                break
        if swap is None:
            # No section can stay whole: take the slot from the section with the most picks.
            n_in = {}
            for i in picks:
                n_in[by_id[i]["section"]] = n_in.get(by_id[i]["section"], 0) + 1
            out = min(stale, key=lambda i: (-n_in[by_id[i]["section"]], by_id[i]["score"]))
            swap = (out, fresh_pool[0])
        out, inn = swap
        fresh_pool.remove(inn)
        picks[picks.index(out)] = inn["id"]

    # 7. judge's pick: takes the weakest slot in its own section (never another section's quota)
    jp = next((c for c in pool if c.get("special") == "judges_pick"), None)
    if jp and jp["id"] not in picks and picks:
        n_fresh = sum(is_fresh(by_id[i], today) for i in picks)
        def removable(i):
            return not is_fresh(by_id[i], today) or is_fresh(jp, today) or n_fresh > need
        cand_out = [i for i in picks if removable(i) and by_id[i]["section"] == jp["section"]]
        if cand_out:
            out = min(cand_out, key=lambda i: by_id[i]["score"])
            if by_id[out]["score"] <= jp["score"] + 1:
                picks[picks.index(out)] = jp["id"]

    order = {s["id"]: k for k, s in enumerate(secs)}
    return sorted(picks, key=lambda i: (order.get(by_id[i]["section"], 99), -by_id[i]["score"]))


def combine(fit: float, quality: float) -> float:
    return 0.6 * fit + 0.4 * quality


def calibrate(raw: dict[str, float]) -> dict[str, int]:
    """Raw combined scores -> 1-10 integers. Keeps the judge's scale but caps 10s at the top ~5%
    and spreads a compressed batch so the score means something relative to the day."""
    if not raw:
        return {}
    ids = sorted(raw, key=lambda i: -raw[i])
    vals = [raw[i] for i in ids]
    lo, hi = min(vals), max(vals)
    out = {}
    n = len(ids)
    for r, i in enumerate(ids):
        v = raw[i]
        if hi - lo < 2.5 and n >= 5:  # compressed: blend with rank
            v = 0.5 * v + 0.5 * (10 - 8 * r / max(1, n - 1))
        out[i] = int(max(1, min(10, round(v))))
    tens = [i for i in ids if out[i] == 10]
    for i in tens[max(1, n // 20):]:
        out[i] = 9
    return out
