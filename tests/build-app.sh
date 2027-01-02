#!/usr/bin/env bash
# Builds an app that only shows an empty screen, or crashes when it is told to.
# Usage: build-app.sh <apk> [<versionCode>]
# (needs ANDROID_HOME. KEY=<file> uses another key than test.jks. PACKAGE=<name> makes it another app)
set -euo pipefail

key="${KEY:-test.jks}"
here=$(dirname "$0")

tools=$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 | sort -V | tail -1)
platform=$(find "$ANDROID_HOME/platforms" -name android.jar | sort -V | tail -1)
"$tools/aapt2" link -o unsigned.apk --manifest "$here/app/AndroidManifest.xml" -I "$platform" \
  --min-sdk-version 24 --target-sdk-version 36 --version-code "${2:-1}" \
  --rename-manifest-package "${PACKAGE:-com.example.acceptance}"
rm -rf build/app
mkdir -p build/app
javac -nowarn --release 17 -cp "$platform" -d build/app "$here/app/java/Crasher.java"
"$tools/d8" --release --min-api 24 --lib "$platform" --output build/app build/app/com/example/acceptance/*.class
(cd build/app && zip -q ../../unsigned.apk classes.dex)
[ -f "$key" ] || keytool -genkeypair -keystore "$key" -storepass android -alias test -dname CN=test -keyalg RSA
"$tools/zipalign" -f 4 unsigned.apk aligned.apk
"$tools/apksigner" sign --ks "$key" --ks-pass pass:android --out "$1" aligned.apk
