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
from windows.pc_input_status import InputTotals, ObservedInput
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
                assert meter.button_forms() == (4,0)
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


def test_outside_click_and_in_place_click_do_not_report_a_test_widget_failure():
    totals = InputTotals()
    totals.pad((20,20,80,80))
    native = NativeInput(send_input=lambda n,*_: n, screen_size=lambda:(800,600))
    target = ObservedInput(OfficeInput(native), totals)
    for down in (True,False):
        totals.queued('button')
        event = dict(type='button',button=1,down=down)
        target.apply(event)
        target.apply(event)
    assert totals.button_forms() == (0,2)
    assert totals.snapshot()[1] == (2,2,0)
    assert '原位' in totals.hint()
    assert totals.pad_result().count('待点击') == 2
    for down in (True,False):
        totals.queued('pointer_button')
        target.button_at(384,415,3,down,lambda:False)
    assert totals.button_forms() == (2,2)
    assert totals.snapshot()[1] == (4,4,0)
    assert '测试区外' in totals.hint()
    assert '384' not in totals.hint() and '415' not in totals.pad_label()
    target.target.request_stop()
    target.apply(dict(type='button',button=1,down=True))
    assert totals.snapshot()[1] == (4,4,0)


def test_pad_caption_distinguishes_window_delivery_and_target_only():
    meter = InputTotals()
    meter.pad((10,20,50,70))
    for down in (True,False):
        meter.targeted(17,35,1,down)
        meter.received(3,down)
    assert '左键  目标已到' in meter.pad_result()
    assert '右键  窗口有响应' in meter.pad_result()
    assert '已收到' not in meter.pad_result()
    for down in (True,False):
        meter.received(1,down)
    assert '左键  已收到' in meter.pad_result()
    assert '右键  已收到' not in meter.pad_result()


@pytest.mark.parametrize('allowed, requested, expected', [
    (False, True, '未授权键鼠'), (True, False, '控制端选择仅显示')])
def test_regular_viewer_distinguishes_no_authority_from_view_only(service, allowed, requested, expected):
    from contextlib import closing
    from tests.test_office_session_v3 import setup
    from tests.test_pc_split_host import display

    host = service[0]
    setup(host)
    peer = scoped(service, Access(control=allowed))
    sock, _, features = display(service, peer, control=requested)
    with closing(sock):
        state = host.pc_input_status
        assert expected in state.summary()
        assert not features.intersection({'input', 'input-v1'})
        assert state.counts() == (0, 0, 0) and not service[4]
    wait_for(lambda: state.closed)
    assert '上次' in state.summary()


def test_regular_session_omits_other_inputs_and_drops_counters_on_reconnect(service):
    from contextlib import closing
    from tests.test_office_server import send, until
    from tests.test_office_session_v3 import configured, join, setup
    from tests.test_pc_split_host import display, connect

    host, phone, authenticate, _, inputs, *_ = service
    setup(host)
    peer = scoped(service, Access(control=True))
    with phone() as other:
        join(other, authenticate, configured())
        send(other, dict(type='text', text='mobile'))
        wait_for(lambda: inputs and inputs[0].events)
        screen, nonce, _ = display(service, peer)
        with closing(screen):
            state = host.pc_input_status
            assert '等待独立输入通道' in state.summary()
            with closing(connect(service, peer, session=nonce)[0]) as side:
                until(side, 'input_ready')
                wait_for(lambda: '独立输入通道已连接' in state.summary())
                assert '尚未收到' in state.summary()
                send(other, dict(type='text', text='second'))
                wait_for(lambda: len(inputs[0].events) == 2)
                assert state.counts() == (0, 0, 0)
                send(side, dict(type='text', text='synthetic-only'))
                wait_for(lambda: state.counts() == (1, 1, 0))
                assert '收到 1' in state.summary() and '提交 1' in state.summary()
                assert 'synthetic-only' not in state.summary()
                assert '已暂停' in state.summary(paused=True)
        wait_for(lambda: state.closed and not host._viewer)
        with closing(display(service, peer, control=False)[0]):
            assert host.pc_input_status is not state
            assert host.pc_input_status.counts() == (0, 0, 0)


def test_regular_display_recognizes_single_lane_and_native_rejection(service):
    from tests.test_ipad_windows_session import _present
    from tests.test_office_session_v3 import setup
    from windows.pc_desktop import Decoder

    host = service[0]
    setup(host)
    peer = scoped(service, Access(control=True))
    host.input_factory = lambda: OfficeInput(NativeInput(send_input=lambda *_: 0))
    with peer.connect('adaptive-v3') as channel:
        channel.send(configuration('office'))
        channel.receive('ready')
        channel.receive('state')
        # A v3 state announcement precedes the first frame and input admission.
        _present(channel.sock, Decoder(), (0, 0, False))
        state = host.pc_input_status
        assert '随画面传输' in state.summary()
        channel.send(dict(type='key', code=0x136, down=True))
        wait_for(lambda: state.counts() == (1, 0, 1))
        assert '失败 1' in state.summary()
        assert '310' not in state.summary() and '136' not in state.summary()
    wait_for(lambda: state.closed)
    assert '失败 1' in state.summary()


def test_regular_counters_do_not_keep_button_details():
    from windows.pc_input_status import DesktopInputStatus

    status = DesktopInputStatus(True, True)
    target = status.observe(OfficeInput(NativeInput(send_input=lambda n, *_: n, screen_size=lambda: (800, 600))))
    for down in (True, False):
        status.received('pointer_button')
        target.button_at(123, 567, 3, down, lambda: False)
        assert not target.totals._pressed_at
    assert status.counts() == (2, 2, 0)
    assert target.totals.timing() is None
    assert target.totals.button_forms() == (0, 0)
