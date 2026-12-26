#!/usr/bin/env bash
# Daily run: pull feedback and notes, export notes, run the pipeline, deploy. Safe to call from launchd, cron or CI.
#
#   scripts/run_daily.sh               fetch -> ... -> build, then scripts/deploy.sh if DEPLOY=1 (default)
#   DEPLOY=0 scripts/run_daily.sh      build only (self-hosting: serve site/public however you like)
#   NO_LLM=1 scripts/run_daily.sh      heuristic run, no model calls
#
# Logs go to me/logs/YYYY-MM-DD.log. Exits non-zero if the pipeline fails; the last good
# site/public/data.json stays in place.
set -euo pipefail
cd "$(dirname "$0")/.."
APP="$PWD"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"   # launchd/cron start with a bare PATH
# Node from nvm (wrangler runs via npx), newest installed version first
for d in $(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -rV); do PATH="$d:$PATH"; break; done
export PATH

PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  for c in "$APP/.venv/bin/python" "$APP/../.venv/bin/python" "$(command -v python3 || true)"; do
    [[ -x "$c" ]] && { PY="$c"; break; }
  done
fi
[[ -n "$PY" ]] || { echo "run_daily: no python found; set PYTHON=" >&2; exit 1; }

mkdir -p me/logs
LOG="me/logs/$(date +%F).log"
exec > >(tee -a "$LOG") 2>&1
echo "== daily-reads $(date -u +%FT%TZ)"

ARGS=()
[[ "${NO_LLM:-0}" == "1" ]] && ARGS+=(--no-llm)

"$PY" -m pipeline sync || echo "sync failed (continuing)"
"$PY" -m pipeline notes || echo "notes export failed (continuing)"
"$PY" -m pipeline run --days "${DAYS:-14}" ${ARGS[@]+"${ARGS[@]}"}

if [[ "${DEPLOY:-1}" == "1" && -x scripts/deploy.sh ]]; then
  scripts/deploy.sh
else
  echo "built site/public/data.json (deploy skipped)"
fi
# keep 30 days of logs
find me/logs -name '*.log' -mtime +30 -delete 2>/dev/null || true
