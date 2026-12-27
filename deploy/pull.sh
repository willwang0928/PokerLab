#!/usr/bin/env bash
# Download container images, trying again when the registry has a passing problem.
#
#   ./deploy/pull.sh             every image the build and the stack use
#   ./deploy/pull.sh --base      only those the Dockerfile builds on
#   ./deploy/pull.sh IMAGE ...   these
#
# Only errors known to pass (5xx, rate limits, timeouts, broken connections) are tried
# again, three times in all. Anything else, such as a missing image, fails at once.
set -euo pipefail
cd "$(dirname "$0")/.."
ATTEMPTS=3
WAIT=${PULL_WAIT:-15}   # seconds before the second attempt; doubled for the third
PASSING='\b50[0-9]\b|\b429\b|toomanyrequests|timeout|timed out|deadline exceeded|connection re(set|fused)|unexpected EOF|no such host|temporary failure|network is unreachable'

base_images() { # FROM lines, with the versions the Dockerfile's ARGs give
  local python node
  python=$(sed -n 's/^ARG PYTHON_VERSION=//p' Dockerfile)
  node=$(sed -n 's/^ARG NODE_VERSION=//p' Dockerfile)
  sed -n 's/^FROM \([^ ]*\).*/\1/p' Dockerfile |
    sed "s/\${PYTHON_VERSION}/$python/; s/\${NODE_VERSION}/$node/" | sort -u
}
stack_images() { sed -n 's/^ *image: *\([^$ ]*\) *$/\1/p' compose.yaml | sort -u; }

pull() {
  local image=$1 try wait=$WAIT out
  for try in $(seq 1 "$ATTEMPTS"); do
    if out=$(docker pull -q "$image" 2>&1); then
      echo "have $image$([ "$try" = 1 ] || echo " (attempt $try)")"
      return 0
    fi
    echo "pulling $image failed (attempt $try of $ATTEMPTS): $out" >&2
    if ! grep -qiE "$PASSING" <<<"$out"; then
      echo "error: $image: not a passing registry problem, so not tried again" >&2
      return 1
    fi
    if [ "$try" -lt "$ATTEMPTS" ]; then sleep "$wait"; wait=$((wait * 2)); fi
  done
  echo "error: $image could not be downloaded in $ATTEMPTS attempts; the registry seems to be down" >&2
  return 1
}

case "${1:-}" in
  "") images=$(base_images; stack_images) ;;
  --base) images=$(base_images) ;;
  *) images=$(printf '%s\n' "$@") ;;
esac
[ -n "$images" ] || { echo "error: no images found" >&2; exit 1; }
for image in $images; do pull "$image"; done
