#!/usr/bin/env bash
# Fails unless Android would take the new APK as an update of the published one: the same app, signed with the same
# key, and no lower versionCode. The same versionCode is fine, because main has it until the next release is prepared.
# Usage: check-update.sh <published apk> <new apk>   (needs ANDROID_HOME)
set -euo pipefail

tools=$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 | sort -V | tail -1)
describe() {
  badging=$("$tools/aapt2" dump badging "$1")
  name=$(sed -n "s/^package: name='\([^']*\)'.*/\1/p" <<< "$badging")
  code=$(sed -n "s/^package:.* versionCode='\([0-9]*\)'.*/\1/p" <<< "$badging")
  key=$("$tools/apksigner" verify --print-certs "$1" | sed -n 's/.*certificate SHA-256 digest: //p')
  if [ -z "$name" ] || [ -z "$code" ] || [ -z "$key" ]; then echo "Cannot read $1" >&2; exit 2; fi
  echo "$1: $name, versionCode $code, test key $key"
}
describe "$1"
old_name=$name old_code=$code old_key=$key
describe "$2"
[ "$name" = "$old_name" ] || { echo "These are two different apps." >&2; exit 1; }
[ "$key" = "$old_key" ] || { echo "The two are signed with different keys." >&2; exit 1; }
[ "$code" -ge "$old_code" ] || { echo "The new versionCode is lower than the published one." >&2; exit 1; }
