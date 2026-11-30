#!/bin/sh
# Updates RambleBase to the latest version from GitHub. Run it whenever you like:
#   ./scripts/update.sh
#
# 1. Downloads any changes from GitHub.
# 2. Rebuilds and restarts the server. The TVs reload themselves within about 10 seconds.
# 3. Only if the stick app changed: builds the new app and installs it on every stick in STICKS.
#
# ./scripts/update.sh --force  rebuilds and reinstalls everything even if nothing changed.
cd "$(dirname "$0")/.." || exit 1

OLD=$(git rev-parse HEAD)
echo "Checking GitHub for changes..."
git pull -q || { echo "Couldn't download the changes (see the message above)."; exit 1; }
NEW=$(git rev-parse HEAD)

if [ "$OLD" = "$NEW" ] && [ "$1" != "--force" ]; then
  echo "Already up to date. Nothing to do."
  exit 0
fi

echo "Rebuilding and restarting the server..."
docker compose up -d --build || { echo "The server didn't rebuild (see above)."; exit 1; }

if [ "$1" = "--force" ] || ! git diff --quiet "$OLD" "$NEW" -- android/; then
  echo "The stick app changed. Building it..."
  docker compose --profile build run --build --rm apkbuilder || { echo "The stick app didn't build (see above)."; exit 1; }
  echo "Installing it on your sticks..."
  docker compose --profile build run --build --rm stickupdate || { echo "Some sticks didn't update (see above)."; exit 1; }
fi

echo "All done."
