"""PC-authenticated Android display choices over local TLS. No native input or monitors."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess

from PIL import Image
import pytest

from tests.test_android_pc import JDK, java
from tests.test_office_display import FakeDisplay, make, mode
from tests.test_office_server import FakeCapture, service
from tests.test_pc_remote import wait_for
from tests.test_pc_split_client import record_requests
from windows import pc_pairing
from windows.office_server import OfficeReceiver


@pytest.fixture(scope='module')
def viewport_java(java, tmp_path_factory):
    classes = tmp_path_factory.mktemp('viewport-jvm')
    subprocess.run([JDK / 'javac.exe', '-encoding', 'UTF-8', '-cp', java, '-d', classes,
                    'tests/java/PcResolutionTest.java'], check=True, timeout=20)
    return str(classes) + os.pathsep + java


def exercise(request, monkeypatch, viewport_java, version, scenario):
    if version == 'v3':
        monkeypatch.setattr(OfficeReceiver, 'pc_split', False)
    receiver, _, _, _, inputs, _, directory = request.getfixturevalue('service')
    backend = FakeDisplay([mode(1280, 720), mode(1600, 900), mode(1280, 960), mode(1920, 1080)])
    backend.original = mode(1366, 768)
    backend.value = backend.original.copy()
    receiver.display_factory = lambda path: make(path, backend)[0]

    async def read(capture):
        capture.reads += 1
        await asyncio.sleep(0)
        value = backend.value
        return Image.new('RGB', (value['width'], value['height']), 'navy'), (0, 0, False)

    monkeypatch.setattr(FakeCapture, 'read', read)
    requests = record_requests(receiver, monkeypatch)
    original = receiver._read

    async def incoming(reader):
        packet = await original(reader)
        if scenario == 'local' and packet.get('rate_kbps') == 4096:
            backend.value = mode(1024, 768)
        return packet

    monkeypatch.setattr(receiver, '_read', incoming)
    write = receiver._write

    async def outgoing(writer, lock, tag, value, *args, **kwargs):
        if tag == b'J' and value.get('type') == 'ready':
            if scenario in ('display-mode', 'viewport', 'reconfigure', 'input', 'input-v1'):
                assert scenario in value['capabilities']
                value = dict(value, capabilities=[x for x in value['capabilities'] if x != scenario])
            elif scenario == 'macos':
                value = dict(value, platform='macos')
        await write(writer, lock, tag, value, *args, **kwargs)

    monkeypatch.setattr(receiver, '_write', outgoing)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(subprocess.run, [JDK / 'java.exe', '-cp', viewport_java,
                           'com.limelight.control.PcResolutionTest', directory, str(receiver.port),
                           scenario, version], check=True, timeout=45)
        wait_for(lambda: task.done() or receiver.pc_pairs.reviews(), seconds=9)
        if task.done():
            task.result()
        review, = receiver.pc_pairs.reviews()
        access = pc_pairing.Access(control=scenario != 'denied')
        assert receiver.pc_pairs.decide(review['id'], True, access=access)
        task.result()
    expected = mode(1024, 768) if scenario == 'local' else backend.original
    wait_for(lambda: receiver.pc_viewer is None and backend.value == expected)
    packets = [p for _, p in requests]
    config = [p for p in packets if p['type'] == 'config']
    assert config[0]['adapt'] is False and 'display_target' not in config[0]
    assert config[0]['role'] == 'display' and config[0]['display'] is True
    if version == 'v4':
        assert config[0]['input'] is (scenario != 'view')
    else:
        assert 'input' not in config[0]
    assert all(not {'input', 'tile_codec', 'timing', 'device_kind'} & p.keys() for p in config[1:])
    return config, packets, backend, inputs


@pytest.mark.parametrize('version', ['v3', 'v4'])
@pytest.mark.parametrize('scenario', ['normal', 'local'])
def test_android_requested_windows_mode_is_scoped_and_uses_actual_geometry(
        request, monkeypatch, viewport_java, version, scenario):
    config, packets, backend, inputs = exercise(request, monkeypatch, viewport_java, version, scenario)
    original = (1920, 1080, False)
    first = (1280, 720, True)
    expected = [original, first, first]
    if scenario == 'normal':
        expected += [(1600, 900, True), (1440, 1080, True), (1920, 1080, True), original, first]
    else:
        expected += [first, original]
    assert [(p['width'], p['height'], p['adapt']) for p in config] == expected
    for p in config:
        if p['adapt']:
            assert p['display_target'] == 'viewport'
        else:
            assert 'display_target' not in p
    assert [p['paused'] for p in packets if p['type'] == 'display_pause'] == [True, False]
    assert [p for p in packets if p['type'] == 'move_abs'] == [dict(type='move_abs', x=1279, y=719)]
    assert any(e['type'] == 'move_abs' for dev in inputs for e in dev.events)
    if version == 'v4':
        assert any(p['type'] == 'pong' and 'fence' in p for p in packets)
    actual = [(e[1]['width'], e[1]['height']) for e in backend.events if e[0] == 'apply']
    assert actual == ([(1280, 720)] if scenario == 'local' else [
        (1280, 720), (1600, 900), (1280, 960), (1920, 1080), (1366, 768), (1280, 720), (1366, 768)])


@pytest.mark.parametrize('scenario', ['temporary', 'view', 'denied', 'macos', 'display-mode', 'viewport',
                                      'reconfigure', 'input', 'input-v1'])
def test_android_never_changes_unsupported_windows_modes(request, monkeypatch, viewport_java, scenario):
    config, _, backend, _ = exercise(request, monkeypatch, viewport_java, 'v4', scenario)
    assert len(config) == 1 and not backend.events
