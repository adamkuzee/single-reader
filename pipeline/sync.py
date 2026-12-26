"""sync: pull feedback events from the Worker's /api/events (Contract 4) into me/feedback.jsonl,
the reader's notes from /api/notes into me/notes.jsonl (latest per item; `pipeline notes` exports them), and
saved links from /api/links into me/links.jsonl (the server's list replaces the file; `pipeline run` turns
them into Backlog items).

Configure with profile `sync: {url: https://<your-site>, token_env: DAILY_READS_TOKEN}` or the env vars
DAILY_READS_URL and DAILY_READS_TOKEN (DR_TOKEN, or the me/dr_token file deploy.sh writes, also work).
Accepts {"events", "count", "until"} (the Worker's default), a JSON list, or JSONL (?format=jsonl).
The Worker's `until` is saved in me/cache/sync.json and sent back as `since` next time; events are
deduplicated on `eid`, so a repeated pull is harmless.
"""
from __future__ import annotations

import json
import os

from .common import Ctx, get, log, read_json, write_json
from .config import load_profile
from .feedback import merge_events
from .links import store_pulled as store_links
from .notes import store_pulled


def main(a):
    prof = load_profile()
    cfg = prof.get("sync") or {}
    base = (a.url or cfg.get("url") or os.environ.get("DAILY_READS_URL") or "").rstrip("/")
    tok_file = Ctx.file("dr_token")  # written by scripts/deploy.sh on first deploy
    token = (os.environ.get(cfg.get("token_env") or "DAILY_READS_TOKEN") or os.environ.get("DR_TOKEN")
             or cfg.get("token") or (tok_file.read_text().strip() if tok_file.exists() else None))
    if not base:
        log("sync: no Worker configured (set sync.url in me/profile.yaml or DAILY_READS_URL); static mode uses the reader's Sync link")
        return 0
    state = read_json(Ctx.cache("sync.json"), {}) or {}
    url = f"{base}/api/events" + (f"?since={state['since']}" if state.get("since") else "")
    try:
        r = get(url, timeout=30, headers={"Authorization": f"Bearer {token}"} if token else {})
    except Exception as ex:
        log(f"sync: {str(ex)[:160]}")
        return 1
    try:
        d = r.json()
        rows = d.get("events", []) if isinstance(d, dict) else d
        until = d.get("until") if isinstance(d, dict) else None
    except ValueError:
        rows = [json.loads(l) for l in r.text.splitlines() if l.strip().startswith("{")]
        until = None
    n = merge_events(rows)
    if until or rows:
        state["since"] = until or max(str(e.get("received_at") or e.get("ts", "")) for e in rows)
        write_json(Ctx.cache("sync.json"), state)
    log(f"sync: {len(rows)} events from the Worker, {n} new")
    try:
        r = get(f"{base}/api/notes", timeout=30, headers={"Authorization": f"Bearer {token}"} if token else {})
        notes = (r.json() or {}).get("notes") or []
        log(f"sync: {store_pulled(notes)} notes from the Worker -> me/notes.jsonl")
    except Exception as ex:  # an older Worker without /api/notes: keep the events, say so
        log(f"sync: notes not pulled ({str(ex)[:160]})")
    try:
        r = get(f"{base}/api/links", timeout=30, headers={"Authorization": f"Bearer {token}"} if token else {})
        d = r.json()
        if not isinstance(d, dict) or not isinstance(d.get("links"), list):
            raise ValueError("no links list in the reply")
        log(f"sync: {store_links(d['links'])} saved links from the Worker -> me/links.jsonl")
    except Exception as ex:  # an older Worker without /api/links: keep me/links.jsonl as it is
        log(f"sync: links not pulled ({str(ex)[:160]})")
    return 0
