#!/bin/sh
# Learn the Expert opponent's strategy again from nothing: build.sh WORKDIR [HANDS] [PROCESSES]
# About 400 MB of disk and, with 4 processes, about 40 minutes on a 4-core laptop.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
work=$1 hands=${2:-40000000} jobs=${3:-4}
mkdir -p "$work"
# No fused arithmetic, so that different processors give the same result.
${CC:-cc} -O3 -march=native -ffp-contract=off -o "$work/train" "$here/train.c" -lpthread -lm
"$work/train" buckets "$work"
printf '%s\n' 200 100 60 35 20 13 8 5 |
  xargs -P "$jobs" -I{} nice "$work/train" solve "$work" {} "$hands" 1
python3 "$here/pack.py" "$work" "$here/../../backend/pokerlab/ai/blueprint.zip"
