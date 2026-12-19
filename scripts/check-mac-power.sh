#!/usr/bin/env bash
# Check transient idle assertions for this process. Never request a screen wake.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
test ! -L .tmp
mkdir -p .tmp
scratch="$(mktemp -d .tmp/handy-power-check.XXXXXXXX)"
trap '/bin/rm -f "$scratch/ReceiverPower"; /bin/rmdir "$scratch"' EXIT
nice -n 15 xcrun swiftc -j 1 -num-threads 1 -parse-as-library \
    AppleApp/Handy/MacHostPower.swift scripts/MacPowerCheck.swift -o "$scratch/ReceiverPower"
nice -n 15 "$scratch/ReceiverPower"
