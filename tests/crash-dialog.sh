#!/usr/bin/env bash
# Makes an app of the system crash on the emulator, and checks that the dialog about it goes away.
set -euo pipefail

app=com.google.android.apps.wellbeing
dialog() { adb shell dumpsys window windows | grep -c "Application Error: $app" || true; }

# During the tests, there is no dialog. Before them, where this script is for, there can be one.
hidden=$(adb shell settings get global hide_error_dialogs | tr -d '\r')
adb shell settings delete global hide_error_dialogs
# Android shows the dialog at the first crash only with this.
adb shell settings put global show_first_crash_dialog 1
adb shell am start -W -n $app/.settings.TopLevelSettingsActivity
adb shell am crash $app
for _ in $(seq 15); do
  if [ "$(dialog)" != 0 ]; then break; fi
  sleep 1
done
test "$(dialog)" != 0
# It does not go away by itself.
sleep 10
test "$(dialog)" != 0
scripts/close-crash-dialogs.sh
test "$(dialog)" = 0
adb shell settings delete global show_first_crash_dialog
adb shell settings put global hide_error_dialogs "$hidden"
adb shell input keyevent HOME
