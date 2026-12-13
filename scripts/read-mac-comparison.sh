#!/usr/bin/env bash
# Read a recent opt-in comparison only. Does not open the app or initiate a connection.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .tmp
xcrun swiftc -parse-as-library AppleApp/Handy/MacCheckSummary.swift scripts/ReadMacComparison.swift \
    -o .tmp/handy-read-comparison
.tmp/handy-read-comparison
