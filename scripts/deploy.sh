#!/usr/bin/env bash
# Deploy the site (and its small /api worker) to Cloudflare Workers.
#
#   scripts/deploy.sh            deploy; on first run also create the KV namespace and DR_TOKEN
#   scripts/deploy.sh --dry-run  build and check everything, upload nothing
#
# Needs Node 18+ (wrangler runs through npx) and a Cloudflare login (`npx wrangler login`,
# or CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID in the environment for CI).
# Self-hosting without Cloudflare: copy site/public to any static host; the reader works without /api.
set -euo pipefail

cd "$(dirname "$0")/.."
APP="$PWD"
# Config: $WRANGLER_CONFIG, else me/wrangler.jsonc (a gitignored copy that keeps your KV id out of the
# repo; paths in it are relative to me/), else the tracked wrangler.jsonc.
CONF="${WRANGLER_CONFIG:-}"
if [[ -z "$CONF" ]]; then
  if [[ -f "$APP/me/wrangler.jsonc" ]]; then CONF="$APP/me/wrangler.jsonc"; else CONF="$APP/wrangler.jsonc"; fi
fi
WR=(npx --yes wrangler@4)
DRY=0
[[ "${1:-}" == "--dry-run" ]] && DRY=1

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf 'deploy: %s\n' "$*" >&2; exit 1; }

command -v npx >/dev/null || die "npx not found. Install Node.js 18+ first."

# 1. Something to show. The pipeline writes site/public/data.json; fall back to the sample.
if [[ ! -s site/public/data.json ]]; then
  if [[ -s examples/data.json ]]; then
    say "No site/public/data.json yet: using examples/data.json (sample)."
    cp examples/data.json site/public/data.json
  else
    die "site/public/data.json is missing. Run: python -m pipeline run"
  fi
fi
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert isinstance(d.get("items"), list)' site/public/data.json \
  || die "site/public/data.json is not valid (needs an items list)."

if [[ $DRY == 1 ]]; then
  say "Dry run: bundling without uploading."
  "${WR[@]}" deploy --dry-run --config "$CONF"
  exit 0
fi

# 2. Logged in?
"${WR[@]}" whoami >/dev/null 2>&1 || die "Not logged in to Cloudflare. Run: npx wrangler login"

# 3. KV namespace for /api (feedback events and profile sync), created once.
if grep -q 'REPLACE_WITH_KV_NAMESPACE_ID' "$CONF"; then
  say "Creating the DR_KV namespace (first deploy only)…"
  out="$("${WR[@]}" kv namespace create DR_KV --config "$CONF" 2>&1)" || { echo "$out"; die "could not create the KV namespace"; }
  id="$(printf '%s' "$out" | grep -oE '[0-9a-f]{32}' | head -1)"
  [[ -n "$id" ]] || { echo "$out"; die "could not read the new namespace id; put it in wrangler.jsonc by hand"; }
  python3 - "$CONF" "$id" <<'PY'
import sys, pathlib
p = pathlib.Path(sys.argv[1]); p.write_text(p.read_text().replace("REPLACE_WITH_KV_NAMESPACE_ID", sys.argv[2]))
PY
  say "KV namespace $id written to wrangler.jsonc."
fi

# 4. DR_TOKEN secret protects /api. Generate one on first deploy and show it once.
NEW_TOKEN=""
if ! "${WR[@]}" secret list --config "$CONF" 2>/dev/null | grep -q 'DR_TOKEN'; then
  NEW_TOKEN="${DR_TOKEN:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')}"
  # The worker must exist before a secret can be attached to it.
  "${WR[@]}" deploy --config "$CONF" >/dev/null
  printf '%s' "$NEW_TOKEN" | "${WR[@]}" secret put DR_TOKEN --config "$CONF" >/dev/null
  mkdir -p me && (umask 077 && printf '%s\n' "$NEW_TOKEN" > me/dr_token)
fi

# 5. Deploy.
say "Deploying…"
"${WR[@]}" deploy --config "$CONF"

if [[ -n "$NEW_TOKEN" ]]; then
  say ""
  say "Sync token (also saved to me/dr_token, which is gitignored):"
  echo "  $NEW_TOKEN"
  echo "Paste it once into the reader: Tune (sliders icon) > Sync feedback."
  echo "The pipeline reads it from me/dr_token or the DR_TOKEN environment variable."
fi
