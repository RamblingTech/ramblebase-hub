#!/bin/sh
# Optional: switch off Amazon extras on your Fire Sticks that you never see behind RambleBase
# (ads, telemetry, Amazon's own apps), so the stick has more memory for what you actually use.
#
# Run it from the ramblebase-hub folder (it uses the same container as stickupdate):
#   docker compose --profile build run --rm stickupdate sh /scripts/debloat.sh
#
# Options (add after debloat.sh):
#   --updates   also switch off Amazon's system updates (no security updates either; your call)
#   --alexa     also switch off Alexa (voice search on the remote stops working)
#   --undo      switch everything in this list back on
#
# Safe by design:
#   - It only DISABLES apps ("pm disable-user"). Nothing is uninstalled, and --undo brings it all back.
#   - It never touches what RambleBase or the stick needs: Amazon's launcher (Fire TV Settings and the
#     Appstore search live in it), the Appstore (the "+ Get apps" tile), the keyboard, Settings, the
#     remote, casting, or Prime Video.
#   - Anything that isn't on your stick is simply skipped.
ADB=/opt/android-sdk/platform-tools/adb
if [ -z "$STICKS" ]; then echo "No STICKS set in .env" && exit 1; fi

UNDO=0; UPDATES=0; ALEXA=0
for a in "$@"; do
  case "$a" in
    --undo) UNDO=1 ;;
    --updates) UPDATES=1 ;;
    --alexa) ALEXA=1 ;;
    *) echo "Unknown option: $a (use --updates, --alexa or --undo)" && exit 1 ;;
  esac
done

# package|what it is|group (base = always, updates / alexa = only with that option)
LIST='com.amazon.device.crashmanager|Crash reports sent to Amazon|base
com.amazon.client.metrics|Usage metrics sent to Amazon|base
com.amazon.client.metrics.api|Usage metrics sent to Amazon (helper)|base
com.amazon.device.metrics|Device metrics sent to Amazon|base
com.amazon.wirelessmetrics.service|Wi-Fi metrics sent to Amazon|base
com.amazon.dp.logger|Amazon logging service|base
com.amazon.tv.acr|Automatic Content Recognition (what is on screen)|base
com.amazon.ags.app|Amazon GameCircle|base
com.amazon.gamehub|Amazon Game Center|base
com.amazon.spiderpork|Amazon Luna (cloud gaming)|base
com.amazon.shoptv.firetv.client|Amazon Live Shopping|base
com.amazon.minitv.android.app|Amazon miniTV|base
com.amazon.bueller.photos|Amazon Photos|base
com.amazon.bueller.music|Amazon Music|base
com.amazon.tahoe|Amazon Kids|base
com.amazon.device.software.ota|Amazon system updates|updates
com.amazon.device.software.ota.override|Amazon system updates (override)|updates
com.amazon.tv.forcedotaupdater.v2|Amazon forced system updates|updates
com.amazon.vizzini|Alexa on Fire TV (voice search)|alexa
com.amazon.alexa.externalmediaplayer.fireos|Alexa media controls|alexa'

STATUS=0
for s in $(echo "$STICKS" | tr ',' ' '); do
  t="$s:5555"
  $ADB connect "$t" >/dev/null 2>&1
  if ! $ADB -s "$t" shell true >/dev/null 2>&1; then
    echo "Can't reach stick $s (is it on? did you approve this server on the TV?)"
    STATUS=1
    continue
  fi
  echo "=== Stick $s"
  HAVE=$($ADB -s "$t" shell pm list packages 2>/dev/null | tr -d '\r' | sed 's/^package://')
  # (</dev/null on the adb lines below: otherwise adb would swallow the rest of this list)
  echo "$LIST" | while IFS='|' read -r pkg what group; do
    [ -z "$pkg" ] && continue
    if [ "$UNDO" = 0 ]; then
      [ "$group" = "updates" ] && [ "$UPDATES" = 0 ] && continue
      [ "$group" = "alexa" ] && [ "$ALEXA" = 0 ] && continue
    fi
    if ! echo "$HAVE" | grep -qx "$pkg"; then
      echo "  -  not on this stick: $what"
      continue
    fi
    if [ "$UNDO" = 1 ]; then
      $ADB -s "$t" shell pm enable "$pkg" </dev/null >/dev/null 2>&1 && echo "  on   $what" || echo "  !! couldn't switch on: $what ($pkg)"
    else
      $ADB -s "$t" shell pm disable-user --user 0 "$pkg" </dev/null >/dev/null 2>&1 && echo "  off  $what" || echo "  !! Fire OS won't let this one be switched off: $what ($pkg)"
    fi
  done
done
$ADB disconnect >/dev/null 2>&1
[ "$UNDO" = 1 ] && echo "Done. Everything in the list is back on." || echo "Done. Restart the stick to free the memory: Settings > My Fire TV > Restart. Undo any time with --undo."
exit $STATUS
