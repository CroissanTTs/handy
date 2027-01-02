"""Exercise only an invisible viewer with a fake sender."""
import gc
import sys
import threading
from unittest.mock import Mock

import pytest
from tests.pc_controller_smoke import example, resize
from windows import pc_mic, pc_pairing
from windows.pc_desktop import ReceiverFeatures

pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Windows Tk')


def labels(view):
    view.computer_menu()
    menu = view.computers
    return [menu.entrycget(i, 'label') for i in range(menu.index('end')+1) if menu.type(i) == 'command']


def test_user_action_binds_badge_and_stop(monkeypatch, request):
    request.addfinalizer(gc.collect)
    sender = Mock(live=threading.Event(), done=threading.Event(), error='')
    monkeypatch.setattr(pc_mic, 'Sender', Mock(return_value=sender))
    monkeypatch.setattr(pc_mic, 'foreground_check', lambda _: lambda: True)
    with example() as view:
        resize(view, 900, 560)
        assert not any('麦克风' in label for label in labels(view))
        view.desktop.receiver = ReceiverFeatures(dict(codec='adaptive-v4', platform='macos',
                                                     capabilities=['input', 'input-v1', pc_pairing.MICROPHONE]))
        view.desktop.mic_session = lambda _: None
        assert not any('麦克风' in label for label in labels(view))
        view.desktop.mic_session = lambda _: 'A' * 43
        assert '开启麦克风' in labels(view)
        sender.start.assert_not_called()
        view.toggle_mic()
        sender.start.assert_called_once()
        assert view._mic is sender and '取消' in view._mic_badge.cget('text')
        sender.live.set()
        view.poll_mic()
        view.window.update()
        assert 'MacBook Pro' in view._mic_badge.cget('text')
        assert '静音' in view._mic_badge.cget('text') and view._mic_badge.winfo_ismapped()
        view._mic_badge.invoke()
        assert view._mic is None and not view._mic_badge.winfo_manager()
        sender.stop.assert_called_once()
        view.poll_mic()
        sender.start.assert_called_once()


def test_target_change_disarms(monkeypatch, request):
    request.addfinalizer(gc.collect)
    sender = Mock(live=threading.Event(), done=threading.Event(), error='')
    with example() as view:
        view._mic = sender
        view.poll_mic()
        sender.stop.assert_called_once()
        assert view._mic is None
