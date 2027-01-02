#!/usr/bin/env bash
# Makes the made-up app go wrong in every way on the emulator, and another app too. From Android 9 on, no dialog may show.
# Usage: crash-app.sh   (needs adb, and app.apk and other.apk of build-app.sh)
set -euo pipefail

records() { adb shell dumpsys dropbox --print "$1" < /dev/null | grep -c "$2" || true; }
go_wrong() {  # <package> <how> <what Android writes about it> <text in that>
  # -S ends what an earlier crash left, and lets Android forget it. After two soon after each other, it shows no dialog.
  adb shell am start -S -n "$1/com.example.acceptance.Crasher" --es how "$2"
  if [ "$2" = anr ]; then
    # Nobody notices that an app does not answer before it is asked something.
    # Old versions only notice when a second key waits for the first one.
    sleep 4
    for _ in 1 2 3; do
      timeout 60 adb shell input keyevent TAB < /dev/null > /dev/null 2>&1 &
      sleep 1
    done
  fi
  for _ in $(seq 60); do
    if [ "$(records "$3" "$4")" != 0 ]; then
      sleep 2
      if [ "$hidden" != 1 ]; then
        adb shell am force-stop "$1"  # Closes the dialog.
        return
      fi
      if adb shell dumpsys window windows | grep -E "Application (Error|Not Responding)"; then
        echo "A dialog is on the screen after: $*"
        exit 1
      fi
      return
    fi
    sleep 1
  done
  echo "Android wrote nothing about: $*"
  adb shell dumpsys window windows | grep -E "mCurrentFocus|mFocusedApp" || true
  adb logcat -d -t 200 -s ActivityManager InputDispatcher WindowManager || true
  exit 1
}

hidden=$(adb shell settings get global hide_error_dialogs | tr -d '\r')
if [ "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" -ge 28 ]; then test "$hidden" = 1; fi
# Otherwise, newer versions show no dialog at the first crash, and its absence would tell nothing.
adb shell settings put global show_first_crash_dialog 1
adb install app.apk
adb install other.apk
if [ "${1:-}" != only-other ]; then
  go_wrong com.example.acceptance main data_app_crash 'the app itself'
  # Like the tests of the apps do before each test.
  adb logcat -c
  go_wrong com.example.acceptance service data_app_crash 'Process: com.example.acceptance:other'
  go_wrong com.example.acceptance named data_app_crash 'Process: org.example.named'
  go_wrong com.example.acceptance anr data_app_anr 'Process: com.example.acceptance$'
fi
go_wrong com.example.other main data_app_crash 'Process: com.example.other'
go_wrong com.example.other anr data_app_anr 'Process: com.example.other'
# Last, because Android 7 shows the dialog about it only after the app is gone. It then stays and gets all the keys.
if [ "${1:-}" != only-other ]; then
  go_wrong com.example.acceptance native data_app_native_crash 'Process: com.example.acceptance$'
fi
adb shell settings delete global show_first_crash_dialog
