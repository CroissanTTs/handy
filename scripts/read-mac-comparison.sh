#!/usr/bin/env bash
# Read a recent opt-in comparison only. Does not open the app or initiate a connection.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .tmp
scratch="$(mktemp -d .tmp/handy-read-comparison.XXXXXXXX)"
probe="$scratch/handy-read-comparison"
trap '/bin/rm -f "$probe"; /bin/rmdir "$scratch"' EXIT
nice -n 15 xcrun swiftc -j 1 -parse-as-library AppleApp/Handy/MacCheckSummary.swift scripts/ReadMacComparison.swift \
    -o "$probe"
"$probe"
