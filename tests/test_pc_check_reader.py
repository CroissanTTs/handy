"""Exercise the Windows status reader against synthetic process metadata only."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(os.name != 'nt', reason='Windows-only diagnostic reader')
def test_anonymous_title_reader_never_echoes_unknown_fields():
    from tests.pc_check_window import WINDOW_NAME, diagnostic_title

    baseline = dict(connections=0, hello=0, requests=0, paired=0, ack=0)
    counts = dict(baseline, connections=2, hello=1)
    label = diagnostic_title(counts, active=True)
    legacy = label.split('  ·  接收异常')[0]
    previous = label.split('  ·  ClientHello')[0]
    old = dict(acceptErrors=0, filtered=0)
    progress = dict(clientHello=0, extended=0, helloWritten=0)
    clean = dict(old, **progress)
    cases = [
        ([], {'state': 'unavailable'}),
        (['other'], {'state': 'unavailable'}),
        ([label, label], {'state': 'ambiguous'}),
        (['private'], {'state': 'unreadable'}),
        ([label + ' private'], {'state': 'unreadable'}),
        ([label + '\n'], {'state': 'unreadable'}),
        ([label.replace('TCP 2', 'TCP 99999999999')], {'state': 'unreadable'}),
        ([label.replace('来源不符 0', '来源不符 -1')], {'state': 'unreadable'}),
        ([label.split('  ·  来源不符')[0]], {'state': 'unreadable'}),
        ([label.split('  ·  hello 已写')[0]], {'state': 'unreadable'}),
        ([label.replace('延长 0', '延长 -1')], {'state': 'unreadable'}),
        ([label.replace('ClientHello 0', 'ClientHello private')], {'state': 'unreadable'}),
        ([legacy], dict(state='running', tcp=2, tls=1, requests=0, paired=0, frames=0)),
        ([previous], dict(state='running', tcp=2, tls=1, requests=0, paired=0, frames=0, **old)),
        ([diagnostic_title(dict(counts, client_hello=1, tls_extended=1, hello_written=1), active=True)],
         dict(state='running', tcp=2, tls=1, requests=0, paired=0, frames=0,
              clientHello=1, extended=1, helloWritten=1, **old)),
        ([diagnostic_title(dict(baseline, accept_errors=2, filtered=3), active=True)],
         dict(state='running', tcp=0, tls=0, requests=0, paired=0, frames=0,
              acceptErrors=2, filtered=3, **progress)),
        ([WINDOW_NAME + '  ·  待机'], {'state': 'idle'}),
        ([WINDOW_NAME + '  ·  正在准备'], {'state': 'starting'}),
        ([WINDOW_NAME + '  ·  未能启动'], {'state': 'start_failed'}),
        ([diagnostic_title(baseline, active=True)],
         dict(state='running', tcp=0, tls=0, requests=0, paired=0, frames=0, **clean)),
        (['other', label], dict(state='running', tcp=2, tls=1, requests=0, paired=0, frames=0, **clean)),
        ([diagnostic_title(dict(counts, requests=1), active=True, pending=True)],
         dict(state='pending', tcp=2, tls=1, requests=1, paired=0, frames=0, **clean)),
        ([diagnostic_title(dict(counts, requests=1, paired=1, ack=32), active=False)],
         dict(state='ended', tcp=2, tls=1, requests=1, paired=1, frames=32, **clean)),
    ]
    # Override Get-Process inside this child, never enumerate live applications.
    harness = r"""
$ErrorActionPreference = 'Stop'
$fixtureExe = Join-Path $PWD 'dist\HandyCheck-Windows-v0.10.14-r4\HandyCheck.exe'
function Get-Process {
    param($Name, $ErrorAction)
    if ($Name -ne 'HandyCheck') { throw 'Unexpected process name' }
    foreach ($title in $example.titles) {
        $path = if ($title -eq 'other') { 'unrelated' }
                elseif (!$title.Contains('接收异常')) { Join-Path $PWD 'dist\HandyCheck-Windows-v0.10.9-r2\HandyCheck.exe' }
                elseif (!$title.Contains('ClientHello')) { Join-Path $PWD 'dist\HandyCheck-Windows-v0.10.10-r3\HandyCheck.exe' }
                else { $fixtureExe }
        [PSCustomObject]@{Path=$path; MainWindowTitle=$title}
    }
}
foreach ($example in ($env:CHECK_CASES | ConvertFrom-Json)) {
    & .\scripts\read-handy-check.ps1
}
$example = [PSCustomObject]@{titles=@('private')}
& .\scripts\read-handy-check.ps1 -PackageDirectory (Join-Path $PWD 'other-folder')
"""
    root = Path(__file__).resolve().parents[1]
    inputs = json.dumps([{'titles': titles} for titles, _ in cases])
    shells = [path for name in ('pwsh.exe', 'powershell.exe') if (path := shutil.which(name))]
    assert shells
    for shell in shells:
        result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', harness],
                                cwd=root, env=dict(os.environ, CHECK_CASES=inputs),
                                timeout=30, capture_output=True, text=True, encoding='utf-8',
                                errors='replace')
        assert result.returncode == 0, result.stderr
        expected = [row for _, row in cases] + [{'state': 'unavailable'}]
        assert [json.loads(line) for line in result.stdout.splitlines()] == expected
        assert not result.stderr
