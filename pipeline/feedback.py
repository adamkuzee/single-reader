"""feedback: fold me/feedback.jsonl (Contract 4) into the profile and the triage examples.

- liked (save, more, read) and skipped (skip) items -> me/cache/examples.json, used by the triage prefilter
  and shown to the triage model as examples.
- `more` on an item adds its topic to interests.recent; recent entries decay after RECENT_DAYS.
- `steer` notes are appended to steer_log with status "pending", for the user's agent to apply.
- a reader note on an item (`note` events, plus me/notes.jsonl from `pipeline sync`) is a strong
  positive signal: writing about something means it was worth your time. Deleted notes don't count.
- a link you saved from anywhere (me/links.jsonl, from `pipeline sync`) counts the same way, while it is saved.

Reads static-mode pastes too: paste the reader's "Sync" JSONL into me/feedback.jsonl (or pass --paste FILE).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .common import Ctx, log, read_json, read_jsonl, write_json, write_jsonl, write_yaml
from .config import load_profile

RECENT_DAYS = 21
LIKE = {"save": 2, "more": 3, "read": 1}
NOTE = 4          # added once per item with a current note
LINK = 4          # added once per saved link
SKIP = {"skip": 1}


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
    write_json(Ctx.file("feedback-items.json"), keep)
    liked = [dict(id=i, **items[i]) for i, s in sorted(score.items(), key=lambda kv: -kv[1]) if s > 0 and i in items][:40]
    skipped = [dict(id=i, **items[i]) for i, s in score.items() if s < 0 and i in items][:40]
    prof_path = Ctx.me / "profile.yaml"
    prof = load_profile()
    # "Tune it" answers (best-worst scaling in onboarding) add examples after real feedback
    tl, ts = tuning_examples(prof.get("tuning"))
    have = {x["id"] for x in liked + skipped}
    liked += [x for x in tl if x["id"] not in have][:max(0, 40 - len(liked))]
    skipped += [x for x in ts if x["id"] not in have][:max(0, 40 - len(skipped))]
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
    log(f"feedback: {len(events)} events, {len(liked)} liked, {len(skipped)} skipped examples")


def main(a):
    fold(a.paste)
    return 0
