#!/usr/bin/env bash
# Writes down which apps crashed or stopped answering on the device since it was set up. crashes.py reads it.
# Android's own records are used and not the log, because tests empty the log and old lines fall out of it.
# Usage: look-for-crashes.sh <apk of the app under test> <file>   (needs adb and ANDROID_HOME)
set -euo pipefail

aapt2=$(find "$ANDROID_HOME/build-tools" -name aapt2 | sort -V | tail -1)
{
  echo "App under test: $("$aapt2" dump packagename "$1")"
  # A process can have any name. Only those that start with ":" get the one of the app in front.
  echo "Its other processes: $("$aapt2" dump xmltree --file AndroidManifest.xml "$1" |
    sed -n 's/.*[:/]process([^)]*)="\([^":][^"]*\)".*/\1/p' | sort -u | tr '\n' ' ')"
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
