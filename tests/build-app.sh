#!/usr/bin/env bash
# Builds an app that does nothing, only to have an APK.
# Usage: build-app.sh <apk> [<versionCode>]   (needs ANDROID_HOME. KEY=<file> uses another key than test.jks)
set -euo pipefail

key="${KEY:-test.jks}"

tools=$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 | sort -V | tail -1)
platform=$(find "$ANDROID_HOME/platforms" -name android.jar | sort -V | tail -1)
"$tools/aapt2" link -o unsigned.apk --manifest "$(dirname "$0")/app/AndroidManifest.xml" -I "$platform" \
  --min-sdk-version 24 --target-sdk-version 36 --version-code "${2:-1}"
[ -f "$key" ] || keytool -genkeypair -keystore "$key" -storepass android -alias test -dname CN=test -keyalg RSA
"$tools/zipalign" -f 4 unsigned.apk aligned.apk
"$tools/apksigner" sign --ks "$key" --ks-pass pass:android --out "$1" aligned.apk
