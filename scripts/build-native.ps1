param(
    [string]$Clang = $env:HANDY_CLANG,
    [string]$JavaHome = $env:JAVA_HOME,
    [switch]$Test
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $JavaHome) { $JavaHome = 'C:\Program Files\Java\jdk-21' }
if (-not $Clang) { $Clang = (Get-Command -Name clang.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source }
if (-not $Clang -or -not (Test-Path -LiteralPath $Clang -PathType Leaf)) { throw 'Pass -Clang or set HANDY_CLANG to an LLVM clang supporting Android targets and lld.' }
if (-not (Test-Path -LiteralPath (Join-Path $JavaHome 'include\jni.h'))) { throw 'JDK JNI headers not found; pass -JavaHome.' }
$common = @('-fuse-ld=lld','-shared','-nostdlib','-fPIC','-ffreestanding','-fno-builtin','-fno-stack-protector','-O2',
    "-I$projectRoot\native\include", "-I$JavaHome\include")
$source = Join-Path $projectRoot 'native\utf8_bridge.c'
if ($Test) {
    $out = Join-Path $projectRoot 'tests\java\out'
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    & $Clang '--target=x86_64-w64-windows-gnu' @common '-DHANDY_TEST_TCP' '-Wl,--entry,DllMainCRTStartup' $source (Join-Path $projectRoot 'tests\native\capture.c') '-o' "$out\lanremote-text.dll"
    if ($LASTEXITCODE -ne 0) { throw 'Native JNI test library build failed.' }
    & "$JavaHome\bin\javac.exe" -encoding UTF-8 -d $out (Join-Path $projectRoot 'android\app\src\main\java\com\limelight\nvstream\jni\Utf8Bridge.java') (Join-Path $projectRoot 'tests\java\NativeUtf8BridgeTest.java')
    if ($LASTEXITCODE -ne 0) { throw 'JNI regression test compilation failed.' }
    & "$JavaHome\bin\java.exe" "-Djava.library.path=$out" -cp $out NativeUtf8BridgeTest
    if ($LASTEXITCODE -ne 0) { throw 'JNI UTF-8 regression test failed.' }
} else {
    $targets = @{'arm64-v8a'='aarch64-linux-android21';'armeabi-v7a'='armv7a-linux-androideabi21';'x86'='i686-linux-android21';'x86_64'='x86_64-linux-android21'}
    foreach ($abi in $targets.Keys) {
        $output = Join-Path $projectRoot "android\app\src\main\jniLibs\$abi"
        if (-not (Test-Path -LiteralPath "$output\libmoonlight-core.so")) { throw "Missing official Moonlight core for $abi; run prepare.py first." }
        & $Clang "--target=$($targets[$abi])" @common '-Wl,-soname,liblanremote-text.so' '-Wl,-z,max-page-size=16384' '-Wl,--no-undefined' '-Wl,--allow-shlib-undefined' $source "-L$output" '-lmoonlight-core' '-o' "$output\liblanremote-text.so"
        if ($LASTEXITCODE -ne 0) { throw "JNI bridge build failed for $abi" }
        Write-Output "Built standard UTF-8 JNI bridge: $abi"
    }
}
