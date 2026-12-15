# Android implementation

## 0.13 常规桌面与横屏

新版的主入口是 `OfficeActivity`。连接前先显示进度。检测到可用画面和本轮权限后才显示对应的工具。主机是否允许输入与本地鼠标开关分开判断。默认保持电脑分辨率。用户主动选定的 1080p 与本地缩放互相独立。

- `HomeLayout` 按可用宽高排电脑和应用，调整列数时保留当前行。独立鼠标页在横屏分栏，体感校准的物理握持方向不随 UI 横竖切换。
- `OfficeToolbar` 在窄屏把放不下的完整按钮放进「更多」。横屏收起后保留恢复工具入口和已获授权的输入菜单。系统栏的控制只针对当前手机窗口。
- `DesktopViewport` 和 `TypingZoom` 只改变本地视图。用统一变换绘制桌面、视频与光标。手势按两指距离相对于平移量的变化判定缩放或滚动，缩放时不会注入移动、点击和滚轮。实时移动默认开启，持久开关独立于旧版其他鼠标偏好。
- `InputDock` 保持系统输入连接，横向空间不足时用滚动功能键行，剩余高度不足时将键盘操作与桌面预览并排显示。`BatchEditor` 与 `SpeechUi` 按实测可用高度排列草稿和确认键。详情见[手机输入](mobile-input-013.md)。
- `FileTransferActivity` 通过独立 TLS 连接读取被控端已授权的位置、浏览分页目录和传输文件。权限变化后刷新位置，目标失效时丢弃待上传选择。详见[文件授权](files-v2.md)及[模拟器验收](../tests/android/README.md)。

## Initial Game prototype (historical)

The following notes describe the original streaming prototype. See the current [Android connection guide](android-channels.md) for normal sessions. Current Handy approval and legacy PIN pairing are separate flows.

The Android fork remains Moonlight v12.2 (`b48494cb96bff23d8886c4775cc4f39a1075495d`), with its existing pairing, streaming, touch, hardware keyboard and mouse implementation. QR import adds an address; the standard host PIN authentication remains required.

## Control panel

`Game` attaches a native `ControlPanel` above the stream `FrameLayout`. Tap 控制面板 to expand; its scroll area uses at most half of the screen. It provides arrow/navigation keys, F1–F12, Ctrl/Alt/Shift/Win toggles, common combinations, committed Unicode text, and a stop/release button. Text entry and panel editing temporarily release pointer capture and suppress the stream's key handlers. The panel is enabled only after `connectionStarted`.

Long press a custom button to edit/delete/reorder it. The + button adds a button. JSON opens the local panel definition, saved in the app's private `remote_panel` preferences as `layout_v1`:

```json
[{"label":"保存并输入","macro":"key CTRL+S\nwait 200\ntext 你好 👋"}]
```

All text editors set `IME_FLAG_NO_EXTRACT_UI | IME_FLAG_NO_FULLSCREEN`; dialogs use `ADJUST_RESIZE`, and the button editor places its fields inside a `ScrollView`. This keeps the separate name and macro fields accessible with a landscape keyboard. The coordinator verified both fields can be filled independently; the final save/JSON-persistence readback remains pending.

Only `key`, `wait`, and `text` commands are accepted. There is no shell, script engine, remote download or host-side macro API. The client permits at most 48 buttons; each macro permits 100 steps, 60 seconds total execution, and 16 KiB cumulative UTF-8 text. Modifier prefixes must precede one supported key. Macro execution uses a background worker; every packet and held-key change is serialized through `PanelInput`. Stop, collapse, canceled touch, focus loss, pause, destruction, connection failure and disconnect cancel macros and release the panel's held keys. A macro replacement cancels its predecessor before starting.

The wire key representation is `(short)(0x8000 | WindowsVK)`, matching `KeyboardTranslator`; down/up are 3/4 and Shift/Ctrl/Alt/Meta flags are 1/2/4/8.

`MoonBridge.sendUtf8Text` forwards to `Utf8Bridge.send`, which encodes with `StandardCharsets.UTF_8`, rejects null or more than 16 KiB, and passes a byte array to `liblanremote-text`. The tiny JNI shim forwards the explicit byte length to the unchanged core's `LiSendUtf8TextEvent`. This avoids JNI modified UTF-8 corrupting Emoji/supplementary code points or changing embedded U+0000. MoonBridge loads `moonlight-core` in its existing static initializer before the wrapper is called; Utf8Bridge loads only `lanremote-text`, so the helper can also be tested with a standalone capture library.

## QR flow

On the PC list, tap + and choose 扫描连接二维码. `QrScannerActivity` is not exported. It requests optional camera permission, previews through the native legacy Camera API, and decodes QR luminance frames on a background executor with ZXing core 3.5.3. Both permission denial and camera failure retain manual entry. A confirmation shows the parsed host and port before launching `AddComputerManually`; its queue waits for the service binder to become ready before adding the host.

Every camera/decode callback captures a camera-session generation. Closing or pausing the camera invalidates the generation; an old decode cannot display a confirmation or install a callback after a subsequent resume. Delayed retry callbacks use the same generation check.

The only accepted payload is `lanremote://add?host=<IP-or-hostname>&port=<1-65535>` (maximum 512 characters). IPv6, including percent-encoded colon characters, is accepted and normalized to bracketed address syntax. Credentials, unknown/repeated query fields, path/fragment injection and invalid ports are rejected without DNS or network access during parsing. Standard IPv4 virtual-network addresses are allowed.

First launch sets 1920×1080, 60 FPS, 20 Mbps, latency pacing and performance statistics before XML defaults. Existing resolution preferences are preserved. Android app backup is disabled. All external connectivity-test calls and STUN discovery paths are disabled, including the manual network diagnostic action; explicit help links remain browser actions.

## Verification

Core tests were written first and observed failing before implementation. From the repository root:

```powershell
$jdk = 'C:\Program Files\Java\jdk-21\bin'
$core = 'android\app\src\main\java\com\limelight\control'
New-Item -ItemType Directory -Force tests\java\out | Out-Null
& "$jdk\javac.exe" -encoding UTF-8 -d tests\java\out "$core\HostAddress.java" "$core\Macro.java" "$core\PanelInput.java" tests\java\ControlCoreTest.java
& "$jdk\java.exe" -cp tests\java\out ControlCoreTest
$zxing = (rg --files "$env:USERPROFILE\.gradle\caches" | Select-String 'core-3.5.3.jar$' | Select-Object -First 1).ToString()
& "$jdk\javac.exe" -encoding UTF-8 -cp $zxing -d tests\java\out "$core\QrDecoder.java" "$core\HostAddress.java" tests\java\QrDecodeTest.java
& "$jdk\java.exe" -cp "tests\java\out;$zxing" QrDecodeTest
```

`ControlCoreTest` passes address validation, macro bounds, invalid command rejection, exact Unicode preservation, not-ready/disconnected/closed input gating, modifier flags/releases, and cancellation during a background wait. `QrDecodeTest` uses an actual encoded QR frame and passes decoding at all four rotations plus a blank-frame rejection. An earlier source/API check compiled the new Android classes against Android SDK 36 and ZXing with host-interface stubs; this historical check is not a device test or the final toolchain. Final standard Gradle assembly passed without a temporary Maven init script, using unmodified SDK Platform 37.0 revision 2, Build-tools 36.1.0, JDK 21, upstream AGP 9.4.0/Gradle 9.7.1/OkHttp 5.5.0, with targetSdk 36. APK v1/v2 signatures verify, and all four ABIs contain the UTF-8 bridge. Current integration results are recorded in `docs/validation.md`.

The review correction additionally passed `NativeUtf8BridgeTest` through the actual Windows JNI capture DLL: Chinese, Emoji, supplementary characters, embedded U+0000, and newlines produce byte-for-byte standard UTF-8. `Utf8BoundsTest` accepts exactly 16 KiB of Emoji and rejects null and inputs exceeding the byte bound. To reproduce after building the capture DLL (`scripts/build-native.ps1 -Test`):

```powershell
& "$jdk\javac.exe" -encoding UTF-8 -d tests\java\out android\app\src\main\java\com\limelight\nvstream\jni\Utf8Bridge.java tests\java\NativeUtf8BridgeTest.java tests\java\Utf8BoundsTest.java
& "$jdk\java.exe" '-Djava.library.path=tests/java/out' -cp tests\java\out NativeUtf8BridgeTest
& "$jdk\java.exe" '-Djava.library.path=tests/java/out' -cp tests\java\out Utf8BoundsTest
```

Real camera permission/preview behavior, IME composition, streaming latency, and host-side Unicode/key behavior require physical Android/Windows end-to-end testing. No device or live host session has been asserted as tested by this implementation task.

## Pairing integration follow-up

During coordinating-task emulator testing, the host accepted a client pairing secret but Android encountered a truncated HTTP response. The supplied stack points to OkHttp's `Http1ExchangeCodec.FixedLengthSource.read`, meaning EOF occurred before the advertised Content-Length was consumed. Existing clients already disable idle connection pooling. A read-only localhost probe of 20 fresh `serverinfo` requests with keep-alive and 20 with explicit close received all declared bytes in every sample; the pairing-specific failure remains unproven as a stale-socket issue. No partial XML acceptance, authentication bypass, or speculative pairing retry was added.

`NvHTTP` no longer logs request queries, response payloads, exception messages or stack traces from its HTTP text helper, including in debug builds. Logs contain only endpoint path and numeric status, or a generic request-failed status. HTTP 404 and other HTTP status exceptions use path/status-only messages; response bodies close even if reading throws. Temporary diagnostic code was removed and the exact strict response helper restored before the final successful rebuild; no partial XML acceptance was added.

The additional invalid-context probe passed 20/20 `/pair` responses (98/98 bytes) on Windows loopback. Through the isolated emulator's `10.0.2.2` route, native `nc` also received 3/3 complete `/pair` responses and 3/3 complete `serverinfo` responses after accounting for adb shell newline conversion. An explicit `Connection: close` GET header was tried as a compatibility experiment and subsequently removed when restoring the upstream request behavior. It was not established as a pairing fix. Later coordinator diagnostics captured 575 of an advertised 576 response bytes on Emulator 36.3.10's old slirp/eth0 path. After enabling WiFiPacketStream, disabling mobile data and connecting AndroidWifi on wlan0, the final strict APK passed a direct `10.0.2.2:47989` smoke test without an observer proxy: PIN pairing, application list, connected desktop stream and ready/visible panel. The truncation did not recur on this netsim Wi-Fi path; no application HTTP bypass was used and the failure is not attributed to an OkHttp version. The emulator reported 1920×1080 at approximately 21.41 fps using `c2.goldfish.hevc.decoder`; this is not a 60 fps or physical-device performance result. Formal UI testing also passed camera-permission denial with manual-entry fallback. The editor revision rebuilt successfully and reconnected to the stream; final button save/JSON-persistence readback remains pending.
