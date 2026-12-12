param(
    [string]$Python = 'python',
    [ValidatePattern('^\d+\.\d+(\.\d+)?$')]
    [string]$Version = '0.1',
    [switch]$SkipBuildWindows,
    [switch]$BuildAndroid,
    [switch]$WindowsOnly,
    [string]$JavaHome = $env:JAVA_HOME,
    [string]$Clang,
    [string]$WindowsBuildPath = '.cache/packaged'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$name = if ($WindowsOnly) { "LANRemote-Windows-v$Version" } else { "LANRemote-Windows-Android-v$Version" }
$dist = Join-Path $projectRoot 'dist'
$target = Join-Path $dist $name
$archive = Join-Path $dist "$name.zip"
$standalone = Join-Path $dist "LANRemote-v$Version.apk"
$outputs = @($target, $archive)
if (-not $WindowsOnly) { $outputs += $standalone }
foreach ($path in $outputs) {
    if (Test-Path -LiteralPath $path) { throw "Output already exists; preserve or move it before packaging again: $path" }
}
Push-Location $projectRoot
$oldPythonPath = $env:PYTHONPATH
try {
    if ($WindowsOnly -and $BuildAndroid) { throw 'WindowsOnly cannot be combined with BuildAndroid.' }
    if ($BuildAndroid) {
        $buildArgs = @{Python=$Python; JavaHome=$JavaHome}
        if ($Clang) { $buildArgs.Clang = $Clang }
        & scripts/build-android.ps1 @buildArgs
    }
    $apk = Join-Path $projectRoot 'android\app\build\outputs\apk\nonRoot\debug\app-nonRoot-debug.apk'
    if (-not $WindowsOnly -and -not (Test-Path -LiteralPath $apk)) { throw 'Build Android first: scripts/build-android.ps1' }
    if (-not $SkipBuildWindows) {
        # Support the documented venv and the initial build's isolated package target.
        if (Test-Path -LiteralPath '.cache\python\PyInstaller') {
            $env:PYTHONPATH = "$projectRoot\.cache\python;$projectRoot;$oldPythonPath"
        }
        & $Python -m PyInstaller --noconfirm --onedir --windowed --name LANRemote --paths $projectRoot `
            --distpath $WindowsBuildPath --workpath .cache/pyinstaller --specpath .cache `
            --exclude-module numpy --exclude-module matplotlib --exclude-module scipy --exclude-module torch `
            --exclude-module pandas --exclude-module IPython --exclude-module pytest --hidden-import pystray._win32 --collect-all av windows/host.py
        if ($LASTEXITCODE -ne 0) { throw 'Windows executable build failed.' }
    }
    $windowsBuild = Join-Path $WindowsBuildPath 'LANRemote'
    if (-not (Test-Path -LiteralPath (Join-Path $windowsBuild 'LANRemote.exe'))) { throw 'Missing Windows executable.' }
    # Always unpack the verified original distribution into a fresh staging directory.
    $staging = Join-Path $projectRoot ('.cache\package-input-' + [Guid]::NewGuid().ToString('N'))
    $prepareCode = @'
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from windows.host_core import verify_digest, safe_extract
root=Path.cwd()
entry=json.loads((root/'dependencies.lock.json').read_text())['downloads']['sunshine']
archive=root/'.cache'/entry['file']
verify_digest(archive, entry['sha256'])
safe_extract(archive, Path(sys.argv[1]))
'@
    & $Python -c $prepareCode $staging
    if ($LASTEXITCODE -ne 0) { throw 'Sunshine archive verification/extraction failed.' }
    New-Item -ItemType Directory -Path $target -Force | Out-Null
    Copy-Item -Path (Join-Path $windowsBuild '*') -Destination $target -Recurse
    $sunshineSource = Join-Path $staging 'Sunshine'
    $sunshineTarget = Join-Path $target 'Sunshine'
    New-Item -ItemType Directory -Path $sunshineTarget | Out-Null
    foreach ($file in Get-ChildItem -LiteralPath $sunshineSource -Recurse -File) {
        $relative = $file.FullName.Substring($sunshineSource.Length + 1)
        if ($relative -match '(^|[\\/])config([\\/]|$)' -or $file.Extension -in @('.log', '.pem', '.key', '.pfx', '.p12') `
            -or $file.Name -match '(^|[-_])(state|credentials)([-_.]|$)') { continue }
        $destination = Join-Path $sunshineTarget $relative
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
        Copy-Item -LiteralPath $file.FullName -Destination $destination
    }
    if (-not $WindowsOnly) {
        New-Item -ItemType Directory -Path (Join-Path $target 'Android') | Out-Null
        Copy-Item -LiteralPath $apk -Destination (Join-Path $target "Android\LANRemote-v$Version.apk")
        Copy-Item -LiteralPath $apk -Destination $standalone
    }
    Copy-Item -LiteralPath 'README.md', 'LICENSE', 'dependencies.lock.json' -Destination $target
    $comparisonDoc = Join-Path $projectRoot "docs\rtsp-timeout-comparison-$Version.md"
    if ($WindowsOnly -and (Test-Path -LiteralPath $comparisonDoc)) {
        Copy-Item -LiteralPath $comparisonDoc -Destination (Join-Path $target 'README.md')
    }
    $releaseDoc = Join-Path $projectRoot "docs\release-$Version.md"
    if ($WindowsOnly -and (Test-Path -LiteralPath $releaseDoc)) {
        Copy-Item -LiteralPath $releaseDoc -Destination (Join-Path $target 'README.md')
    }
    [IO.File]::WriteAllText((Join-Path $target 'VERSION.txt'), "LAN Remote v$Version`r`n", [Text.UTF8Encoding]::new($false))
    Copy-Item -LiteralPath 'windows\firewall.ps1', 'windows\start.cmd' -Destination $target
    if ($WindowsOnly) {
        Copy-Item -LiteralPath 'windows\rtsp-60s-test.cmd', 'windows\rtsp-10s-baseline.cmd' -Destination $target
    }
    Copy-Item -LiteralPath 'docs', 'third_party' -Destination $target -Recurse
    $licenses = Join-Path $target 'third_party'
    Copy-Item -LiteralPath 'android\LICENSE.txt' -Destination (Join-Path $licenses 'Moonlight-LICENSE.txt')
    # Ship the source changes and build recipe with this GPL-based proof of concept.
    $sourceTarget = Join-Path $target 'source'
    New-Item -ItemType Directory -Path $sourceTarget | Out-Null
    Copy-Item -LiteralPath 'windows', 'scripts', 'native', 'patches', 'docs', 'third_party', 'requirements-build.txt', 'dependencies.lock.json', 'README.md', 'LICENSE' -Destination $sourceTarget -Recurse
    $ipadTarget = Join-Path $sourceTarget 'ipad'
    New-Item -ItemType Directory -Path $ipadTarget | Out-Null
    Copy-Item -LiteralPath 'ipad\Package.swift', 'ipad\Sources', 'ipad\Tests', 'ipad\Example' -Destination $ipadTarget -Recurse
    $testTarget = Join-Path $sourceTarget 'tests'
    New-Item -ItemType Directory -Path "$testTarget\java", "$testTarget\native" -Force | Out-Null
    Copy-Item -Path 'tests\*.py' -Destination $testTarget
    Copy-Item -Path 'tests\java\*.java' -Destination "$testTarget\java"
    Copy-Item -Path 'tests\native\*.c' -Destination "$testTarget\native"
    $licenseCode = @'
import importlib.metadata, shutil, sys
from pathlib import Path
target=Path(sys.argv[1])/'python'
for name in ('qrcode','pillow','PyInstaller','altgraph','packaging','pefile','pyinstaller-hooks-contrib','pywin32-ctypes','setuptools','colorama','cryptography','cffi','pycparser','typing-extensions','pystray','six','av'):
    dist=importlib.metadata.distribution(name)
    for file in dist.files or []:
        if any(term in file.name.upper() for term in ('LICENSE','COPYING','NOTICE')) and '.dist-info/' in str(file).replace('\\','/'):
            source=Path(dist.locate_file(file))
            if source.is_file():
                dest=target/name/file.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source,dest)
'@
    & $Python -c $licenseCode $licenses
    if ($LASTEXITCODE -ne 0) { throw 'Collecting Python dependency licenses failed.' }
    Get-ChildItem -LiteralPath $sourceTarget -Directory -Recurse | Where-Object Name -eq '__pycache__' | ForEach-Object {
        # Delete only generated Python cache under the just-created source staging tree.
        $resolved = $_.FullName
        if (-not $resolved.StartsWith($sourceTarget + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Source cache path escaped package.' }
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
    $manifest = Get-ChildItem -LiteralPath $target -Recurse -File | Sort-Object FullName | ForEach-Object {
        $hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        "$hash  $($_.FullName.Substring($target.Length + 1).Replace('\', '/'))"
    }
    [IO.File]::WriteAllLines((Join-Path $target 'SHA256SUMS.txt'), $manifest, [Text.UTF8Encoding]::new($false))
    Compress-Archive -LiteralPath $target -DestinationPath $archive -CompressionLevel Optimal
    $hashTargets = @($archive)
    if (-not $WindowsOnly) { $hashTargets += $standalone }
    Get-FileHash -Algorithm SHA256 -LiteralPath $hashTargets
    Write-Output "Packaged: $target"
} finally { $env:PYTHONPATH = $oldPythonPath; Pop-Location }
