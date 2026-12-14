"""Generated local peers only. No OS input, real desktop, or clipboard data."""
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from tests.test_office_collaboration import arbiter
from tests.test_office_server import service
from tests.test_office_session_v3 import config, setup
from tests.test_pc_remote import approved, wait_for
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration


def key(code, down=True):
    return dict(type='key', code=code, down=down)


def button(number, down=True):
    return dict(type='button', button=number, down=down)


def click(number, x, down=True):
    return dict(type='pointer_button', button=number, x=x, y=20, down=down)


@pytest.mark.parametrize('first,second', [
    (0x11D, 17), (0x8011, 0x11D), (0xA2, 0x11D), (0x19D, 0xA3),
    (0x12A, 16), (0xA0, 0x12A), (0x136, 0xA1),
    (18, 0x138), (0xA4, 0x138), (0x1B8, 0xA5),
    (0x5B, 0x1DB), (0x1DC, 0x5C),
])
def test_modifier_aliases_keep_first_native_code_until_final_owner(first, second):
    sink, _, a, b = arbiter()
    a.apply(key(first))
    b.apply(key(second))
    b.apply(key(second))
    a.release_all()
    expected = first & 255 if first > 0x1FF else first
    assert sink.events == [key(expected)]
    b.apply(key(second, False))
    b.release_all()
    assert sink.events == [key(expected), key(expected, False)]


@pytest.mark.parametrize('left,right', [(0x11D, 0x19D), (16, 0x136), (0x138, 0xA5),
                                         (0x5B, 0x5C), (0x11C, 0x19C)])
def test_opposite_modifiers_and_keypad_remain_independent(left, right):
    sink, _, a, b = arbiter()
    a.apply(key(left))
    b.apply(key(right))
    a.release_all()
    b.release_all()
    assert sink.events == [key(left), key(right), key(left, False), key(right, False)]


def test_release_reverses_mixed_press_order_including_repress_and_duplicates():
    sink, _, a, b = arbiter()
    a.apply(key(18))
    a.apply(button(3))
    a.apply(key(65))
    a.apply(key(18, False))
    a.apply(key(18))
    a.apply(button(1))
    a.apply(button(3))
    b.apply(key(65, False))
    before = list(sink.events)
    a.release_all()
    a.release_all()
    assert sink.events == before + [button(1, False), key(18, False), key(65, False), button(3, False)]


def test_delayed_up_for_denied_click_cannot_move_or_take_pointer_after_drag():
    sink, shared, display, controller = arbiter()
    controller.apply(click(1, 8))
    controller.apply(button(3))
    assert display.apply(click(1, 65)) == 'pointer_busy'
    display.apply(key(16))
    display.apply(key(16, False))
    controller.apply(button(1, False))
    assert display.last_reason == 'pointer_busy'
    controller.apply(button(3, False))
    assert display.last_reason is None
    controller.apply(button(1))
    assert display.last_reason is None
    controller.apply(button(1, False))
    before = list(sink.events)
    display.apply(click(1, 65, False))
    display.apply(button(3, False))
    assert shared.pointer_owner == controller.token and sink.events == before
    display.apply(click(1, 30))
    assert sink.events[-2:] == [dict(type='move_abs', x=30, y=20), button(1)]
    display.release_all()


@pytest.mark.parametrize('event', [click(1, 20),
                                  dict(type='pointer_wheel', x=20, y=20, vertical=120, horizontal=0)])
def test_owner_stopped_during_positioning_cannot_complete_a_click_or_scroll(event):
    sink, shared, display, controller = arbiter()
    record = sink.apply

    def stop_after_move(value):
        record(value)
        if value['type'] == 'move_abs':
            controller.request_stop()

    sink.apply = stop_after_move
    controller.apply(event)
    controller.release_all()
    assert sink.events == [dict(type='move_abs', x=20, y=20)]
    display.apply(button(1))
    assert sink.events[-1] == button(1) and shared.pointer_owner == display.token
    display.release_all()


def test_file_channel_does_not_wait_for_blocked_input_status(service, monkeypatch):
    receiver = service[0]
    setup(receiver)
    paired = approved(service)
    viewer = Desktop(paired)
    files = Peer(paired.data, paired.address, paired.port)
    blocked, unblock, status_tick = (threading.Event() for _ in range(3))
    status = receiver._status

    async def observe_status(writer, lock, view):
        if blocked.is_set() and view.config['role'] == 'display':
            status_tick.set()
        await status(writer, lock, view)

    monkeypatch.setattr(receiver, '_status', observe_status)
    with ThreadPoolExecutor(2) as pool:
        streaming = pool.submit(viewer.run, configuration('office'))
        try:
            viewer.frames.get(timeout=4)
            wait_for(lambda: bool(service[4]))
            target = service[4][0]
            apply = target.apply

            def wait_on_up(event):
                if event == key(65, False):
                    blocked.set()
                    assert unblock.wait(6)
                apply(event)

            monkeypatch.setattr(target, 'apply', wait_on_up)
            viewer.send(key(65))
            viewer.send(key(65, False))
            assert blocked.wait(3) and status_tick.wait(2)
            # The TLS event loop continues working while the fake OS call is blocked.
            assert pool.submit(files.listing).result(timeout=2) == ([], False)
            assert not streaming.done()
        finally:
            unblock.set()
            paired.cancel()
            files.cancel()


@pytest.mark.parametrize('end', ['stop', 'disconnect', 'revoke', 'invalid_ack'])
def test_two_identities_preserve_display_keys_and_independent_file_access(service, end):
    receiver, _, _, captures, inputs, _, data = service
    displays, _ = setup(receiver)
    display = approved(service, clipboard=True)
    existing = set(receiver.pc_pairs.devices())
    controller = approved((*service[:-1], data / 'second'), clipboard=True)
    identity, = set(receiver.pc_pairs.devices()) - existing
    files = Peer(controller.data, controller.address, controller.port)
    display_files = Peer(display.data, display.address, display.port)
    viewer = Desktop(display)
    path = controller.data / 'shared.txt'
    path.write_bytes(b'isolated test')
    with ThreadPoolExecutor(1) as pool:
        streaming = pool.submit(viewer.run, configuration('office'))
        try:
            viewer.frames.get(timeout=4)
            viewer.send(key(0x11D))
            wait_for(lambda: inputs and inputs[0].events == [key(0x11D)])
            primary = receiver._viewer
            with controller.connect('adaptive-v3') as channel:
                channel.sock.settimeout(4)
                channel.send(config())
                ready = channel.receive('ready')
                assert set(ready['capabilities']) == {'input', 'files-v1', 'files-v2'}
                assert channel.receive('state')['display'] is False
                assert channel.receive('status')['status_codec'] == 'control'
                for event in (key(17), key(18), click(1, 18), key(65)):
                    channel.send(event)
                wait_for(lambda: inputs[0].events[-1] == key(65))
                viewer.send(click(3, 68))
                wait_for(lambda: viewer.status.get('reason') == 'pointer_busy')
                assert viewer.status['remote_cursor'] and viewer.status['peers'] == 2

                assert files.upload(path, lambda *_: None) == path.name
                assert display_files.listing() == ([(path.name, path.stat().st_size)], False)
                with pytest.raises(PeerError, match='剪贴板'):
                    files.connect('clipboard-v1')
                if end == 'stop':
                    channel.send(dict(type='stop'))
                elif end == 'disconnect':
                    controller.cancel()
                else:
                    if end == 'revoke':
                        receiver.pc_pairs.remove(identity)
                    else:
                        channel.send(dict(type='ack', sequence=1))
                    with pytest.raises(PeerError, match='撤销' if end == 'revoke' else '协议'):
                        for _ in range(32):
                            msg = channel.receive('ping', 'status', 'state')
                            if msg['type'] == 'ping':
                                channel.send(dict(type='pong'))
            wait_for(lambda: len(receiver._collaborators) == 1 and viewer.status.get('peers') == 1)
            assert receiver._viewer is primary and not streaming.done()
            assert len(captures) == len(displays) == len(inputs) == 1 and not displays[0].closed
            assert not viewer.status['remote_cursor'] and viewer.status['reason'] != 'pointer_busy'
            viewer.send(click(3, 68, False))
            viewer.send(key(0x11D, False))
            wait_for(lambda: inputs[0].events[-1] == key(0x11D, False))
            assert inputs[0].events == [
                key(0x11D), key(18), dict(type='move_abs', x=18, y=20), button(1), key(65),
                key(65, False), button(1, False), key(18, False), key(0x11D, False)]
            if end == 'revoke':
                with pytest.raises(PeerError, match='授权'):
                    files.listing()
            saved = display_files.download(path.name, display.data, lambda *_: None)
            assert saved.read_bytes() == path.read_bytes() and not streaming.done()
        finally:
            controller.cancel()
            display.cancel()
            display_files.cancel()
            files.cancel()
    wait_for(lambda: not receiver._collaborators)
    assert not receiver.pc_pairs.reviews()


def test_controller_drag_and_files_survive_revocation_of_the_display_peer(service):
    receiver, _, _, captures, inputs, _, data = service
    displays, readonly = setup(receiver)
    display = approved(service)
    identity, = receiver.pc_pairs.devices()
    controller = approved((*service[:-1], data / 'other'))
    files = Peer(controller.data, controller.address, controller.port)
    viewer = Desktop(display)
    with controller.connect('adaptive-v3') as channel, ThreadPoolExecutor(1) as pool:
        channel.send(config())
        channel.receive('ready')
        assert channel.receive('state')['display'] is False
        assert len(readonly) == 1 and not displays and not captures
        channel.send(key(0x138))
        channel.send(click(1, 18))
        wait_for(lambda: inputs and inputs[0].events[-1:] == [button(1)])
        streaming = pool.submit(viewer.run, configuration('office'))
        try:
            viewer.frames.get(timeout=4)
            viewer.send(key(18))
            viewer.send(key(67))
            wait_for(lambda: inputs[0].events[-1] == key(67))
            receiver.pc_pairs.remove(identity)
            with pytest.raises(PeerError, match='撤销'):
                streaming.result(timeout=4)
            wait_for(lambda: receiver._viewer is None and displays[0].closed)
            assert list(receiver._collaborators.values()) == ['controller']
            assert inputs[0].events == [key(0x138), dict(type='move_abs', x=18, y=20),
                                        button(1), key(67), key(67, False)]
            assert files.listing() == ([], False)
            channel.send(click(1, 30, False))
            channel.send(key(0x138, False))
            wait_for(lambda: inputs[0].events[-1] == key(0x138, False))
            assert inputs[0].events[-3:] == [dict(type='move_abs', x=30, y=20),
                                             button(1, False), key(0x138, False)]
            channel.send(dict(type='stop'))
        finally:
            display.cancel()
            files.cancel()
    wait_for(lambda: not receiver._collaborators)
    assert readonly[0].closed and captures[0].closed
