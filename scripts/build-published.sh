#!/usr/bin/env bash
# Builds the app of a tag from its own sources, beside the current ones.
# Usage: build-published.sh <tag> <commands> <apk in those sources> <where to put the apk>
set -euo pipefail

tag=$1 commands=$2 apk=$3 output=$4
sources="$(dirname "$output")/published-sources"
git fetch -q --depth 1 origin "refs/tags/$tag:refs/tags/$tag"
git worktree add --detach "$sources" "refs/tags/$tag"
(cd "$sources" && bash -eo pipefail -c "$commands")
cp "$sources/$apk" "$output"
# Another version of Gradle would stay in the memory next to the one of the current sources and the emulator.
if [ -x "$sources/gradlew" ]; then (cd "$sources" && ./gradlew --stop); fi
