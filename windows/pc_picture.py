"""Display preferences stay on this controller and never grant remote access."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re

from windows import device_profiles, pc_pairing
from windows.file_access import guarded_open


PRESETS = (('原始分辨率', None), ('1280 × 720', (1280, 720)), ('1600 × 900', (1600, 900)),
           ('1440 × 1080  ·  4:3', (1440, 1080)), ('1920 × 1080', (1920, 1080)))
STRATEGIES = (('跟随默认设置', None), ('自动平衡', 'auto'), ('办公清晰', 'office'), ('视频优先', 'video'))
LIMITS = (0, 30, 60)
_MAX_BYTES = 512 * 1024


@dataclass(frozen=True)
class Preference:
    strategy: str | None = None
    resolution: tuple[int, int] | None = None
    refresh: int = 0
    task_preview: bool = True

    def valid(self):
        size = self.resolution
        return (self.strategy in tuple(value for _, value in STRATEGIES)
                and type(self.refresh) is int and self.refresh in LIMITS
                and type(self.task_preview) is bool
                and (size is None or (isinstance(size, tuple) and len(size) == 2
                     and all(type(n) is int for n in size) and size in tuple(v for _, v in PRESETS))))


@dataclass(frozen=True)
class Selection:
    address: str
    pin: str
    windows: bool
    value: Preference


def _load(path):
    try:
        with open(path, 'rb', opener=guarded_open) as stream:
            raw = stream.read(_MAX_BYTES + 1)
    except FileNotFoundError:
        return {}
    if len(raw) > _MAX_BYTES:
        raise ValueError
    entries = json.loads(raw)
    if type(entries) is not dict:
        raise ValueError
    return entries


def _read(data, address, pin):
    if not isinstance(pin, str) or not re.fullmatch('[a-f0-9]{64}', pin):
        return None, None
    if pc_pairing.read_map(data / 'pc-peers.json').get(address) != pin:
        return None, None
    entries = _load(data / 'pc-picture.json')
    raw = entries.get(pin, {})
    if type(raw) is not dict:
        raise ValueError
    size = raw.get('resolution')
    value = Preference(raw.get('strategy'), tuple(size) if type(size) is list else size,
                       raw.get('refresh', 0), raw.get('task_preview', True))
    if not value.valid():
        raise ValueError
    return Selection(address, pin, device_profiles.is_windows_host(data, pin), value), entries


def select(data, address, pin):
    with pc_pairing.LOCK:
        try:
            return _read(Path(data), address, pin)[0]
        except (ValueError, OSError, RecursionError):
            return None  # A damaged preference must not interrupt a normal desktop.


def save(data, original, value):
    if not isinstance(original, Selection) or not isinstance(value, Preference) or not value.valid():
        return False
    with pc_pairing.LOCK:
        try:
            data = Path(data)
            current, entries = _read(data, original.address, original.pin)
            if current != original:
                return False
            if value.resolution and value.resolution != current.value.resolution and not current.windows:
                return False
            if value == current.value:
                return True
            if value == Preference():
                entries.pop(current.pin, None)
            else:
                entries[current.pin] = asdict(value)
            if len(json.dumps(entries, ensure_ascii=False).encode('utf8')) > _MAX_BYTES:
                return False
            pc_pairing.write_map(data / 'pc-picture.json', entries)
            return True
        except (ValueError, OSError, RecursionError):
            return False


def forget(data, pin):
    with pc_pairing.LOCK:
        if pin in pc_pairing.read_map(Path(data) / 'pc-peers.json').values():
            return
        path = Path(data) / 'pc-picture.json'
        entries = _load(path)
        if pin in entries:
            del entries[pin]
            pc_pairing.write_map(path, entries)


class PictureClock:
    """Pace UI delivery only. The decoder owns a single replaceable complete frame."""
    def __init__(self, limit):
        self.period = 1 / limit if limit in (30, 60) else 0
        self.generation = self.deadline = self.earliest = None

    def due(self, now, generation):
        return (not self.period or self.generation != generation
                or self.earliest is None or now >= self.earliest)

    def deliver(self, now, generation, queued=None):
        if not self.period:
            return
        # After idle, avoid carrying the first slow poll into the whole burst.
        # Reclaim at most one period, and only from a matching complete frame.
        # Normal playback keeps its original slots and minimum separation.
        base = now if queued is None else max(now - self.period, min(queued, now))
        if (generation == self.generation and self.deadline is not None
                and 0 <= now - self.deadline < self.period):
            base = self.deadline
        self.deadline = base + self.period
        self.earliest = max(self.deadline, now + self.period * 2 / 3)
        self.generation = generation
