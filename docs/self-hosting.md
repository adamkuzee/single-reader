# Self-hosting daily-reads

The site is plain static files in `site/public/`: the reader (`index.html`), onboarding (`start/`),
`palette.css`, `logos/` and the generated `data.json`. There is no build step. A small optional
Cloudflare Worker (`site/worker/index.js`) adds `/api` so the reader can send your feedback back to the
pipeline. Without it the reader runs in **static mode**: feedback stays in the browser, and you copy it
out from Tune → Sync feedback.

So you need to decide two things:

1. **Where the page is served:** Cloudflare Workers (with or without the API), or any static host.
2. **Where the pipeline runs:** your own machine (Claude subscription) or a GitHub Action (API key).

---

## Cloudflare Workers

Free plan is enough. Needs Node 18+.

### The easy way

```bash
npx wrangler login
scripts/deploy.sh               # or: scripts/deploy.sh --dry-run  to check without uploading
```

On first run `deploy.sh`:

1. falls back to `examples/data.json` if there is no `site/public/data.json`;
2. creates the KV namespace `DR_KV` and writes its id into `wrangler.jsonc` (the id is not a secret; commit
   it if you deploy from CI). To keep the id out of git, copy `wrangler.jsonc` to `me/wrangler.jsonc` first
   and prefix its `main` and `assets.directory` paths with `../`; `deploy.sh` uses that file when it exists
   (or any file named in `WRANGLER_CONFIG`);
3. generates a `DR_TOKEN` secret, stores it on the worker, prints it once and saves it to `me/dr_token`;
4. deploys. The site is at `https://daily-reads.<your-subdomain>.workers.dev`.

Later runs only deploy. Paste the token once into the reader (Tune → Sync feedback). Then point the
pipeline at the site:

```yaml
# me/profile.yaml
sync: {url: https://daily-reads.<your-subdomain>.workers.dev}
```

`python -m pipeline sync` (run by `scripts/run_daily.sh`) reads the token from `DR_TOKEN`,
`DAILY_READS_TOKEN` or `me/dr_token`.

### By hand

```bash
npx wrangler kv namespace create DR_KV          # copy the id into wrangler.jsonc (replace REPLACE_WITH_KV_NAMESPACE_ID)
npx wrangler deploy                             # the worker must exist before it can hold a secret
npx wrangler secret put DR_TOKEN                # paste a long random string, e.g. python3 -c 'import secrets; print(secrets.token_urlsafe(24))'
npx wrangler deploy
curl https://daily-reads.<sub>.workers.dev/api/health   # {"ok":true,"service":"daily-reads",...,"auth":true}
```

To rename the worker, change `"name"` in `wrangler.jsonc`. To use your own domain, add it under
**Workers & Pages → daily-reads → Settings → Domains & Routes**.

Optional: keep events in D1 instead of KV. Run `npx wrangler d1 create daily-reads` and uncomment the
`d1_databases` block in `wrangler.jsonc`.

### Static assets only (no worker code)

To skip the API, delete `"main"`, `"assets.binding"`, `"run_worker_first"` and `kv_namespaces` from
`wrangler.jsonc`, then `npx wrangler deploy`. Wrangler refuses an assets binding without `main`. Cloudflare then serves `site/public` as is. The reader notices there is no
`/api/health` and switches to static mode.

### Keep it private: Cloudflare Access

The pages are public by default. To restrict them to you:

1. **Workers & Pages → daily-reads → Settings → Domains & Routes → workers.dev → Enable Cloudflare
   Access.** On a custom domain, go to **Zero Trust → Access → Applications → Add an application →
   Self-hosted** with your hostname instead.
2. Add a policy: **Allow** → Include → **Emails** → your address. You log in with an emailed one-time code.
3. Add a second application for the same host with path **`api/*`** and a **Bypass** policy (Include:
   Everyone). The worker checks `DR_TOKEN` itself, and this lets `pipeline sync` reach the API from
   scripts.

---

## Plain static hosting (no worker)

Everything below serves `site/public/` as is. The reader runs in static mode, so feedback goes back by
copying: Tune → Sync feedback → **Copy events**, then give it to your agent or run
`python -m pipeline feedback --paste events.jsonl`.

These hosts are public. Your `data.json` shows your picks and your interests. Use a private host, or one
with access control, if that matters to you.

**Local only.** The page works from your machine and needs no hosting:

```bash
cd site/public && python3 -m http.server 8000      # http://localhost:8000
```

(`onboarding/serve.py` also serves the reader at `/`.) Opening `index.html` as a `file://` doesn't
work, because browsers block it from fetching `data.json`.

**Any web server** (nginx, Caddy, Apache, S3 + CloudFront): copy the folder after each run.

```bash
rsync -a --delete site/public/ user@host:/var/www/daily-reads/
```

Serve `data.json` with `Cache-Control: no-cache` so the page updates daily.

**Netlify:** `npx netlify-cli deploy --prod --dir site/public` (first run links a site), or drag the
`site/public` folder onto app.netlify.com/drop.

**GitHub Pages:** don't commit your `data.json` to a public repo. Have a workflow publish the built folder
as a Pages artifact instead. In the GitHub Action below, replace the deploy step with:

```yaml
      - run: DEPLOY=0 bash scripts/run_daily.sh
      - uses: actions/upload-pages-artifact@v3
        with: {path: site/public}
      - uses: actions/deploy-pages@v4
```

Then add `permissions: {pages: write, id-token: write}` and `environment: github-pages` to the job, and
set **Settings → Pages → Source** to **GitHub Actions**. Pages sites are public, even from a private
repo, on most plans.

To run `scripts/run_daily.sh` without Cloudflare, set `DEPLOY=0` and then copy `site/public` however you
like.

---

## Where the pipeline runs

### Your own machine (default: your Claude subscription)

The `claude-cli` runner calls `claude -p` and uses your Claude Code login, so it has to run where you
are logged in.

- **macOS (launchd):** `scripts/com.daily-reads.plist.example`. Replace `/PATH/TO/daily-reads` with the
  repo path, copy it to `~/Library/LaunchAgents/com.daily-reads.plist`, then run
  `launchctl load ~/Library/LaunchAgents/com.daily-reads.plist`. If the Mac is asleep at 06:30, the job
  runs when it wakes.
- **Linux/macOS (cron):** the line in `scripts/crontab.example`, added with `crontab -e`.
- Logs: `me/logs/YYYY-MM-DD.log` (kept for 30 days). If a run fails, the last good `data.json` stays.

`run_daily.sh` takes `DEPLOY=0` (build only), `NO_LLM=1` (no model) and `DAYS=14`.

### GitHub Action (Anthropic API key)

Use this when no machine of yours is on in the morning. Copy `scripts/github-action.yml.example` to
`.github/workflows/daily.yml` and add these repository secrets:

| secret | value |
|---|---|
| `PROFILE_YAML` | the contents of `me/profile.yaml` |
| `SOURCES_YAML` | the contents of `me/sources.yaml` |
| `ANTHROPIC_API_KEY` | your API key (the workflow sets `DAILY_READS_RUNNER=api`) |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | a token with "Edit Cloudflare Workers" permission |
| `DR_TOKEN`, `DAILY_READS_URL` | optional: pull feedback from the worker |

Run `scripts/deploy.sh` once locally first and commit `wrangler.jsonc` with its KV id. Otherwise every CI
run would try to create a new namespace. Caches persist between runs through `actions/cache`. When you
change your profile, update the `PROFILE_YAML` secret. Steering notes the run folds in stay in that run's
cache, so apply them to the secret now and then.

Costs on the API runner are about the same as the subscription estimate (around $0.20–0.25 a day), and
`budget.usd_per_day` caps them.

---

## Updating

```bash
git pull                                  # me/ is untouched; your data.json is skip-worktree
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q pipeline/tests   # optional
scripts/deploy.sh                         # ship the new reader
```

If `git pull` complains about `site/public/data.json`, the upstream sample changed. Run
`git update-index --no-skip-worktree site/public/data.json && git stash && git pull && git stash pop`,
then mark it skip-worktree again. Your next run rewrites the file anyway.

If you changed `wrangler.jsonc` (the KV id) and upstream changed it too, keep your id.

## Backing up `me/`

`me/` is the only state: profile, sources, feedback, the items seen so far, caches and `dr_token`.
Everything else can be rebuilt.

```bash
tar czf daily-reads-me-$(date +%F).tgz me/      # copy somewhere safe; it contains your token
```

To restore, unpack it into a fresh clone and run `pipeline run`. The essentials are `profile.yaml`,
`sources.yaml`, `feedback.jsonl`, `backlogs/` and `dr_token`. `cache/` and `items.jsonl` just make the
next run faster and cheaper. Keep the backup private.
