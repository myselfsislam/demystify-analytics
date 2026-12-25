#!/bin/bash
# Sets up the 3-hourly update on this Mac. Safe to run again. To stop it:
#   launchctl bootout gui/$(id -u)/com.demystify.dashboard; rm ~/Library/LaunchAgents/com.demystify.dashboard.plist
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
copy="$HOME/Library/Application Support/demystify-dashboard"
label=com.demystify.dashboard
plist="$HOME/Library/LaunchAgents/$label.plist"
log="$HOME/Library/Logs/demystify-dashboard.log"
if [ ! -d "$copy" ]; then
  git clone -q "$(git -C "$here" remote get-url origin)" "$copy"
  touch "$copy/.git/auto-update-copy"
fi
[ -f "$copy/.git/auto-update-copy" ] || { echo "$copy exists but isn't the job's copy. Look at it first."; exit 1; }
git -C "$copy" config user.name "$(git -C "$here" config user.name)"
git -C "$copy" config user.email "$(git -C "$here" config --local user.email)"
[ -d "$copy/.venv" ] || /opt/homebrew/bin/python3.10 -m venv "$copy/.venv"
"$copy/.venv/bin/python" -m pip install -q -r "$here/requirements.txt" -r "$here/job/requirements.txt"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
rm -f "$plist"
/usr/bin/plutil -create xml1 "$plist"
/usr/bin/plutil -insert Label -string "$label" "$plist"
/usr/bin/plutil -insert ProgramArguments -json '["/bin/bash"]' "$plist"
/usr/bin/plutil -insert ProgramArguments.1 -string "$copy/job/update.sh" "$plist"
/usr/bin/plutil -insert StandardOutPath -string "$log" "$plist"
/usr/bin/plutil -insert StandardErrorPath -string "$log" "$plist"
/usr/bin/plutil -insert StartCalendarInterval -json "[$(for h in 0 3 6 9 12 15 18 21; do printf '%s{"Hour":%s,"Minute":17}' "$([ $h = 0 ] || echo ,)" $h; done)]" "$plist"
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "Installed. Log: $log"
