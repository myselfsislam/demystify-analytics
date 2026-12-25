#!/bin/bash
# Reads YouTube, saves the check and publishes it. Started by launchd every 3 hours (see install.sh). No Claude session needed.
# It works in its own copy of this repository, because macOS keeps background jobs out of Downloads. That copy is reset to
# GitHub's version on every run, so it refuses to run in any folder install.sh did not mark.
# YouTube only. Instagram numbers are kept from the last check a Claude session made.
main() {
  export GIT_TERMINAL_PROMPT=0 GIT_HTTP_LOW_SPEED_LIMIT=1000 GIT_HTTP_LOW_SPEED_TIME=60
  cd "$(dirname "$0")/.." || exit 1
  [ -f .git/auto-update-copy ] || { echo "Not the job's own copy. Run job/install.sh."; exit 1; }
  local py=.venv/bin/python out
  echo "--- $(date '+%Y-%m-%d %H:%M %Z')"
  # After the Mac wakes, the network can take a moment.
  local n; for n in 1 2 3 4; do git fetch -q origin main && break; [ "$n" = 4 ] && { echo "GitHub can't be reached. Trying again next time."; exit 1; }; sleep "${RETRY_WAIT:-20}"; done
  git reset -q --hard origin/main || fail "Could not refresh the job's copy."
  out=$("$py" fetch_youtube.py 2>&1) || { echo "$out"; fail "$(echo "$out" | tail -1)"; }
  echo "$out"
  out=$("$py" -m pytest -q 2>&1) || { echo "$out"; fail "Tests failed, so nothing was published."; }
  git add posts.csv channel.csv traffic.csv || fail "Could not prepare the files."
  [ ! -f reach.csv ] || git add reach.csv
  git diff --cached --quiet && { echo "Nothing new."; exit 0; }
  git commit -qm "Check $(date -u '+%Y-%m-%d %H:%M GMT'), automatic" || fail "Could not save the commit."
  git push -q origin HEAD:main || fail "Could not publish to GitHub."
  echo "Published $(git rev-parse --short HEAD)"
}
fail() {
  echo "FAILED: $1"
  [ -n "$NO_NOTIFY" ] || osascript -e 'on run a' -e 'display notification (item 1 of a) with title "Dashboard not updated"' -e 'end run' "$1"
  exit 1
}
main "$@"
exit
