#!/usr/bin/env bash
# Makes another app crash on the emulator, and checks that the dialog about it goes away.
# Usage: crash-dialog.sh   (needs adb, and dialog.apk of build-app.sh)
set -euo pipefail

# Not an app of the system. One that crashes by itself during the start gets no dialog when it crashes again within
# a minute, and Digital Wellbeing does.
app=com.example.dialog
dialog() { adb shell dumpsys window windows | grep -c "Application Error: $app" || true; }

# During the tests, there is no dialog. Before them, where this script is for, there can be one.
hidden=$(adb shell settings get global hide_error_dialogs | tr -d '\r')
adb shell settings delete global hide_error_dialogs
# Android shows the dialog at the first crash only with this.
adb shell settings put global show_first_crash_dialog 1
adb install dialog.apk
adb shell am start -n $app/com.example.acceptance.Crasher --es how main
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
