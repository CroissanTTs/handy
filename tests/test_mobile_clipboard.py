"""In-memory clipboard and focus simulation. Never instantiate a Windows API."""
from contextlib import contextmanager
from unittest.mock import Mock

import pytest

from windows import mobile_clipboard as clip, mobile_paste
from windows.mobile_clipboard_win32 import Focus


OPEN = dict(authorize=lambda: None, cancelled=lambda: False)
EDIT = Focus((11, 12, 13, 14), 'edit')
WEB = Focus(EDIT.window, 'uia', (12, 4))
OTHER = Focus(EDIT.window, 'other')
PASSWORD = Focus(EDIT.window, 'password')


def prepare(text='例子', markup=''):
    return mobile_paste.prepare(text.encode(), markup.encode())


class Fake:
    def __init__(self):
        self.formats = {13: prepare().unicode}
        self.number = 8
        self.reads = []
        self.writes = []
        self.target = OTHER
        self.busy = False
        self.events = []
        self.opened = False
        self.before_publish = self.after_publish = self.after_read = lambda: None

    def sequence(self):
        return self.number

    @contextmanager
    def open(self, check, *, writing):
        check()
        assert not self.opened
        self.opened = True
        try:
            yield
        finally:
            self.opened = False

    def has(self, fmt):
        assert self.opened
        return fmt in self.formats

    def read_bytes(self, fmt, size):
        assert self.opened
        self.reads.append(fmt)
        data = self.formats[fmt]
        self.after_read()
        return data if len(data) <= size else None

    def publish(self, data, check):
        assert self.opened
        self.before_publish()
        check()
        self.writes.append(data)
        self.formats = {13: data.unicode}
        self.number += 1
        self.after_publish()
        return bool(data.html)

    def focus(self):
        assert not self.opened
        return self.target

    def same_window(self, focus):
        return focus.window == self.target.window

    def keys_down(self):
        return self.busy

    def replace(self, focus, text):
        assert not self.opened
        self.events.append(('replace', focus, text))

    def paste(self, focus):
        assert not self.opened
        self.events.append(('paste', focus))


@pytest.fixture
def board():
    return clip.Clipboard(Fake())


def test_no_history_or_old_sequence_is_read_and_changed_during_read_is_dropped(board):
    os = board.backend
    assert board.sequence() == 8
    for expected in (0, 7, 9):
        assert board.read(expected, **OPEN) is None
    assert not os.reads and not os.writes
    os.after_read = lambda: setattr(os, 'number', 9)
    assert board.read(8, **OPEN) is None
    assert not os.opened


@pytest.mark.parametrize('fmt', [15, 'FileGroupDescriptorW', 'FileGroupDescriptor', 'FileContents',
                                 'Shell IDList Array', 'FileNameW', 'FileName',
                                 'ExcludeClipboardContentFromMonitorProcessing', 'Clipboard Viewer Ignore',
                                 'CanIncludeInClipboardHistory', 'CanUploadToCloudClipboard'])
def test_files_and_sensitive_formats_are_skipped_before_text(board, fmt):
    os = board.backend
    os.formats[fmt] = bytes(4)
    assert board.read(8, **OPEN) is None
    assert 13 not in os.reads and not os.writes


def test_authorized_current_text_and_sanitized_html_never_send_context_or_metadata(board):
    os = board.backend
    os.formats[13] = prepare('例子😀\n123').unicode + b'padding'
    markup = '<b onclick="bad()">例子😀</b><br>123<script>secret</script><img src="file://no">'
    os.formats.update({'HTML Format': mobile_paste.html_clipboard(markup),
                       'CanIncludeInClipboardHistory': b'\1\0\0\0'})
    result = board.read(8, **OPEN)
    assert result == clip.Snapshot(8, '例子😀\n123'.encode(), '<b>例子😀</b><br>123'.encode())
    assert not os.opened and not os.events


@pytest.mark.parametrize('markup', [b'invalid', b'x'*300000, mobile_paste.html_clipboard('other private content'),
                                    mobile_paste.html_clipboard('<script>x</script>')],
                         ids=['invalid','too-large','unrelated','script'])
def test_optional_broken_or_unrelated_markup_falls_back_to_plain_text(board, markup):
    board.backend.formats['HTML Format'] = markup
    assert board.read(8, **OPEN).html == b''


@pytest.mark.parametrize('plain,markup,formatted', [
    ('word boundary', '<b>wordboundary</b>', False),
    ('wordboundary', '<b>word boundary</b>', False),
    ('first\nsecond', '<p>first</p><p>second</p>', True),
    ('first\nsecond', 'first<br>second', True),
    ('word boundary', '<b>word</b>&nbsp;<i>boundary</i>', True)])
def test_html_preserves_word_boundaries_in_both_directions(board, plain, markup, formatted):
    os = board.backend
    content = prepare(plain, markup)
    os.formats = {13:content.unicode, 'HTML Format':content.html}
    snapshot = board.read(8, **OPEN)
    assert snapshot.text == plain.encode() and bool(snapshot.html) == formatted
    assert board.write(content, **OPEN) == (formatted,9)
    assert os.writes[0].unicode == content.unicode


@pytest.mark.parametrize('raw', [b'', b'\0\0', b'\xff\xda\0\0', b'a\0', b'\x1b\0\0\0',
                                ('汉'*22000+'\0').encode('utf-16-le'), b'X'*300000],
                         ids=['empty', 'nul', 'surrogate', 'unterminated', 'control', 'utf8-limit', 'raw-limit'])
def test_invalid_or_oversize_clipboard_is_not_forwarded(board, raw):
    board.backend.formats[13] = raw
    assert board.read(8, **OPEN) is None


def test_sync_write_only_does_not_read_paste_or_echo(board):
    os = board.backend
    os.target = EDIT
    data = prepare('例子', '<b>例子</b>')
    assert board.write(data, expected_sequence=8, **OPEN) == (True, 9)
    assert os.writes == [data] and not os.events and not os.reads
    assert board.read(9, **OPEN) is None
    assert not os.reads
    os.number += 1
    assert board.read(10, **OPEN).text == '例子'.encode()


def test_sync_conflict_after_open_keeps_existing_content(board):
    os = board.backend
    with pytest.raises(clip.ConflictError):
        board.write(prepare(), expected_sequence=7, **OPEN)
    os.before_publish = lambda: setattr(os, 'number', 9)
    with pytest.raises(clip.ConflictError):
        board.write(prepare(), expected_sequence=8, **OPEN)
    assert not os.writes and not os.events and not os.opened


def test_revoked_during_delayed_render_does_not_read_second_format(board):
    os = board.backend
    os.formats['HTML Format'] = mobile_paste.html_clipboard('<b>例子</b>')
    revoked = []
    os.after_read = lambda: revoked.append(True)
    with pytest.raises(PermissionError):
        board.read(8, authorize=lambda:None, cancelled=lambda:bool(revoked))
    assert os.reads == [13]
    assert not os.opened


@pytest.mark.parametrize('target', [WEB, OTHER, EDIT])
def test_output_cannot_replace_clipboard_without_sequence(board,target):
    os = board.backend
    os.number, os.target = 0, target
    native = Mock()
    assert board.output(prepare('one','<i>one</i>'), native=native, **OPEN) in ('busy','changed')
    assert not os.writes and not os.events and not native.method_calls


def test_copy_receipt_does_not_claim_intervening_clipboard(board):
    os = board.backend
    prior = os.open
    @contextmanager
    def open_then_change(*args,**kwargs):
        with prior(*args,**kwargs):
            yield
        os.number += 1
        os.formats = {13:prepare('newer').unicode}
    os.open = open_then_change
    assert board.output(prepare(), **OPEN) == 'changed'
    assert os.formats[13] == prepare('newer').unicode
    assert len(os.writes) == 1 and not os.events


@pytest.mark.parametrize('initial', [OTHER, WEB])
def test_retry_after_busy_rechecks_same_window_password_before_open(board,initial):
    os = board.backend
    os.target = initial
    native = Mock()
    prior = os.open

    @contextmanager
    def after_first_attempt(check, *, writing):
        check()
        os.target = PASSWORD
        with prior(check, writing=writing):
            yield
    os.open = after_first_attempt
    assert board.output(prepare('one','<i>one</i>'), native=native, **OPEN) == 'password'
    assert not os.writes and not native.method_calls


def test_no_slow_authorization_between_last_field_check_and_unicode_send(board):
    os = board.backend
    os.target = WEB
    native = Mock()
    visits = []
    def focus():
        visits.append(os.target)
        return os.target
    def authorize():
        # A disk-backed permission check can yield to another field in this same HWND.
        if len(visits) >= 2:
            os.target = PASSWORD
    os.focus = focus
    native.text.side_effect = lambda text: visits.append(('sent',os.target))
    assert board.output(prepare(), native=native, authorize=authorize, cancelled=lambda:False) in ('typed','password')
    assert ('sent', PASSWORD) not in visits


def test_cancel_during_final_focus_query_prevents_unicode_injection(board):
    os = board.backend
    os.target = WEB
    native = Mock()
    queries = []
    def probe():
        queries.append(WEB)
        return WEB
    os.focus = probe
    with pytest.raises(PermissionError):
        board.output(prepare(),native=native,authorize=lambda:None,cancelled=lambda:len(queries)>=2)
    assert not native.method_calls and not os.writes and not os.events


def test_sync_write_does_not_interleave_with_confirmed_web_paste(board):
    os = board.backend
    os.target = WEB
    native = Mock()
    observed = []
    def paste():
        try:
            board.write(prepare('unrelated'), expected_sequence=board.sequence(), **OPEN)
        except clip.ClipboardBusy:
            pass
        observed.append(os.formats[13])
    native.paste_shortcut.side_effect = paste
    content = prepare('one','<i>one</i>')
    assert board.output(content, native=native, **OPEN) == 'rich'
    assert observed == [content.unicode] and os.writes == [content]
    assert board.write(prepare('later'), expected_sequence=board.sequence(), **OPEN)[1] == 10


@pytest.mark.parametrize('accepted', [0, 1, 2, 3, 4])
def test_shared_input_routing_and_partial_shortcut_cleanup(board,monkeypatch,accepted):
    # Exercise the real arbiter and keyboard encoder with a Python packet sink.
    from windows.office_collaboration import SharedInputArbiter
    from windows.office_input import NativeInput, OfficeInput
    os = board.backend
    os.target = WEB
    monkeypatch.setattr(clip, '_local', lambda:board)
    batches = []
    def send(count, inputs, size):
        batches.append([(entry.ki.wVk,entry.ki.dwFlags) for entry in inputs])
        return accepted if count == 4 else count
    shared = SharedInputArbiter(OfficeInput(native=NativeInput(send_input=send)))
    phone, other = shared.owner(object()), shared.owner(object())
    other.apply(dict(type='key', code=17, down=True))
    content = prepare('one', '<i>one</i>')
    assert phone.output(content, **OPEN) == 'busy'
    assert not os.writes
    other.release_all()
    assert batches == [[(17,0)],[(17,2)]]
    batches.clear()
    assert clip.write(prepare('sync'),expected_sequence=8,**OPEN) == (False,9)
    assert not batches and not os.events
    assert phone.output(content, **OPEN) == ('rich' if accepted == 4 else 'partial')
    assert batches[0] == [(17,0),(86,0),(86,2),(17,2)]
    assert batches[1:] == {0:[],1:[[(17,2)]],2:[[(86,2),(17,2)]],3:[[(17,2)]],4:[]}[accepted]
    assert os.writes == [prepare('sync'),content]


@pytest.mark.parametrize('method', ['read', 'write', 'output'])
def test_missing_or_withdrawn_consent_prevents_access(board, method):
    args = (8,) if method == 'read' else (prepare(),)
    with pytest.raises(PermissionError):
        getattr(board, method)(*args, authorize=lambda:False, cancelled=lambda:False)
    with pytest.raises(PermissionError):
        getattr(board, method)(*args, authorize=lambda:None, cancelled=lambda:True)
    assert not board.backend.reads and not board.backend.writes and not board.backend.events


@pytest.mark.parametrize('method', ['write', 'output'])
def test_recheck_at_commit(board, method):
    os = board.backend
    allowed = [True]
    os.before_publish = lambda: allowed.clear()
    with pytest.raises(PermissionError):
        getattr(board, method)(prepare(), authorize=lambda:bool(allowed), cancelled=lambda: False)
    assert not os.writes and not os.events


def test_edit_target_uses_direct_text_without_clipboard_or_hotkeys(board):
    os = board.backend
    os.target = EDIT
    assert board.output(prepare('line\n汉😀'), **OPEN) == 'typed'
    assert os.events == [('replace', EDIT, 'line\r\n汉😀')]
    assert not os.writes and not os.reads


def test_other_window_only_copies_and_password_does_neither(board):
    os = board.backend
    assert board.output(prepare(), **OPEN) == 'copied'
    assert board.read(os.number, **OPEN) is None
    os.target = PASSWORD
    assert board.output(prepare(), **OPEN) == 'password'
    assert len(os.writes) == 1 and not os.events


@pytest.mark.parametrize('initial', [OTHER, WEB])
def test_password_switch_before_commit_preserves_existing_clipboard(board, initial):
    os = board.backend
    os.target = initial
    os.focus = Mock(side_effect=[initial, PASSWORD])
    native = Mock()
    assert board.output(prepare('x','<b>x</b>'), native=native, **OPEN) == 'password'
    assert not native.method_calls and not os.writes


def test_maximum_lf_snapshot_round_trip_and_no_payload_in_repr(board):
    raw = ('initial secret' + '\n' * (clip.MAX_TEXT-14)).encode()
    board.backend.formats[13] = mobile_paste.prepare(raw, b'').unicode
    result = board.read(8, **OPEN)
    assert result.text == raw
    assert 'secret' not in repr(result)


def test_rich_edit_uses_targeted_paste_only_after_commit(board):
    os = board.backend
    os.target = EDIT
    data = prepare('例子', '<i>例子</i>')
    assert board.output(data, **OPEN) == 'rich'
    assert os.events == [('paste', EDIT)] and os.writes == [data]


def test_web_short_text_uses_unicode_long_or_rich_paste_checks_focus_and_keys(board):
    os = board.backend
    os.target = WEB
    native = Mock()
    assert board.output(prepare(), native=native, **OPEN) == 'typed'
    native.text.assert_called_once_with('例子')
    assert not os.writes
    assert board.output(prepare('one\ntwo'), native=native, **OPEN) == 'plain'
    native.paste_shortcut.assert_called_once()
    os.busy = True
    assert board.output(prepare('one\ntwo'), native=native, **OPEN) == 'busy'
    assert len(os.writes) == 1
    native.paste_shortcut.assert_called_once()


@pytest.mark.parametrize('change', ['window', 'element', 'password', 'keys', 'clipboard', 'cancel'])
def test_never_paste_into_changed_target(board, change):
    os = board.backend
    os.target = WEB
    native = Mock()
    cancelled = []

    def change_target():
        if change == 'window':
            os.target = Focus((20, 22, 33, 44), 'uia', WEB.element)
        elif change == 'element':
            os.target = Focus(WEB.window, 'uia', (1, 2, 3))
        elif change == 'password':
            os.target = PASSWORD
        elif change == 'keys':
            os.busy = True
        elif change == 'clipboard':
            os.number += 1
        elif change == 'cancel':
            cancelled.append(True)

    # Simulate changes after the Windows sequence of the committed write was recorded.
    initial_open = os.open
    @contextmanager
    def open_then_change(*args, **kwargs):
        with initial_open(*args, **kwargs):
            yield
        change_target()
    os.open = open_then_change
    data = prepare('例子', '<b>例子</b>')
    if change == 'cancel':
        with pytest.raises(PermissionError):
            board.output(data, native=native, authorize=lambda:None, cancelled=lambda:bool(cancelled))
    else:
        assert board.output(data, native=native, **OPEN) in ('changed', 'password', 'busy')
    assert not native.method_calls and not os.events
