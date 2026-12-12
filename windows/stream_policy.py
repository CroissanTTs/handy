"""Persist the next-start idle-frame policy without modifying a live receiver."""

import json
import os
from pathlib import Path
import tempfile


def validate_stream_mode(mode):
    if mode not in ('desktop', 'realtime'):
        raise ValueError('串流模式须为 desktop 或 realtime')
    return mode


def load_stream_mode(directory):
    try:
        with (Path(directory)/'stream-policy.json').open('r', encoding='utf-8') as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            return 'desktop'
        value = json.loads(raw)
        if isinstance(value, dict):
            return validate_stream_mode(value.get('mode'))
    except (OSError, ValueError, TypeError):
        pass
    return 'desktop'


def save_stream_mode(directory, mode):
    validate_stream_mode(mode)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory,
                                         prefix='stream-policy-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({'mode': mode}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory/'stream-policy.json')
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
