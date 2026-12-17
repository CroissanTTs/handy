# Run explicitly from an elevated PowerShell. Never changes global firewall policy.
param(
    [string]$Program = (Join-Path $PSScriptRoot 'Sunshine\sunshine.exe'),
    [string]$CompanionProgram = (Join-Path $PSScriptRoot 'Handy.exe'),
    [string]$RemoteSubnet = 'LocalSubnet',
    [switch]$Remove
)
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]::new($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw '请在“以管理员身份运行”的 PowerShell 中显式执行此脚本。'
}
# Keep the original group ID for explicit removal of this script's existing rules.
$group = 'LAN Remote POC v0.1'
if ($Remove) {
    Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Write-Output '已移除 Handy 手动授权脚本创建的规则。'
    return
}
if ($RemoteSubnet -ne 'LocalSubnet') {
    $parts = $RemoteSubnet.Split('/')
    $address = $null
    if ($parts.Count -gt 2 -or -not [System.Net.IPAddress]::TryParse($parts[0], [ref]$address)) {
        throw '-RemoteSubnet 只接受一个 IPv4/IPv6 地址或 CIDR，或默认 LocalSubnet。'
    }
    if ($parts.Count -eq 2) {
        $prefix = 0
        $maxPrefix = if ($address.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork) { 32 } else { 128 }
        if (-not [int]::TryParse($parts[1], [ref]$prefix) -or $prefix -lt 1 -or $prefix -gt $maxPrefix) {
            throw 'CIDR 前缀无效；不允许 /0 全网放行。'
        }
    }
    if ($address.Equals([System.Net.IPAddress]::Any) -or $address.Equals([System.Net.IPAddress]::IPv6Any)) {
        throw '不允许未指定地址。请填写手机 IP 或具体虚拟局域网网段。'
    }
}
$resolvedProgram = (Resolve-Path -LiteralPath $Program).Path
if ([System.IO.Path]::GetFileName($resolvedProgram) -ne 'sunshine.exe') { throw 'Program 必须指向此包 Sunshine\sunshine.exe。' }
$resolvedCompanion = $null
if (Test-Path -LiteralPath $CompanionProgram) {
    $resolvedCompanion = (Resolve-Path -LiteralPath $CompanionProgram).Path
    if ([System.IO.Path]::GetFileName($resolvedCompanion) -ne 'Handy.exe') { throw 'CompanionProgram 必须指向 Handy.exe。' }
}
# Names are tied to the exact executable location so multiple extracted copies are explicit.
$hasher = [System.Security.Cryptography.SHA256]::Create()
try { $id = ([BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($resolvedProgram.ToLowerInvariant())))).Replace('-', '').Substring(0, 12) }
finally { $hasher.Dispose() }
foreach ($protocol in @('TCP', 'UDP')) {
    $ports = if ($protocol -eq 'TCP') { @(47984, 47989, 48010) } else { @(47998, 47999, 48000, 48002, 48010) }
    $name = "LANRemote-v01-$id-$protocol"
    $existing = Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
    if ($existing) {
        if ($existing.Group -ne $group) { throw '同名规则不属于 Handy，未更改。' }
        $existing | Remove-NetFirewallRule
    }
    New-NetFirewallRule -Name $name -DisplayName "Handy $protocol ($id)" -Group $group `
        -Direction Inbound -Action Allow -Program $resolvedProgram -Protocol $protocol -LocalPort $ports `
        -Profile Private -RemoteAddress $RemoteSubnet -EdgeTraversalPolicy Block | Out-Null
}
if ($resolvedCompanion) {
    $diagnosticHasher = [System.Security.Cryptography.SHA256]::Create()
    try { $diagnosticId = ([BitConverter]::ToString($diagnosticHasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($resolvedCompanion.ToLowerInvariant())))).Replace('-', '').Substring(0, 12) }
    finally { $diagnosticHasher.Dispose() }
    $diagnosticName = "LANRemote-v031-$diagnosticId-Diagnostics"
    $existing = Get-NetFirewallRule -Name $diagnosticName -ErrorAction SilentlyContinue
    if ($existing) {
        if ($existing.Group -ne $group) { throw '同名日志规则不属于 Handy，未更改。' }
        $existing | Remove-NetFirewallRule
    }
    New-NetFirewallRule -Name $diagnosticName -DisplayName "Handy 办公与手机日志 ($diagnosticId)" -Group $group `
        -Direction Inbound -Action Allow -Program $resolvedCompanion -Protocol TCP -LocalPort 47992,47993 `
        -Profile Private -RemoteAddress $RemoteSubnet -EdgeTraversalPolicy Block | Out-Null
    Write-Output "已对同一专用网络范围允许 $resolvedCompanion 接收 TLS 手机错误报告及办公连接（TCP 47992、47993）。"
    $discoveryName = "LANRemote-v086-$diagnosticId-Discovery"
    $discoveryRule = Get-NetFirewallRule -Name $discoveryName -ErrorAction SilentlyContinue
    if ($discoveryRule) {
        if ($discoveryRule.Group -ne $group) { throw '同名发现规则不属于 Handy，未更改。' }
        $discoveryRule | Remove-NetFirewallRule
    }
    New-NetFirewallRule -Name $discoveryName -DisplayName "Handy 局域网发现 ($diagnosticId)" -Group $group `
        -Direction Inbound -Action Allow -Program $resolvedCompanion -Protocol UDP -LocalPort 47994 `
        -Profile Private -RemoteAddress LocalSubnet -EdgeTraversalPolicy Block | Out-Null
    Write-Output '已在专用网络的本地子网启用局域网发现（UDP 47994）。'
} else {
    Write-Output '未找到 Handy.exe，未创建手机错误回传规则；串流规则不受影响。'
}
Write-Output "已仅对专用网络、$RemoteSubnet、$resolvedProgram 放行串流端口。管理端口 47990 未放行。"
