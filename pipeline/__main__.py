"""python -m pipeline <command>   (run from the repo root)

  run             fetch -> enrich -> triage -> judge -> cards -> build
  fetch           feeds + backlog archives -> me/items.jsonl, me/backlog.jsonl
  enrich          OpenAlex, Substack stats, curator links, paper marks, logos
  triage          TF-IDF prefilter + cheap-model fit scores -> me/triage.json
  judge           stronger model scores the shortlist, picks Today -> me/judge.json
  cards           headline / summary / why for shown items -> me/cache/cards.json
  links           saved links (me/links.jsonl): look up pages, guess sections, write cards
  build           site/public/data.json (+ logos)
  discover        verify candidate URLs into me/sources.yaml, or --suggest from the starter set
  import_follows  Substack public profile, OPML, X handles or following.js -> sources
  sync            pull feedback from the Worker /api/events, notes from /api/notes, links from /api/links
  feedback        fold me/feedback.jsonl into the profile and triage examples
  notes           export reader notes as Markdown to notes.export_dir (default me/notes/)
  tasks           onboarding: list open agent tasks (me/agent_tasks.jsonl)
  status          onboarding: report progress to the page (me/agent_status.json)

Common flags: --me DIR (default <repo>/me), --profile FILE, --sources FILE, --no-llm, --date YYYY-MM-DD.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

from .common import Ctx, log


def cmd_run(a):
    from . import backlog, build, cards, enrich, feedback, fetch, judge, links, triage
    from .config import load_profile
    from .llm import Runner
    t0 = time.time()
    if not a.skip_fetch:
        fetch.fetch_all(days=a.days, limit=a.limit)
        backlog.refresh(limit=a.limit)
    feedback.fold()
    prof = load_profile()
    runner = Runner(prof, enabled=not a.no_llm)
    items = enrich.load_items()
    enrich.light(items, prof)
    tri, sl = triage.run(items, prof, runner, top=a.top, n_short=a.shortlist)
    enrich.deep(items, prof, set(sl))
    judged, today = judge.run(items, prof, runner, tri, sl)
    cs, tops = cards.run(items, prof, runner, judged, today, per_section=a.per_section)
    saved = links.run(prof, runner, tops)
    out = Path(a.out) if a.out else None
    build.build(items, prof, judged, today, cs, tops, out=out,
                stats={"model_usd": round(sum(c["usd"] for c in runner.calls), 4),
                       "runner": runner.runner if runner.enabled else "none"},
                remote_logos=a.remote_logos, sample=a.sample, links=[] if a.sample else saved)
    log(runner.summary() if runner.enabled else "no model used (--no-llm or runner unavailable)")
    log(f"done in {time.time() - t0:.0f}s")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pipeline", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--me", help="personal data dir (default <repo>/me)")
    ap.add_argument("--profile", help="profile.yaml to use instead of me/profile.yaml")
    ap.add_argument("--sources", help="sources.yaml to use instead of me/sources.yaml")
    ap.add_argument("--date", help="pretend today is this date (YYYY-MM-DD)")
    ap.add_argument("-q", "--quiet", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def p(name, **kw):
        s = sub.add_parser(name, **kw)
        return s

    r = p("run")
    for s in (r, f := p("fetch")):
        s.add_argument("--days", type=int, default=14)
        s.add_argument("--limit", type=int, help="max items per source (testing)")
    f.add_argument("--only", help="only sources whose name contains this")
    f.add_argument("--no-backlog", action="store_true")
    r.add_argument("--skip-fetch", action="store_true")
    for s in (r, t := p("triage"), j := p("judge"), c := p("cards"), p("links")):
        s.add_argument("--no-llm", action="store_true", help="heuristic fallback, no model calls")
    for s in (r, t):
        s.add_argument("--top", type=int, default=200, help="items sent to the cheap model")
    t.add_argument("--limit", type=int)
    r.add_argument("--shortlist", type=int, default=40)
    r.add_argument("--per-section", type=int, default=8, help="items shown per section column")
    for s in (r, b := p("build")):
        s.add_argument("--out", help="write data.json here instead of site/public/data.json")
        s.add_argument("--remote-logos", action="store_true", help="link logos by their https URL instead of copying files")
        s.add_argument("--sample", action="store_true", help='mark the output as sample data ("sample": true)')
    e = p("enrich")
    e.add_argument("--limit", type=int, help="deep-enrich this many recent items when there is no triage yet")
    d = p("discover")
    d.add_argument("--urls", nargs="*")
    d.add_argument("--file")
    d.add_argument("--suggest", action="store_true")
    d.add_argument("--add", action="store_true", help="append verified sources to me/sources.yaml")
    d.add_argument("--group")
    d.add_argument("--section")
    i = p("import_follows")
    i.add_argument("--substack")
    i.add_argument("--opml")
    i.add_argument("--x", nargs="*")
    i.add_argument("--x-file")
    i.add_argument("--x-archive")
    i.add_argument("--group")
    i.add_argument("--limit", type=int)
    i.add_argument("--dry-run", action="store_true")
    sy = p("sync")
    sy.add_argument("--url")
    fb = p("feedback")
    fb.add_argument("--paste", help="JSONL copied from the reader's Sync link")

    nt = p("notes")
    nt.add_argument("--out", help="export here instead of the profile's notes.export_dir")

    tk = p("tasks")
    tk.add_argument("--all", action="store_true", help="include done/failed/skipped tasks")
    ss = p("status")
    ss.add_argument("--state", choices=["waiting", "working", "idle", "done", "error"])
    ss.add_argument("--message")
    ss.add_argument("--task", help="task id, e.g. t-1a2b3c4d")
    ss.add_argument("--status", choices=["working", "done", "failed", "skipped"])
    ss.add_argument("--note")

    a = ap.parse_args(argv)
    if a.me:
        Ctx.me = Path(a.me).resolve()
    if a.profile:
        Ctx.profile_path = Path(a.profile).resolve()
    if a.sources:
        Ctx.sources_path = Path(a.sources).resolve()
    if a.date:
        Ctx.today = dt.date.fromisoformat(a.date)
    Ctx.verbose = not a.quiet
    Ctx.me.mkdir(parents=True, exist_ok=True)

    from . import agent, build, cards, discover, enrich, feedback, fetch, import_follows, judge, links, notes, sync, triage
    table = {"tasks": agent.tasks_main, "status": agent.status_main, "run": cmd_run, "fetch": fetch.main, "enrich": enrich.main, "triage": triage.main, "judge": judge.main,
             "cards": cards.main, "build": build.main, "discover": discover.main,
             "import_follows": import_follows.main, "sync": sync.main, "feedback": feedback.main, "notes": notes.main,
             "links": links.main}
    return table[a.cmd](a) or 0


if __name__ == "__main__":
    sys.exit(main())
