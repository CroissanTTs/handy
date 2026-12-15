#!/usr/bin/env bash
# Run from a Mac with Xcode selected as the active developer directory.
set -euo pipefail
cd "$(dirname "$0")/.."

swift test -j 1 --no-parallel --package-path ipad
swift build -j 1 --package-path ipad --product HandyPreview

sdk="$(xcrun --sdk iphonesimulator --show-sdk-path)"
target="$(uname -m)-apple-ios16.0-simulator"
out="ipad/.build/handy-simulator"
mkdir -p "$out"
xcrun swiftc -j 1 -sdk "$sdk" -target "$target" -parse-as-library \
    -emit-module -module-name OfficeDisplayCore \
    -emit-module-path "$out/OfficeDisplayCore.swiftmodule" \
    ipad/Sources/OfficeDisplayCore/*.swift
xcrun swiftc -j 1 -sdk "$sdk" -target "$target" -parse-as-library \
    -I "$out" -typecheck ipad/Example/LANRemotePreviewApp.swift
echo "Swift tests, macOS preview build and iOS simulator type check passed."
