#!/usr/bin/env bash
# One isolated test at a time. Optional argument is the just-built package, never an installed driver.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .tmp
scratch="$(mktemp -d .tmp/handy-mic-check.XXXXXXXX)"
trap '[[ "$scratch" == .tmp/handy-mic-check.???????? ]] && /bin/rm -rf -- "$scratch"' EXIT
source_dir=native/handy-microphone
flags=(-std=c11 -Wall -Wextra -Werror -Wno-unused-parameter -O1 -mmacosx-version-min=13.0)
frameworks=(-framework CoreFoundation -framework CoreAudio)
nice -n 19 xcrun clang "${flags[@]}" -c "$source_dir/HandyMicrophone.c" -o "$scratch/input.o"
nice -n 19 xcrun clang "${flags[@]}" "${frameworks[@]}" "$source_dir/tests/DriverTests.c" "$scratch/input.o" -o "$scratch/driver-test"
nice -n 19 "$scratch/driver-test"
nice -n 19 xcrun clang "${flags[@]}" -c "$source_dir/tests/StreamTests.c" -o "$scratch/stream.o"
core=ipad/Sources/OfficeDisplayCore
nice -n 19 xcrun swiftc -j 1 -num-threads 1 -parse-as-library -whole-module-optimization \
    -target "$(uname -m)-apple-macosx13.0" -import-objc-header "$source_dir/tests/StreamTests.h" \
    "$core/PCMicWire.swift" "$core/PCMicCodec.swift" "$core/PCMicBuffer.swift" "$core/MacMicDevice.swift" \
    "$source_dir/tests/StreamTests.swift" "$scratch/stream.o" "$scratch/input.o" -o "$scratch/stream-test"
nice -n 19 "$scratch/stream-test"
if [[ -n "${HANDY_TEST_OPUS_PREFIX:-}" ]]; then
    # Independent reference codec for this test executable only. Do not download or link it into the app.
    prefix="$HANDY_TEST_OPUS_PREFIX"
    [[ -f "$prefix/include/opus/opus.h" && -f "$prefix/lib/libopus.dylib" ]]
    nice -n 19 xcrun swiftc -j 1 -num-threads 1 -parse-as-library -whole-module-optimization \
        -target "$(uname -m)-apple-macosx$(sw_vers -productVersion)" \
        -import-objc-header "$prefix/include/opus/opus.h" -L "$prefix/lib" -lopus \
        ipad/Sources/OfficeDisplayCore/PCMicWire.swift ipad/Sources/OfficeDisplayCore/PCMicCodec.swift \
        "$source_dir/tests/CodecTests.swift" -o "$scratch/codec-test"
    nice -n 19 "$scratch/codec-test"
fi
if [[ $# == 0 ]]; then exit 0; fi
[[ $# == 1 && -f "$1" && ! -L "$1" && "${1##*/}" == HandyMicrophone.pkg ]]
nice -n 19 pkgutil --expand-full "$1" "$scratch/pkg"
driver="$scratch/pkg/Payload/HandyMicrophone.driver"
[[ ! -e "$scratch/pkg/Scripts" && "$(find "$scratch/pkg/Payload" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" == 1 ]]
[[ "$(/usr/bin/xmllint --xpath 'string(/pkg-info/@install-location)' "$scratch/pkg/PackageInfo")" == /Library/Audio/Plug-Ins/HAL ]]
codesign --verify --strict -R='anchor apple generic and identifier "org.lanremote.handy.microphone"' "$driver"
nice -n 19 xcrun clang "${flags[@]}" "${frameworks[@]}" "$source_dir/tests/BundleTests.c" -o "$scratch/bundle-test"
nice -n 19 "$scratch/bundle-test" "$PWD/$driver"
