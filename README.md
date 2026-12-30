# Single Reader

Check one source for all the content you want to see from across the internet: papers, blogs, Substacks, news,
YouTube videos and podcasts, with a daily brief and recommendations based on exactly what you're looking for.

(It used to be called daily-reads, and some file, tag and server names still use that.)

A small reading page that gives you a few things worth your time every day: papers, research-org reports,
Substacks and blogs, and optionally news, YouTube and podcasts. Claude picks them against a taste profile
you set up in about five minutes. Your backlog sits next to them: classic essays from writers you follow,
plus reading lists you choose.

![The reader on a laptop: a dashboard of colour-coded sections above one column per section](docs/img/reader.png)

<img src="docs/img/reader-phone.png" alt="The reader on a phone: a colour-coded list under a small dashboard" width="260">

- **Plain cards.** A short headline, a two-line summary and one line on why it's here. There's a 1–10
  score for how strong the pick is, and paper badges show the field (arXiv `econ.GN`, NBER `LS·EFG`,
  RePEc `NEP-AIN`) instead of a generic logo.
- **Colour-coded sections.** On a laptop each section is its own column; on a phone you get one list.
  Hover or hold a card to peek at it, and click to open it in a reader pane (a bottom sheet on phones).
- **Fresh and old together.** At least `fresh_min` of each day's picks come from the last 7 days. "Mixed"
  sections let older gems fill quiet days.
- **It learns.** Open, save, skip and "more like this" all count. You can also type "more on compute
  supply chains" into the Tune box.

## Quickstart: point your agent at this repo

1. **Clone** the repo and open it in Claude Code (or any coding agent):
   ```bash
   git clone https://github.com/<you>/single-reader && cd single-reader && claude
   ```
2. **Say:** "Set this up for me." The agent follows [`AGENTS.md`](AGENTS.md). It installs everything,
   starts the onboarding page and gives you a link (`http://127.0.0.1:8765/start/`).
3. **Answer six short questions** (about 5 minutes). While you answer, the agent searches for feeds,
   checks them and adds them. Your first page is usually ready a few minutes after you finish. The
   onboarding page then shows **See your first page**.

After that the agent can put the page online (Cloudflare, free) and schedule a fresh page every morning.

Without an agent, you can run the same steps by hand:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python onboarding/serve.py                 # answer at http://127.0.0.1:8765/start/
.venv/bin/python -m pipeline discover --suggest --add   # starter feeds that fit your answers
.venv/bin/python -m pipeline run                     # writes site/public/data.json
# open http://127.0.0.1:8765/ (served by onboarding/serve.py), or: cd site/public && python3 -m http.server
```

## How it works

```
fetch → enrich → triage → judge → cards → build → (deploy)
```

| stage | what it does | model |
|---|---|---|
| `fetch` | Reads your feeds (RSS/Atom, Substack, arXiv API, NBER, RePEc NEP, YouTube, podcasts) for the last 14 days, plus backlog archives. | none |
| `enrich` | Adds outside signals: OpenAlex citations, Substack reactions, links from curator feeds, the arXiv category, NBER programmes, logos. | none |
| `triage` | A TF-IDF prefilter, then a cheap model scores how well every candidate fits your profile. | Haiku |
| `judge` | A stronger model scores the shortlist (1–10, relative to the day's batch) and picks Today, keeping per-section quotas and `fresh_min`. | Sonnet |
| `cards` | Reads the full text for shown items only and writes headline, summary and "why". | Sonnet |
| `links` | For links you saved from anywhere: looks each page up once, picks a section if you didn't, writes a card. | Haiku, Sonnet |
| `build` | Writes `site/public/data.json` and copies the logos it needs. | none |

**Cost.** Through your Claude subscription (the `claude -p` CLI, the default), a typical day costs about
**$0.30–0.40** of usage with Sonnet (measured: $0.33 and $0.41 on two real runs over ~45 sources). The hard cap is `budget.usd_per_day` (default **$0.50**). A run that
would pass it finishes the remaining steps without the model. The Anthropic API runner (`budget.runner:
api` plus `ANTHROPIC_API_KEY`) costs about the same. Spend is logged in `me/cache/costs.json`.

**No model at all.** `python -m pipeline run --no-llm` (or no `claude` CLI and no API key) still works.
It ranks with TF-IDF and the outside signals, and it uses feed summaries. The page is rougher but useful.

Each daily run (`scripts/run_daily.sh`) does `sync` (pulls feedback, notes and saved links from the site), then `notes`,
then `run`, then `deploy`.

**Where your notes go.** Notes you type in the reader's item pane are saved in the browser as you type.
With the Worker they also go to your site's `/api/notes` (behind your `DR_TOKEN`), so they show up on every
device you've given the token. Each daily run pulls them into `me/notes.jsonl`, counts each one as a strong
"more like this", and exports each as a Markdown file with frontmatter (title, link, source, authors, date,
score, `tags: [daily-reads]`) and the item's summary. The files go to `me/notes/`, or to any folder you set as
`notes: {export_dir: ~/path/to/your/Obsidian/vault/Reads}` in `me/profile.yaml`. Run
`python -m pipeline notes` to export now. If you edit an exported file, the export won't overwrite it; it
writes a `… (daily-reads).md` copy next to it instead. Without the Worker, notes leave the browser with the
reader's Sync link, like the rest of your feedback.

**Ratings.** Each item's pane has up to three 1-10 scales (by default *Worth my time*, *On my interests* and
*Well done*); rate any or none, and tap a score again to clear it. Every rating is kept in `me/ratings.jsonl`
with the item's source, section, topic and the judge's own score, so there is data to fit your taste on later.
For now ratings barely move the picks: `ratings: {weight: 0.25}` in `me/profile.yaml` lets the first scale
reorder and tip the liked and skipped examples, and a rating by itself never creates one. Set `weight: 0` to
only collect, raise it towards 1 when you want ratings to count like "More like this" and "Not for me", and
change the scales with `ratings: {scales: [{id, label}, …]}`.

**Why you liked it.** After "More like this" or "Not for me", the pane asks what about it: tap any of
Topic, Method or data, Author, Source, The writing, and add a line in your own words. The daily picker is shown
that reason next to the item, along with your 1-10 ratings of it, so it looks for the thing you named and not
just similar-sounding titles.

**Reading log.** "Read original" starts a timer. When you come back to the tab, a bar shows the minutes and
asks whether it was a *light skim* or a *deep skim* (adjust the minutes, or dismiss it); the pane's Reading log
buttons add a sitting by hand. Tune → Reading then shows, week by week, how many abstracts you opened and how
many light and deep skims you logged, the hours, and the papers/field split, next to targets derived from
`reading: {hours: 6}` in `me/profile.yaml`. Once items are four weeks old it also shows what share went on to a
skim, a deep skim, and a repeat deep skim.

**Add to Zotero.** With the Worker, each item's pane gets an *Add to Zotero* button once the worker has a
Zotero key: make one with write access at zotero.org/settings/keys, then run
`npx wrangler secret put ZOTERO_API_KEY` and deploy. The button files the item in your library (title, authors,
date, link, a DOI for arXiv, NBER and doi.org links, and the tag `single-reader`) and then becomes *In Zotero*,
which opens it in the Zotero app. No PDF is attached: in Zotero, right-click the item → *Find Full Text*. Set
the variable `ZOTERO_COLLECTION` to a collection key to file new items there. Adding counts as a like.

## Save links from anywhere

Saw something worth reading somewhere else? Send it to **Backlog → Saved**. It needs the Cloudflare Worker
(the saved list lives on your site, behind your `DR_TOKEN`), and each browser asks for the token once (the
same one as Tune → Sync feedback; the reader and the save page share it). Saving takes one tap; the save
page then offers an optional section and note. The next daily run looks the page up (title, description,
authors; arXiv and DOI links get the real paper details), picks a section if you didn't (cheap model, or a
keyword match with `--no-llm`), writes a short card within the budget cap, and treats the save as a strong
"more like this". The same steps, with your own site address filled in, are on the reader's Tune page.

- **Desktop (any browser):** open Tune, drag **Save to Single Reader** to your bookmarks bar, then click it
  on any page. A small window opens and saves the page.
- **Android:** in Chrome, open your site, menu → **Add to Home screen** (or **Install app**). Single Reader
  then shows up in the share sheet; share any page to it.
- **iPhone, with a Shortcut** (Safari can't be a share target, but a shortcut can):
  1. Open the **Shortcuts** app, tap **+**.
  2. Tap the shortcut's name → **Details** (the ⓘ) → turn on **Show in Share Sheet**. At the top, the
     shortcut now says **Receive Any input from Share Sheet**; tap **Any** and leave only **URLs** and
     **Safari web pages** on.
  3. Add the action **URL Encode** (it encodes *Shortcut Input*).
  4. Add the action **Text** and type `https://<your-site>/save/?url=`, then insert the **URL Encoded Text**
     variable right after it (no space).
  5. Add the action **Open URLs** (it opens the *Text*). Name the shortcut "Save to Single Reader".
  6. In Safari (or any app), tap **Share** → **Save to Single Reader**. It opens the save page in Safari; the
     first time, paste your token there.
- **iPhone, with a bookmark:** on Tune, tap **copy the bookmarklet**. In Safari, bookmark any page, then
  open Bookmarks → Edit → that bookmark, and replace its address with what you copied. To save a page, open
  Bookmarks and tap it.
- **By hand:** paste a link into **Add a link** in Backlog → Saved, or open `https://<your-site>/save/`.

Remove a link with its ✕ (it's gone on every device). Clicking a saved link opens the page itself in a new tab.

## Onboarding and "Tune it"

The onboarding app (`site/public/start/`, served locally by `onboarding/serve.py`) asks:

1. **Reader type.** Researcher, field follower, news follower, deep reader, builder, policy watcher or
   curious generalist. You can blend two. This sets the defaults.
2. **Interests.** Core, occasional (only when exceptional, at most N a week) and things to avoid (a hard
   filter).
3. **Media.** Papers, research-org posts, Substacks, blogs, news, YouTube, podcasts.
4. **People and sources you like.** Names, URLs or feeds. You can also import your Substack
   subscriptions (public profile), X follows (handles or your archive's `following.js`) or an OPML file.
5. **Your page.** Sections, their colours, how many per day, and how new things should be.
6. **Backlog.** Classic essays from your writers, well-known reading lists and a Zotero collection.

After every step it writes `me/profile.yaml` and queues search tasks for your agent
(`me/agent_tasks.jsonl`). It shows the agent's progress live.

**Tune it** is an optional preference check of about two minutes. It shows you four real items at a
time; you mark the best one and the worst one (best–worst scaling). Ten rounds rank items more reliably
than star ratings. The answers go into `profile.tuning`, and triage uses them as examples. In the reader,
the **Tune** page (sliders icon) takes plain-language steering ("less crypto", "more from Construction
Physics"). It shows the change it will make and keeps a history you can undo.

## Media and sources

| medium | source types | notes |
|---|---|---|
| Papers | `arxiv_api`, `nber`, `repec_nep`, RSS | arXiv via the API by category (and an optional query); NBER programmes read from paper pages |
| Research orgs, blogs, news | `rss`, `atom` | full text via trafilatura for shown items |
| Substack | `substack` | reactions as a signal; archive top posts feed the Classics backlog |
| YouTube | `youtube` | `https://www.youtube.com/feeds/videos.xml?channel_id=…`; thumbnails and durations |
| Podcasts | `podcast` | show notes as the summary, or the transcript when the feed links one |

Add a source by hand. `discover` finds the feed and checks it:

```bash
.venv/bin/python -m pipeline discover --urls https://simonwillison.net https://www.youtube.com/@3blue1brown \
    arxiv:cs.CY nep:lab https://podcasts.apple.com/us/podcast/…/id123 --section writing --add
```

Or edit `me/sources.yaml` directly. It uses groups of `{name, url, type, section, note}`;
`config/sources.example.yaml` shows every type. The `curators` group isn't shown; its outbound links count
as a signal. Imports: `python -m pipeline import_follows --substack <handle> | --opml FILE | --x a b c |
--x-archive following.js`.

## Privacy

- Everything about you lives in **`me/`**: profile, sources, fetched items, feedback, caches, tokens and
  logs. It is gitignored. Back it up (see [self-hosting](docs/self-hosting.md#backing-up-me)).
- `site/public/data.json` in the repo is a public sample (`"sample": true`). After your first run it holds
  your picks and interests. `AGENTS.md` runs `git update-index --skip-worktree site/public/data.json`, so
  it doesn't get committed by accident.
- Requests to feeds and APIs use a generic user agent. Nothing about you is sent except to the model runner
  you chose.
- **The deployed site is public** unless you protect it. Anyone with the URL can see your picks and your
  "Tuned to" interests. The feedback API needs your `DR_TOKEN`; the pages don't.

**Protect it with Cloudflare Access (free for up to 50 users):**

1. Cloudflare dashboard → **Workers & Pages** → `daily-reads` → **Settings** → **Domains & Routes**. Next to
   `workers.dev`, choose **Enable Cloudflare Access** (or, on a custom domain, **Zero Trust → Access →
   Applications → Add → Self-hosted** for your hostname).
2. Add a policy: **Allow**, **Emails** = your address. You sign in with a one-time code sent by email.
3. Add a second Access application for the path **`/api/*`** with a **Bypass** policy (Everyone). The API
   already checks your token, and this lets `pipeline sync` reach it from your machine or CI.

## Self-hosting

Cloudflare is the default, but the site is plain static files. Any static host works, and the feedback
worker is optional. See **[docs/self-hosting.md](docs/self-hosting.md)** for Cloudflare in detail, GitHub
Pages, Netlify, your own server and a local-only setup. It also covers running the pipeline on your
machine or in a GitHub Action, updating, and backing up `me/`.

## Troubleshooting

| symptom | fix |
|---|---|
| Page says "This is sample data" | No real run yet: `python -m pipeline run`. On a host, redeploy after the run. |
| "No reads yet" / can't load `data.json` | Serve the folder (`cd site/public && python3 -m http.server`); browsers block `file://` fetches. |
| `claude CLI not found … Falling back to --no-llm` | Install Claude Code, or set `budget.runner: api` and `ANTHROPIC_API_KEY` (and `pip install anthropic`). |
| Run stops using the model halfway | It hit `budget.usd_per_day`. Raise it, or lower `--top` / `--shortlist`. |
| A feed fails with 403 or parses empty | The site blocks bots or has no feed. Give `discover` the explicit feed URL, or skip it. |
| Onboarding shows "Waiting for your agent" | Your agent isn't running the task loop. Ask it to follow AGENTS.md step 3. |
| Reader's Sync says "Needs your token" | Paste the token from `me/dr_token` (Tune → Sync feedback). |
| `pipeline sync` gets 401 or 403 | Wrong token, or Cloudflare Access is blocking `/api/*` (add the Bypass rule above). |
| Nothing from the last week shows up | Raise `fresh_min`, or check `me/logs/` for feeds that stopped updating. |
| launchd job doesn't run | `launchctl list \| grep daily-reads`; check `/tmp/daily-reads.err`; use absolute paths in the plist. |

## Limitations

- **X:** follows import only from handles you list or your archive's `following.js`. Resolving archive
  account ids to names needs an X API bearer token (`X_BEARER_TOKEN`). X posts themselves are never fetched.
- **Substack** subscriptions import only if your profile lists them publicly.
- Paywalled pieces are summarised from the feed or abstract (`summary_basis` says which).
- The `claude-cli` runner needs a machine that is on at the scheduled time. Use the GitHub Action with an
  API key if yours isn't.
- One person per deployment. There are no accounts.

## Repo layout

```
AGENTS.md            what your coding agent follows ("set this up for me")
SPEC.md              data contracts between pipeline, reader and onboarding
config/              personas.yaml, profile.example.yaml, sources.example.yaml
examples/data.json   public sample page
pipeline/            python -m pipeline (fetch, enrich, triage, judge, cards, build, discover, import_follows, sync, feedback, notes)
onboarding/serve.py  local onboarding server (writes me/)
site/public/         the reader (index.html), save page (save/), onboarding (start/), manifest, palette.css, logos/, data.json
site/worker/         optional Cloudflare Worker for /api (feedback events, notes, saved links, profile sync)
scripts/             run_daily.sh, deploy.sh, launchd/cron/GitHub Action examples
docs/                self-hosting guide, screenshots
me/                  (gitignored) everything personal
```

## Licence

MIT. See [LICENSE](LICENSE).
