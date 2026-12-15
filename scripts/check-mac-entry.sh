#!/usr/bin/env bash
# Offscreen AppKit and SwiftUI smoke check. Requires a Mac with macOS 14 or later.
set -euo pipefail
cd "$(dirname "$0")/.."
swift build -j 1 --package-path ipad --target OfficeDisplayCore
bin="$(swift build -j 1 --package-path ipad --show-bin-path)"
mkdir -p .tmp
set --
minimum=13.0
runtime=ipad/Vendor/HandyWhisperRuntime.xcframework/macos-arm64_x86_64
if [[ -d "$runtime" ]]; then
    minimum=13.4
    set -- -I "$runtime/Headers" "$runtime/libHandyWhisperRuntime.a" -lc++ -lz \
        -framework Accelerate -framework CoreML -framework AudioToolbox -framework CoreAudio
fi
xcrun swiftc -j 1 -target "$(uname -m)-apple-macosx$minimum" -parse-as-library -whole-module-optimization \
    -D HANDY_ENTRY_CHECK -I "$bin/Modules" "$bin"/OfficeDisplayCore.build/*.swift.o \
    "$@" AppleApp/Handy/*.swift scripts/MacEntryCheck.swift -o .tmp/handy-entry-check
.tmp/handy-entry-check
