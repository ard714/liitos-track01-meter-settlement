#!/bin/sh
# Execute on the trusted Linux Docker host from the task directory.
set -eu
dir=${REWARD_DIR:-/logs/verifier}
mkdir -p "$dir"
echo 0 > "$dir/reward.txt"
python3 -I tests/check.py "$1"
echo 1 > "$dir/reward.txt"
