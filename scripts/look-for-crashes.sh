#!/usr/bin/env bash
# Writes down which apps crashed or stopped answering on the device since it was set up. crashes.py reads it.
# Android's own records are used and not the log, because tests empty the log and old lines fall out of it.
# Usage: look-for-crashes.sh <package of the app under test> <file>   (needs adb)
set -euo pipefail

{
  echo "App under test: $1"
  # Android writes these files a moment after the crash. While it still does, the events already tell.
  sleep 5
  for kind in crash native_crash anr; do
    for owner in data system; do
      echo "Record: ${owner}_app_$kind"
      timeout 60 adb shell dumpsys dropbox --print "${owner}_app_$kind" < /dev/null | tr -d '\r'
    done
  done
  echo "Events:"
  timeout 60 adb shell logcat -b events -d -s am_crash am_anr < /dev/null | tr -d '\r'
  echo "Everything was read."
} > "$2"
