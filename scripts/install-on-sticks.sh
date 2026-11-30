#!/bin/sh
# Installs apk/ramblebase.apk on every stick in $STICKS, tells each stick where this server is,
# and makes sure RambleBase keeps the Home button.
ADB=/opt/android-sdk/platform-tools/adb
SVC=com.theramblingtech.ramblebase/com.theramblingtech.ramblebase.RambleService
if [ -z "$STICKS" ]; then echo "No STICKS set in .env - skipping stick install" && exit 0; fi
[ -f /out/ramblebase.apk ] || { echo "No APK in apk/ - build it first" && exit 1; }

# This server's address as the stick sees it. Set SERVER_URL in .env to choose it yourself;
# otherwise use this machine's address on the same network as the stick (same first three numbers).
server_for() {
  if [ -n "$SERVER_URL" ]; then echo "$SERVER_URL"; return; fi
  net=$(echo "$1" | cut -d. -f1-3)
  ip=$(hostname -I 2>/dev/null | tr ' ' '\n' | grep "^$net\." | head -n 1)
  [ -n "$ip" ] && echo "http://$ip:8088/"
}

# The version inside the APK, so sticks that already have it are left alone (no restart mid-show).
AAPT=$(ls /opt/android-sdk/build-tools/*/aapt 2>/dev/null | tail -n 1)
APKVER=$([ -n "$AAPT" ] && $AAPT dump badging /out/ramblebase.apk 2>/dev/null | sed -n "s/.*versionCode='\([0-9]*\)'.*/\1/p")

STATUS=0
for s in $(echo "$STICKS" | tr ',' ' '); do
  t="$s:5555"
  url=$(server_for "$s")
  if [ -z "$url" ]; then
    echo "$(date) SKIPPED stick $s: couldn't work out this server's address for it. Add SERVER_URL=http://<this-server-ip>:8088/ to .env"
    STATUS=1
    continue
  fi
  $ADB connect "$t" >/dev/null 2>&1
  CUR=$($ADB -s "$t" shell dumpsys package com.theramblingtech.ramblebase 2>/dev/null | sed -n 's/.*versionCode=\([0-9]*\).*/\1/p' | head -n 1)
  if [ -n "$APKVER" ] && [ "$CUR" = "$APKVER" ]; then
    # Already up to date: just make sure it still has the Home button and the screen timers.
    if $ADB -s "$t" shell settings put secure enabled_accessibility_services "$SVC" \
       && $ADB -s "$t" shell settings put secure accessibility_enabled 1 \
       && $ADB -s "$t" shell settings put system screen_off_timeout 2147460000 \
       && $ADB -s "$t" shell settings put secure screensaver_enabled 0; then
      echo "$(date) stick $s already has version $APKVER - checked its settings"
    else
      echo "$(date) FAILED to reach stick $s (is it on? did you approve this server on the TV?)"
      STATUS=1
    fi
    continue
  fi
  # Amazon's screensaver would cover the standby screen. Fine if it's already off or can't be switched off.
  $ADB -s "$t" shell pm disable-user --user 0 com.amazon.ftv.screensaver >/dev/null 2>&1
  if $ADB -s "$t" install -r /out/ramblebase.apk \
     && $ADB -s "$t" shell pm grant com.theramblingtech.ramblebase android.permission.WRITE_SECURE_SETTINGS \
     && $ADB -s "$t" shell settings put secure enabled_accessibility_services "$SVC" \
     && $ADB -s "$t" shell settings put secure accessibility_enabled 1 \
     && $ADB -s "$t" shell settings put system screen_off_timeout 2147460000 \
     && $ADB -s "$t" shell settings put secure screensaver_enabled 0 \
     && $ADB -s "$t" shell am start -n com.theramblingtech.ramblebase/.MainActivity --es server "$url" >/dev/null; then
    echo "$(date) updated stick $s (server $url)"
  else
    echo "$(date) FAILED to update stick $s (is it on? did you approve this server on the TV?)"
    STATUS=1
  fi
done
$ADB disconnect >/dev/null 2>&1
exit $STATUS
