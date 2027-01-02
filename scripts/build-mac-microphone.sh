#!/usr/bin/env bash
# Stage the first-party input component in a private build directory. Never install, load or restart HAL.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# -eq 4 ]] || { echo "usage: $0 new-staging-directory build-number signing-hash team" >&2; exit 2; }
stage="$1"
version="$2"
identity="$3"
team="$4"
[[ "$version" =~ ^[1-9][0-9]*$ && "$identity" =~ ^[[:xdigit:]]{40}$ && "$team" =~ ^[A-Z0-9]{10}$ ]]
mkdir "$stage"
source_dir=native/handy-microphone
driver="$stage/root/HandyMicrophone.driver"
mkdir -p "$driver/Contents/MacOS"
cp "$source_dir/Info.plist" "$driver/Contents/"
plutil -replace CFBundleVersion -string "$version" "$driver/Contents/Info.plist"
nice -n 19 xcrun clang -std=c11 -Wall -Wextra -Werror -Wno-unused-parameter -O2 \
    -mmacosx-version-min=13.0 -fvisibility=hidden -bundle "-DHANDY_MIC_TEAM=\"$team\"" \
    "$source_dir/HandyMicrophone.c" "$source_dir/Identity.c" \
    -framework CoreFoundation -framework CoreAudio -framework Security \
    -o "$driver/Contents/MacOS/HandyMicrophone"
codesign --force --options runtime --timestamp=none --sign "$identity" "$driver"
codesign --verify --strict -R="anchor apple generic and identifier \"org.lanremote.handy.microphone\" and certificate leaf[subject.OU] = \"$team\"" "$driver"
# The local app's outer signature seals the whole package. Distribution additionally requires
# a Developer ID Installer certificate and notarization, neither of which is requested here.
pkg="$stage/HandyMicrophone.pkg"
nice -n 19 pkgbuild --root "$stage/root" --component-plist "$source_dir/Components.plist" \
    --identifier org.lanremote.handy.microphone.pkg --version "$version" --ownership recommended \
    --install-location /Library/Audio/Plug-Ins/HAL "$pkg"
nice -n 19 pkgutil --expand-full "$pkg" "$stage/check"
[[ ! -e "$stage/check/Scripts" && -d "$stage/check/Payload/HandyMicrophone.driver" ]]
[[ "$(find "$stage/check/Payload" -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ')" == 1 ]]
codesign --verify --strict "$stage/check/Payload/HandyMicrophone.driver"
cmp "$driver/Contents/MacOS/HandyMicrophone" "$stage/check/Payload/HandyMicrophone.driver/Contents/MacOS/HandyMicrophone"
