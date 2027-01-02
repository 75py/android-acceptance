#!/usr/bin/env bash
# Starts an emulator of a foldable phone with Google Play, runs the given command and stops the emulator.
# With ANDROID_API=<level> below 36, it is an ordinary phone with that version of Android.
# LONG_PRESS_TIMEOUT=<milliseconds> changes how long a touch must last to count as a long press.
# APP=<apk> and CRASHES=<file> write down which apps crashed. Only then, Android 9 and newer
# show no dialogs about crashes.
# UNTIL=<seconds since 1970> and HANG=<folder> stop a command that still runs then. See run-until.sh.
# Usage: run-on-emulator.sh <command...>   (needs ANDROID_HOME and KVM)
set -euo pipefail

# The build machines have KVM, but only root may use it at first.
if [ -n "${GITHUB_ACTIONS:-}" ] && [ ! -w /dev/kvm ]; then
  echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
  sudo udevadm control --reload-rules
  sudo udevadm trigger --name-match=kvm
  sudo udevadm settle
fi

# Not 37.2, the update of Android 17: its NFC service crashes every few seconds because the emulator has no NFC.
# That slows the emulator down so much that tests fail now and then.
api="${ANDROID_API:-37.0}"
# Since 36.1, the names of the images have a minor version, like 37.0.
level="${api%.*}"
if [ "$level" -ge 28 ]; then flavor=google_apis_playstore; else flavor=google_apis; fi
abi=x86_64
cores=4
# The 64-bit images of Android 7 never finish starting on the build machines. The 32-bit one with Google Play does.
# It is also what the tests of android-emulator-runner use there, with 2 cores.
if [ "$level" -lt 26 ]; then flavor=google_apis_playstore; abi=x86; cores=2; fi
image="system-images;android-$api;$flavor;$abi"
tools="$ANDROID_HOME/cmdline-tools/latest/bin"
adb="$ANDROID_HOME/platform-tools/adb"
export PATH="$ANDROID_HOME/platform-tools:$PATH"  # So that the given command can use adb.
# avdmanager and the emulator do not agree on the default place.
export ANDROID_AVD_HOME="$HOME/.android/avd"
mkdir -p "$ANDROID_AVD_HOME"

yes | "$tools/sdkmanager" --install "$image" emulator platform-tools > /dev/null || true
echo no | "$tools/avdmanager" create avd --force --name acceptance --package "$image" --device pixel_7
# The avdmanager of the build machine does not know minor versions, and writes "target=android-0". The
# emulator then takes the image for a very old Android and leaves out graphics features that the image
# needs. Without them, the display service (surfaceflinger) crashes over and over.
# https://github.com/actions/runner-images/issues/14484
sed -i "s/^target=android-0\$/target=android-$api/" "$ANDROID_AVD_HOME/acceptance.ini"
# Displays and hinge of a Pixel 9 Pro Fold. The avdmanager of the build machine does not know it.
config="$ANDROID_AVD_HOME/acceptance.avd/config.ini"
# The emulator adds the cover display only for this device name.
foldable='hw.device.name=pixel_9_pro_fold
hw.lcd.width=2076
hw.lcd.height=2152
hw.lcd.density=390
hw.displayRegion.0.1.xOffset=0
hw.displayRegion.0.1.yOffset=0
hw.displayRegion.0.1.width=1080
hw.displayRegion.0.1.height=2424
hw.sensor.hinge=yes
hw.sensor.hinge.count=1
hw.sensor.hinge.type=1
hw.sensor.hinge.sub_type=1
hw.sensor.hinge.ranges=0-180
hw.sensor.hinge.defaults=180
hw.sensor.hinge.areas=1038-0-0-2152
hw.sensor.hinge.fold_to_displayRegion.0.1_at_posture=1
hw.sensor.hinge_angles_posture_definitions=0-30, 30-150, 150-180
hw.sensor.posture_list=1, 2, 3'
if [ "$level" -ge 36 ]; then
  # shellcheck disable=SC2001
  grep -vFf <(sed 's/=.*/=/' <<< "$foldable") "$config" > "$config.new" || true
  echo "$foldable" >> "$config.new"
  mv "$config.new" "$config"
fi
# Gradle closes the input of adb at once. On Android 8 and older, a command can finish before the device reads
# that, and its answer then gets lost: exit code 255 and no output. Measured on a busy machine with Android 8.0:
# 41 of 4,000 times, and never with an open input. Gradle does not try again, and no test runs. So adb gets an
# input that stays open and empty. Do not pipe anything into adb there.
if [ "$level" -lt 28 ] && [ ! -e "$adb.real" ]; then
  mv "$adb" "$adb.real"
  mkfifo "$adb.input"
  # shellcheck disable=SC2016
  printf '#!/bin/sh\nexec "$0.real" "$@" <> "$0.input"\n' > "$adb"
  chmod +x "$adb"
fi
# Create the key before the emulator starts. When both create one at the same moment, the emulator
# trusts the wrong key and stays "unauthorized".
[ -f "$HOME/.android/adbkey" ] || "$adb" keygen "$HOME/.android/adbkey"
"$adb" start-server
"$ANDROID_HOME/emulator/emulator" -avd acceptance -memory 4096 -cores "$cores" -no-window -no-audio \
  -no-boot-anim -no-snapshot -gpu swiftshader_indirect > emulator.log 2>&1 &
stop() {
  timeout 30 "$adb" emu kill > /dev/null 2>&1 || true
  if [ -e "$adb.real" ]; then
    mv -f "$adb.real" "$adb"
    rm -f "$adb.input"
  fi
}
trap stop EXIT

for _ in $(seq 150); do
  if ! kill -0 $! 2> /dev/null; then break; fi
  booted=$(timeout 10 "$adb" shell getprop sys.boot_completed 2> /dev/null || true)
  if [ "$booted" = 1 ]; then break; fi
  sleep 2
done
if [ "${booted:-}" != 1 ]; then
  echo "The emulator did not start:"
  tail -50 emulator.log
  exit 1
fi
# The system can restart shortly after the first start.
sleep 20
# Any command can also hang when the connection breaks at that moment.
for _ in $(seq 30); do
  if timeout 10 "$adb" shell service check package | grep ": found"; then break; fi
  sleep 2
done
timeout 30 "$adb" logcat -b crash -d | tail -40 || true
# Shortly after the start, a command can still fail for no lasting reason.
patiently() {
  for _ in 1 2 3 4 5; do
    if timeout 30 "$adb" "$@"; then return; fi
    echo "Failed, trying again: adb $*"
    sleep 5
  done
  return 1
}
# The tests fold the device through the emulator's console, which asks for this token.
patiently push "$HOME/.emulator_console_auth_token" /data/local/tmp/console-token
patiently shell chmod 644 /data/local/tmp/console-token
for scale in window_animation_scale transition_animation_scale animator_duration_scale; do
  patiently shell settings put global "$scale" 0
done
# On a slow machine a tap can take long enough to count as a long press.
[ -z "${LONG_PRESS_TIMEOUT:-}" ] || patiently shell settings put secure long_press_timeout "$LONG_PRESS_TIMEOUT"
# The emulator's GPS can block Android 16 for good, and Android then restarts in the middle of a test.
[ "$level" -lt 30 ] || patiently shell cmd location set-location-enabled false
# Lets the tests show the same status bar in every screenshot.
patiently shell settings put global sysui_demo_allowed 1
patiently shell settings put secure notification_badging 0
# The demo mode sometimes leaves icons of notifications in the status bar. Android 8.0 cannot hide them.
"$adb" shell cmd statusbar send-disable-flag notification-icons || true
# Lets the tests change the language of the device.
patiently shell settings put global hidden_api_policy 1
# An app of the system can crash during the start. Digital Wellbeing on Android 17 did, when the quick settings
# loaded its tile, and the dialog about it then hid the app in every test.
"$(dirname "$0")/close-crash-dialogs.sh" || echo "Could not make sure that no crash dialog is on the screen."
# An app that crashes during the tests must not hide the app under test either. Without a dialog, nobody would see that
# the app under test crashed, so this is never done without looking for that afterwards. Android 8 and older always
# show the dialogs.
[ -z "${CRASHES:-}" ] || [ "$level" -lt 28 ] || patiently shell settings put global hide_error_dialogs 1
if [ -n "${UNTIL:-}" ]; then set -- "$(dirname "$0")/run-until.sh" "$UNTIL" "$HANG" "$@"; fi
passed=1
"$@" || passed=
if [ -n "${CRASHES:-}" ]; then
  "$(dirname "$0")/look-for-crashes.sh" "$APP" "$CRASHES" || echo "Could not see which apps crashed."
fi
if [ -z "$passed" ]; then
  echo "What crashed on the device:"
  timeout 30 "$adb" logcat -b crash -d | tail -60 || true
  echo "Why Android itself restarted, if it did:"
  timeout 30 "$adb" logcat -d -s Watchdog | tail -60 || true
  timeout 30 "$adb" shell dumpsys dropbox --print system_server_watchdog | head -150 || true
  exit 1
fi
