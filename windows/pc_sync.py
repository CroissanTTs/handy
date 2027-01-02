"""Revision-based plain-text sync for one active PC desktop.

The network owner serializes all transitions. Only the paste gate crosses
threads. Keep counters and opaque IDs between calls, never clipboard payloads.
"""
import json
import re
import threading
import time
import uuid

from windows import pc_clipboard
from windows.mobile_clipboard import ConflictError

SETTLE = .06
TIMEOUT = 4.
_UUID = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')


def _id(value):
    if not isinstance(value, str) or _UUID.fullmatch(value) is None:
        raise ValueError('Invalid clipboard identifier')
    return value.lower()


def _message(value, kind, *fields):
    if (type(value) is not dict or set(value) != {'type', *fields} or value['type'] != kind
            or len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()) > 32768):
        raise ValueError('Invalid clipboard message')
    if 'text' in fields:
        pc_clipboard.text_value(value['text'])


class _Observer:
    def __init__(self, board, authorize, clock):
        self.board, self.authorize, self.clock = board, authorize, clock
        self.number = self._current()
        self._candidate = None

    def _require_access(self):
        if self.authorize() is False:
            raise PermissionError()

    def _current(self):
        self._require_access()
        return self.board.sequence()

    def _stable(self):
        number = self._current()
        if number == self.number:
            self._candidate = None
        elif number != self._candidate:
            self._candidate, self._due = number, self.clock() + SETTLE
        elif self.clock() >= self._due:
            return number

    def _read(self, number):
        if self.board.is_written(number):
            return None
        try:
            value = self.board.read(number, authorize=self.authorize)
            return pc_clipboard.text_value(value)
        except PermissionError:
            raise
        except (ValueError, OSError):
            return None


class Host(_Observer):
    def __init__(self, board, authorize, *, clock=time.monotonic):
        super().__init__(board, authorize, clock)
        self.rev = str(uuid.uuid4())

    def ready(self):
        return dict(type='sync_ready', rev=self.rev)

    def _change(self, number, text=None):
        self.number = number
        self.rev = str(uuid.uuid4())
        change = dict(type='sync_change', rev=self.rev)
        if text is not None:
            try:
                _message(dict(change, text=text), 'sync_change', 'rev', 'text')
                change['text'] = text
            except ValueError:
                pass  # Escaped JSON too large. Invalidate without a prefix.
        return change

    def poll(self):
        number = self._stable()
        if number is None:
            return []
        text = self._read(number)
        return [self._change(number, text)] if self._current() == number else []

    def put(self, packet, *, writable=True):
        _message(packet, 'sync_put', 'id', 'base', 'text')
        _id(packet['id'])
        base = _id(packet['base'])
        result = 'conflict'
        if base == self.rev and self._current() == self.number:
            result = 'failed'
            if writable:
                try:
                    written = self.board.write(packet['text'], self.number, authorize=self.authorize)
                except PermissionError:
                    raise
                except ConflictError:
                    result = 'conflict'
                except (OSError, ValueError):
                    pass
                else:
                    self.number = written
                    self.rev = str(uuid.uuid4())
                    result = 'ok'
        # The local owner may have copied before the next settled notification,
        # or between the native write and its receipt. Publish the invalidation
        # first. Never force a read of an unstable or private item on conflict.
        current = self._current()
        changes = []
        if current != self.number:
            changes.append(self._change(current))
            result = 'conflict'
        changes.append(dict(type='sync_result', id=packet['id'], rev=self.rev, result=result))
        return changes


class Controller(_Observer):
    _DURING_IMPORT = object()

    def __init__(self, board, authorize, ready, *, clock=time.monotonic, last_active=None):
        _message(ready, 'sync_ready', 'rev')
        self.rev = _id(ready['rev'])
        super().__init__(board, authorize, clock)
        self._lock = threading.Lock()
        self._clean, self._wanted, self._completed = self.number, None, None
        self._sent = self._blocked = None
        self._importing = False
        # Only the prior focus of this very same canvas can provide a counter.
        # A copy made while away is never uploaded by the idle observer.
        self._explicit = self.number if last_active is not None and last_active != self.number else None
        self.refused = threading.Event()
        self._refusal = None

    def _refuse(self, reason):
        # Called under _lock. Keep no clipboard text, format names or peer IDs.
        self._refusal = reason
        self.refused.set()

    def take_refusal(self):
        with self._lock:
            if self.refused.is_set():
                self.refused.clear()
                return self._refusal

    def paste(self, *, expected=None):
        """True for a native paste now. Coalesce presses waiting for one write."""
        self._require_access()  # Session lock stays outside the paste lock.
        with self._lock:
            if self._importing and expected is None:
                # EmptyClipboard and individual formats can expose intermediate
                # counters. Bind this press to the open write, never to a time
                # window or a guessed sequence. Cancel still clears _wanted.
                self.refused.clear()
                self._wanted = self._DURING_IMPORT
                return False
            number = self.board.sequence()  # Counter only, no OpenClipboard.
            if expected is not None and expected != number:
                return False
            self.refused.clear()
            if self._blocked and number == self._blocked[0]:
                self._refuse(self._blocked[1])
                return False
            if self.board.is_written(number) or (number == self._clean and number != self._explicit):
                return True
            self._wanted = number
            return False

    def cancel_paste(self):
        with self._lock:
            self._wanted = self._completed = None

    def retire(self):
        """Called by the sole channel worker. A new proof starts a new transaction."""
        with self._lock:
            pending = self._wanted is not None or self._completed is not None
            self._importing = False
            self._wanted = self._completed = self._sent = self._explicit = self._candidate = None
            return pending

    def take_paste(self):
        with self._lock:
            number, self._completed = self._completed, None
        if number is not None and self._current() == number:
            return number

    def _settle(self, number, *, confirmed=False, blocked=False, imported=False):
        self.number = number
        with self._lock:
            self._clean, self._explicit = number, None
            self._blocked = (number, 'local') if blocked else None
            self._importing = False
            # Only a successful local import can complete a press made during
            # it. take_paste and Link recheck its final counter and session.
            if imported and self._wanted is self._DURING_IMPORT:
                self._completed, self._wanted = number, None
            elif confirmed:
                if self._wanted == number:
                    self._completed, self._wanted = number, None
            else:
                if self._wanted is not None:
                    self._refuse('local' if blocked else 'conflict')
                self._wanted = self._completed = None

    def _check(self):
        if self._sent and self.clock() >= self._sent[3]:
            raise TimeoutError('Clipboard receipt expired')
        return self._current()

    def poll(self):
        """At most one outstanding put. Sample only the newest copy after it."""
        if self._sent:
            self._check()
        number = self._stable()
        if self._sent:
            return None
        explicit = number is None
        if explicit:
            with self._lock:
                if self._explicit is None or self._wanted != self._explicit:
                    return None
                number = self._explicit
            if self._current() != number:
                return None
        text = self._read(number)
        if self._current() != number:
            return None
        if explicit:
            with self._lock:
                if self._wanted != number:
                    return None
        packet = dict(type='sync_put', id=str(uuid.uuid4()), base=self.rev, text=text)
        try:
            _message(packet, 'sync_put', 'id', 'base', 'text')
        except ValueError:
            self._settle(number, blocked=True)
            return None
        self.number = number
        self._sent = (packet['id'], number, self.rev, self.clock() + TIMEOUT)
        return packet

    def receive(self, packet):
        if type(packet) is not dict:
            raise ValueError('Invalid clipboard update')
        if packet.get('type') == 'sync_change':
            if 'text' in packet:
                _message(packet, 'sync_change', 'rev', 'text')
            else:
                _message(packet, 'sync_change', 'rev')
            rev = _id(packet['rev'])
            if rev == self.rev:
                raise ValueError('Repeated clipboard revision')
            current = self._check()
            imported = False
            publish = not self._sent and current == self.number and 'text' in packet
            with self._lock:
                # Invalidate already queued keys before a native write can stall.
                self.rev, self._completed = rev, None
                self._importing = publish
            if publish:
                try:
                    current = self.board.write(packet['text'], current, authorize=self.authorize)
                    imported = current != self.number
                except PermissionError:
                    with self._lock:
                        self._importing = False
                    raise
                except (OSError, ValueError):
                    current = self._current()
            # Simultaneous copies keep their local values. Never rebase an
            # unsent change or replay it on another connection.
            self._settle(current, imported=imported)
            return
        _message(packet, 'sync_result', 'id', 'rev', 'result')
        token, rev, result = _id(packet['id']), _id(packet['rev']), packet['result']
        self._check()
        if (not self._sent or self._sent[0] != token or result not in ('ok', 'conflict', 'failed')
                or (result == 'ok' and (self.rev != self._sent[2] or rev == self.rev))
                or (result != 'ok' and rev != self.rev)):
            raise ValueError('Unexpected clipboard receipt')
        number = self._sent[1]
        self.rev, self._sent = rev, None
        if result == 'ok':
            self._settle(number, confirmed=True)
        else:
            # An obsolete failure retires its own attempt. A different copy
            # made since the last host change is still a new user action.
            with self._lock:
                self._clean, self._explicit = self.number, None
                self._blocked = (number, result) if result == 'failed' else None
                if self._wanted == number:
                    self._refuse(result)
                    self._wanted = None
                self._completed = None
