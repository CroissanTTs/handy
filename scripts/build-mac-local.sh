#!/usr/bin/env bash
# Local development only. Never replace a version or silently fall back to ad hoc signing.
set -euo pipefail
cd "$(dirname "$0")/.."

# Keep experimental model preparation out of signed distribution builds.
for speech_asset in ipad/Vendor/HandyWhisperRuntime.xcframework ipad/Sources/OfficeDisplayCore/VoiceAssets; do
    if [[ -e "$speech_asset" || -L "$speech_asset" ]]; then
        echo "请使用标准工程导出。离线识别开发副本仅作本机测试。" >&2
        exit 1
    fi
done

version="$(awk '$1 == "CURRENT_PROJECT_VERSION:" { print $2 }' AppleApp/project.yml)"
[[ "$version" =~ ^[1-9][0-9]*$ ]] || { echo "无法读取构建号" >&2; exit 1; }
destination="$(printf 'build/Apple-%03d' "$version")"
if [[ -e "$destination" || -L "$destination" ]]; then
    echo "已存在 ${destination}，未覆盖。" >&2
    exit 1
fi

identity="$(security find-identity -v -p codesigning |
    awk '/"Apple Development:/ && length($2) == 40 { print $2 }')"
if [[ ! "$identity" =~ ^[[:xdigit:]]{40}$ ]]; then
    echo "此脚本需要唯一可用的 Apple Development 签名身份。请在 Xcode 中选择开发团队。" >&2
    exit 1
fi

# Launch Services may still be running an old build from DerivedData.
# Never let a new link, asset copy or signature touch that product.
for folder in .tmp build; do
    if [[ -L "$folder" || ( -e "$folder" && ! -d "$folder" ) ]]; then
        echo "构建目录异常，未写入 ${folder}。" >&2
        exit 1
    fi
done
mkdir -p .tmp build
derived="$(mktemp -d ".tmp/HandyMacLocal-${version}.XXXXXXXX")"

# A Release Swift package can force whole-module optimization. Xcode expects
# one object per source. Request that output with a single compiler thread.
nice -n 15 xcodebuild -project AppleApp/Handy.xcodeproj -scheme HandyMac \
    -configuration Release -sdk macosx -destination "platform=macOS,arch=$(uname -m)" \
    -derivedDataPath "$derived" -jobs 1 -parallel-testing-enabled NO ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO \
    SWIFT_USE_PARALLEL_WHOLE_MODULE_OPTIMIZATION=NO SWIFT_USE_PARALLEL_WMO_TARGETS=NO \
    SWIFT_COMPILATION_MODE=wholemodule 'OTHER_SWIFT_FLAGS=$(inherited) -j1 -num-threads 1' build
app="$derived/Build/Products/Release/HandyMac.app"
if [[ -n "$(find "$app/Contents/Resources" -name VoiceAssets -print -quit)" ]]; then
    echo "标准包内不应包含独立语音资源。" >&2
    exit 1
fi
[[ "$(plutil -extract CFBundleVersion raw "$app/Contents/Info.plist")" == "$version" ]]
[[ "$(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist")" == org.lanremote.handy.mac ]]
if [[ "$(plutil -extract CFBundleIconFile raw "$app/Contents/Info.plist")" != Handy.icns ]] ||
   ! cmp -s AppleApp/Handy.icns "$app/Contents/Resources/Handy.icns"; then
    echo "Handy 图标未正确写入应用，已中止导出。" >&2
    exit 1
fi
codesign --force --options runtime --entitlements AppleApp/HandyMac.entitlements --timestamp=none --sign "$identity" "$app"
team="$(codesign -dvv "$app" 2>&1 | awk -F= '/^TeamIdentifier=/ { print $2 }')"
bash scripts/build-mac-microphone.sh "$derived/Microphone" "$version" "$identity" "$team"
cp "$derived/Microphone/HandyMicrophone.pkg" "$app/Contents/Resources/"
codesign --force --options runtime --entitlements AppleApp/HandyMac.entitlements --timestamp=none --sign "$identity" "$app"
codesign --verify --deep --strict "$app"
requirement="$(codesign -d -r- "$app" 2>&1)"
[[ "$requirement" == *'anchor apple generic'* && "$requirement" != *cdhash* ]]
# Reserve the version atomically. Keep only the verified export launchable.
mkdir "$destination"
mv "$app" "$destination/HandyMac.app"
codesign --verify --deep --strict "$destination/HandyMac.app"
echo "$destination/HandyMac.app"
