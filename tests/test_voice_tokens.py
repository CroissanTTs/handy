"""Whisper byte-level tokens. These tests use no microphone, network or speech clips."""
import base64
import ctypes
import hashlib
import os
from pathlib import Path

import pytest

from windows import voice_engine as voice


def marked(raw):
    return ''.join(chr(0xe000 + n) for n in raw).encode()


def test_split_unicode_pua_and_nul_have_lossless_collision_free_encoding():
    for value in ('中', '繁體', 'hello ', '🎶', '\ue100'):
        original = value.encode()
        assert voice._token_bytes(original) == original
    for raw in (b'\xe4\xb8', b'\xad', b'part\x00', '\ue000x'.encode(), '\ue0ff'.encode()):
        assert voice._token_bytes(raw) == marked(raw)
    text = '普通話、普通话 👩🏽‍💻 \ue000\ue0ff'
    split = b''.join(voice._token_bytes(bytes([byte])) for byte in text.encode())
    assert voice._restore_text(b' \t' + split + b'\n') == text
    assert voice._restore_text('測'.encode() + marked('試'.encode())) == '測試'
    assert voice._restore_text('🚲'.encode() * 4096) == '🚲' * 4096


@pytest.mark.parametrize('invalid', [
    b'', b' \r\n', b'\xff', b'prefix\x00suffix', marked(b'\x00'), marked(b'\xe4\xb8'),
    marked(b'\xff') + b'ok', b'ok' + marked(b'\xad'), marked(b'\xed\xa0\x80'),
    pytest.param(b'a' * 16385, id='long-ascii'),
    pytest.param('🚲'.encode() * 4097, id='long-multibyte'),
])
def test_malformed_or_oversize_text_is_rejected(invalid):
    with pytest.raises(ValueError):
        voice._restore_text(invalid)


def test_entire_pinned_whisper_vocabulary_matches_apple():
    folder = voice.installation()
    original = folder / 'base-tokens.txt'
    if not original.is_file():
        pytest.skip('Optional pinned Whisper vocabulary not installed')
    source = original.read_bytes()
    fixed = voice._vocabulary(folder)
    assert hashlib.sha256(fixed).hexdigest() == 'c99f344caec505d16c7691993d5cfee88c69c9d488fd8bb15a6421f60857d4cb'
    before, after = source.splitlines(), fixed.splitlines()
    assert len(before) == len(after) == 50257
    assert before[-1] == after[-1] == b'= 50256'
    changed = 0
    for i, (old, new) in enumerate(zip(before[:-1], after[:-1])):
        payload, number = old.split()
        encoded, index = new.split()
        assert index == number == str(i).encode('ascii')
        raw = base64.b64decode(payload, validate=True)
        text = base64.b64decode(encoded, validate=True).decode('utf-8')
        assert '\0' not in text
        if old != new:
            assert marked(raw) == text.encode()
            changed += 1
        else:
            assert not any(0xe000 <= ord(c) < 0xe100 for c in text)
    assert changed == 1477
    assert original.read_bytes() == source


def test_vocabulary_read_rechecks_original_digest_even_after_verify(tmp_path, monkeypatch):
    (tmp_path / 'base-tokens.txt').write_bytes(b'YQ== 0\n= 1\n')
    monkeypatch.setattr(voice, 'verify', lambda _: None)
    monkeypatch.setattr(voice, '_api', lambda _: pytest.fail('changed vocabulary reached native code'))
    with pytest.raises(ValueError, match='语音组件'):
        voice.transcribe(tmp_path, b'\x00\x00\x44\x11' * 4096)


@pytest.mark.parametrize('outcome', ['success', 'bad_text', 'bad_init', 'bad_decode'])
def test_temporary_dictionary_lifetime_and_no_audio_or_result_files(tmp_path, monkeypatch, outcome):
    monkeypatch.setattr(voice, 'verify', lambda _: None)
    monkeypatch.setattr(voice, '_vocabulary', lambda _: b'YQ== 0\n= 1\n')
    events = []
    class Native:
        def CreateOfflineRecognizer(self, config):
            self.tokens = Path(os.fsdecode(ctypes.cast(
                config, ctypes.POINTER(voice._RecognizerConfig)).contents.model_config.tokens))
            assert self.tokens.parent != tmp_path
            assert list(self.tokens.parent.iterdir()) == [self.tokens]
            assert self.tokens.read_bytes() == b'YQ== 0\n= 1\n'
            return 0 if outcome == 'bad_init' else 1

        def CreateOfflineStream(self, recognizer):
            # The helper may be forcibly stopped during the long decode.
            assert not self.tokens.parent.exists()
            return 2
        def AcceptWaveformOffline(self, *args): pass
        def DecodeOfflineStream(self, *args):
            if outcome == 'bad_decode':
                raise ValueError('simulated')

        def GetOfflineStreamResult(self, stream):
            return [marked(b'\xe6') if outcome == 'bad_text' else marked('测'.encode()) + '试'.encode()]

        def DestroyOfflineRecognizerResult(self, result): events.append('result')
        def DestroyOfflineStream(self, stream): events.append('stream')
        def DestroyOfflineRecognizer(self, recognizer):
            events.append('recognizer')

    api = Native()
    monkeypatch.setattr(voice, '_api', lambda _: api)
    pcm = b'\x00\x00\x44\x11' * 4096
    if outcome == 'success':
        assert voice.transcribe(tmp_path, pcm) == '测试'
    else:
        with pytest.raises(ValueError):
            voice.transcribe(tmp_path, pcm)
    expected = [] if outcome == 'bad_init' else ['stream', 'recognizer']
    if outcome in ('success', 'bad_text'):
        expected.insert(0, 'result')
    assert events == expected
    assert not api.tokens.parent.exists()
    assert not list(tmp_path.iterdir())
