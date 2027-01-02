#!/usr/bin/env bash
# Closes the "keeps stopping" dialogs that are on the screen, by stopping the apps that they are about.
# Android keeps such a dialog above everything until someone answers it, so it hides the app under test.
# Call it only before the tests. Afterwards it could hide that the app under test crashed.
# Usage: close-crash-dialogs.sh   (needs adb)
set -euo pipefail

crashed() {
  timeout 30 adb shell dumpsys window windows | tr -d '\r' |
    sed -n 's/.*Application Error: \([A-Za-z0-9._]*\).*/\1/p' | sort -u
}

for _ in 1 2 3 4 5; do
  apps=$(crashed)
  if [ -z "$apps" ]; then exit; fi
  for app in $apps; do
    echo "$app crashed before the tests. Closing the dialog about it."
    timeout 30 adb shell am force-stop "$app" < /dev/null
  done
  sleep 2
done
echo "A dialog about a crash stays on the screen: $apps"
exit 1
