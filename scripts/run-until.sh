#!/usr/bin/env bash
# Runs a command, and stops it when it is still running at the given time. Before that, it writes down what the device
# and this machine are doing. Without this, GitHub stops the whole job at its limit, and nothing tells why it hung.
# Usage: run-until.sh <seconds since 1970> <folder> <command...>   (needs adb; the folder exists only after a stop)
set -euo pipefail

end="$1" folder="$2"
shift 2
rm -rf "$folder"
# A session of its own, so that everything that the command started can be stopped with it. A group is not enough:
# "timeout", for example, starts another one.
setsid "$@" &
command=$!
while kill -0 "$command" 2> /dev/null; do
  if [ "$(date +%s)" -lt "$end" ]; then sleep 1; continue; fi

  echo "The tests are still running, and there is no time left. Writing down what the device is doing."
  mkdir -p "$folder"
  # The device may not answer any more, so nothing here may take long or stop the rest.
  look() {  # <file> <command...>
    local file="$folder/$1"
    shift
    timeout -k 5 30 "$@" > "$file" 2>&1 < /dev/null || echo "Did not finish: $*" >> "$file"
  }
  looks=()
  look log.txt adb logcat -d -v threadtime & looks+=($!)
  look activities.txt adb shell dumpsys activity activities & looks+=($!)
  look windows.txt adb shell dumpsys window & looks+=($!)
  # Android 7 does not know -A and lists everything without it. Newer versions only list everything with it.
  look processes.txt adb shell 'ps; ps -A' & looks+=($!)
  {
    timeout -k 5 15 adb shell screencap -p /data/local/tmp/hang.png &&
      timeout -k 5 15 adb pull /data/local/tmp/hang.png "$folder/screen.png"
  } > "$folder/screen.txt" 2>&1 < /dev/null || echo "There is no picture of the screen." >> "$folder/screen.txt" & looks+=($!)
  # Gradle and what it starts can hang too.
  for java in $(pgrep -x java || true); do look "java-$java.txt" jstack "$java" & looks+=($!); done
  wait "${looks[@]}" || true

  echo "The tests that the device ran, as far as its log goes back:"
  grep TestRunner "$folder/log.txt" | tail -20 || true
  echo "What was on the screen:"
  grep -E 'mCurrentFocus|mFocusedApp' "$folder/windows.txt" || true
  echo "The end of the log of the device:"
  tail -100 "$folder/log.txt"

  pkill -TERM -s "$command" || true
  for _ in $(seq 10); do pgrep -s "$command" > /dev/null || break; sleep 1; done
  pkill -KILL -s "$command" || true
  # Gradle does the work in a daemon, which has a session of its own and may come from an earlier step. Its workers are in
  # that session. Only on a build machine: elsewhere, the daemons may belong to other work.
  if [ -n "${GITHUB_ACTIONS:-}" ]; then
    for daemon in $(pgrep -f '^[^ ]*java .*org[.]gradle[.]launcher[.]daemon[.]bootstrap[.]GradleDaemon' || true); do
      session=$(ps -o sess= -p "$daemon" | tr -d ' ') || continue
      pkill -KILL -s "$session" || true
    done
  fi
  echo "::error::The tests took too long and were stopped. What the device was doing is in the folder \"hang\" of the results."
  exit 124
done
wait "$command"
