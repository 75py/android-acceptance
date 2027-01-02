#!/usr/bin/env bash
# Leaves the files that Gradle leaves after the given tests. All pass but the one named by FAIL. The screenshots come
# from the running emulator when there is one.
# Usage: fake-tests.sh <acceptance folder> <test...>
set -euo pipefail

output="$1/build/outputs"
shift
rm -rf "$output"
mkdir -p "$output"
{
  echo '<testsuite>'
  for name; do
    if [ "$name" = "${FAIL:-}" ]; then result='<failure>lost</failure>'; else result=; fi
    echo "<testcase name=\"$name\" time=\"1\">$result</testcase>"
  done
  echo '</testsuite>'
} > "$output/TEST-fake.xml"
for name; do
  if [ -n "${ANDROID_API:-}" ]; then
    adb shell screencap -p /data/local/tmp/screen.png
    adb pull /data/local/tmp/screen.png "$output/$name-01-screen.png"
  else
    python3 -c 'import sys; from PIL import Image; Image.new("RGB", (100, 100), "white").save(sys.argv[1])' "$output/$name-01-screen.png"
  fi
done
[ -z "${FAIL:-}" ]  # Like Gradle, which fails with its tests.
