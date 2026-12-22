#!/bin/zsh
# Asks GitHub to refresh the Cirqa data: pushes a small commit that touches
# trigger/last.txt, which starts the "Update Cirqa data" workflow.
# Run hourly by launchd (~/Library/LaunchAgents/com.cirqa.refresh.plist).
# Only a spare since 2026-12-22: the timer on GitHub (.github/workflows/timer.yml)
# starts the updates, and this steps in when none has run for 75 minutes.
# Works in its own bare clone, so it never touches the project folder.
# FORCE=1 skips the time-of-day and "already fresh" checks.
set -u
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/cirqa_deploy -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20"
export GIT_AUTHOR_NAME=cirqa-mac GIT_AUTHOR_EMAIL=cirqa-mac@users.noreply.github.com
export GIT_COMMITTER_NAME=$GIT_AUTHOR_NAME GIT_COMMITTER_EMAIL=$GIT_AUTHOR_EMAIL

base="$HOME/Library/Application Support/Cirqa"
repo="$base/repo.git"
log="$base/refresh.log"
mkdir -p "$base"
say() { print -r -- "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$log"; }
[[ -f $log ]] && (( $(stat -f %z "$log") > 200000 )) && tail -n 500 "$log" > "$log.new" && mv "$log.new" "$log"

# Refresh from 09:00 to 02:59; the hours in between are quiet.
hour=$(date +%-H)
if [[ -z ${FORCE:-} ]] && (( hour >= 3 && hour < 9 )); then say "skip: night"; exit 0; fi

# Right after the Mac wakes up the network may need a moment.
for i in {1..10}; do
  curl -s -o /dev/null --max-time 10 https://api.github.com/zen && break
  (( i == 10 )) && { say "fail: no network"; exit 1; }
  sleep 30
done

# Skip when an update (from the GitHub timer, its schedule or a push) started recently.
if [[ -z ${FORCE:-} ]]; then
  last=$(curl -s --max-time 20 "https://api.github.com/repos/vikanik95100/cirqa/actions/workflows/update.yml/runs?per_page=1" \
    | sed -n 's/.*"created_at": *"\([0-9TZ:-]*\)".*/\1/p' | head -1)
  if [[ -n $last ]]; then
    age=$(( ($(date +%s) - $(date -j -u -f %Y-%m-%dT%H:%M:%SZ "$last" +%s)) / 60 ))
    (( age < 75 )) && { say "skip: last run $age min ago"; exit 0; }
  fi
fi

[[ -d $repo ]] || git init -q --bare "$repo"
export GIT_DIR="$repo" GIT_INDEX_FILE="$base/index"
url=git@github.com:vikanik95100/cirqa.git
for i in 1 2 3; do
  rm -f "$GIT_INDEX_FILE"
  if err=$( { git fetch -q "$url" main \
      && git read-tree FETCH_HEAD \
      && blob=$(date -u +%Y-%m-%dT%H:%M:%SZ | git hash-object -w --stdin) \
      && git update-index --add --cacheinfo "100644,$blob,trigger/last.txt" \
      && tree=$(git write-tree) \
      && commit=$(git commit-tree "$tree" -p FETCH_HEAD -m "Hourly refresh from Mac") \
      && git push -q "$url" "${commit}:refs/heads/main" } 2>&1 ); then
    say "ok: refresh requested"; exit 0
  fi
  say "try $i failed: ${err//$'\n'/ | }"
  sleep 20
done
exit 1
