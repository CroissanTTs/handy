"""Cosmetic hints only. Neither device identity nor permission comes from this module."""
from collections import OrderedDict
import ctypes
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import stat
import threading

from windows.file_access import guarded_open, reparse


# Each ALPN variant extends only the initial configuration and ready objects.
PC_TILES = 'handy-pc-tiles-hints-v1'
PC_SPLIT = 'handy-pc-hints-v1'
MOBILE_60 = 'handy-mobile-60-hints-v1'
MOBILE_REGIONS = 'handy-mobile-regions-hints-v1'
MOBILE_EDIT = 'handy-mobile-edit-hints-v1'
SPATIAL = 'handy-spatial-hints-v1'
V3 = 'handy-hints-v1'

_WIN_KINDS = {'pc', 'tower', 'laptop', 'aio', 'convertible', 'winpad', 'winmini', 'server'}
_MAC_KINDS = {'mac', 'macstudio', 'macpro', 'mini', 'imac', 'imacpro', 'book', 'air', 'pro', 'neo'}
_MOBILE_KINDS = {'iphone', 'ipad', 'android', 'droidpad', 'fold', 'harmony', 'matepad'}
_ALLOWED = {'host': _WIN_KINDS | _MAC_KINDS, 'mobile': _MOBILE_KINDS,
            'pc': _WIN_KINDS | _MAC_KINDS | _MOBILE_KINDS}  # Mobile apps can sign PC sessions.


def _catalog():
    try:
        path = Path(__file__).resolve().parents[1] / 'docs' / 'handy-design' / 'devices.json'
        models = json.loads(path.read_text(encoding='utf-8'))['models']
        return ({code: kind for kind, item in models.items() if kind in _WIN_KINDS
                 for code in item.get('chassis', ())},
                {code: kind for kind, item in models.items() if kind in _MAC_KINDS
                 for code in item.get('modelIDs', ())})
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError):
        return {}, {}


_WINDOWS, _MAC = _catalog()
_LEGACY = {'MacBookPro': 'pro', 'MacBookAir': 'air', 'MacBook': 'book', 'Macmini': 'mini',
           'MacPro': 'macpro', 'iMacPro': 'imacpro', 'iMac': 'imac'}


def detect_windows(codes):
    if not isinstance(codes, (list, tuple, set, frozenset)):
        codes = (codes,)
    kinds = {_WINDOWS[n] for n in codes if type(n) is int and n in _WINDOWS}
    return kinds.pop() if len(kinds) == 1 else 'pc'


def detect_mac(model_id):
    """Match modern identifiers exactly. Only legacy names encode the family."""
    code = model_id.strip() if isinstance(model_id, str) else ''
    if code in _MAC:
        return _MAC[code]
    match = re.fullmatch(r'([A-Za-z]+)[1-9][0-9]?,[1-9][0-9]?', code)
    return _LEGACY.get(match[1], 'mac') if match else 'mac'


def _firmware():
    if os.name != 'nt':
        return b''
    query = ctypes.WinDLL('kernel32').GetSystemFirmwareTable
    query.argtypes = (ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32)
    query.restype = ctypes.c_uint32
    provider = int.from_bytes(b'RSMB', 'big')
    size = query(provider, 0, None, 0)
    if not 8 <= size <= 1024 * 1024:
        return b''
    raw = ctypes.create_string_buffer(size)
    return raw.raw if query(provider, 0, raw, size) == size else b''


def _chassis(raw):
    """Scan RawSMBIOSData without decoding strings, serials or product identifiers."""
    if len(raw) < 8 or int.from_bytes(raw[4:8], 'little') != len(raw) - 8:
        return []
    codes, offset = [], 8
    while offset < len(raw):
        if offset + 4 > len(raw):
            return []
        record, length = raw[offset:offset + 2]
        if length < (9 if record == 3 else 4):
            return []
        end = raw.find(b'\x00\x00', offset + length)
        if end == -1:
            return []
        if record == 127:
            break
        if record == 3:
            codes.append(raw[offset + 5] & 0x7f)  # Bit 7 is the chassis lock.
        offset = end + 2
    return codes


_local = None
_start_lock = threading.Lock()


def _probe():
    global _local
    try:
        _local = detect_windows(_chassis(_firmware()))
    except (OSError, AttributeError, ValueError, ctypes.ArgumentError):
        pass


def warm_up():
    """One background probe per process, even if the firmware provider hangs."""
    global _local
    with _start_lock:
        if _local is None:
            _local = 'pc'
            try:
                threading.Thread(target=_probe, name='Handy chassis', daemon=True).start()
            except RuntimeError:
                pass


def local_kind():
    if _local is None:
        warm_up()
    return _local


_IDENTITY = re.compile(r'(host|pc|mobile):[0-9a-f]{64}')
_MAX_HINTS = 256
_MAX_BYTES = 32768
_MAX_PENDING = 64
_queue_lock = threading.Lock()
_pending = OrderedDict()
_active = None
_idle = threading.Event()
_idle.set()


def _valid(identity, kind):
    match = isinstance(identity, str) and _IDENTITY.fullmatch(identity)
    return match and isinstance(kind, str) and kind in _ALLOWED[match[1]]


@lru_cache(maxsize=4)
def _load(path, revision):
    """Share one parse across rows. A replaced file has a new revision."""
    with open(path, 'rb', opener=guarded_open) as file:
        raw = file.read(_MAX_BYTES + 1)
    records = json.loads(raw) if len(raw) <= _MAX_BYTES else None
    if isinstance(records, dict):
        return {key: kind for key, kind in list(records.items())[-_MAX_HINTS:] if _valid(key, kind)}
    return {}


def _read(path):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or reparse(info) or info.st_nlink != 1:
            return None
        return _load(path, (info.st_ino, info.st_mtime_ns, info.st_size))
    except (FileNotFoundError, ValueError, RecursionError):
        return {}
    except OSError:
        return None


def kind_for(data, identity, fallback='unknown'):
    if isinstance(identity, str) and _IDENTITY.fullmatch(identity):
        return (_read(Path(data) / 'device-hints.json') or {}).get(identity, fallback)
    return fallback


def is_windows_host(data, pin):
    """Use verified host hints, never user-selected device artwork."""
    return kind_for(data, 'host:' + pin) in _WIN_KINDS


def _preserve(previous, kind):
    # A legacy or still-starting peer can confirm a platform without a subtype.
    return (previous == kind or (kind == 'pc' and previous in _WIN_KINDS)
            or (kind == 'mac' and previous in _MAC_KINDS))


def _persist(data, identity, kind):
    from windows.pc_pairing import write_map
    path = data / 'device-hints.json'
    records = _read(path)
    if records is None or _preserve(records.get(identity), kind) or not data.is_dir():
        return
    records = records.copy()
    records.pop(identity, None)
    if len(records) >= _MAX_HINTS:
        del records[next(iter(records))]
    records[identity] = kind
    write_map(path, records)
    _load.cache_clear()


def _drain():
    """Only one daemon writes. Slow or unavailable disks never hold the queue lock."""
    global _active
    while True:
        with _queue_lock:
            if not _pending:
                _active = None
                _idle.set()
                return
            _active = _pending.popitem(last=False)
            (data, identity), kind = _active
        try:
            _persist(data, identity, kind)
        except Exception:
            # This update is expendable. Keep processing other identities.
            continue


def remember(data, identity, kind, *, background=False):
    """Record an already verified identity. Live sessions never wait for disk I/O."""
    if not _valid(identity, kind):
        return
    key = (Path(data), identity)
    with _queue_lock:
        current = _active[1] if _active and _active[0] == key else None
        if not _preserve(_pending.get(key, current), kind):
            _pending.pop(key, None)
            if kind != current:
                _pending[key] = kind
                if len(_pending) > _MAX_PENDING:
                    _pending.popitem(last=False)
        if _idle.is_set():
            _idle.clear()
            try:
                threading.Thread(target=_drain, name='Handy device hints', daemon=True).start()
            except (RuntimeError, OSError):
                _pending.clear()
                _idle.set()
    if not background:
        _idle.wait()


def remember_host(data, pin, platform, kind=None, *, background=False):
    """Legacy ready.platform can independently identify a generic host."""
    if not isinstance(pin, str):
        return
    if platform == 'windows':
        kind = kind if isinstance(kind, str) and kind in _WIN_KINDS else 'pc'
    elif platform == 'macos':
        kind = kind if isinstance(kind, str) and kind in _MAC_KINDS else 'mac'
    else:
        return
    remember(data, 'host:' + pin, kind, background=background)
