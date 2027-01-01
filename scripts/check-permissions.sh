#!/usr/bin/env bash
# Fails when the given APK asks for one of the given permissions. Libraries can add permissions
# without anyone noticing.
# Usage: check-permissions.sh <apk> <permission...>   (needs ANDROID_HOME)
set -euo pipefail

apk=$1
shift
[ $# -gt 0 ] || { echo "No permission to look for." >&2; exit 2; }
aapt2=$(find "$ANDROID_HOME/build-tools" -name aapt2 | sort -V | tail -1)
permissions=$("$aapt2" dump permissions "$apk")
echo "$permissions"
# Without this line, the output is not the list of an app.
grep -q '^package: ' <<< "$permissions"
for permission; do
  if grep -qF "'$permission'" <<< "$permissions"; then
    echo "The app must not have the permission $permission: $apk" >&2
    exit 1
  fi
done
echo "The app has none of these permissions: $*"
