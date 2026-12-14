#!/usr/bin/env bash
# Prepare a separate, reproducible Apple tree without checking out, resetting,
# applying a patch in the user's workspace, or launching the app.
set -euo pipefail
umask 077
base=a197d88b8f5496ec7cd37f4b9cacdb80edb95ab8
ref="${1:-}"
[[ "$ref" =~ ^[0-9a-f]{40}$ ]] || { echo '请传入 Windows 分支完整的提交号。' >&2; exit 1; }
mode="${2:---build}"
case "$mode" in
    --prepare-only|--build|--build-voice) ;;
    *) echo '只接受 --prepare-only、--build 或 --build-voice' >&2; exit 1 ;;
esac
if [[ "$mode" != --prepare-only && "$(uname -s)" != Darwin ]]; then
    echo '请在装有 Xcode 的 Mac 上构建。' >&2
    exit 1
fi
root="$(git rev-parse --show-toplevel)"
cd "$root"
git cat-file -e "$ref^{commit}"
if ! git cat-file -e "$base^{commit}" 2>/dev/null; then
    git fetch --no-tags origin "$base"
fi
[[ ! -L build ]] || { echo 'build 是符号链接，已停止。' >&2; exit 1; }
mkdir -p build
dest="$(mktemp -d "$root/build/HandyMac-029.XXXXXXXX")"
echo "新建副本 $dest"
git -c core.autocrlf=false archive --format=tar "$base" AppleApp ipad LICENSE docs/protocol \
    scripts/check-mac-entry.sh scripts/build-mac-local.sh scripts/MacEntryCheck.swift |
    tar -xf - -C "$dest"
git show "$ref:docs/collaboration/mac-native-input.patch" > "$dest/changes.patch"
for path in scripts/prepare-voice.py scripts/voice.lock.json; do
    git show "$ref:$path" > "$dest/$path"
done
cd "$dest"
(
    unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR
    export GIT_CEILING_DIRECTORIES="$(cd .. && pwd -P)"
    if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        echo '未能隔离当前 Git 工作区，已停止。' >&2
        exit 1
    fi
    git -c core.autocrlf=false apply --check --unidiff-zero --whitespace=error changes.patch
    git -c core.autocrlf=false apply --unidiff-zero --whitespace=error changes.patch
)
[[ "$(awk '$1 == "CURRENT_PROJECT_VERSION:" { print $2 }' AppleApp/project.yml)" == 29 ]]
[[ "$(grep -c 'CURRENT_PROJECT_VERSION = 29;' AppleApp/Handy.xcodeproj/project.pbxproj)" == 2 ]]
echo "工程 $dest/AppleApp/Handy.xcodeproj"
if [[ "$mode" == --prepare-only ]]; then exit 0; fi
if [[ "$mode" == --build-voice ]]; then
    python3 scripts/prepare-voice.py --platform apple
fi
python3 -B scripts/test_desktop_windows.py
swift test -j 1 --package-path ipad --filter 'PCKeyboard|ActionRecipe|OfflineSpeech|MacSplitState|MacFrameWindow|MacHostMetrics|TransferPermissionTests'
bash scripts/check-mac-entry.sh
bash scripts/build-mac-local.sh
echo "本地签名通过，未启动 $dest/build/Apple-029/HandyMac.app"
