# AGENTS.md: set up daily-reads for a person

You are a coding agent (Claude Code or similar). The person said something like "set this up for me".
Follow these steps in order. Each step ends with a **Check**; do not move on until it passes.
Run every command from the repo root. Keep the person informed in one short line per step.

Everything personal goes in `me/` (gitignored). Never commit `me/`, never paste its contents into
issues or commits, and never put tokens or API keys anywhere else.

Reference: `SPEC.md` (data contracts), `README.md` (what the person sees), `docs/self-hosting.md` (hosting).

---

## 1. Prerequisites

```bash
python3 --version                       # needs 3.11+
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
git update-index --skip-worktree site/public/data.json   # their real page must never be committed
claude --version                        # the default model runner (uses their Claude subscription)
node --version                          # optional: only for Cloudflare deploys (Node 18+)
```

- If `claude` is missing and they have no Claude Code: ask for an Anthropic API key, then
  `.venv/bin/pip install anthropic`, `export ANTHROPIC_API_KEY=…`, and set `budget.runner: api` in
  `me/profile.yaml` after onboarding. With neither, the pipeline still runs (heuristic ranking, feed
  summaries); say so plainly.
- Use `.venv/bin/python` for every `python` below (or activate the venv).

**Check:** `.venv/bin/python -c "import feedparser, yaml, requests, trafilatura, sklearn"` exits 0.

## 2. Start onboarding and give the person the URL

Run in the background (it must keep running while you work):

```bash
.venv/bin/python onboarding/serve.py          # prints: Onboarding at http://127.0.0.1:8765/start/
```

Tell the person: "Open http://127.0.0.1:8765/start/ . It's six short questions, about 5 minutes. I'll start
finding sources as soon as you answer the first one." If port 8765 is taken, add `--port 8766`.

**Check:** `curl -s http://127.0.0.1:8765/api/ping` returns `"ok": true`.

If the person can't use a local browser (remote machine), they can fill in the hosted page at
`/start/` on any copy of the site, copy the profile it shows, and give it to you: save it as
`me/profile.yaml`, then run `.venv/bin/python onboarding/serve.py --plan` to create the same tasks.

## 3. Work the task queue while they answer

After each answered step the server writes `me/profile.yaml` and appends search tasks to
`me/agent_tasks.jsonl` (also printed as `TASK {json}` lines on its stdout). Loop until onboarding is done
and no tasks are open:

```bash
.venv/bin/python -m pipeline tasks            # open tasks, highest priority first (superseded ones removed)
```

Each task has `id, kind, priority, title, inputs, how, write_to`, and maybe `supersedes`. When the person
changes an answer, a new task with `supersedes: <old id>` replaces the old one: drop the old one, and if
you already finished it, do only what is new. `pipeline tasks` already hides superseded tasks.

Report progress so the onboarding page can show it (it polls `me/agent_status.json`):

```bash
.venv/bin/python -m pipeline status --state working --message "Finding feeds for Policy & regulation"
.venv/bin/python -m pipeline status --task t-1a2b3c4d --status working
.venv/bin/python -m pipeline status --task t-1a2b3c4d --status done --note "added 4 feeds"
```

The file format is `{state, message, updated_at, tasks: {id: {status, note}}}`; `state` is
`waiting|working|idle|done|error`, task `status` is `working|done|failed|skipped`. Use `skipped` with a
note when a task can't be done (for example a reading list you couldn't verify).

How to do each kind (work priority 1 first; batch URLs into one `discover` call where you can):

| kind | what to do |
|---|---|
| `starter_sources` | `.venv/bin/python -m pipeline discover --suggest` shows starter feeds ranked for this profile. Add the good ones: `… discover --suggest --add` (adds all) or pass chosen URLs to `discover --urls … --add`. |
| `find_feeds`, `section_sources`, `youtube_channels`, `podcast_feeds` | Web-search for where each person/publication publishes, or for 3-6 high-signal sources for the section. Then verify and add: `.venv/bin/python -m pipeline discover --urls URL1 URL2 … --section <id> --add`. `discover` accepts home pages, Substack URLs, YouTube `@handles`/channel URLs, Apple Podcasts URLs, `arxiv:cs.AI`, `nep:ain`; it finds the feed and keeps only ones that parse. Retry a `FAIL` with the site's explicit feed URL. |
| `add_feeds`, `verify_feeds` | Run `discover --urls …` on the listed feeds; `--add` the ones that pass; remove dead ones from `me/sources.yaml`. |
| `resolve_substack` | `.venv/bin/python -m pipeline import_follows --substack <handle>` |
| `import_opml` | `.venv/bin/python -m pipeline import_follows --opml me/imports/subscriptions.opml` |
| `resolve_x_handles` | `.venv/bin/python -m pipeline import_follows --x handle1 handle2 …`, then web-search the rest (bio links to a blog, Substack, YouTube or podcast) and `discover --urls … --add`. X itself is never fetched. |
| `resolve_x_archive` | `.venv/bin/python -m pipeline import_follows --x-archive <file>`. Without `X_BEARER_TOKEN` the archive only has account ids; resolve what you can and say the rest needs a token. |
| `reading_list` | Find the canonical list and check it exists, then write it to `write_to` (`me/backlogs/<id>.yaml`) as a YAML list of `{title, authors, year, url}`, 10-60 rows. That file wins over the profile's `from`, also for non-Substack "archive" sites like paulgraham.com. `archive_top` lists with an empty `from` need nothing: they come from Substack sources. Zotero: ask the person for a key; put it in the environment as `ZOTERO_API_KEY`, never in a file in the repo. |
| `first_run` | Step 4. |

Rules: prefer primary sources and people over aggregators; respect `avoid`; 3-6 sources per section is
enough for day one; don't add paywalled-only feeds unless the person asked for them.

**Check:** `grep -c "url:" me/sources.yaml` is at least 8, and `pipeline tasks` shows no priority-1 task open.

## 4. Build the first page as soon as there are enough sources

Don't wait for every task. Once there are about 8 working feeds:

```bash
.venv/bin/python -m pipeline run              # about 2-5 minutes with the model; under a minute with --no-llm
```

If the person is waiting and the model run is slow, run `--no-llm` first for an instant page, then the
full run. Then tell the person: "Your first page is ready: the onboarding page now shows *See your first
page*, or open http://127.0.0.1:8765/". Mark the `first_run` task done and set `--state done`.
Keep working the remaining tasks, then run `pipeline run` once more so the new sources show today
(otherwise tomorrow's run picks them up).

**Check:** `python3 -c "import json; d=json.load(open('site/public/data.json')); print(d['sample'], len(d['items']))"`
prints `False` and a number above 0.

## 5. Put it online

Ask whether they want it online (Cloudflare, free) or local only.

**Cloudflare** (default):

```bash
npx wrangler login                            # opens a browser; the person signs in
scripts/deploy.sh                             # first run creates the KV namespace and the DR_TOKEN secret
```

`deploy.sh` prints the site URL and a sync token (also saved to `me/dr_token`). Tell the person to open
the URL, then Tune (sliders icon) → Sync feedback → paste the token once. Then add the site to their
profile so the daily run pulls their feedback:

```yaml
# me/profile.yaml
sync: {url: https://daily-reads.<their-subdomain>.workers.dev}
```

The site is **public** unless they protect it; offer the Cloudflare Access recipe in `README.md`.

**Notes:** the reader saves notes to the worker (`/api/notes`), and each daily run exports them as
Markdown, one file per item, to `me/notes/`. Ask whether they keep notes somewhere, such as an Obsidian
vault, and if so point the export there:

```yaml
# me/profile.yaml
notes: {export_dir: ~/Documents/Obsidian/Vault/Reads}   # absolute, ~, or relative to the repo root
```

Then run `.venv/bin/python -m pipeline notes` once to check. Files they edit are never overwritten (a
`… (daily-reads).md` copy is written instead).

**Saved links:** tell the person they can save any page to their Backlog from other tabs or their phone:
Tune → "Save links from anywhere" has a bookmarklet for desktop, the iPhone Shortcut and the Android
install step (details in `README.md`). They arrive through `pipeline sync` in `me/links.jsonl`, and the daily
run turns them into Backlog items.

**Elsewhere:** follow `docs/self-hosting.md` (GitHub Pages, Netlify, any static host, or just
`python -m http.server` in `site/public`). Without the worker, feedback stays in the browser and the person
uses the reader's "Copy events" button; paste what they give you with
`.venv/bin/python -m pipeline feedback --paste FILE`.

**Check:** the site URL loads and shows `sample: false` data (no "This is sample data" banner).

## 6. Schedule the daily run

- **Claude subscription (`claude-cli` runner), macOS:** copy `scripts/com.daily-reads.plist.example` to
  `~/Library/LaunchAgents/com.daily-reads.plist`, replace `/PATH/TO/daily-reads` with the repo's absolute
  path, then `launchctl load ~/Library/LaunchAgents/com.daily-reads.plist`. Test with
  `launchctl start com.daily-reads` and read `me/logs/<today>.log`.
- **Linux (or macOS without launchd):** add the line from `scripts/crontab.example` with `crontab -e`.
- **API runner, no machine on:** copy `scripts/github-action.yml.example` to `.github/workflows/daily.yml`
  in their fork and add the repository secrets listed at its top. Deploy once locally first and commit
  `wrangler.jsonc` with the KV id.
- Local only: `DEPLOY=0 scripts/run_daily.sh` in the schedule.

`scripts/run_daily.sh` does `sync → notes → run → deploy` and keeps the last good page if anything fails.

**Check:** the scheduled job ran once by hand and wrote today's log without errors.

## 7. Later: steering

The person will say things like "more from X", "less crypto", "add this list", or type into the reader's
Tune box.

- **"More from <source/person>":** find the feed and `discover --urls … --section <id> --add`.
- **"More/less of <topic>":** edit `me/profile.yaml` `interests` (`core`, `recent`, `occasional` with
  `bar`/`max_per_week`, `avoid` as a hard filter). Change sections, colours, `per_day` or `fresh_min` the
  same way, or re-open onboarding (`onboarding/serve.py`; answers are kept).
- **Record what you changed** in `steer_log`: `{date, said, change, status: applied}`. The reader shows
  it on the Tune page.
- **Steer box entries** arrive as `steer` events (via `pipeline sync`, or pasted). The next run folds them
  into `steer_log` with `status: pending`, and the models already follow pending entries. When you are
  next asked, turn each pending entry into a real profile edit and set `status: applied` (or `rejected`
  with a reason in `change`). An entry whose `change` starts with `Undo: ` cancels the earlier change.
- **Taste calibration:** the onboarding page's "Tune it" (best/worst picks from real items) writes
  `tuning` to the profile; suggest it if the picks feel off.
- After a change, `.venv/bin/python -m pipeline run --skip-fetch` rebuilds today's page quickly.

## Troubleshooting

- `claude CLI not found … Falling back to --no-llm`: install Claude Code or switch to `runner: api`.
- `budget` messages: the run hit `budget.usd_per_day` and finished the rest without the model.
- A feed fails with 403: the site blocks bots; look for its explicit RSS URL or skip it.
- Onboarding page says "Waiting for your agent": write a `pipeline status` line; the page polls every few seconds.
- See `README.md` → Troubleshooting for more.
