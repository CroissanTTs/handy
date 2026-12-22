#!/usr/bin/env bash
# Offscreen AppKit and SwiftUI smoke check. Requires a Mac with macOS 14 or later.
set -euo pipefail
cd "$(dirname "$0")/.."
check="${1:-}"
entry=scripts/MacEntryCheck.swift
# Only this opt-in mode opens a loopback listener. The UI suite stays offline.
if [[ "$check" == --console || "$check" == --android-covers || "$check" == --login || "$check" == --observe-console ]]; then entry=scripts/MacConsoleCheck.swift; fi
nice -n 15 swift build -j 1 --package-path ipad --target OfficeDisplayCore
bin="$(nice -n 15 swift build -j 1 --package-path ipad --show-bin-path)"
mkdir -p .tmp
scratch="$(mktemp -d .tmp/handy-entry-check.XXXXXXXX)"
probe="$scratch/handy-entry-check"
trap '/bin/rm -f "$probe" "$scratch/Brand" "$scratch/DeviceArt"; /bin/rmdir "$scratch"' EXIT
# Render the same bundled icons in the isolated fixture as in the app.
for folder in Brand DeviceArt; do
    /bin/ln -s "$PWD/AppleApp/$folder" "$scratch/$folder"
done
set --
minimum=13.0
runtime=ipad/Vendor/HandyWhisperRuntime.xcframework/macos-arm64_x86_64
if [[ -d "$runtime" ]]; then
    minimum=13.4
    set -- -I "$runtime/Headers" "$runtime/libHandyWhisperRuntime.a" -lc++ -lz \
        -framework Accelerate -framework CoreML -framework AudioToolbox -framework CoreAudio
fi
# Deleted source files can leave linkable .swift.o files in an incremental build.
objects="$(nice -n 15 python3 -B scripts/apple_build_objects.py "$bin")"
core=()
while IFS= read -r file; do core+=("$file"); done <<< "$objects"
nice -n 15 xcrun swiftc -j 1 -num-threads 1 -target "$(uname -m)-apple-macosx$minimum" -parse-as-library -whole-module-optimization \
    -D HANDY_ENTRY_CHECK -I "$bin/Modules" "${core[@]}" \
    "$@" AppleApp/Handy/*.swift "$entry" -o "$probe"
if [[ "$check" == --frames || "$check" == --clipboard || "$check" == --receiver || "$check" == --tray || "$check" == --android-covers || "$check" == --login || "$check" == --observe-console ]]; then "$probe" "$check"; else "$probe"; fi
