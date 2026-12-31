#!/usr/bin/env bash
# Runs HACS's own checker, the image behind hacs/action, until it gives a clean answer.
#
# The checker downloads files from raw.githubusercontent.com without retrying. That server
# sometimes answers HTTP 503, and the checker then calls a valid hacs.json invalid. So a failure
# counts only if it is still there after several tries. Warnings count as failures.
set -uo pipefail

tries=${TRIES:-8}
pause=${PAUSE:-15}
image=ghcr.io/hacs/action:main

docker pull --quiet "$image" || exit 1

for try in $(seq 1 "$tries"); do
  docker run --rm \
    -e INPUT_GITHUB_TOKEN -e INPUT_CATEGORY=integration -e INPUT_COMMENT=false \
    -e GITHUB_ACTOR -e GITHUB_REPOSITORY -e REPOSITORY_REF \
    -e GITHUB_WORKSPACE=/github/workspace -e GITHUB_EVENT_PATH=/event.json \
    -v "$GITHUB_EVENT_PATH:/event.json:ro" \
    "$image" > output.txt 2>&1
  code=$?
  # "All (10) checks passed": without that line, nothing was checked.
  if [ "$code" = 0 ] && grep -q "checks passed" output.txt && ! grep -qi "::warning" output.txt; then
    cat output.txt
    echo "Passed on try $try."
    exit 0
  fi
  if [ "$try" -lt "$tries" ]; then
    # Shown for reference, without letting GitHub turn it into error marks on a passing run.
    echo "Try $try of $tries was not clean:"
    grep -iE "::(warning|error)" output.txt | sed 's/::/  /g'
    sleep $((pause * try))
  fi
done

cat output.txt
echo "::error::HACS's checker reported a problem on all $tries tries, so it is probably real. See above."
exit 1
