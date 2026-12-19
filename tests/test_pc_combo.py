"""Headless recipe tests using the real Windows PC wire encoder. No devices or sockets."""
from types import SimpleNamespace

import pytest

from windows import pc_combo
from windows.pc_client import Channel, PeerError


@pytest.mark.parametrize('escape', ['"', '\\', '\t'])
def test_json_boundary_is_preflighted_before_any_step_or_favorite_write(tmp_path, escape):
    # The compact text envelope costs 25 bytes, each escaped character costs two.
    value = escape * 16371 + 'x'
    source = 'key CTRL+A\ntext ' + value
    events = pc_combo.compile_steps(source)[1].events
    assert len(Channel.encode(events[0])) == 32768 + 5
    store = pc_combo.Favorites(tmp_path)
    before = store.change(store.read(), '边界', source)
    for bad in [value+'x', escape*16384]:
        assert len(bad.encode()) <= 16384
        with pytest.raises(PeerError):
            Channel.encode({'type':'text','text':bad})
        with pytest.raises(ValueError, match='32 KiB'):
            pc_combo.compile_steps('key CTRL+A\ntext '+bad, mac=True)
        with pytest.raises(ValueError, match='32 KiB'):
            store.change(before, '边界', 'text '+bad)
        assert store.read() == before


def test_raw_utf8_and_per_message_budget_are_independent():
    steps = pc_combo.compile_steps('文字 '+'🖥'*4096)
    assert len(Channel.encode(steps[0].events[0])) == 16384 + 25 + 5
    # Windows' encoder emits forward slashes unchanged, unlike some JSON encoders.
    assert pc_combo.compile_steps('text '+'/'*16384)[0].events[0]['text'] == '/'*16384
    assert len(pc_combo.compile_steps('text '+'"'*8192+'\ntext '+'\\'*8192)) == 2
    with pytest.raises(ValueError, match='16 KiB'):
        pc_combo.compile_steps('text '+'🖥'*4096+'\ntext x')
    for bad in ['\x1b','\x7f','\x85','\ud800']:
        with pytest.raises(ValueError):
            pc_combo.compile_steps('text bad'+bad)


@pytest.mark.parametrize('mac,automatic,ctrl', [(True,True,91), (True,False,17), (False,True,17)])
def test_control_and_command_are_distinct_and_release_in_reverse(mac, automatic, ctrl):
    def keys(value):
        steps = pc_combo.compile_steps('按键 '+value, mac=mac, map_ctrl=automatic)
        return [(p['code'],p['down']) for p in steps[0].events]

    def chord(*codes):
        return [(code,True) for code in codes] + [(code,False) for code in reversed(codes)]

    assert keys('CTRL+S') == chord(ctrl,83)
    assert keys('Control+C') == chord(17,67)
    for alias in ['cmd', 'Command', 'WIN', 'META']:
        assert keys(alias+'+OPTION+X') == chord(91,18,88)
    assert keys('CONTROL+CMD+S') == chord(17,91,83)
    with pytest.raises(ValueError):
        keys('META+CMD+Y')
    # Physical Insert is Help on an extended Mac. Legacy sessions are
    # rejected separately before the first step is sent.
    assert keys('INSERT') == chord(45)
    if ctrl==91:
        with pytest.raises(ValueError):
            keys('CTRL+COMMAND+A')


def test_mac_target_is_independent_of_shortcut_toggle_and_voice_rejects_oversize():
    # Invoke only the validation methods with inert fields, never create a Tk window.
    from windows.pc_actions import Actions
    notes, sent = [], []
    tools = Actions.__new__(Actions)
    tools.viewer = SimpleNamespace(desktop=SimpleNamespace(receiver=SimpleNamespace(platform='macos')))
    tools.shortcut = SimpleNamespace(get=lambda:False)
    with pytest.raises(ValueError, match='Insert'):
        tools.compile_recipe('key INSERT')
    assert tools.compile_recipe('key CTRL+C')[0].events[0]['code']==17
    tools.recorder = None
    tools.draft = SimpleNamespace(get=lambda *_:'"'*16384)
    tools.note = SimpleNamespace(set=notes.append)
    tools.send = lambda events:sent.extend(events)
    tools.confirm()
    assert not sent and '32 KiB' in notes[-1]


def test_confirmed_voice_preserves_draft_until_an_explicit_valid_submission():
    from windows.pc_actions import Actions
    notes, sent, discarded = [], [], []
    tools = Actions.__new__(Actions)
    tools.viewer = SimpleNamespace(address='fixture.invalid')
    tools.note = SimpleNamespace(set=notes.append)
    tools.recorder = None
    tools.discard = lambda:discarded.append(True)
    draft = ['  \t\n']
    tools.draft = SimpleNamespace(get=lambda *_:draft[0])
    tools.send = lambda events:sent.extend(events) or True
    tools.confirm()
    assert not sent and not discarded
    draft[0] = '第一行\r\n第二行\t🖥'
    tools.send = lambda events:False
    tools.confirm()
    assert not discarded and '保留' in notes[-1]
    tools.send = lambda events:sent.extend(events) or True
    tools.confirm()
    assert sent==[dict(type='text',text=draft[0])] and discarded==[True]
