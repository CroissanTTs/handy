param(
    [string]$Python = 'python',
    [string]$JavaHome = $env:JAVA_HOME,
    [string]$Sdk = $env:ANDROID_HOME,
    [string]$Clang,
    [string]$Gradle,
    [switch]$SkipPrepare,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $JavaHome) { $JavaHome = 'C:\Program Files\Java\jdk-21' }
if (-not $Sdk) { $Sdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
if (-not (Test-Path -LiteralPath "$JavaHome\bin\javac.exe")) { throw 'JDK missing; pass -JavaHome.' }
$javacVersion = & "$JavaHome\bin\javac.exe" --version
if ($LASTEXITCODE -ne 0 -or $javacVersion -notmatch '^javac 21(\.|$)') { throw 'JDK 21 is required; pass -JavaHome pointing to JDK 21.' }
if (-not (Test-Path -LiteralPath "$Sdk\platforms\android-37.0\android.jar")) { throw 'Install Android SDK Platform 37.0 revision 2, then pass -Sdk. targetSdk remains 36.' }
$platformProperties = Join-Path $Sdk 'platforms\android-37.0\source.properties'
if (-not (Test-Path -LiteralPath $platformProperties) -or
    -not ((Get-Content -LiteralPath $platformProperties -Raw) -match '(?m)^AndroidVersion\.ApiLevel=37\.0\s*$')) {
    throw 'The unmodified Android SDK Platform 37.0 metadata is required.'
}
if (-not $SkipPrepare) {
    & $Python (Join-Path $PSScriptRoot 'prepare.py')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency preparation failed.' }
}
$nativeArgs = @{JavaHome=$JavaHome}
if ($Clang) { $nativeArgs.Clang = $Clang }
& (Join-Path $PSScriptRoot 'build-native.ps1') @nativeArgs
$oldJavaHome, $oldAndroidHome = $env:JAVA_HOME, $env:ANDROID_HOME
try {
    $env:JAVA_HOME, $env:ANDROID_HOME = $JavaHome, $Sdk
    $properties = Join-Path $projectRoot 'android\local.properties'
    if (-not (Test-Path -LiteralPath $properties)) {
        $escapedSdk = $Sdk.Replace('\', '/').Replace(':', '\:')
        [System.IO.File]::WriteAllText($properties, "sdk.dir=$escapedSdk`n", [System.Text.UTF8Encoding]::new($false))
    }
    $gradleArgs = @('--no-daemon', '--console=plain', ':app:assembleNonRootDebug')
    if ($Offline) { $gradleArgs += '--offline' }
    $voiceArgs = @('--platform', 'android')
    if ($Offline) { $voiceArgs += '--offline' }
    & $Python (Join-Path $PSScriptRoot 'prepare-voice.py') @voiceArgs
    if ($LASTEXITCODE -ne 0) { throw 'Android speech runtime verification failed.' }
    if ($Gradle) {
        $Gradle = (Resolve-Path -LiteralPath $Gradle -ErrorAction Stop).Path
    } else {
        $Gradle = Join-Path $projectRoot 'android\gradlew.bat'
    }
    Push-Location (Join-Path $projectRoot 'android')
    try {
        & $Gradle @gradleArgs
        if ($LASTEXITCODE -ne 0) { throw 'Android Gradle build failed.' }
    } finally { Pop-Location }
    $apk = Join-Path $projectRoot 'android\app\build\outputs\apk\nonRoot\debug\app-nonRoot-debug.apk'
    if (-not (Test-Path -LiteralPath $apk)) { throw "Expected APK missing: $apk" }
    Get-FileHash -Algorithm SHA256 -LiteralPath $apk
} finally { $env:JAVA_HOME, $env:ANDROID_HOME = $oldJavaHome, $oldAndroidHome }
