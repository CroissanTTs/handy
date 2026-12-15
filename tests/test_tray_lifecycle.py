from types import SimpleNamespace

from windows.host import Companion
from windows.file_grants import FileGrants


def companion(ready=True):
    events = []
    app = Companion.__new__(Companion)
    app.closed = app.closing = False
    app.root = SimpleNamespace(withdraw=lambda: events.append('hide'), deiconify=lambda: events.append('show'),
                               lift=lambda: events.append('lift'), destroy=lambda: events.append('destroy'))
    app.status = SimpleNamespace(set=lambda text: events.append(('status', text)))
    app.tray = SimpleNamespace(is_ready=lambda: ready, stop=lambda: events.append('tray-stop'))
    app.runtime = SimpleNamespace(file_grants=FileGrants(), request_stop=lambda: events.append('cancel'), stop=lambda: events.append('stop'))
    app.background = lambda work, complete, **kwargs: complete(work())
    return app, events


def test_window_close_only_hides_and_keeps_receiver_running():
    app, events = companion()
    app.hide()
    assert events == ['hide']
    assert not app.closed and not app.closing


def test_failed_tray_keeps_window_accessible():
    app, events = companion(False)
    app.hide()
    assert 'hide' not in events and 'stop' not in events


def test_only_tray_exit_stops_our_receiver_and_destroys_window():
    app, events = companion()
    app.on_tray_action('open')
    assert events == ['show', 'lift']
    app.on_tray_action('exit')
    assert events.count('stop') == 1 and events.count('destroy') == 1
    assert events.index('stop') < events.index('tray-stop') < events.index('destroy')


def test_approval_prompt_returns_to_event_loop_so_tray_can_exit(monkeypatch):
    app, events = companion()
    class Requests(dict):
        def current(self, index=None): return -1
    app.requests = Requests()
    app.selection = SimpleNamespace(set=lambda value: None)
    app.request_summary = SimpleNamespace(set=lambda value: events.append(('request-summary', value)))
    app.allow_button = SimpleNamespace(state=lambda value: events.append(('allow-state', value)))
    app.reject_button = SimpleNamespace(state=lambda value: events.append(('reject-state', value)))
    app.pending = []
    app.seen_requests = set()
    app.approval_prompt = False
    app.show_approval_prompt = lambda item: events.append('nonblocking-prompt')
    def forbidden(*args, **kwargs):
        raise AssertionError('Blocking dialog would prevent tray exit')
    monkeypatch.setattr('windows.host.messagebox.askyesno', forbidden)
    pending = [{'id': 'a'*32, 'name': 'Android', 'address': '192.0.2.21', 'expires': 2000}]
    app.runtime.file_grants.reviewing.set()
    app.update_requests(pending)
    assert 'nonblocking-prompt' not in events
    app.runtime.file_grants.reviewing.clear()
    app.update_requests(pending)
    assert 'nonblocking-prompt' in events
    assert ('allow-state', ['!disabled']) in events
    app.update_requests([])
    assert ('allow-state', ['disabled']) in events and ('reject-state', ['disabled']) in events
    app.on_tray_action('exit')
    assert 'stop' in events and app.closed
