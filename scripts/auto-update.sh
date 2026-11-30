#!/bin/sh
# Pulls the latest RambleBase from GitHub. If anything changed:
#   - rebuilds and restarts the server (the TV reloads itself within ~2 minutes)
#   - if the stick app changed, builds the new APK and installs it on every stick in STICKS
# Run from cron every 10 minutes (see README).
cd "$(dirname "$0")/.." || exit 1

# Only one update at a time (cron and a manual run can otherwise collide).
if [ -z "$RB_LOCKED" ]; then
  RB_LOCKED=1 exec flock -n /tmp/ramblebase-update.lock "$0" "$@" || exit 0
fi

# Pull first, then re-run the freshly pulled copy of this script.
if [ "$1" != "--pulled" ]; then
  git pull -q || { echo "$(date) git pull failed" && exit 1; }
  exec "$0" --pulled
fi

NEW=$(git rev-parse HEAD)
OLD=$(cat .deployed 2>/dev/null)
[ "$NEW" = "$OLD" ] && exit 0

docker compose up -d --build || { echo "$(date) server rebuild failed" && exit 1; }
echo "$(date) server deployed $NEW"

if [ -n "$OLD" ] && ! git diff --quiet "$OLD" "$NEW" -- android/; then
  echo "$(date) stick app changed - building and installing"
  if ! docker compose --profile build run --build --rm apkbuilder; then
    # A broken build won't fix itself by retrying - wait for the next push instead.
    echo "$(date) APK BUILD FAILED for $NEW - not retrying until the next change"
    echo "$NEW" > .deployed
    exit 1
  fi
  docker compose --profile build run --build --rm stickupdate \
    || { echo "$(date) stick install failed (stick off/asleep?) - will retry next run" && exit 1; }
fi

echo "$NEW" > .deployed
