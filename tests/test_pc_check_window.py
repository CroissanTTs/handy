"""No live Tailscale connections, firewall changes, approval prompts or real input."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import tkinter as tk

import pytest

from tests import pc_check_window as ui
from tests import pc_check_firewall as rules


LOCAL, PEER = '100.64.0.1', '100.64.0.2'
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('bad', ['', LOCAL, '0.0.0.0', '::', 45, '127.0.0.1', '100.63.255.255',
                                 '100.128.0.0', '100.64.0.2:47993', '100.64.0.2/32', '100.64.0.2 -File x'])
def test_only_two_distinct_virtual_ips(bad):
    with pytest.raises(ValueError):
        ui.endpoints(LOCAL, bad)
    with pytest.raises(ValueError):
        ui.endpoints(bad, LOCAL)


def test_defaults_are_addresses_only(tmp_path):
    assert ui.defaults(tmp_path) == ('', '')
    file = tmp_path/'targets.json'
    for data in ('not json', 'null', '[1]', '{"bind":1}', ' ' * 1100,
                 json.dumps(dict(bind=LOCAL, peer=PEER, auto=True))):
        file.write_text(data, encoding='utf-8')
        assert ui.defaults(tmp_path) == ('', '')
    file.write_text(json.dumps(dict(bind=LOCAL+' ', peer=PEER)), encoding='utf-8-sig')
    assert ui.defaults(tmp_path) == (LOCAL, PEER)


def test_milestones_never_treat_nc_or_approval_as_video():
    counts = Counter()
    assert '尚未收到 TCP' in ui.diagnose(counts)[0]
    assert '接收时出现异常' in ui.diagnose(Counter(accept_errors=1))[0]
    assert '已拒绝其他来源' in ui.diagnose(Counter(filtered=1))[0]
    counts['connections'] += 1
    assert '未完成 TLS' in ui.diagnose(counts, 'tls')[0]
    counts['hello'] += 1
    assert '加密握手成功' in ui.diagnose(counts)[0]
    counts['requests'] += 1
    assert '等待本机批准' in ui.diagnose(counts, pending=True)[0]
    counts['denied'] += 1
    assert '未完成' in ui.diagnose(counts)[0]
    counts['paired'] += 1
    assert '等待显示会话' in ui.diagnose(counts)[0]
    counts['ready'] += 1
    assert '等待首帧' in ui.diagnose(counts)[0]
    counts['ack'] += 1
    assert '画面已确认' in ui.diagnose(counts)[0]
    assert 'secret' not in str(ui.diagnose(counts, 'secret'))


def test_local_title_exposes_only_fixed_counters():
    counts = Counter(connections=3, hello=2, requests=1, paired=0, ack=0,
                     address='secret', message='secret', check='secret')
    title = ui.diagnostic_title(counts, active=True, pending=True)
    assert title == ('Handy  /  Mac 连接测试  ·  等待核对  ·  TCP 3  ·  TLS 2  ·  请求 1  ·  配对 0  ·  帧 0'
                     '  ·  接收异常 0  ·  来源不符 0  ·  ClientHello 0  ·  延长 0  ·  hello 已写 0')
    counts['hello'] = 'secret'
    assert 'secret' not in ui.diagnostic_title(counts, active=False)


def test_diagnostic_keeps_tcp_client_hello_tls_and_application_hello_separate():
    counts = Counter(connections=2, client_hello=1, tls_extended=1)
    assert '未完成 TLS' in ui.diagnose(counts, 'tls')[0]
    assert 'ClientHello' in ui.diagnose(counts)[0]
    counts['hello'] = 1
    assert '尚未确认' in ui.diagnose(counts)[0]
    counts['hello_written'] = 1
    assert '已写出 hello' in ui.diagnose(counts, 'auth')[0]
    assert '核对通过' in ui.diagnose(counts)[1]
    counts.update({'requests': 1, 'paired': 1})
    assert '已允许' in ui.diagnose(counts)[0]
    counts['client_hello'] = counts['hello_written'] = 'sensitive'
    assert 'sensitive' not in ui.diagnostic_title(counts, active=True)


def test_rule_integrity_and_pid_listener_scope():
    raw = (ROOT/'scripts'/rules.SCRIPT).read_bytes()
    assert rules.verified(raw) and rules.verified(raw.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
    assert not rules.verified(raw + b'x')
    content = raw.decode('ascii')
    for fragment in ('-Profile Private -InterfaceAlias Tailscale -Protocol TCP -LocalPort 47993',
                     '-LocalAddress $LocalIP.IPAddressToString', '-RemoteAddress $PeerIP.IPAddressToString',
                     '-Program $proc.Path', '$bound.OwningProcess -ne $proc.Id', 'finally {',
                     'Remove-NetFirewallRule -Name $ruleName', '$deadline.Elapsed.TotalSeconds -lt 420'):
        assert fragment in content
    if os.name == 'nt':
        with rules.locked_script(ROOT/'scripts'/rules.SCRIPT):
            assert rules.powershell().is_file()


def test_rule_cleanup_poll_does_not_stop_its_owner(monkeypatch):
    check = rules.TemporaryRule.__new__(rules.TemporaryRule)
    check.lock = SimpleNamespace(close=lambda: closed.append(True))
    closed = []
    check.token = '0'*32
    check.process = SimpleNamespace(poll=lambda: None)
    check.probe = None
    check.next_probe = 0
    check.enforced = False
    calls = []

    def launch(mode):
        calls.append(mode)
        return SimpleNamespace(returncode=0, poll=lambda: 0)

    monkeypatch.setattr(check, '_launch', launch)
    assert not check.poll(True)[0]
    assert '已确认' in check.poll(True)[1]
    assert not check.poll(False)[0] and calls == ['Query'] and not closed
    check.process = SimpleNamespace(poll=lambda: 0)
    assert check.poll(False) == (True, '临时规则已清除。') and closed
    check.process = SimpleNamespace(poll=lambda: 5)
    assert check.token in check.poll(False)[1]


def test_failed_probe_withdraws_previously_confirmed_status(monkeypatch):
    rule = rules.TemporaryRule.__new__(rules.TemporaryRule)
    rule.process = SimpleNamespace(poll=lambda: None)
    rule.probe = None
    rule.next_probe = 0
    rule.enforced = True

    def unavailable(mode):
        assert mode == 'Query'
        raise OSError('private details')

    monkeypatch.setattr(rule, '_launch', unavailable)
    done, message = rule.poll(True)
    assert not done and '无法核实' in message and 'private' not in message
    assert not rule.enforced


def listener_and_rule_guidance(window, monkeypatch):
    assert '尚未监听' in window.head['text']
    assert '开始测试' in window.hint['text']
    assert '待机' in window.root.title()
    window.root.update_idletasks()
    idle_width = window.root.winfo_reqwidth()
    window.start()
    assert '正在监听' in window.head['text']
    assert '开始两次对照' in window.hint['text']
    assert '未请求' in window.rule_info['text']
    window.stop()
    assert '正在监听' not in window.head['text']

    rule = SimpleNamespace(enforced=False, poll=lambda active: (False, '核实中'))
    monkeypatch.setattr(ui, 'TemporaryRule', lambda *args: rule)
    window.opt_in.set(True)
    window.start()
    assert '核实' in window.head['text'] and '未请求' not in window.rule_info['text']
    assert '开始两次对照' not in window.hint['text']
    assert '测试中' in window.root.title()
    assert not window.opt_in.get()

    def confirm(active):
        assert active
        rule.enforced = True
        return False, '已确认'

    rule.poll = confirm
    window.tick()
    assert '已确认' in window.head['text'] and '已确认' in window.rule_info['text']
    assert '尚未收到 TCP' in window.head['text']
    assert '未收到证书' in window.hint['text']
    assert '使用代理' in window.hint['text'] and '网络允许' in window.hint['text']
    assert '为此地址优先直连' in window.hint['text']
    assert '代理' not in window.root.title()
    window.root.update_idletasks()
    assert window.root.winfo_reqwidth() == idle_width

    counts = window.server.tally
    for key, title in (('filtered', '拒绝'), ('accept_errors', '接收时出现异常'),
                       ('connections', '未完成 TLS'), ('hello', '加密握手成功'),
                       ('ack', '画面已确认')):
        counts.clear()
        counts[key] = 1
        window.tick()
        assert title in window.head['text']
        assert '优先直连' not in window.hint['text']
    counts.clear()
    window.server.review = [dict(id='pending', check='SAMPLE')]
    window.tick()
    assert '等待本机批准' in window.head['text'] and not window.server.decisions
    window.server.review = []
    rule.poll = lambda active: (True, '放行已结束')
    window.tick()
    assert '未确认' in window.head['text'] and '开始两次对照' not in window.hint['text']
    window.stop()
    window.start()
    assert '未请求' in window.rule_info['text'] and '正在监听' in window.head['text']


def rule_request_failure_does_not_look_ready(window, monkeypatch):
    def unavailable(*args):
        raise OSError('private details')

    monkeypatch.setattr(ui, 'TemporaryRule', unavailable)
    window.opt_in.set(True)
    window.start()
    window.tick()
    assert window.server and not window.rule
    assert '未确认' in window.head['text'] and '未能请求' in window.rule_info['text']
    assert '开始两次对照' not in window.hint['text']
    assert 'private' not in window.hint['text'] and 'private' not in window.root.title()


def run_window_case(case, monkeypatch):
    # Never create Tcl objects in the main test runner. A later TLS worker can
    # trigger cyclic GC there, finalizing a Tcl interpreter on the wrong thread.
    try:
        root = tk.Tk()
    except tk.TclError as error:
        if sys.platform.startswith('linux') and 'display' in str(error).lower():
            raise SystemExit(77) from None
        raise
    root.withdraw()
    # Test ticks are explicit and deterministic, not driven by wall time.
    monkeypatch.setattr(root, 'after', lambda *args: None)

    class Fake:
        def __init__(self, folder, bind, peer):
            self.folder = Path(folder)
            assert (bind, peer) == (LOCAL, PEER)
            self.tally = Counter()
            self.last_stage = ''
            self.done_at = self.first = self.last_arrival = None
            self.review = []
            self.decisions = []
            self.pc_pairs = SimpleNamespace(reviews=lambda: self.review,
                                            decide=lambda *args: self.decisions.append(args))

        def start(self):
            (self.folder/'fake-id').touch()

        def stop(self):
            self.stopped = True

        def summary(self):
            return dict(frames=self.tally, events={}, median_ack_ms=18, max_gap_ms=60, ack_fps=24)

    monkeypatch.setattr(ui, 'SyntheticReceiver', Fake)
    monkeypatch.setattr(ui, 'TemporaryRule', lambda *a: pytest.fail('No implicit rule'))
    app = ui.CheckWindow(root, (LOCAL, PEER))
    try:
        case(app, monkeypatch)
    finally:
        if app.server:
            app.stop()
        root.destroy()


def idle_validation_approval_and_timed_cleanup(window, monkeypatch):
    assert window.server is None and not window.opt_in.get()
    assert window.rule is None and str(window.yes['state']) == 'disabled'
    window.addresses[1].set(PEER + ':47993')
    window.start()
    assert not window.server and 'IPv4' in window.hint['text']
    window.addresses[1].set(PEER)
    window.start_btn.invoke()
    s = window.server
    assert s.folder.exists() and not window.rule
    assert '测试中' in window.root.title() and 'TCP 0' in window.root.title()
    s.review = [{'check': 'SAMPLE', 'id': 'first'}]
    window.tick()
    assert '等待核对' in window.root.title() and 'SAMPLE' not in window.root.title()
    window.decide(True)
    assert not s.decisions
    window.review_after = 0
    s.review = [{'check': 'DIFFERENT', 'id': 'second'}]
    window.tick()
    window.decide(True)
    assert not s.decisions
    window.review_after = 0
    window.tick()
    window.yes.invoke()
    assert s.decisions == [('second', True, False)]
    s.review = []
    s.tally.update(connections=2, hello=2, paired=1, ack=50)
    window.deadline = 0
    window.tick()
    assert window.server is None and s.stopped and not s.folder.exists()
    assert window.cards[-1]['text'] == '50' and 'SAMPLE' not in window.code['text']
    assert '确认中位' in window.stats['text'] and '时间到' in window.timer['text']
    assert '已结束' in window.root.title() and '帧 50' in window.root.title()
    window.start()
    assert '帧 0' in window.root.title() and '测试中' in window.root.title()


def new_session_must_reselect_exception_and_wait_for_cleanup(window, monkeypatch):
    done = []
    calls = []

    def request(*args):
        assert window.server and window.server.folder.is_dir()
        calls.append(args)
        return SimpleNamespace(poll=lambda active: (bool(done), '模拟结果'))

    monkeypatch.setattr(ui, 'TemporaryRule', request)
    window.opt_in.set(True)
    assert not calls
    window.start()
    assert calls == [(LOCAL, PEER)] and not window.opt_in.get()
    window.server.done_at = 1
    window.tick()
    window.start()
    assert not window.server and str(window.start_btn['state']) == 'disabled'
    done.append(True)
    window.tick()
    window.start()
    assert window.server and not window.rule and len(calls) == 1


def address_busy_stops_without_touching_other_apps(window, monkeypatch):
    def busy(*args):
        raise OSError(10048, 'private details')

    monkeypatch.setattr(ui.SyntheticReceiver, 'start', busy)
    window.opt_in.set(True)
    window.start()
    assert not window.server and not window.folder and not window.rule
    assert not window.opt_in.get() and '未请求' in window.rule_info['text']
    assert '47993' in window.hint['text'] and 'private' not in window.hint['text']
    assert '未能启动' in window.root.title() and 'private' not in window.root.title()


CASES = {case.__name__: case for case in (listener_and_rule_guidance,
                                          rule_request_failure_does_not_look_ready,
                                          idle_validation_approval_and_timed_cleanup,
                                          new_session_must_reselect_exception_and_wait_for_cleanup,
                                          address_busy_stops_without_touching_other_apps)}


@pytest.mark.parametrize('case', CASES)
def test_window_in_its_own_process(case):
    result = subprocess.run([sys.executable, '-m', 'tests.test_pc_check_window', case],
                            cwd=ROOT, capture_output=True, timeout=30)
    if result.returncode == 77 and sys.platform.startswith('linux'):
        pytest.skip('No display for Tk')
    assert result.returncode == 0, result.stderr.decode('utf-8', 'replace')


if __name__ == '__main__':
    with pytest.MonkeyPatch.context() as patches:
        run_window_case(CASES[sys.argv[1]], patches)
