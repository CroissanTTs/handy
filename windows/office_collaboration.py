"""Per-connection input ownership over one serialized desktop input target."""
import math
import threading
import time

from windows.office_input import validate_input, key_identity


def validate_collaboration_input(command):
    if type(command) is not dict:
        raise ValueError('Invalid input')
    kind = command.get('type')
    if kind not in ('pointer_button', 'pointer_wheel'):
        return validate_input(command)
    action = 'button' if kind == 'pointer_button' else 'wheel'
    fields = {'type','x','y'} | ({'button','down'} if action == 'button' else {'vertical','horizontal'})
    if set(command) != fields:
        raise ValueError('Invalid atomic pointer')
    validate_input({'type':'move_abs','x':command['x'],'y':command['y']})
    validate_input(dict({k:v for k,v in command.items() if k not in ('x','y')}, type=action))
    return dict(command)


class SharedInputArbiter:
    def __init__(self, target):
        self.target = target
        self._lock = threading.RLock()
        self._keys, self._buttons = {}, {}
        self._drag_owner = self._pointer_owner = None

    @property
    def pointer_owner(self):
        with self._lock:
            return self._pointer_owner

    def owner(self, token, *, smooth=False, clock=time.perf_counter):
        return _InputOwner(self, token, smooth, clock)


class _InputOwner:
    _POINTER_INTERVAL = 1 / 120
    _MAX_STRIDE = 72  # physical pixels per update, including diagonal motion

    def __init__(self, arbiter, token, smooth, clock):
        self.arbiter, self.token = arbiter, token
        self.keys, self.buttons = set(), set()
        self.cancelled = threading.Event()
        self.last_reason = None
        self._read_cursor = getattr(arbiter.target, 'cursor_position', None) if smooth else None
        self._clock = clock
        self._goal = None
        self._position = self._last_pixel = None
        self._steps = 0
        self._next_tick = 0.0
        self._last_motion = float('-inf')

    def _track(self, goal):
        current = self._read_cursor()
        if current is None or not all(0 <= axis <= 4095 for axis in current):
            self._goal = None
            return False
        if current == goal:
            self._goal = None
            return True
        now = self._clock()
        continuous = now - self._last_motion <= .040
        self._last_motion = now
        distance = math.dist(current, goal)
        # Small corrections are already filtered on the phone. Avoid another
        # settling delay before the user can see and click the final pixel.
        if distance <= 10:
            self._goal = None
            return False
        if self._goal is None or current != self._last_pixel:
            self._position = self._last_pixel = current
            self._next_tick = now + self._POINTER_INTERVAL
        elif self._goal == goal:
            return True
        self._goal = goal
        # Only the current goal survives. Large gaps need a longer path even
        # if TCP delivers several delayed samples back-to-back.
        self._steps = max(2 if continuous else 3, math.ceil(distance / self._MAX_STRIDE))
        return True

    def advance_pointer(self):
        """Run one due tick on the input worker. Return its next queue wait."""
        if self._goal is None:
            return .05
        with self.arbiter._lock:
            shared = self.arbiter
            if (self.cancelled.is_set() or shared._pointer_owner is not self.token
                    or shared._drag_owner not in (None, self)):
                self._goal = None
                return .05
            now = self._clock()
            if now + 1e-9 < self._next_tick:
                return self._next_tick - now
            if self._read_cursor() != self._last_pixel:
                # A physical mouse movement or changed display takes precedence.
                self._goal = None
                return .05
            # A late wake-up may finish a small adjustment, never collapse a
            # long movement into a single update or a burst of overdue ticks.
            due = 1
            if math.dist(self._position, self._goal) <= self._MAX_STRIDE:
                due = min(self._steps, 1 + int((now - self._next_tick + 1e-9) / self._POINTER_INTERVAL))
            self._position = tuple(current + (goal - current) * due / self._steps
                                   for current, goal in zip(self._position, self._goal))
            point = tuple(round(axis) for axis in self._position)
            if point != self._last_pixel:
                shared.target.apply(dict(type='move_abs', x=point[0], y=point[1]))
                self._last_pixel = point
            self._steps -= due
            if self._steps == 0:
                self._goal = None
                return .05
            self._next_tick = max(self._next_tick + due * self._POINTER_INTERVAL,
                                  now + .8 * self._POINTER_INTERVAL)
            return self._next_tick - now

    def request_stop(self):
        # No lock: cancellation must interrupt a long text between chunks.
        self.cancelled.set()

    def paste(self, value, cancelled):
        with self.arbiter._lock:
            if self.arbiter._keys or self.arbiter._buttons or self.cancelled.is_set() or cancelled():
                return 'busy'
            return self.arbiter.target.paste(value, lambda: self.cancelled.is_set() or cancelled())

    def _held(self, kind, code, down):
        shared = self.arbiter
        own, counts = (self.keys, shared._keys) if kind == 'key' else (self.buttons, shared._buttons)
        if down and code not in own:
            if not counts.get(code):
                shared.target.apply({'type':kind, 'code' if kind == 'key' else 'button':code,'down':True})
            counts[code] = counts.get(code, 0) + 1
            own.add(code)
        elif not down and code in own:
            if counts[code] == 1:
                shared.target.apply({'type':kind, 'code' if kind == 'key' else 'button':code,'down':False})
                del counts[code]
            else:
                counts[code] -= 1
            own.remove(code)
        if kind == 'button':
            if self.buttons:
                shared._drag_owner = self
            elif shared._drag_owner is self:
                shared._drag_owner = None

    def apply(self, command):
        command = validate_collaboration_input(command)
        kind = command['type']
        if kind == 'stop':
            return self.release_all()
        if kind == 'text':
            for offset in range(0, len(command['text']), 64):
                with self.arbiter._lock:
                    if self.cancelled.is_set():
                        break
                    self.arbiter.target.apply({'type':'text','text':command['text'][offset:offset+64]})
            return
        with self.arbiter._lock:
            if self.cancelled.is_set():
                return
            shared = self.arbiter
            pointer = kind in ('move','move_abs','button','wheel','pointer_button','pointer_wheel')
            if pointer and shared._drag_owner is not None and shared._drag_owner is not self:
                self.last_reason = 'pointer_busy'
                return self.last_reason
            self.last_reason = None
            if pointer:
                shared._pointer_owner = self.token
                if kind == 'move_abs' and self._read_cursor is not None:
                    if self._track((command['x'], command['y'])):
                        return
                else:
                    self._goal = None
            if kind in ('pointer_button','pointer_wheel'):
                shared.target.apply({'type':'move_abs','x':command['x'],'y':command['y']})
                kind = 'button' if kind == 'pointer_button' else 'wheel'
                command = dict({k:v for k,v in command.items() if k not in ('x','y')},type=kind)
            if kind in ('key','button'):
                self._held(kind, key_identity(command['code']) if kind == 'key' else command['button'],command['down'])
            else:
                shared.target.apply(command)

    def release_all(self):
        error = None
        with self.arbiter._lock:
            self._goal = None
            for kind, owned in (('key',self.keys),('button',self.buttons)):
                for code in sorted(owned):
                    try:
                        self._held(kind,code,False)
                    except Exception as exc:
                        error = exc
                        counts = self.arbiter._keys if kind == 'key' else self.arbiter._buttons
                        counts[code] -= 1
                        if not counts[code]:
                            del counts[code]
                        owned.remove(code)
            if self.arbiter._drag_owner is self:
                self.arbiter._drag_owner = None
            if self.arbiter._pointer_owner is self.token:
                self.arbiter._pointer_owner = None
        if error is not None:
            raise error
        return True
