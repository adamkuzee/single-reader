# daily-reads: design spec (the contracts between the pipeline, the reader and onboarding)

A personal daily-reading site: each day it shows a few things worth reading (papers, research posts, Substacks/blogs, optionally news, YouTube, podcasts), picked by Claude against the owner's taste profile, plus a backlog of classics and reading lists. The goal: **someone points their coding agent (e.g. Claude Code) at this repo, spends about 5 minutes in an onboarding app, and sees their first results right away**, then gets a fresh page every day.

The reader UI (`site/public/index.html`) is the reference for look and behaviour: one colour-coded column per section on wide screens, a colour-coded list with a small dashboard on phones, hover/hold to peek, and a docked reader pane. Change it in place; there is no build step.

## Hard rules

- **No personal data in the repo.** Everything specific to one person lives in `me/`, which is gitignored: their profile, sources, fetched items, feedback, generated data and logos cache. The repo ships only `config/*.example.*` and a small **synthetic or public sample** in `examples/` so the site renders out of the box.
- **Cost:** default under **$0.50/day**. Run the model through the user's own Claude subscription via the `claude -p` CLI by default, with the Anthropic API as an option (`ANTHROPIC_API_KEY`). Enforce a hard per-run budget cap (`budget.usd_per_day`). Use a cheap model for triage over all candidates and a stronger model only for the shortlist and card text. Read full text only for items that will be shown.
- **Plain, not "Clauded":** short scan headlines, plain summaries, a one-line "why it's here". No chatty prose in the UI.
- **Python 3.11+** for the pipeline: stdlib plus `feedparser`, `pyyaml`, `requests`, `trafilatura`, `scikit-learn`. The site is plain HTML/JS with no build step. Deploy to Cloudflare Workers (static assets) via `wrangler`, and also make it self-hostable as plain static files.

## Layout

```
app/
  README.md            human guide (setup, self-hosting, costs, FAQ)
  AGENTS.md            instructions an agent follows end to end ("set this up for me")
  SPEC.md              this file
  config/              profile.example.yaml, sources.example.yaml, personas.yaml
  examples/            sample data.json + sample profile (synthetic/public) so the site renders immediately
  me/                  (gitignored) profile.yaml, sources.yaml, items.jsonl, feedback.jsonl, ratings.jsonl, notes.jsonl, links.jsonl, notes/, cache/
  pipeline/            python package: fetch, enrich, triage, judge, cards, build, discover, import_follows
  site/
    public/            static site: index.html (reader), save/ (save a link), start/ (onboarding), manifest.webmanifest, icons/, logos/, data.json (generated; examples copy by default)
    worker/            optional Cloudflare Worker for /api (feedback, notes, saved links, profile sync); static-only works without it
  onboarding/serve.py  local onboarding server (writes me/profile.yaml as the user answers)
  wrangler.jsonc
  scripts/             run_daily.sh, deploy.sh, schedule (launchd/cron/GitHub Action examples)
```

## Contract 1: `me/profile.yaml` (written by onboarding, read by pipeline)

```yaml
version: 1
persona: researcher            # id from config/personas.yaml
notes: {export_dir: me/notes/} # optional: where `pipeline notes` writes Markdown (any folder, e.g. an Obsidian vault)
per_day: 5                     # total picks shown in Today
sections:                      # user's categories; each becomes a column/colour in the reader
  - id: papers
    label: Papers & research
    color: blue                # blue|orange|green|violet|red|teal|amber|pink
    media: [papers, research_orgs]
    kinds: [empirical, theory, review, data]   # optional preferences within the section
    per_day: 3
    freshness: fresh           # fresh | mixed | timeless (mixed: new must clear an absolute bar, small present bias; backlog fills weak days)
  - {id: field, label: Field writing, color: orange, media: [substack, blogs], per_day: 1, freshness: fresh}
  - {id: writing, label: Good writing, color: green, media: [substack, blogs], per_day: 1, freshness: mixed}
media: [papers, research_orgs, substack, blogs, news, youtube, podcasts]   # which media are on at all
interests:
  core: ["…"]                  # plain statements
  recent: ["…"]                # decays; refreshed from feedback
  occasional: [{topic: "biosecurity", bar: exceptional, max_per_week: 1}]
  avoid: ["…"]                 # hard filters, not soft weights
people: [{name: "…", url: "…", note: "…"}]
imports: {substack_handle: "…", x_handles: ["…"], opml: null}
backlogs: [{id: classics, name: "Classic essays", kind: archive_top|list|zotero|url, from: ["…"]}]
fresh_min: 2                   # at least this many Today picks from the last 7 days when available
impact: support                # uptake is a tie-breaker and resurfacing signal only; discount engagement bait
budget: {usd_per_day: 0.5, runner: claude-cli}   # claude-cli | api
tuning: {pairs: []}            # optional preference-capture answers (see onboarding)
reading: {hours: 6}            # optional weekly reading budget; sets the targets on the Tune page (targets: {abstracts, light, deep} overrides)
ratings:                       # optional; these are the defaults
  weight: 0.25                 # how much the first scale moves ranking: 0 = collect only, 1 = a 10 counts like "more", a 1 like "skip"
  scales: [{id: overall, label: Worth my time}, {id: fit, label: On my interests}, {id: quality, label: Well done}]   # one to three; the first is the overall one
steer_log: [{date, said, change, status}]
```

## Contract 2: `me/sources.yaml` (written by onboarding plus discovery, read by fetch)

Groups of `{name, url, type, section, note}`. Types: `rss | atom | rss1 | arxiv_api | substack | youtube | podcast | nber | repec_nep`. YouTube channels use `https://www.youtube.com/feeds/videos.xml?channel_id=…`. Podcasts use their RSS; take summaries from show notes, and from transcripts when the feed links one.

## Contract 3: `site/public/data.json` (written by pipeline `build`, read by the reader)

```json
{
  "generated_at": "2026-12-25T07:00:00Z", "date": "2026-12-25",
  "sample": false,
  "sections": [{"id": "papers", "label": "Papers & research", "short": "Papers", "color": "blue", "per_day": 3, "freshness": "fresh"}],
  "topics": {"labor": {"label": "Jobs & workers", "glyph": "labor"}},
  "items": [{
    "id": "sha1[:12]", "section": "papers", "headline": "Checkable tasks are where AI replaces work",
    "title": "original title", "url": "…", "source": "RePEc NEP-AIN",
    "mark": {"kind": "logo|badge", "logo": "logos/metr.png", "text": "econ.GN", "sub": "arXiv", "color": "#b31b1b", "name": "General Economics"},
    "authors": "…", "affiliation": "Uppsala", "kind": "Empirical paper", "type": "paper|report|post|essay|roundup|talk|video|podcast|news",
    "topic": "labor", "date": "2026-12-21", "minutes": 25,
    "summary": "…", "summary_basis": "full text|abstract|feed",
    "why": "one plain line", "signals": "…", "score": 9,
    "today": true, "fresh": true, "backlog": false, "special": null
  }],
  "backlog": {"lists": [{"id": "…", "name": "…", "source": "Zotero", "items": [{"title": "…", "authors": "…", "year": "…", "url": "…"}], "done": 0}],
              "classics": [{"…item fields…": "", "writer": "…"}],
              "links": [{"id": "…", "url": "…", "title": "…", "headline": "…", "summary": "…", "source": "…", "section": "papers",
                         "section_guessed": true, "note": "…", "added": "ISO time", "type": "post", "kind": "…", "minutes": 8}]},
  "stats": {"scanned": 1230, "new_week": 38},
  "steer_log": [{"date": "2026-12-20", "said": "more on compute", "change": "More: compute supply chains · a bit · for 6 weeks, then ask", "status": "applied"}],
  "ratings": {"scales": [{"id": "overall", "label": "Worth my time"}]},
  "reading": {"weeks": [{"week": "2026-12-21", "abstracts": 62, "light": 16, "deep": 5, "minutes": 410, "minutes_papers": 330, "minutes_field": 80}], "targets": {"hours": 6, "abstracts": 60, "light": 15, "deep": 4, "slack_minutes": 34}, "went_on": {"n": 120, "light": 30, "deep": 6, "again": 2, "reference": 1, "min_age_days": 28}},
  "profile": {"persona": "researcher", "per_day": 5, "fresh_min": 2,
              "interests": {"core": ["…"], "recent": ["…"], "occasional": [{"topic": "…", "bar": "exceptional", "max_per_week": 1}], "avoid": ["…"]},
              "steer_log": ["…same as top-level steer_log…"]}
}
```

Optional fields the reader uses when present: `sample` (true shows the "this is sample data" banner; the shipped `site/public/data.json` is a copy of `examples/data.json` with `"sample": true`, and `pipeline build` writes `false` unless `--sample`), `sections[].short` (tab label on narrow screens; build derives it from the label when the profile has none), `mark.name` (tooltip and key: the arXiv/NEP category name, NBER programmes, or the source name for logos), `steer_log` (the Tune page's change history), and `profile` (the Tune page's "Tuned to" summary). Items may also carry `thumb` (video thumbnail), and classics carry `writer`, `rank` and `reactions`.

`special` is one of `judges_pick | catching_up | tangential | null`. The `score` (1–10) comes from the judge, calibrated relative to the day's batch. Today's picks honour `per_day`, per-section quotas and `fresh_min`.

## Contract 4: feedback events (written by the reader, read by the pipeline)

`{ts, item_id, action: open|read|save|skip|more|peek|steer|note|rate|session|zotero|why, eid, reasons?, note?, said?, change?, scores?, depth?, minutes?, undo?}`, one JSON object per line.
- `eid` is a random id the reader gives each event; the Worker and `pipeline sync`/`feedback` deduplicate on it (events without one fall back to `(ts, item_id, action)`).
- `note` is free text. `note: "undo"` on a toggle action reverses an earlier one.
- `note` events carry the reader's note on an item in `note` (the whole current text, up to 20,000 characters). The reader sends one after each edit (about 1.5 s after typing stops) and keeps at most one unsent `note` event per item, replacing older ones. A `note` event with no `note` means the note was deleted. `pipeline feedback` counts a current note as a strong positive for triage.
- `rate` events carry `scores`: `{scale_id: 1..10}` for the one to three scales in `data.json` `ratings.scales` (the reader falls back to the defaults when that is missing). Each event holds all of the item's current scores, so the newest per item wins, and one with empty `scores` means the rating was cleared. The reader keeps at most one unsent `rate` event per item. `pipeline feedback` writes the current ratings to `me/ratings.jsonl`, one row per item: `{item_id, rated_at, scores, title, headline?, url, source, section, topic?, type?, date, judge_score?}` (details are kept after the item rotates out of `items.jsonl`). Ranking uses only the first scale, and only a little: it adds `ratings.weight × (score − 5.5) / 1.5` to the item's feedback score (at most ±0.75 at the default weight, where `read` is 1 and `skip` is −3), and an item needs a whole point either way to become a liked or skipped example. So a rating alone never makes an example; it orders the examples and can tip one that is on the edge.
- `session` events record one sitting with the original: `depth: light|deep` and `minutes` (0–600). "Read original" starts a timer in the reader, and coming back to the tab (after at least 45 seconds, at most 6 hours) shows a bar with the minutes, − / +, and *Light skim* / *Deep skim*; the pane's Reading log buttons open the same bar by hand. An item can have any number of sessions. A `session` event with `undo: <eid>` takes that one back. `pipeline build` turns `open` (pane) and `session` events into `data.json` `reading` (`pipeline/reading.py`): `{weeks: [{week (its Monday), abstracts, light, deep, minutes, minutes_papers, minutes_field}] (last 8), targets: {hours, abstracts, light, deep, slack_minutes}, avg_minutes: {light, deep}, went_on: {n, light, deep, again, reference, min_age_days}}`. Targets split the profile's `reading.hours` (default 6) 12.5% abstracts / 33% light / 45% deep / 9.5% slack at 0.75, 8 and 40 minutes each (your own average minutes replace 8 and 40 after five sessions; `reading.targets` overrides any number). `went_on` counts only items first opened at least 28 days ago: how many got any skim, a deep skim, two or more deep skims (`again`), three or more (`reference`). The Tune page shows it under Reading.
- `why` events say what about an item you liked or disliked: `reasons` (any of `topic|method|author|source|writing`) and free text in `note` (300 characters). The reader shows the chips and a text line under "More like this" / "Not for me" once either is on; each event holds the whole current answer (newest per item wins, empty clears). `pipeline feedback` attaches it to the item's liked or skipped example as `why`, with its ratings as `rated` (unless `ratings.weight` is 0), and triage shows both to the model: `- Title (liked for the method or data: uses job-posting data; rated Worth my time 9/10, …)`, examples with a reason first. A `why` alone does not make an example.
- `zotero` events mark an item added to Zotero from the reader; `pipeline feedback` counts them like `more`. The reader makes them after `POST /api/zotero` `{id, title, url, source, authors, date, type}` succeeds (auth `DR_TOKEN`; needs the worker secret `ZOTERO_API_KEY`, else 501; `/api/health` reports `zotero: true|false` and the reader shows the button only when true). The worker creates a Zotero item (`paper` → preprint, `report` → report, `video` → videoRecording, `podcast` → podcast, anything else → blogPost; DOI from arXiv, NBER and doi.org URLs; tag `single-reader`; optional `ZOTERO_COLLECTION`), remembers its key in KV under `zotero:<id>` so a repeat returns `{ok, key, existing: true}`, and returns `{ok, key}`.
- `steer` events have `item_id: null`, `said` (what the person typed), `change` (the proposed change the reader showed), and `note` (= `change`). `pipeline feedback` appends them to the profile's `steer_log` as `{date, said, change, status: "pending"}` for the agent to apply.
- **Static mode:** the events stay in localStorage, and the reader has a "Sync" link that copies them as JSONL for the agent to paste into `me/feedback.jsonl` (or `python -m pipeline feedback --paste FILE`).
- **Worker mode:** the reader POSTs `{events:[…]}` to `/api/events` with `Authorization: Bearer <DR_TOKEN>` (token stored in localStorage). `GET /api/events?since=<ISO or epoch ms>` returns `{events, count, until}`, or JSONL with `?format=jsonl` (then `until` is in the `X-Until` header). The Worker adds `received_at`. `pipeline sync` stores `until` in `me/cache/sync.json` and sends it back as `since` on the next pull.

## Notes

The reader's item pane has a Note box. A note is saved in localStorage as you type, and then:

- **Worker mode:** about 1.5 s after typing stops, it is `PUT` to `/api/notes/<item_id>` as `{text, title, headline, url, source, section, updated}` (an empty `text` deletes it; `DELETE /api/notes/<item_id>` does too). `GET /api/notes` returns `{notes:[…], count}`. All routes need `DR_TOKEN`, and notes live in KV under `note:<item_id>`. On load, and whenever the tab comes back into view, the reader merges `GET /api/notes` with its local copies (the newer `updated` wins; a synced note that is gone from the server was deleted on another device). So notes follow you between devices. The status under the box says "Saved" once the server has the note, and "Saved on this device only" otherwise.
- **Both modes:** each edit is also a Contract 4 `note` event, so static mode carries notes in the Sync JSONL.
- Cards and rows with a note show a small pencil mark, and the Backlog has a **Notes** group that lists every noted item.

In the pipeline, `pipeline sync` writes the Worker's notes to `me/notes.jsonl` (latest per item). `pipeline notes` exports every current note, from `me/notes.jsonl` plus `note` events in `me/feedback.jsonl` (newest wins), as Markdown to the profile's `notes.export_dir` (default `me/notes/`; any folder, such as an Obsidian vault):

- one file per item, `<slug of headline or title>.md` (with `-<id>` added if the name is taken);
- YAML frontmatter `title, original_title?, url, source, authors, date, section, topic, score, noted, tags: [daily-reads]`;
- a body with the note text, then the item's summary under `## Summary`.

Files edited outside the app are never overwritten. `me/cache/notes_index.json` keeps a hash of the body last written for each item, and if the body on disk differs, the export writes `<name> (daily-reads).md` instead and logs it. A note deleted in the reader removes its file only if the body is unchanged. `scripts/run_daily.sh` runs `notes` right after `sync`.

## Saved links

Links saved from outside the reader: the bookmarklet, the Android share target (`manifest.webmanifest` →
`share_target`), an Apple Shortcut, the reader's "Add a link" box, or the save page directly.

- **Save page** `site/public/save/` (served at `/save/`): reads `?url=&title=&text=`; a URL inside `text` or
  `title` also counts (Android share targets often send it there), and the rest of `text` becomes the title
  if there is none. With the token in localStorage (`daily-reads:token`, the reader's key) it saves at once and
  shows "Saved to backlog", then a one-tap section picker (`data.json` `sections`) and a note; each change is
  PUT again. Without a token it asks for one; without `url` it shows a paste box.
- **Worker** (all routes need `DR_TOKEN`; one KV key `links` holding `{id: link}`, so a save shows up in the next GET; at most 2,000 links):
  - `PUT /api/links` `{url, title?, note?, section?, added?}` upserts. `id` = first 12 hex of SHA-1 of the
    normalised URL: `https://`, lowercase host without `www.`, no default port, fragment, trailing slash or
    tracking parameters (`utm_*`, `fbclid`, `gclid`, `ref`, `si`, `source`, … see `TRACKING`), the other
    parameters sorted as written; arXiv `abs|pdf|html` links become `arxiv.org/abs/<id>`. Fields left out
    keep their stored value, `""`/`null` clears them, `added` is kept from the first save, `section` must be a
    section id. Returns `{ok, created, link}`. `normUrl` in the worker and `norm_url` in `pipeline/common.py`
    must agree (tests carry shared vectors).
  - `GET /api/links` → `{links: [{id, url, title, note, section, added, updated}], count}`, newest `added` first.
  - `DELETE /api/links?id=<id>` (or `?url=`) removes one.
- **Reader:** fetches `/api/links` on load and when the tab comes back into view (cached in
  `daily-reads:links:v1`), and merges it with `data.json` `backlog.links` by `id`: the worker's list decides
  which links exist and holds your section and note; the daily run's copy gives the title (headline, else
  page title) and summary. Without the worker it shows `backlog.links`. Saved links sit in Backlog → Saved
  with bookmarked cards, newest first, and count toward the Backlog and "N saved" counts. Opening one opens
  the URL in a new tab (and records an `open` event with the link id).
- **Pipeline:** `pipeline sync` writes the worker's list to `me/links.jsonl` (replacing it, so removals carry
  over): `{id, url, title?, note?, section?, added, updated}` per line. `pipeline run` (and `pipeline links`)
  looks each new link up once (page meta tags; arXiv API; OpenAlex for `doi.org` links), guesses a section
  when none was picked (triage model with `prompts/links.md`, TF-IDF fallback), writes a card with the cards
  prompt inside the budget, caches all of it in `me/cache/links.json`, and `build` writes `backlog.links`.
  `pipeline feedback` counts every saved link as a strong positive (like a note).

## Daily run

Run `python -m pipeline run`, which does fetch → enrich → triage → judge → cards → build (writes `site/public/data.json`), then `scripts/deploy.sh` (`wrangler deploy`). The run is scheduled by launchd/cron on the user's machine when it uses `claude-cli`, or by a GitHub Action when it uses the API.
