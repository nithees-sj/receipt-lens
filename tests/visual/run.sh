#!/usr/bin/env bash
# Runs the visual comparison inside the Playwright container (pinned by digest), the same image
# CI uses, so every machine renders the same pixels. Add --update-snapshots to make baselines.
set -euo pipefail
cd "$(dirname "$0")/../.."

IMAGE="mcr.microsoft.com/playwright:v1.66.1-noble@sha256:6e51ecafc37cbc4a35e851b5610767561f89e7f0de7d2e91032b74a24f854199"

exec docker run --rm --init --ipc=host \
  --user "$(id -u):$(id -g)" -e HOME=/tmp -e CI \
  -v "$PWD:/work" -w /work/tests \
  "$IMAGE" npx playwright test --project=visual "$@"
