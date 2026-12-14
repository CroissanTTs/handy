param(
    [string]$Python = 'python',
    [ValidatePattern('^\d+\.\d+(\.\d+)?(-rc\.\d+)?$')]
    [string]$Version = '0.12.0-rc.1',
    [switch]$SkipBuildWindows,
    [switch]$BuildAndroid,
    [switch]$WindowsOnly,
    [string]$JavaHome = $env:JAVA_HOME,
    [string]$Clang,
    [string]$WindowsBuildPath,
    [switch]$Voice
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$oldPythonPath = $env:PYTHONPATH
Push-Location $projectRoot
try {
    if ($WindowsOnly -and $BuildAndroid) { throw 'WindowsOnly cannot be combined with BuildAndroid.' }
    if ($BuildAndroid) {
        $buildArgs = @{Python=$Python; JavaHome=$JavaHome; Voice=$Voice}
        if ($Clang) { $buildArgs.Clang = $Clang }
        & (Join-Path $PSScriptRoot 'build-android.ps1') @buildArgs
    }
    if (Test-Path -LiteralPath '.cache\python\PyInstaller') {
        $env:PYTHONPATH = "$projectRoot\.cache\python;$projectRoot;$oldPythonPath"
    }
    $packageArgs = @('--version', $Version)
    if ($Voice) { $packageArgs += '--voice' }
    if ($WindowsOnly) { $packageArgs += '--windows-only' }
    if ($SkipBuildWindows) { $packageArgs += '--skip-build-windows' }
    if ($WindowsBuildPath) { $packageArgs += @('--windows-build-path', $WindowsBuildPath) }
    & $Python (Join-Path $PSScriptRoot 'package_windows.py') @packageArgs
    if ($LASTEXITCODE -ne 0) { throw 'Windows packaging or synthetic verification failed.' }
} finally {
    $env:PYTHONPATH = $oldPythonPath
    Pop-Location
}
