"""Discovery consent is scoped to one address and one regular receiver lifetime."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.test_office_server import service
from windows import host_ui


def ready():
    app = SimpleNamespace(address=Mock(), closing=False, transition='', status=Mock())
    app.address.get.return_value = '10.0.0.7'
    app.runtime = SimpleNamespace(process=Mock(), client=object(), temporary=None,
                                  office=SimpleNamespace(listening=True, port=47993, host=None))
    app.runtime.process.poll.return_value = None
    window = host_ui.Home.__new__(host_ui.Home)
    window.app, window.root = app, Mock()
    window.temporary_selected = False
    window.temporary = SimpleNamespace(active=False, diagnostic=None)
    window.discover_button = Mock()
    window.publisher = Mock(status='未开启', active=False, pending=False)
    window.discovery_lease = None
    return window


def test_choice_is_per_session_and_explicit(monkeypatch):
    view = ready()
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr('tkinter.messagebox.askyesno', confirm)
    view.sync_discovery()
    view.toggle_discovery()
    view.publisher.update.assert_not_called()
    view.publisher.pending = True
    view.toggle_discovery()
    view.publisher.update.assert_called_once_with(enabled=True, receiving=True, address='10.0.0.7', port=47993)
    view.publisher.pending = False
    view.publisher.active = True
    view.sync_discovery()
    assert view.discovery_lease is not None
    view.toggle_discovery()
    assert view.discovery_lease is None and confirm.call_count == 2
    view.publisher.stop.assert_called_once()
    view.sync_discovery()
    assert view.publisher.update.call_count == 1


@pytest.mark.parametrize('change', ['stop', 'new', 'address', 'temporary', 'dying', 'port',
                                     'process', 'transition', 'loopback', 'client', 'closing'])
@pytest.mark.parametrize('during', [False, True])
def test_no_publish_or_reuse_after_a_state_change(monkeypatch, change, during):
    view = ready()
    app, runtime = view.app, view.app.runtime

    def changed():
        if change == 'stop':
            runtime.office = None
        elif change == 'new':
            runtime.office = SimpleNamespace(listening=True, port=47993, host=None)
        elif change == 'address':
            app.address.get.return_value = '10.0.0.8'
        elif change == 'temporary':
            view.temporary_selected = True
        elif change == 'dying':
            runtime.office.listening = False
        elif change == 'port':
            runtime.office.port += 1
        elif change == 'process':
            runtime.process.poll.return_value = 1
        elif change == 'transition':
            app.transition = 'stopping'
        elif change == 'loopback':
            runtime.office.host = '127.0.0.1'
        elif change == 'client':
            runtime.client = None
        elif change == 'closing':
            app.closing = True

    def confirm(*_, **kw):
        if during:
            changed()
        return True

    monkeypatch.setattr('tkinter.messagebox.askyesno', confirm)
    view.publisher.pending = True
    view.toggle_discovery()
    if during:
        view.publisher.update.assert_not_called()
    else:
        assert view.discovery_lease is not None
        changed()
        view.sync_discovery()
        view.publisher.stop.assert_called_once()
    assert view.discovery_lease is None


def test_vpn_and_manual_nonlocal_addresses_never_trigger_bonjour(monkeypatch):
    view = ready()
    confirm = Mock(return_value=True)
    monkeypatch.setattr('tkinter.messagebox.askyesno', confirm)
    for address in ('100.64.0.1', '127.0.0.1', 'example.test', '192.0.2.1'):
        view.app.address.get.return_value = address
        view.toggle_discovery()
    view.publisher.update.assert_not_called()
    confirm.assert_not_called()


def test_real_local_listener_reports_state_but_is_not_eligible(service):
    listener = service[0]
    assert listener.listening
    view = ready()
    view.app.runtime.office = listener
    assert not view.discoverable()
    listener.stop()
    assert not listener.listening


def test_stopped_worker_disarms_before_any_other_link_is_advertised(monkeypatch):
    view = ready()
    monkeypatch.setattr('tkinter.messagebox.askyesno', lambda *a, **kw: True)
    view.publisher.pending = True
    view.toggle_discovery()
    view.publisher.pending = False
    view.publisher.status = '网络已变化，请重新开启'
    view.sync_discovery()
    assert view.discovery_lease is None
    assert '变化' in view.app.status.set.call_args.args[0]
    view.publisher.stop.assert_called_once()
    view.sync_discovery()
    assert view.publisher.update.call_count == 1
