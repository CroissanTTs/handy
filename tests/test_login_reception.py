"""User choices at login must not initiate a new permission request."""
from types import SimpleNamespace
from tests.test_network_access import fake_companion, Calls, drain


def registered(app):
    app.login_item = SimpleNamespace(REGISTERED=1, snapshot=lambda: (1, '"Handy.exe"'))


def test_automatic_launch_does_not_request_missing_firewall_grants(tmp_path):
    calls = Calls(10)
    app = fake_companion(tmp_path, calls)
    registered(app)
    app.auto_start()
    drain(app, lambda: not app.working)
    assert calls.seen == ['--check']
    assert not app.runtime.started
    assert '授权' in app.status.value


def test_already_authorized_automatic_launch_can_receive(tmp_path):
    calls = Calls(0)
    app = fake_companion(tmp_path, calls)
    registered(app)
    app.auto_start()
    drain(app, lambda: not app.working)
    assert calls.seen == ['--check']
    assert app.runtime.started == [1]


def test_turning_off_auto_receive_preserves_manual_access(tmp_path):
    calls = Calls(0)
    app = fake_companion(tmp_path, calls)
    registered(app)
    app.edit_auto_receive(False)
    assert not app.network.auto_receive()
    other = fake_companion(tmp_path, calls)
    registered(other)
    other.auto_start()
    assert not other.runtime.started and not calls.seen
    other.start()
    drain(other, lambda: not other.working)
    assert other.runtime.started == [1]
    assert not other.network.auto_receive()
    other.edit_auto_receive(True)
    assert other.network.auto_receive()
    assert calls.seen == ['--check']


def test_explicit_stop_is_remembered_even_when_login_is_enabled(tmp_path):
    calls = Calls()
    first = fake_companion(tmp_path, calls)
    registered(first)
    first.stop()
    drain(first, lambda: not first.working)
    second = fake_companion(tmp_path, calls)
    registered(second)
    second.auto_start()
    assert '暂停' in second.status.value
    assert not calls.seen
    second.edit_auto_receive(True)
    assert second.network.paused() and not second.runtime.started


def test_temporary_only_does_not_resume_regular_host_automatically(tmp_path):
    app = fake_companion(tmp_path, Calls())
    registered(app)
    app.temporary = SimpleNamespace(active=False)
    app.home = SimpleNamespace(temporary_selected=True)
    app.auto_start()
    assert '本次共享' in app.status.value and not app.runtime.started
