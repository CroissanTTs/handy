"""Exercise Apple-shaped input through TLS, real dispatch and a synthetic Win32 sink."""
from concurrent.futures import ThreadPoolExecutor
import ctypes

import pytest

from tests.test_office_server import service
from tests.test_office_session_v2 import setup_display
from tests.test_pc_remote import wait_for
from tests.test_pc_permissions import scoped
from windows.office_input import INPUT, NativeInput, OfficeInput
from windows.pc_client import Peer, PeerError
from windows.pc_desktop import Desktop, configuration
from windows.pc_input_status import InputTotals
from windows.pc_pairing import Access
from windows.pc_share import OneSessionReceiver


@pytest.mark.parametrize('reject', [False, True])
def test_apple_display_mouse_key_text_without_access_to_system_input(service, reject):
    host, *_, folder = service
    peer = scoped(service, Access())
    key, = host.pc_pairs.devices()
    host.stop()
    sent, moved = [], []

    def synthetic(count, packets, size):
        assert size == ctypes.sizeof(INPUT)
        if reject:
            return 0
        for value in packets:
            if value.type == 0:
                sent.append(('mouse', value.mi.dwFlags))
            else:
                sent.append(('keyboard', value.ki.dwFlags))
        return count

    def fake_input():
        native = NativeInput(send_input=synthetic, absolute_move=lambda x,y: moved.append((x,y)) or True,
                             screen_size=lambda:(80,80))
        return OfficeInput(native)

    receiver = OneSessionReceiver(folder, host.host, host.host, selected=key,
                                  scope=Access(control=True), port=0,
                                  capture_factory=host.capture_factory, input_factory=fake_input)
    setup_display(receiver)
    receiver.start()
    other = Peer(peer.data, receiver.host, receiver.port)
    desk = Desktop(other, ack_on_paint=True)
    meter = receiver.pc_input_totals
    meter.pad((60,40,80,75))
    try:
        with ThreadPoolExecutor(1) as pool:
            job = pool.submit(desk.run, configuration('auto'))
            try:
                seq, _, _ = desk.frames.get(timeout=5)
                assert desk.presented(seq) and desk.receiver.supports('input')
                assert not desk.receiver.supports('files-v1')
                desk.send({'type':'move_abs', 'x':10, 'y':15})
                for down in (True,False):
                    desk.send(dict(type='pointer_button', x=72, y=61, button=1, down=down))
                if reject:
                    wait_for(lambda: meter.snapshot()[1][2] == 1)
                    with pytest.raises(PeerError):
                        job.result(timeout=4)
                    assert '失败 1' in meter.summary()
                    assert not sent
                    return
                for down in (True,False):
                    desk.send(dict(type='pointer_button', x=61, y=71, button=3, down=down))
                for down in (True,False):
                    desk.send(dict(type='key', code=0x11e, down=down))
                desk.send(dict(type='text', text='中🙂'))
                desk.send(dict(type='pointer_wheel', x=12, y=17, vertical=-120, horizontal=0))
                wait_for(lambda: meter.snapshot()[-1][1] == 1)
                assert moved == [(10,15),(12,17)]
                assert sent == [('mouse',0x8003),('mouse',0x8005),('mouse',0x8009),('mouse',0x8011),
                                ('keyboard',8),('keyboard',10)] + [
                    ('keyboard',4),('keyboard',6)] * 3 + [('mouse',0x800)]
                assert meter.snapshot() == ((1,2,0),(4,4,0),(2,2,0),(1,1,0),(1,1,0))
                assert meter.pad_snapshot() == ((1,1,0,0),(1,1,0,0))
                assert '尚未收到完整点击' in meter.hint()
                for button in (1,3):
                    meter.received(button, True)
                    meter.received(button, False)
                assert meter.pad_snapshot() == ((1,1,1,1),(1,1,1,1))
                assert '收到了按下和松开' in meter.hint()
                assert '中🙂' not in meter.summary() and '72' not in meter.summary()
                assert not job.done()
            finally:
                other.cancel()
    finally:
        receiver.stop()


def test_counts_only_known_categories_and_never_publish_values():
    totals = InputTotals()
    for fn in (totals.queued, totals.sent, totals.failed):
        fn('unknown user data')
    assert totals.snapshot() == ((0,0,0),)*5
    assert 'user' not in totals.summary()
