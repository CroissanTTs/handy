"""Receiver capabilities affect UI only, never authorization."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_office_server import service
from tests.test_pc_remote import approved, setup_display
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, ReceiverFeatures, configuration


@pytest.mark.parametrize('clipboard', [False, True])
def test_pc_ready_matches_authorized_capabilities(service, clipboard):
    setup_display(service[0])
    desk = Desktop(approved(service, clipboard=clipboard), ack_on_paint=True)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(desk.run, configuration('office'))
        try:
            sequence, _, _ = desk.frames.get(timeout=4)
            assert desk.presented(sequence)
            assert desk.receiver.platform == 'windows'
            assert desk.receiver.supports('clipboard-v1') is clipboard
            assert all(desk.receiver.supports(name) for name in
                       ('input', 'reconfigure', 'viewport', 'display-mode', 'h264', 'files-v1'))
            assert not task.done()
        finally:
            desk.peer.cancel()


def test_macos_view_only_does_not_send_input_or_incompatible_config(tmp_path):
    desk = Desktop(Peer(tmp_path, 'example.invalid'))
    desk.receiver = ReceiverFeatures(dict(platform='macos', capabilities=['files-v1', 'future']))
    assert desk.receiver.supports('files-v1')
    for event in [dict(type='key', code=66, down=True), dict(type='move_abs', x=1, y=1),
                  dict(type='text', text='hello'), configuration('video')]:
        desk.send(event)
    assert not desk.commands.qsize()
    for name in ('pong', 'ack', 'stop'):
        desk.send(dict(type=name))
        assert desk.commands.get(block=False)['type'] == name


def test_legacy_display_and_explicit_capabilities():
    win = ReceiverFeatures(dict(fps_limit=60))
    assert win.supports('reconfigure') and win.supports('input') and not win.supports('viewport')
    early = ReceiverFeatures(dict(fps_limit=4))
    assert not early.supports('reconfigure') and early.supports('input')
    explicit = ReceiverFeatures(dict(fps_limit=4, platform='macos', capabilities=['reconfigure']))
    assert explicit.supports('reconfigure') and not explicit.supports('input')


@pytest.mark.parametrize('invalid', [None, {}, True, 'input', ['input', 1], ['x'] * 65])
def test_bad_capabilities_are_not_treated_as_prior_approval(invalid):
    with pytest.raises(PeerError):
        ReceiverFeatures(dict(capabilities=invalid))
