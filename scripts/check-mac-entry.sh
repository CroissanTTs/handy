#!/usr/bin/env bash
# Offscreen AppKit and SwiftUI smoke check. Requires a Mac with macOS 14 or later.
set -euo pipefail
cd "$(dirname "$0")/.."
swift build --package-path ipad --target OfficeDisplayCore
bin="$(swift build --package-path ipad --show-bin-path)"
mkdir -p .tmp
xcrun swiftc -target "$(uname -m)-apple-macosx13.0" -parse-as-library -whole-module-optimization \
    -D HANDY_ENTRY_CHECK -I "$bin/Modules" "$bin"/OfficeDisplayCore.build/*.swift.o \
    AppleApp/Handy/*.swift scripts/MacEntryCheck.swift -o .tmp/handy-entry-check
.tmp/handy-entry-check
