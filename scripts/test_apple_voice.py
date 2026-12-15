"""The Apple Whisper vocabulary must preserve partial UTF-8 byte sequences."""
import base64
from pathlib import Path
import runpy

prepare = runpy.run_path(str(Path(__file__).with_name("prepare-voice.py")))


def test_apple_preserves_valid_tokens_and_rejoins_partial_bytes(tmp_path):
    items = [b" hello", "中文".encode(), b"\xe5\x9c", b"\x92", b"\xf0", b"\x9f\x99\x82", b"\0",
             "\ue083".encode()]
    source = tmp_path / "base-tokens.txt"
    original = b"".join(base64.b64encode(value) + b" %d\n" % i for i, value in enumerate(items)) + b"= 8\n"
    source.write_bytes(original)
    dest = tmp_path / "derived"
    dest.mkdir()
    prepare["apple_vocabulary"](source, dest)
    lines = (dest / "base-tokens-utf8.txt").read_bytes().splitlines()
    assert source.read_bytes() == original
    assert len(lines) == 9 and lines[-1] == b"= 8"
    assert lines[:2] == original.splitlines()[:2]
    for index, raw in enumerate(items):
        encoded, number = lines[index].split()
        assert int(number) == index
        text = base64.b64decode(encoded, validate=True).decode()
        assert "\0" not in text
        restored = b"".join(bytes([ord(c) - 0xe000]) if 0xe000 <= ord(c) < 0xe100
                            else c.encode() for c in text)
        assert restored == raw
