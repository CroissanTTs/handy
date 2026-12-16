param(
    [string]$Python = 'python',
    [string]$JavaHome = $env:JAVA_HOME,
    [string]$Clang
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $JavaHome) { $JavaHome = 'C:\Program Files\Java\jdk-21' }
Push-Location $projectRoot
try {
    & $Python -m pytest tests -q
    if ($LASTEXITCODE -ne 0) { throw 'Python tests failed.' }
    & $Python scripts/prepare.py --downloads-only
    if ($LASTEXITCODE -ne 0) { throw 'Verified test dependency download failed.' }
    $out = Join-Path $projectRoot 'tests\java\out'
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    $source = Join-Path $projectRoot 'android\app\src\main\java\com\limelight\control'
    $zxing = Join-Path $projectRoot '.cache\core-3.5.3.jar'
    & "$JavaHome\bin\javac.exe" -encoding UTF-8 -cp $zxing -d $out `
        "$source\HandyKind.java" 'tests/java/HandyKindTest.java' "$source\ChineseUi.java" "$source\HostAddress.java" "$source\Macro.java" "$source\PanelInput.java" "$source\QrDecoder.java" "$source\ApprovalRequest.java" "$source\RtspDiagnostics.java" `
        "$source\SessionTraffic.java" "$source\TrackpadInput.java" "$source\LocalPointer.java" "$source\ScrollJoystick.java" "$source\StreamProfile.java" "$source\TiltPointer.java" "$source\OfficeStatus.java" `
        "$source\AbsoluteRemotePointer.java" "$source\DeskMotionPointer.java" "$source\MouseModeState.java" "$source\MouseJoystick.java" `
        "$source\OfficeInputQueue.java" "$source\MouseCoordinates.java" "$source\RemoteCalibration.java" `
        "$source\DiagnosticEnvelope.java" "$source\DiagnosticQueue.java" `
        "$source\OfficeFrame.java" "$source\OfficeAuth.java" "$source\OfficeFrameOrder.java" "$source\OfficePacketReader.java" "$source\OfficeVideoFrame.java" "$source\OfficeVideoLifecycle.java" `
        'tests/java/ControlCoreTest.java' 'tests/java/QrDecodeTest.java' 'tests/java/ApprovalRequestTest.java' 'tests/java/RtspDiagnosticsTest.java' `
        'tests/java/SessionTrafficTest.java' 'tests/java/TrackpadInputTest.java' 'tests/java/StreamProfileTest.java' `
        'tests/java/DiagnosticEnvelopeTest.java' 'tests/java/DiagnosticQueueTest.java' `
        'tests/java/OfficeFrameTest.java' 'tests/java/OfficeAuthTest.java' 'tests/java/OfficeFrameOrderTest.java' 'tests/java/OfficePacketReaderTest.java' 'tests/java/OfficeDesktopLifecycleTest.java' 'tests/java/OfficeConnectionPolicyTest.java' `
        'tests/java/LocalPointerTest.java' 'tests/java/ScrollJoystickTest.java' 'tests/java/TiltPointerTest.java' 'tests/java/OfficeStatusTest.java' 'tests/java/OfficeVideoFrameTest.java' 'tests/java/OfficeVideoLifecycleTest.java' 'tests/java/OfficeVideoSurfaceTest.java' 'tests/java/OfficeActivityLifecycleTest.java' `
        'tests/java/AbsoluteRemotePointerTest.java' 'tests/java/DeskMotionPointerTest.java' 'tests/java/MouseModeStateTest.java' 'tests/java/MouseJoystickTest.java' 'tests/java/MouseEntryTest.java' 'tests/java/MouseSensorsLifecycleTest.java' 'tests/java/MouseActivityLifecycleTest.java' `
        'tests/java/OfficeInputQueueTest.java' 'tests/java/MouseCoordinatesTest.java' 'tests/java/RemoteCalibrationTest.java' 'tests/java/GameDecoderSetupTest.java'
    if ($LASTEXITCODE -ne 0) { throw 'Java core/QR test compilation failed.' }
    & "$JavaHome\bin\javac.exe" -encoding UTF-8 -d $out 'android/app/src/main/java/com/limelight/discovery/LanDiscoveryProbe.java' 'tests/java/LanDiscoveryProbeTest.java'
    if ($LASTEXITCODE -ne 0) { throw 'LAN discovery test compilation failed.' }
    & "$JavaHome\bin\java.exe" -cp $out LanDiscoveryProbeTest
    if ($LASTEXITCODE -ne 0) { throw 'LAN discovery test failed.' }
    foreach ($test in @('ControlCoreTest', 'QrDecodeTest', 'ApprovalRequestTest', 'RtspDiagnosticsTest', 'SessionTrafficTest', 'DiagnosticEnvelopeTest', 'DiagnosticQueueTest', 'TrackpadInputTest', 'LocalPointerTest', 'ScrollJoystickTest', 'StreamProfileTest', 'OfficeFrameTest', 'OfficeAuthTest', 'com.limelight.control.OfficeFrameOrderTest', 'OfficePacketReaderTest', 'OfficeDesktopLifecycleTest', 'OfficeConnectionPolicyTest', 'TiltPointerTest', 'com.limelight.control.OfficeStatusTest', 'com.limelight.control.OfficeVideoFrameTest', 'com.limelight.control.OfficeVideoLifecycleTest', 'OfficeVideoSurfaceTest', 'OfficeActivityLifecycleTest', 'AbsoluteRemotePointerTest', 'DeskMotionPointerTest', 'HandyKindTest', 'MouseModeStateTest', 'MouseJoystickTest', 'MouseEntryTest', 'MouseSensorsLifecycleTest', 'MouseActivityLifecycleTest', 'OfficeInputQueueTest', 'MouseCoordinatesTest', 'RemoteCalibrationTest', 'GameDecoderSetupTest')) {
        & "$JavaHome\bin\java.exe" -cp "$out;$zxing" $test
        if ($LASTEXITCODE -ne 0) { throw "$test failed." }
    }
    $httpSource = Join-Path $projectRoot 'android\app\src\main\java\com\limelight\nvstream\http'
    & "$JavaHome\bin\javac.exe" -encoding UTF-8 -d $out "$httpSource\HostHttpResponseException.java" "$httpSource\PairingCompletion.java" 'tests/java/PairingCompletionTest.java'
    if ($LASTEXITCODE -ne 0) { throw 'Pairing completion test compilation failed.' }
    & "$JavaHome\bin\java.exe" -cp $out com.limelight.nvstream.http.PairingCompletionTest
    if ($LASTEXITCODE -ne 0) { throw 'Pairing completion test failed.' }
    $nativeArgs = @{JavaHome=$JavaHome; Test=$true}
    if ($Clang) { $nativeArgs.Clang = $Clang }
    & scripts/build-native.ps1 @nativeArgs
    & "$JavaHome\bin\javac.exe" -encoding UTF-8 -cp $out -d $out tests/java/Utf8BoundsTest.java
    if ($LASTEXITCODE -ne 0) { throw 'UTF-8 bounds test compilation failed.' }
    & "$JavaHome\bin\java.exe" "-Djava.library.path=$out" -cp $out Utf8BoundsTest
    if ($LASTEXITCODE -ne 0) { throw 'UTF-8 bounds test failed.' }
    Write-Output 'All automated Python, Java QR/control, and actual JNI UTF-8 checks passed.'
} finally { Pop-Location }
