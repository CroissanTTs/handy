# Optional one-session exception for the manually started, one-peer Windows receiver.
# Never elevate the receiver itself. The user must opt in and approve UAC.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Request','Grant','Query')][string]$Mode,
    [Parameter(Mandatory)][ValidateRange(1,2147483647)][int]$TestProcessId,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{32}$')][string]$Token,
    [Parameter(Mandatory)][ipaddress]$LocalIP,
    [Parameter(Mandatory)][ipaddress]$PeerIP
)
$ErrorActionPreference = 'Stop'
$ruleName = "Handy-Share-$Token"
foreach ($item in @($LocalIP, $PeerIP)) {
    $octets = $item.GetAddressBytes()
    if ($octets.Length -ne 4 -or $octets[0] -ne 100 -or $octets[1] -lt 64 -or $octets[1] -gt 127) {
        throw 'Requires two specific Tailscale IPv4 addresses.'
    }
}
if ($LocalIP.Equals($PeerIP)) { throw 'Two different endpoints are required.' }
if ($Mode -eq 'Query') {
    $rule = Get-NetFirewallRule -Name $ruleName -PolicyStore ActiveStore -ErrorAction SilentlyContinue
    if ($rule -and $rule.Enabled -eq 'True' -and $rule.EnforcementStatus -contains 'Enforced') { exit 0 }
    exit 9
}
$proc = Get-Process -Id $TestProcessId
$expected = [IO.Path]::GetFullPath((Join-Path -Path $PSScriptRoot -ChildPath '..\HandyPC.exe'))
if ($proc.ProcessName -ne 'HandyPC' -or $proc.Path -ne $expected) {
    throw 'Unexpected receiver. No firewall change.'
}
if ($Mode -eq 'Request') {
    $exe = (Get-Process -Id $PID).Path
    $arguments = @('-NoProfile','-NonInteractive','-File', ('"' + $PSCommandPath + '"'),
        '-Mode','Grant','-TestProcessId',$TestProcessId,'-Token',$Token,
        '-LocalIP',$LocalIP.IPAddressToString,'-PeerIP',$PeerIP.IPAddressToString)
    $child = Start-Process -FilePath $exe -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -PassThru -Wait
    exit $child.ExitCode
}
# The app owns an exclusive, bound TCP socket, but has not begun listening.
# Do the slower adapter/profile checks once, here, before creating any rule.
$bound = Get-NetTCPConnection -LocalAddress $LocalIP.IPAddressToString -LocalPort 47993 -State Bound -OwningProcess $TestProcessId
if (@($bound).Count -ne 1 -or $bound.OwningProcess -ne $proc.Id) { throw 'The receiver is no longer active.' }
$adapter = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LocalIP.IPAddressToString -InterfaceAlias Tailscale
$profile = Get-NetConnectionProfile -InterfaceIndex $adapter.InterfaceIndex
if (@($adapter).Count -ne 1 -or @($profile).Count -ne 1 -or $profile.NetworkCategory -ne 'Private') {
    throw 'Private Tailscale interface required.'
}
$account = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $account.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 3 }
if (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) { exit 4 }
$deadline = [Diagnostics.Stopwatch]::StartNew()
$created = $false
try {
    New-NetFirewallRule -Name $ruleName -DisplayName $ruleName -Direction Inbound -Action Allow -Enabled True `
        -Profile Private -InterfaceAlias Tailscale -Protocol TCP -LocalPort 47993 -LocalAddress $LocalIP.IPAddressToString `
        -RemoteAddress $PeerIP.IPAddressToString -Program $proc.Path -EdgeTraversalPolicy Block | Out-Null
    $created = $true
    while ($deadline.Elapsed.TotalSeconds -lt 420 -and -not $proc.WaitForExit(1200)) {
        $listener = Get-NetTCPConnection -LocalAddress $LocalIP.IPAddressToString -LocalPort 47993 -State Bound,Listen -OwningProcess $TestProcessId -ErrorAction SilentlyContinue
        if (-not $listener -or $listener.OwningProcess -ne $TestProcessId) { break }
    }
} finally {
    if ($created) {
        for ($attempt = 0; $attempt -lt 3; $attempt++) {
            Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
            if (-not (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue)) { break }
        }
        if (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) { exit 5 }
    }
}
exit 0
