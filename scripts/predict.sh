#!/usr/bin/env bash
# Make and save new predictions from a machine that Torvik's site serves. GitHub's own daily run
# starts shortly after, records results and publishes the website from this log.
# On Tuesday mornings (UTC) the model relearns first. Prints a short summary; stops on any error.
set -euo pipefail
cd "$(dirname "$0")/.."
git checkout -q -- docs  # reports are written by GitHub's run, never from here
git pull -q --rebase origin main
PY=.venv/bin/python
if ! "$PY" -c "import pipeline, pytest" 2>/dev/null; then
  python3.12 -m venv .venv
  .venv/bin/pip install -q -e ".[dev]"
fi
mkdir -p data/state
LOG=data/state/predict.log
run() { "$PY" -m pipeline "$@" >"$LOG" 2>&1 || { tail -n 25 "$LOG"; exit 1; }; }
save() {  # save "message" paths...
  local message=$1; shift
  git add "$@"
  git diff --cached --quiet && return 0
  git commit -q -m "$message"
  git checkout -q -- .  # drop reports rewritten by this run
  for _ in 1 2 3; do git pull -q --rebase origin main && git push -q origin HEAD:main && return 0; sleep 5; done
  echo "could not push: $message"; exit 1
}
# Rebuilding every season from nothing costs about 300 of the month's 1,000 free data calls.
if [ ! -d data/raw/cbbd ]; then
  used=$("$PY" -c "from pipeline.sources.cbbd import CBBD; print(CBBD().account()['usedCalls'])")
  if [ "$used" -gt 400 ]; then echo "saved data is gone and $used data calls are used"; exit 1; fi
fi
run build
due() {  # Tuesday from 12:00 UTC, once
  [ "$(date -u +%u)" = 2 ] && [ "$(date -u +%H)" -ge 12 ] &&
    ! tail -n 1 model/history.jsonl | grep -q "game-$(date -u +%Y%m%d)"
}
if [ "${1:-}" = "relearn" ] || due; then
  run features
  run train
  "$PY" -m pytest -q >"$LOG" 2>&1 || { tail -n 25 "$LOG"; git checkout -q -- model; exit 1; }
  save "Weekly relearning $(date -u +%F)" model
  tail -n 1 model/history.jsonl
fi
run predict
grep -E "::warning::|listed in|logged|no upcoming" "$LOG" || true
if grep -q "No new predictions" "$LOG"; then exit 1; fi
save "Log predictions $(date -u +%FT%H:%MZ)" predictions
"$PY" -m pipeline budget
