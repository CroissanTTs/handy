"""A-036. Apple 69 desktop messages, real Windows lease, synthetic monitor only."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
import time

from PIL import Image
import pytest

from tests.test_office_display import FakeDisplay, make, mode, native_mode
from tests.test_office_server import FakeCapture, service
from tests.test_pc_multi_windows import Value, pair_of_windows
from tests.test_pc_remote import approved, wait_for
from tests.test_pc_split_client import record_requests
from windows import pc_desktop, pc_pairing, pc_viewer


HOST_FEATURES = ['input', 'input-v1', 'display-mode', 'viewport', 'reconfigure']


def features(platform='windows', drop='', control=True):
    return pc_desktop.ReceiverFeatures(
        dict(platform=platform, codec='adaptive-v4', capabilities=[f for f in HOST_FEATURES if f != drop]),
        request_control=control)


@pytest.mark.parametrize('drop', HOST_FEATURES)
def test_resolution_requires_all_authenticated_display_capabilities(drop):
    assert not features(drop=drop).viewport_modes
    assert not features(platform='macos').viewport_modes
    assert not features(control=False).viewport_modes
    assert not pc_desktop.ReceiverFeatures().viewport_modes


@pytest.mark.parametrize('index,size', [(0,None),(1,(1280,720)),(2,(1600,900)),(3,(1440,1080)),(4,(1920,1080))])
def test_current_window_resolution_never_persists_an_unrelated_1080p_setting(tmp_path,index,size):
    hub, view, other = pair_of_windows(tmp_path)
    view.resolution = Value(index)
    view.desktop.receiver = features()
    view.interactive = True
    view.current = Mock(return_value=True)
    view.route = Mock()
    view.choose_resolution()
    packet, = view.desktop._take_commands()
    assert (packet['width'], packet['height']) == (size or (1920,1080))
    assert packet['adapt'] == bool(size)
    assert packet.get('display_target') == ('viewport' if size else None)
    assert not hub.adapt.get() and not hub.picture_settings[view.address][1]
    assert not other.desktop._take_commands()
    view.rate.set(2048)
    view.configure()
    change, = view.desktop._take_commands()
    assert change == dict(packet, rate_kbps=2048)
    reconnect = view.reconnect_plan().config
    assert not reconnect['adapt'] and 'display_target' not in reconnect
    assert (reconnect['width'],reconnect['height']) == (1920,1080)


def test_current_window_does_not_erase_existing_1080p_preference_on_rate_change(tmp_path):
    hub, view, _ = pair_of_windows(tmp_path)
    view.resolution = Value(3)
    view.desktop.receiver = features()
    view.initial_adapt = view.interactive = True
    view.current, view.route = Mock(return_value=True), Mock()
    view.choose_resolution()
    view.rate.set(3072)
    view.configure()
    assert hub.picture_settings[view.address] == (3072, True)
    assert hub.adapt.get()


@pytest.mark.parametrize('mode', ['waiting','switched','guest','readonly','background','missing'])
def test_disabled_commands_do_not_touch_the_host(tmp_path, mode):
    _, v, _ = pair_of_windows(tmp_path)
    v.resolution = Value(3)
    v.current = Mock(return_value=mode != 'switched')
    v.foreground, v.interactive = mode != 'background', mode != 'readonly'
    v.desktop.receiver = features(drop='viewport' if mode=='missing' else '')
    v.desktop.waiting_for_frame = mode=='waiting'
    v.job.peer.temporary = mode=='guest'
    v.choose_resolution()
    assert not v.desktop._take_commands() and v.resolution.get() == 0


@pytest.mark.parametrize('split', [True,False])
@pytest.mark.parametrize('scenario', ['exact','nearest','manual','restore','reject'])
def test_windows_replays_apple69_resolution_and_preserves_manual_changes(service, monkeypatch, split, scenario):
    receiver, _, _, _, inputs, _, data = service
    monkeypatch.setattr(pc_pairing, 'windows_name', lambda: 'Handy Apple')
    peer = approved(service)
    monitor = FakeDisplay([mode(1280,960)] if scenario=='nearest' else [mode(640,360)])
    monitor.original = (mode if scenario in ('nearest','reject') else native_mode)(1366,768)
    monitor.value = monitor.original.copy()
    lease, _ = make(data, monitor)
    receiver.display_factory = lambda _: lease
    requests = record_requests(receiver, monkeypatch)

    async def capture(self):
        self.reads += 1
        current = monitor.value
        return Image.new('RGB',(current['width'],current['height']),'#112244'),(5,9,True)

    monkeypatch.setattr(FakeCapture, 'read', capture)
    desk = pc_desktop.Desktop(peer, ack_on_paint=True, split=split, dict_tiles=False)
    first = pc_desktop.configuration('office', rate=4096)
    change = dict(first, width=1440, height=1080, adapt=True, display_target='viewport')
    rate = dict(change,rate_kbps=2048)
    before = (1366,768)
    actual = (1280,960) if scenario=='nearest' else before if scenario=='reject' else (1440,1080)

    def present(expected, reason):
        deadline = time.monotonic()+6
        while time.monotonic() < deadline:
            if work.done():
                work.result()
                pytest.fail('early close')
            if desk.frames.empty():
                time.sleep(.005)
                continue
            number, image, _ = desk.frames.get_nowait()
            if desk.presented(number) and image.size == expected:
                assert desk.display_result == (*expected,reason)
                wait_for(lambda: not desk.waiting_for_frame)
                return
        pytest.fail('Windows never confirmed the active size')

    with ThreadPoolExecutor(1) as pool:
        work = pool.submit(desk.run,first)
        try:
            present(before,'disabled')
            assert desk.receiver.viewport_modes and desk.split_input == split
            # Local rotation and the on-screen keyboard only resize the preview.
            desk.viewport = (600,820)
            desk.viewport = (900,440)
            desk.send(change)
            reason = {'nearest':'nearest_mode','reject':'no_matching_mode'}.get(scenario,'exact_mode')
            present(actual,reason)
            label = pc_viewer.resolution_status(change,desk.display_result,actual)
            if scenario=='nearest':
                assert '就近匹配' in label
            elif scenario=='reject':
                assert '无匹配' in label
            else:
                assert not label
            applied = list(monitor.events)
            desk.send(rate)
            wait_for(lambda: any(note == rate for _, note in requests))
            assert monitor.events == applied
            if scenario in ('restore','nearest'):
                desk.send(dict(first,rate_kbps=2048))
                present(before,'disabled')
            elif scenario=='manual':
                monitor.value = native_mode(1600,900)
                present((1600,900),'user_changed')
                assert '本地调整' in pc_viewer.resolution_status(change,desk.display_result,(1600,900))
            assert all(not [e for e in sink.events if e['type']!='stop'] for sink in inputs)
            configs = [v for _,v in requests if v.get('type')=='config']
            assert configs == [dict(first,input=True) if split else first,change,rate] + (
                [dict(first,rate_kbps=2048)] if scenario in ('restore','nearest') else [])
        finally:
            desk.cancel()
        work.result(5)
    wait_for(lambda: receiver._viewer is None)
    assert monitor.value == (native_mode(1600,900) if scenario=='manual' else monitor.original)
