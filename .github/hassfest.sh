#!/usr/bin/env bash
# Runs Home Assistant's own validator. Its warnings count as errors.
set -uo pipefail

docker run --rm -v "$PWD:/github/workspace" ghcr.io/home-assistant/hassfest 2>&1 | tee hassfest.txt
[ "${PIPESTATUS[0]}" = 0 ] || exit 1
if ! grep -q "^Invalid integrations: 0" hassfest.txt; then
  echo "::error::hassfest checked nothing"
  exit 1
fi
if grep -qi "\[warning\]" hassfest.txt; then
  echo "::error::hassfest gave a warning, and warnings count as errors here"
  exit 1
fi
