#!/usr/bin/env bash
# Replaces a branch with the results in the current folder, which GitHub then shows as a page.
# When all tests passed on the default branch, acceptance-baseline gets the screenshots too: the next
# runs compare theirs with these.
# Usage: publish.sh <branch>   (needs REMOTE; RESULT=success and DEFAULT_BRANCH for the comparison)
set -euo pipefail

# Device logs, screen contents and other files stay in the artifact of the run.
find . -type f ! -name README.md ! -name '*.png' -delete
# Several variants of an app, each in its own folder: make a page that leads to them.
if [ ! -f README.md ]; then
  {
    echo "# 受け入れ試験の結果"
    for page in */README.md; do
      printf '\n## [%s](%s)\n\n' "$(sed -n '1s/.*結果: //p' "$page")" "$page"
      sed -n '3,/^$/p' "$page"
    done
  } > README.md.new
  mv README.md.new README.md
fi
publish() {
  git add -A
  git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
    commit -qm "Acceptance test results of run ${GITHUB_RUN_ID:-}"
  git push -qf "$REMOTE" "HEAD:refs/heads/$1"
}
git init -q -b results
publish "$1"
if [ "${RESULT:-}" = success ] && [ "${GITHUB_REF:-}" = "refs/heads/$DEFAULT_BRANCH" ]; then
  find . -path ./.git -prune -o '(' -name README.md -o -name 'before-*.png' -o -name 'diff-*.png' ')' -exec rm {} +
  publish acceptance-baseline
fi
