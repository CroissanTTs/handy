# Snapshot of one local HandyCheck r2 window. No clipboard, IPC, network or files.
[CmdletBinding()]
param(
    [string]$PackageDirectory = (Join-Path $PSScriptRoot '..\dist\HandyCheck-Windows-v0.10.9-r2')
)
$ErrorActionPreference = 'Stop'
$result = [ordered]@{ state = 'unavailable' }
try {
    $expected = [IO.Path]::GetFullPath((Join-Path $PackageDirectory 'HandyCheck.exe'))
    $apps = @(Get-Process -Name HandyCheck -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $expected })
    if ($apps.Count -gt 1) {
        $result.state = 'ambiguous'
    } elseif ($apps.Count -eq 1) {
        # Never emit the original window title, paths, or exception messages.
        $title = $apps[0].MainWindowTitle
        $prefix = '\AHandy  /  Mac 连接测试  ·  '
        $phases = @{ '待机' = 'idle'; '正在准备' = 'starting'; '未能启动' = 'start_failed'
                     '测试中' = 'running'; '等待核对' = 'pending'; '已结束' = 'ended' }
        $counters = '(测试中|等待核对|已结束)  ·  TCP ([0-9]{1,9})  ·  TLS ([0-9]{1,9})' +
                    '  ·  请求 ([0-9]{1,9})  ·  配对 ([0-9]{1,9})  ·  帧 ([0-9]{1,9})\z'
        if ($title -cmatch ($prefix + $counters)) {
            $result = [ordered]@{
                state = $phases[$Matches[1]]
                tcp = [int]$Matches[2]
                tls = [int]$Matches[3]
                requests = [int]$Matches[4]
                paired = [int]$Matches[5]
                frames = [int]$Matches[6]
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
