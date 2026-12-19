"""Multiple outgoing desktops. Only loopback TLS, generated pixels and fake inputs."""
import queue
import socket
import threading
from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image

from tests.test_office_server import service
from tests.test_pc_remote import setup_display, wait_for
from windows import pc_client, pc_clipboard, pc_pairing, pc_ui, pc_viewer
from windows.pc_client import Peer, PeerError
from windows.pc_controls import Controls
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration
from windows.pc_ui import Hub, Reconnect
from windows.pc_viewer import Viewer


WIN, MAC = '192.0.2.21', '192.0.2.22'


class Value:
    def __init__(self, value=None):
        self.set(value)

    def set(self, value):
        self.value = value

    def get(self):
        return self.value


def picker(tmp_path):
    hub = Hub.__new__(Hub)
    hub.data, hub.book, hub.local = tmp_path, tmp_path/'pc-peers.json', []
    hub.address, hub.rate, hub.adapt = Value(WIN), Value(512), Value(False)
    hub.window, hub.results, hub.refresh, hub.note = Mock(), queue.SimpleQueue(), Mock(), Value()
    hub.entry = Mock()
    hub.rate_box, hub.adapt_box, hub.cancel_button, hub.recover_button = Mock(), Mock(), Mock(), Mock()
    hub.closed = hub.show_search_note = False
    hub.job = hub.desktop = hub.viewer = hub.retry_timer = hub.renewal = hub.changed = None
    hub.viewers, hub.transfers = {}, {}
    return hub


def window(hub, desk, job, config):
    """Real Viewer methods, replacing only the Tk + HWND shell."""
    v = Viewer.__new__(Viewer)
    v.hub, v.desktop, v.job, v.config, v.address = hub, desk, job, config, job.peer.address
    v.window, v.native, v.canvas, v.note = Mock(), Mock(), Mock(), Value()
    v.canvas.winfo_width.return_value = v.canvas.winfo_height.return_value = 80
    v.window.focus_get.return_value = v.canvas
    v.native.enabled = False
    v.keyboard, v.mac_keys, v.adapt = Value(True), Value(False), Value(False)
    v.full = v.cross_keys = v.win_next = v.closed = v.resume_wait = v.frame_wait = v.engaged = False
    v.interactive = desk.receiver.supports('input')
    v.frame = (1, Image.new('RGB', (80, 80)), (0, 0, False))
    v.controls, v.events = Controls(desk.send), queue.SimpleQueue()
    v.timer, v.paint_ack, v.pending_move, v.clip_job = 'poll', None, None, None
    v.rate, v.mode = Value(config['rate_kbps']), Value('office')
    return v


def pair_of_windows(tmp_path):
    hub = picker(tmp_path)
    for target, pin in ((WIN, 'a'), (MAC, 'b')):
        peer = Peer(tmp_path, target)
        peer.fingerprint = pin*64
        job = SimpleNamespace(peer=peer, done=threading.Event(), error=None)
        hub.viewers[target] = window(hub, Desktop(peer), job, configuration())
    return hub, hub.viewers[WIN], hub.viewers[MAC]


def test_switch_releases_before_arming_another_canvas_and_rejects_late_input(tmp_path):
    hub, left, right = pair_of_windows(tmp_path)
    point = SimpleNamespace(x=12, y=20)
    left.click(point, 1, True)
    left.key(17, 0, True)
    left.pending_move = (3, 4)
    right.click(point, 1, True)  # May precede Tk's FocusOut on the old canvas.
    assert not left.native.enabled and not left.engaged
    assert not left.controls.keys and not left.controls.buttons and not left.pending_move
    assert right.native.enabled and right.engaged
    left.key(65, 0, True)
    left.commit(dict(type='text', text='late'))
    left.click(point, 1, False)
    left.move(point)
    left.wheel(SimpleNamespace(x=20, y=12, state=0, delta=120))
    left.flush_move()
    assert [(v['type'], v['down']) for v in left.desktop._take_commands()] == [
        ('pointer_button', True), ('key', True), ('key', False), ('button', False)]
    assert right.desktop._take_commands() == [dict(type='pointer_button', x=12, y=20, button=1, down=True)]
    left.lost_focus()  # Delayed notification must leave the new owner alone.
    right.key(65, 0, True)
    assert right.desktop._take_commands() == [dict(type='key', code=65, down=True)]
    hub.show()
    assert not right.engaged and not right.controls.keys


def test_settings_and_close_callbacks_stay_bound_to_the_original_window(tmp_path):
    hub, left, right = pair_of_windows(tmp_path)
    hub.address.set(MAC)
    left.rate.set(256)
    left.configure()
    assert hub.rate.get() == 512 and right.rate.get() == 4096
    assert left.desktop._take_commands()[0]['rate_kbps'] == 256
    assert not right.desktop._take_commands()
    left.close()
    assert hub.viewers == {MAC: right} and left.job.peer.cancelled.is_set()
    assert not right.job.peer.cancelled.is_set()
    before = hub.note.get()
    hub.viewers[WIN] = replacement = object()
    hub.viewer_closed(left, '过期')
    assert hub.viewers[WIN] is replacement and hub.note.get() == before


def test_new_address_never_inherits_another_desktops_display_adaptation(tmp_path, monkeypatch):
    hub = picker(tmp_path)
    hub.rate.set(256)
    hub.adapt.set(True)
    monkeypatch.setattr(pc_ui, 'Job', lambda peer, operation: SimpleNamespace(peer=peer))
    hub.start('desktop')
    assert hub.config['adapt'] and hub.config['rate_kbps'] == 256
    hub.cancel()
    hub.address.set(MAC)
    hub._target_changed()
    hub.start('desktop')
    assert not hub.config['adapt'] and hub.config['rate_kbps'] == 4096
    hub.cancel()
    hub.address.set(WIN)
    hub._target_changed()
    assert hub.rate.get() == 256 and hub.adapt.get()


def test_bad_platform_metadata_cannot_break_the_window_picker():
    for item in ([], {}, None, 'x'*65):
        with pytest.raises(PeerError):
            ReceiverFeatures({'platform': item})


def test_dismissing_picker_only_stops_the_unfinished_manual_request(tmp_path):
    hub, left, right = pair_of_windows(tmp_path)
    peer = Peer(tmp_path, '192.0.2.13')
    hub.job = SimpleNamespace(peer=peer)
    hub.dismiss()
    assert peer.cancelled.is_set() and not hub.job and not hub.closed
    assert left.current() and right.current()


def test_paste_is_cancelled_before_clicking_another_destination(tmp_path):
    hub, left, right = pair_of_windows(tmp_path)
    peer = Peer(tmp_path, WIN)
    left.paste = True
    left.clip_job = SimpleNamespace(peer=peer)
    left.click(SimpleNamespace(x=4, y=12), 1, True)
    assert peer.cancelled.is_set() and left.clip_job is None
    assert left.desktop._take_commands() == [dict(type='pointer_button', button=1, down=True, x=4, y=12)]
    assert not right.desktop._take_commands()


def test_independent_retries_ignore_stale_timers_and_keep_the_picker_free(tmp_path, monkeypatch):
    hub = picker(tmp_path)
    hub.address.set('192.0.2.88')
    plans = [Reconnect(ip, pin*64, configuration(rate=rate), True, ip == MAC)
             for ip, pin, rate in ((WIN, 'a', 256), (MAC, 'b', 4096))]
    starts = []
    monkeypatch.setattr(pc_ui, 'Job', lambda peer, operation: starts.append(peer) or
                        SimpleNamespace(peer=peer, done=threading.Event(), note='连接中'))
    for plan in plans:
        hub.reconnect(plan, detached=True)
    first, second = [call.args[1] for call in hub.window.after.call_args_list]
    hub.cancel_retry(WIN)
    hub.reconnect(plans[0], detached=True)
    first()
    assert not starts
    second()
    hub.window.after.call_args.args[1]()
    assert [(p.address, p.resume_pin) for p in starts] == [(MAC, 'b'*64), (WIN, 'a'*64)]
    assert not hub.job and hub.address.get() == '192.0.2.88' and hub.rate.get() == 512
    hub.cancel_retry(MAC)
    assert starts[0].cancelled.is_set() and not starts[1].cancelled.is_set()
    hub.timer = 'poll'
    hub.close()
    assert starts[1].cancelled.is_set() and not hub.retries


def test_clipboard_is_bound_to_one_desktop_until_the_worker_ends(tmp_path, monkeypatch):
    hub, left, right = pair_of_windows(tmp_path)
    called, ready, finish = [], threading.Event(), threading.Event()

    def fake(peer, push, progress, trigger, *, text_sequence=None):
        assert text_sequence is None  # Manual exchange still supports file selections.
        called.append((peer.address, peer.expected_pin))
        ready.set()
        assert finish.wait(4)
        if trigger:
            trigger()  # Simulate a late copy-ready reply after cancellation.

    monkeypatch.setattr(pc_clipboard, 'exchange', fake)
    left.exchange(False, copy=True)
    first = left.clip_job
    try:
        assert ready.wait(2)
        left.lost_focus()
        right.exchange(True)
        assert right.clip_job is None and first.peer.cancelled.is_set()
    finally:
        finish.set()
        assert first.done.wait(2)
    assert not left.desktop._take_commands() and not right.desktop._take_commands()
    right.exchange(True)
    assert right.clip_job.done.wait(2)
    assert called == [(WIN, 'a'*64), (MAC, 'b'*64)]


def test_local_actions_must_have_focus_current_session_and_a_balanced_batch(tmp_path):
    hub, left, right = pair_of_windows(tmp_path)
    dialog = Mock(master=left.window)
    field = Mock()
    field.winfo_toplevel.return_value = dialog
    left.window.focus_get.return_value = field
    down = dict(type='key', code=17, down=True)
    text = dict(type='text', text='合成文字')
    assert left.action_ready(dialog) and not right.action_ready(dialog)
    for bad in ([], [down], [down, text], [dict(type='stop')], [text]*33):
        assert not left.send_actions(dialog, bad)
    assert not left.desktop._take_commands()
    batch = [down, dict(down, down=False), text]
    assert left.send_actions(dialog, batch)
    assert left.desktop._take_commands() == batch and not right.desktop._take_commands()
    for owner, key, value in ((left, 'resume_wait', True), (left, 'interactive', False),
                              (left.desktop, 'waiting_for_frame', True), (left, 'clip_job', object()),
                              (left, 'keyboard', Value(False)), (left, 'closed', True)):
        old = getattr(owner, key)
        setattr(owner, key, value)
        assert not left.send_actions(dialog, batch)
        setattr(owner, key, old)
    left.window.focus_get.return_value = right.canvas
    assert not left.send_actions(dialog, batch)
    left.window.focus_get.return_value = field
    hub.viewers[WIN] = object()
    assert not left.send_actions(dialog, batch) and not left.desktop._take_commands()


def test_action_queue_is_atomic_when_nearly_full(tmp_path):
    desk = Desktop(Peer(tmp_path, WIN))
    key = dict(type='key', code=17, down=True)
    batch = [key, dict(key, down=False)]
    for n in range(desk.commands.maxsize-1):
        desk.send(dict(type='ack', sequence=n))
    assert not desk.send_actions(batch)
    assert desk.commands.qsize() == desk.commands.maxsize-1
    assert not desk.peer.cancelled.is_set()


def test_tile_releases_controls_and_uses_disjoint_columns_on_small_screens(tmp_path):
    hub, left, right = pair_of_windows(tmp_path)
    hub.window.winfo_screenwidth.return_value = 1366
    hub.window.winfo_screenheight.return_value = 768
    left.click(SimpleNamespace(x=11, y=9), 1, True)
    hub.tile()
    assert not left.engaged and not left.controls.buttons
    bounds = []
    for view in (left, right):
        geometry = view.window.geometry.call_args.args[0]
        size, x, y = geometry.split('+')
        width, height = map(int, size.split('x'))
        assert 490 <= width and 280 <= height and int(y)+height <= 768
        bounds.append((int(x), int(x)+width))
    assert 0 <= bounds[0][0] < bounds[0][1] < bounds[1][0] < bounds[1][1] <= 1366


def test_stale_clipboard_shortcut_does_not_replay_after_switching_back(tmp_path):
    hub, left, right = pair_of_windows(tmp_path)
    left.exchange = Mock()
    left.paint = Mock()
    left.last_status, left.active_until = float('inf'), 0
    left.cross_keys = True
    p = SimpleNamespace(x=8, y=8)
    left.click(p, 1, True)
    left.key(17, 0, True)
    left.key(86, 0, True)
    assert not left.events.empty()
    right.click(p, 1, True)
    left.click(p, 1, True)
    left.poll()
    assert left.engaged and not left.exchange.called


def test_auxiliary_channels_never_follow_a_replaced_pin(tmp_path, monkeypatch):
    hub, left, right = pair_of_windows(tmp_path)
    peer = left.job.peer
    pc_pairing.write_map(peer.book, {WIN: 'd'*64})
    opened = Mock(side_effect=AssertionError('untrusted endpoint was contacted'))
    monkeypatch.setattr(pc_client.socket, 'create_connection', opened)
    panel = pc_ui.Transfers.__new__(pc_ui.Transfers)
    panel.address, panel.hub = WIN, hub
    panel.expected_pin = peer.fingerprint
    panel.closed, panel.job, panel.progress, panel.stop = False, None, Mock(), Mock()
    panel.run(lambda job: job.peer.listing(), None)
    assert panel.job.done.wait(2)
    assert panel.job.peer.expected_pin == peer.fingerprint and panel.job.error
    with pytest.raises(PeerError):
        panel.job.peer.connect('clipboard-v1')
    assert not opened.called


@contextmanager
def receiver(path):
    path.mkdir()
    factory = service.__wrapped__(path)
    values = next(factory)
    try:
        setup_display(values[0])
        yield values
    finally:
        next(factory, None)


@pytest.mark.parametrize('second_split', [True, False])
def test_two_pinned_tls_desktops_revoke_independently(tmp_path, monkeypatch, second_split):
    from windows.office_server import OfficeReceiver
    with ExitStack() as stack:
        hosts = {WIN: stack.enter_context(receiver(tmp_path/WIN))}
        # An older PC / Mac-style TLS listener has no PC split ALPN option.
        with monkeypatch.context() as mode:
            mode.setattr(OfficeReceiver, 'pc_split', second_split)
            hosts[MAC] = stack.enter_context(receiver(tmp_path/MAC))
        actual = pc_client.socket.create_connection

        def loopback(endpoint, **opts):
            address, port = endpoint
            assert port == pc_client.PORT and address in hosts
            return actual(('127.0.0.1', hosts[address][0].port), **opts)

        monkeypatch.setattr(pc_client.socket, 'create_connection', loopback)
        monkeypatch.setattr(pc_viewer, 'Viewer', window)
        hub = picker(tmp_path/'controller')
        hub.timer = 'poll'
        stack.callback(hub.close)
        for address, values in hosts.items():
            hub.address.set(address)
            hub.start('desktop')
            job = hub.job
            wait_for(lambda: values[0].pc_pairs.reviews() or job.done.is_set())
            assert not job.error
            request, = values[0].pc_pairs.reviews()
            assert values[0].pc_pairs.decide(request['id'], True)
            wait_for(lambda: not hub.desktop.frames.empty() or job.done.is_set())
            assert not job.error
            hub.poll()
            assert address in hub.viewers and hub.job is None
            view = hub.viewers[address]
            assert view.desktop.presented(view.desktop.frames.get(timeout=2)[0])
        pins = pc_pairing.read_map(hub.book)
        assert len(set(pins.values())) == 2 and set(pins) == set(hub.viewers) == set(hosts)
        left, right = hub.viewers.values()
        assert left.desktop.split_input and right.desktop.split_input is second_split
        hub.start('desktop')
        assert hub.job is None and hub.viewers[MAC] is right
        for target, view in hub.viewers.items():
            view.chord((65 if target == WIN else 66,))
        for target, values in hosts.items():
            wait_for(lambda: values[4] and len(values[4][0].events) == 2)
            assert [e['code'] for e in values[4][0].events] == [65 if target == WIN else 66]*2
        # A real transport cut on A must leave B's session and address entry intact.
        left.reconnect_option = Value(True)
        left.window.geometry.return_value = '600x450+2+4'
        socket.socket.shutdown(left.job.peer.sock, socket.SHUT_RDWR)
        assert left.job.done.wait(4) and left.job.retryable
        left.poll()
        assert left.closed and hub.viewers == {MAC: right}
        assert not right.job.done.is_set() and hub.address.get() == MAC
        wait_for(lambda: hosts[WIN][0]._viewer is None)
        hub.window.after.call_args.args[1]()
        attempt = hub.retries[WIN]
        wait_for(lambda: not attempt.desktop.frames.empty() or attempt.job.done.is_set())
        assert not attempt.job.error
        hub.poll()
        resumed = hub.viewers[WIN]
        assert resumed is not left and resumed.job.peer.fingerprint == pins[WIN]
        assert resumed.desktop.split_input and resumed.job.peer.input_peer is not left.job.peer.input_peer
        assert resumed.job.resume.geometry == '600x450+2+4'
        assert not hosts[WIN][0].pc_pairs.reviews() and hub.address.get() == MAC
        assert resumed.desktop.presented(resumed.desktop.frames.get(timeout=2)[0])
        hosts[WIN][0].pc_pairs.revoke()
        assert resumed.job.done.wait(4)
        resumed.close()
        assert not right.job.done.is_set() and hub.viewers == {MAC: right}
        right.chord((67,))
        wait_for(lambda: len(hosts[MAC][4][0].events) == 4)
        assert len(hosts[WIN][4][0].events) == 2
        hub.close()
        assert right.job.done.wait(4) and not hub.viewers
