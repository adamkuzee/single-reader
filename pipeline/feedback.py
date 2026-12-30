"""feedback: fold me/feedback.jsonl (Contract 4) into the profile and the triage examples.

- liked (save, more, read, zotero: added to your Zotero library from the reader) and skipped (skip) items -> me/cache/examples.json, used by the triage prefilter
  and shown to the triage model as examples.
- `more` on an item adds its topic to interests.recent; recent entries decay after RECENT_DAYS.
- `steer` notes are appended to steer_log with status "pending", for the user's agent to apply.
- a reader note on an item (`note` events, plus me/notes.jsonl from `pipeline sync`) is a strong
  positive signal: writing about something means it was worth your time. Deleted notes don't count.
- a link you saved from anywhere (me/links.jsonl, from `pipeline sync`) counts the same way, while it is saved.
- `why` events (what about it, after "More like this" or "Not for me") and the item's ratings are attached to
  its example and shown to the triage model, so it matches on your reason and how strongly you felt.
- ratings (`rate` events: one to three 1-10 scales per item) are kept in full in me/ratings.jsonl as
  preference data. For now they only nudge the examples: the first scale moves an item's score by at most
  ratings.weight * 3 either way (0.75 at the default weight, less than one "read"), so a rating alone never
  makes an item a liked or skipped example; it reorders examples and can tip one that is on the edge.

Reads static-mode pastes too: paste the reader's "Sync" JSONL into me/feedback.jsonl (or pass --paste FILE).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .common import Ctx, log, read_json, read_jsonl, write_json, write_jsonl, write_yaml
from .config import load_profile

RECENT_DAYS = 21
LIKE = {"save": 2, "more": 3, "read": 1, "zotero": 3}
NOTE = 4          # added once per item with a current note
LINK = 4          # added once per saved link
SKIP = {"skip": 1}
WHY = {"topic": "the topic", "method": "the method or data", "author": "the author", "source": "the source",
       "writing": "the writing"}
RATE_WEIGHT = 0.25   # default for profile ratings.weight; 1.0 would make a 10 count like "more" and a 1 like "skip"
RATE_SCALES = [{"id": "overall", "label": "Worth my time"},
               {"id": "fit", "label": "On my interests"},
               {"id": "quality", "label": "Well done"}]


def _key(e: dict):
    """Events from the reader carry an `eid`; older pastes may not, so fall back to (ts, item, action)."""
    return ("eid", e["eid"]) if e.get("eid") else (e.get("ts"), e.get("item_id"), e.get("action"))


def merge_events(new: list[dict]) -> int:
    p = Ctx.file("feedback.jsonl")
    have = read_jsonl(p)
    keys = {_key(e) for e in have}
    add = []
    for e in new:
        if isinstance(e, dict) and e.get("action") and _key(e) not in keys:
            keys.add(_key(e))
            add.append(e)
    if add:
        write_jsonl(p, have + add)
    return len(add)


def rating_scales(prof: dict | None) -> list[dict]:
    """The profile's ratings.scales (one to three `{id, label}`), or the defaults. The first scale is the
    overall one: the only one that touches ranking for now."""
    out = []
    for x in ((prof or {}).get("ratings") or {}).get("scales") or []:
        if isinstance(x, str):
            x = {"id": x}
        i = str((x or {}).get("id") or "").strip().lower()
        if i and i.replace("_", "").isalnum() and len(i) <= 24 and i not in [o["id"] for o in out]:
            out.append({"id": i, "label": str(x.get("label") or i.replace("_", " ").capitalize())[:40]})
    return out[:3] or [dict(x) for x in RATE_SCALES]


def rating_weight(prof: dict | None) -> float:
    try:
        return max(0.0, float(((prof or {}).get("ratings") or {}).get("weight", RATE_WEIGHT)))
    except (TypeError, ValueError):
        return RATE_WEIGHT


def current_ratings(events: list[dict]) -> dict[str, dict]:
    """Latest `rate` event per item -> {item_id: {ts, scores}}. Each event carries all of the item's current
    scores, so the newest one wins; one with no valid scores means the rating was cleared."""
    out: dict[str, dict] = {}
    for e in sorted((e for e in events if e.get("action") == "rate" and e.get("item_id")), key=lambda e: str(e.get("ts") or "")):
        sc = {}
        for k, v in (e.get("scores") or {}).items() if isinstance(e.get("scores"), dict) else []:
            try:
                n = int(round(float(v)))
            except (TypeError, ValueError):
                continue
            if 1 <= n <= 10:
                sc[str(k)] = n
        if sc:
            out[e["item_id"]] = {"ts": e.get("ts"), "scores": sc}
        else:
            out.pop(e["item_id"], None)
    return out


def store_ratings(ratings: dict[str, dict], details: dict[str, dict] | None = None) -> list[dict]:
    """Write me/ratings.jsonl: one row per rated item with what the item was and what the judge gave it, so
    the file can be modelled on its own later. Details are kept from earlier rows once the item rotates out."""
    p = Ctx.file("ratings.jsonl")
    old = {r.get("item_id"): r for r in read_jsonl(p)}
    if not ratings and not old:
        return []
    if details is None:
        from .notes import item_details
        details = item_details()
    rows = []
    for i, r in ratings.items():
        d, o = details.get(i) or {}, old.get(i) or {}
        row = {"item_id": i, "rated_at": r["ts"], "scores": r["scores"]}
        for k, src in (("title", "title"), ("headline", "headline"), ("url", "url"), ("source", "source"),
                       ("section", "section"), ("topic", "topic"), ("type", "type"), ("date", "date"),
                       ("judge_score", "score")):
            v = d.get(src) if d.get(src) not in (None, "") else o.get(k)
            if v not in (None, ""):
                row[k] = v
        rows.append(row)
    rows.sort(key=lambda r: str(r.get("rated_at") or ""))
    write_jsonl(p, rows)
    return rows


def current_whys(events: list[dict]) -> dict[str, str]:
    """Latest `why` event per item, as one phrase: 'the method or data, the author: uses job-posting data'."""
    out: dict[str, str] = {}
    for e in sorted((e for e in events if e.get("action") == "why" and e.get("item_id")), key=lambda e: str(e.get("ts") or "")):
        tags = [WHY[k] for k in e.get("reasons") or [] if k in WHY]
        text = " ".join(str(e.get("note") or "").split())[:300]
        s = ", ".join(tags) + (": " if tags and text else "") + text
        if s:
            out[e["item_id"]] = s
        else:
            out.pop(e["item_id"], None)
    return out


def tuning_examples(tuning) -> tuple[list[dict], list[dict]]:
    """profile.tuning from onboarding's "Tune it": {method: best_worst, scores: [{id, title, u, se, n}], none_u}.
    Items above the "none of these" anchor (or the top 5) are liked; the bottom 3 below it are skipped."""
    if not isinstance(tuning, dict) or not isinstance(tuning.get("scores"), list):
        return [], []
    sc = [x for x in tuning["scores"] if isinstance(x, dict) and x.get("id") and x.get("title")]
    if len(sc) < 4:
        return [], []
    sc.sort(key=lambda x: -float(x.get("u") or 0))
    anchor = tuning.get("none_u")
    top = [x for x in sc if anchor is None or float(x.get("u") or 0) > float(anchor)][:8] or sc[:5]
    bottom = [x for x in sc[-3:] if x not in top and (anchor is None or float(x.get("u") or 0) < float(anchor) + 0.5)]
    row = lambda x: {"id": x["id"], "title": x["title"], "summary": ""}
    return [row(x) for x in top], [row(x) for x in bottom]


def known_items() -> dict:
    out = {}
    for it in read_jsonl(Ctx.file("items.jsonl")) + read_jsonl(Ctx.file("backlog.jsonl")):
        out[it["id"]] = {"title": it["title"], "summary": (it.get("summary") or "")[:400]}
    data = read_json(Ctx.file("feedback-items.json"), {}) or {}
    out.update(data)
    cards = read_json(Ctx.cache("cards.json"), {}) or {}
    for i, c in cards.items():
        out.setdefault(i, {"title": c.get("headline", ""), "summary": c.get("summary", "")})
        out[i]["topic"] = c.get("topic")
    return out


def fold(paste: str | None = None):
    if paste:
        rows = [json.loads(l) for l in Path(paste).read_text().splitlines() if l.strip().startswith("{")]
        log(f"feedback: {merge_events(rows)} new events from {paste}")
    events = read_jsonl(Ctx.file("feedback.jsonl"))
    items = known_items()
    # remember titles of items with feedback, so examples survive items.jsonl rotating
    keep = read_json(Ctx.file("feedback-items.json"), {}) or {}
    score: dict[str, int] = {}
    for e in events:
        i = e.get("item_id")
        if not i:
            continue
        a = e.get("action")
        score[i] = score.get(i, 0) + LIKE.get(a, 0) - 3 * SKIP.get(a, 0)
        if i in items and i not in keep:
            keep[i] = {"title": items[i]["title"], "summary": items[i].get("summary", "")}
    from .notes import collect
    for i, n in collect().items():
        score[i] = score.get(i, 0) + NOTE
        if i not in items and n.get("title"):   # noted item no longer in items.jsonl: the note carries its title
            items[i] = {"title": n.get("headline") or n["title"], "summary": ""}
        if i in items and i not in keep:
            keep[i] = {"title": items[i]["title"], "summary": items[i].get("summary", "")}
    from .links import liked as saved_links
    for i, ln in saved_links().items():
        score[i] = score.get(i, 0) + LINK
        items.setdefault(i, ln)
        if i not in keep:
            keep[i] = {"title": items[i]["title"], "summary": items[i].get("summary", "")}
    prof_path = Ctx.me / "profile.yaml"
    prof = load_profile()
    # ratings: saved in full as preference data; only a small nudge to the example scores for now
    ratings = current_ratings(events)
    store_ratings(ratings)
    overall, w = rating_scales(prof)[0]["id"], rating_weight(prof)
    for i, r in ratings.items():
        if overall in r["scores"] and w:
            score[i] = score.get(i, 0) + w * (r["scores"][overall] - 5.5) / 1.5
        if i in items and i not in keep:
            keep[i] = {"title": items[i]["title"], "summary": items[i].get("summary", "")}
    write_json(Ctx.file("feedback-items.json"), keep)
    # a whole point either way makes an example (every non-rating signal is a whole number)
    liked = [dict(id=i, **items[i]) for i, s in sorted(score.items(), key=lambda kv: -kv[1]) if s >= 1 and i in items][:40]
    skipped = [dict(id=i, **items[i]) for i, s in sorted(score.items(), key=lambda kv: kv[1]) if s <= -1 and i in items][:40]
    # "Tune it" answers (best-worst scaling in onboarding) add examples after real feedback
    tl, ts = tuning_examples(prof.get("tuning"))
    have = {x["id"] for x in liked + skipped}
    liked += [x for x in tl if x["id"] not in have][:max(0, 40 - len(liked))]
    skipped += [x for x in ts if x["id"] not in have][:max(0, 40 - len(skipped))]
    # what you said about an example, and how you rated it, go with it to the triage model
    whys, labels = current_whys(events), {s["id"]: s["label"] for s in rating_scales(prof)}
    for x in liked + skipped:
        if x["id"] in whys:
            x["why"] = whys[x["id"]]
        r = ratings.get(x["id"])
        if r and w:
            x["rated"] = ", ".join(f"{labels[k]} {v}/10" for k, v in r["scores"].items() if k in labels)
    write_json(Ctx.cache("examples.json"), {"liked": liked, "skipped": skipped})

    changed = False
    # recent interests from 'more' (topic labels), with decay
    rec = read_json(Ctx.cache("recent.json"), {}) or {}
    tops = (read_json(Ctx.cache("topics.json"), {}) or {}).get("topics", {})
    for e in events:
        if e.get("action") == "more" and e.get("item_id") in items:
            t = items[e["item_id"]].get("topic")
            label = (tops.get(t) or {}).get("label") if t and t != "other" else None
            stmt = f"More on {label.lower()}" if label else f"More like: {items[e['item_id']]['title'][:80]}"
            rec[stmt] = max(rec.get(stmt, ""), (e.get("ts") or Ctx.today.isoformat())[:10])
    cutoff = (Ctx.today - dt.timedelta(days=RECENT_DAYS)).isoformat()
    rec = {k: v for k, v in rec.items() if v >= cutoff}
    write_json(Ctx.cache("recent.json"), rec)
    manual = [r for r in prof["interests"]["recent"] if not str(r).startswith(("More on ", "More like: "))]
    new_recent = manual + sorted(rec, key=lambda k: rec[k], reverse=True)[:6]
    if new_recent != prof["interests"]["recent"]:
        prof["interests"]["recent"] = new_recent
        changed = True
    # steer notes
    log_ = prof.get("steer_log") or []
    seen = {(s.get("date"), s.get("said")) for s in log_ if isinstance(s, dict)}
    for e in events:
        if e.get("action") != "steer":
            continue
        # reader steer events: {said: what the person typed, change: the proposed change, note: same as change}
        said = e.get("said") or e.get("note")
        if not said:
            continue
        k = ((e.get("ts") or "")[:10], said)
        if k not in seen:
            log_.append({"date": k[0], "said": said, "change": e.get("change") or "", "status": "pending"})
            seen.add(k)
            changed = True
    prof["steer_log"] = log_
    if changed and prof_path.exists():
        write_yaml(prof_path, prof)
        log("feedback: updated me/profile.yaml (interests.recent / steer_log)")
    log(f"feedback: {len(events)} events, {len(liked)} liked, {len(skipped)} skipped examples, {len(ratings)} rated")


def main(a):
    fold(a.paste)
    return 0
