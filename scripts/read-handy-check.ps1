# Snapshot of one local HandyCheck r4, r3 or r2 window. No clipboard, IPC, network or files.
[CmdletBinding()]
param(
    [string]$PackageDirectory
)
$ErrorActionPreference = 'Stop'
$result = [ordered]@{ state = 'unavailable' }
try {
    $folders = if ($PSBoundParameters.ContainsKey('PackageDirectory')) {
        @($PackageDirectory)
    } else {
        @('HandyCheck-Windows-v0.10.14-r4', 'HandyCheck-Windows-v0.10.10-r3',
          'HandyCheck-Windows-v0.10.9-r2') | ForEach-Object { Join-Path $PSScriptRoot "..\dist\$_" }
    }
    $expected = @($folders | ForEach-Object { [IO.Path]::GetFullPath((Join-Path $_ 'HandyCheck.exe')) })
    $apps = @(Get-Process -Name HandyCheck -ErrorAction SilentlyContinue |
        Where-Object { $expected -contains $_.Path })
    if ($apps.Count -gt 1) {
        $result.state = 'ambiguous'
    } elseif ($apps.Count -eq 1) {
        # Never emit the original window title, paths, or exception messages.
        $title = $apps[0].MainWindowTitle
        $prefix = '\AHandy  /  Mac 连接测试  ·  '
        $phases = @{ '待机' = 'idle'; '正在准备' = 'starting'; '未能启动' = 'start_failed'
                     '测试中' = 'running'; '等待核对' = 'pending'; '已结束' = 'ended' }
        $counters = '(测试中|等待核对|已结束)  ·  TCP ([0-9]{1,9})  ·  TLS ([0-9]{1,9})' +
                    '  ·  请求 ([0-9]{1,9})  ·  配对 ([0-9]{1,9})  ·  帧 ([0-9]{1,9})' +
                    '(?:  ·  接收异常 ([0-9]{1,9})  ·  来源不符 ([0-9]{1,9})' +
                    '(?:  ·  ClientHello ([0-9]{1,9})  ·  延长 ([0-9]{1,9})  ·  hello 已写 ([0-9]{1,9}))?)?\z'
        if ($title -cmatch ($prefix + $counters)) {
            $result = [ordered]@{
                state = $phases[$Matches[1]]
                tcp = [int]$Matches[2]
                tls = [int]$Matches[3]
                requests = [int]$Matches[4]
                paired = [int]$Matches[5]
                frames = [int]$Matches[6]
            }
            # Absent in r2. Never invent zero counts for an older build.
            if ($Matches.ContainsKey(7)) {
                $result['acceptErrors'] = [int]$Matches[7]
                $result['filtered'] = [int]$Matches[8]
            }
            if ($Matches.ContainsKey(9)) {
                $result['clientHello'] = [int]$Matches[9]
                $result['extended'] = [int]$Matches[10]
                $result['helloWritten'] = [int]$Matches[11]
            }
        } elseif ($title -cmatch ($prefix + '(待机|正在准备|未能启动)\z')) {
            $result.state = $phases[$Matches[1]]
        } else {
            $result.state = 'unreadable'
        }
    }
} catch {
    $result = [ordered]@{ state = 'unavailable' }
}
$result | ConvertTo-Json -Compress
