"""Helpers for the person's coding agent during onboarding (see AGENTS.md).

  python -m pipeline tasks                      open tasks from me/agent_tasks.jsonl, highest priority first
  python -m pipeline tasks --all                every current task with its status
  python -m pipeline status --state working --message "Checking 14 feeds"
  python -m pipeline status --task t-1a2b3c4d --status done --note "added 3 feeds"

`status` writes me/agent_status.json, which the onboarding page polls:
  {"state": waiting|working|idle|done|error, "message": "...", "updated_at": "...",
   "tasks": {"<task id>": {"status": working|done|failed|skipped, "note": "..."}}}
A task whose id appears in a later task's `supersedes` is replaced: skip it and do the newer one.
"""
from __future__ import annotations

import datetime as dt
import json

from .common import Ctx, read_json, read_jsonl, write_json

CLOSED = {"done", "failed", "skipped"}


def current(include_closed=False) -> list[dict]:
    rows = read_jsonl(Ctx.file("agent_tasks.jsonl"))
    superseded = {r.get("supersedes") for r in rows if r.get("supersedes")}
    status = (read_json(Ctx.file("agent_status.json"), {}) or {}).get("tasks") or {}
    out = []
    for r in rows:
        if r.get("id") in superseded:
            continue
        st = status.get(r["id"]) or {}
        r = {**r, "status": st.get("status", "open") if isinstance(st, dict) else str(st),
             "note": st.get("note", "") if isinstance(st, dict) else ""}
        if include_closed or r["status"] not in CLOSED:
            out.append(r)
    out.sort(key=lambda r: (r.get("priority", 2), r.get("ts", "")))
    return out


def set_status(state=None, message=None, task=None, status=None, note=None) -> dict:
    p = Ctx.file("agent_status.json")
    d = read_json(p, {}) or {}
    d.setdefault("tasks", {})
    if state:
        d["state"] = state
    if message is not None:
        d["message"] = message
    if task:
        t = d["tasks"].get(task) if isinstance(d["tasks"].get(task), dict) else {}
        if status:
            t["status"] = status
        if note is not None:
            t["note"] = note
        d["tasks"][task] = t
        if not state and d.get("state") in (None, "waiting"):
            d["state"] = "working"
    d["updated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_json(p, d)
    return d


def tasks_main(a):
    print(json.dumps(current(a.all), indent=1, ensure_ascii=False))
    return 0


def status_main(a):
    d = set_status(a.state, a.message, a.task, a.status, a.note)
    print(json.dumps(d, indent=1, ensure_ascii=False))
    return 0
