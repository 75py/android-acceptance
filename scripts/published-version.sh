#!/usr/bin/env bash
# Prints the version that people have now: the newest release that is not a prerelease, with a tag of only numbers
# and dots. Other tags, such as foss-1.0, are for other places than Google Play.
# GitHub's own "latest" release is not used, because it can be one of those.
# Usage: GH_TOKEN=<token> published-version.sh <owner/repo>
set -euo pipefail

tags=$(gh api --paginate "repos/$1/releases?per_page=100" \
  --jq '.[] | select((.draft or .prerelease) | not) | .tag_name | select(test("^[0-9]+([.][0-9]+)*$"))')
if [ -z "$tags" ]; then
  echo "::error::$1 has no full release with a tag like 1.2.3, so the published version is unknown." >&2
  exit 1
fi
sort -V <<< "$tags" | tail -n 1
