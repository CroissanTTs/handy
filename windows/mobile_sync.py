"""Explicit, scoped Android clipboard sharing. No content is persisted here."""
import asyncio
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time
import unicodedata

from cryptography.hazmat.primitives import hashes

from windows import mobile_clipboard, mobile_paste


@dataclass(frozen=True)
class Checkpoint:
    device: str
    base: int
    sequence: int
    expires: float


@dataclass(eq=False)
class Request:
    device: str
    label: str
    allowed: threading.Event = field(default_factory=threading.Event)
    denied: threading.Event = field(default_factory=threading.Event)
    previous: Checkpoint | None = None
    confirmed: tuple[int, int] | None = None

    def start_revision(self, seq):
        old = self.previous
        self.previous = None
        if (old and old.device == self.device and old.expires > time.monotonic()
                and seq and old.sequence == seq):
            return old.base
        # Never signal a match to a known stale revision, even on random collision.
        value = 1 + secrets.randbelow(2**31 - 1)
        return value % (2**31 - 1) + 1 if old and old.base == value else value


class ClipboardGrants:
    """One viewer at a time. A stale UI selection never grants a newer session."""

    def __init__(self, data):
        self.path = Path(data) / 'mobile-clipboard.json'
        self.lock = threading.RLock()
        self._request = None
        self._temporary = None
        self._checkpoint = None
        self._stored = self._load()
        self._forget_failed = False

    def _load(self):
        try:
            if self.path.is_symlink() or self.path.stat().st_size > 256:
                return
            data = json.loads(self.path.read_text('utf8'))
            if (type(data) is dict and set(data) == {'peer'} and type(data['peer']) is str and
                    re.fullmatch('[0-9a-f]{64}', data['peer'])):
                return data['peer']
        except (OSError, ValueError):
            pass

    def _save(self, device):
        if device == self._stored and (device or not self.path.exists()):
            return
        with tempfile.TemporaryDirectory(dir=self.path.parent) as scratch:
            pending = Path(scratch) / 'preference'
            pending.write_text(json.dumps({'peer':device} if device else {}), 'ascii')
            os.replace(pending, self.path)
        self._stored = device
        self._forget_failed = False

    def _forget(self):
        # A failed on-disk change must not silently authorize the next link in
        # this process. Keep the retry action visible until a save succeeds.
        try:
            self._save(None)
            self._forget_failed = False
        except OSError:
            self._stored = None
            self._forget_failed = True
            raise

    def pending_revoke(self):
        with self.lock:
            return self._forget_failed

    def current(self):
        with self.lock:
            return self._request

    def remembered(self, ticket=None):
        with self.lock:
            return bool(self._stored) and (ticket is None or self._stored == ticket.device)

    def granted(self):
        with self.lock:
            return bool(self._temporary or self._stored)

    def attach(self, cert, host, name):
        key = cert.fingerprint(hashes.SHA256())
        device = hashlib.sha256(bytes.fromhex(host) + key).hexdigest()
        label = ''.join(c for c in name if unicodedata.category(c)[0] != 'C').strip()[:28] or '安卓手机'
        with self.lock:
            if self._request is not None:
                raise PermissionError()
            ticket = Request(device, label + '  ·  ' + key.hex()[:12].upper())
            if device in (self._temporary, self._stored):
                ticket.allowed.set()
                ticket.previous = self._checkpoint
            self._checkpoint = None
            self._request = ticket
            return ticket

    def decide(self, ticket, *, allow, remember=False):
        with self.lock:
            if not ticket or ticket is not self._request or ticket.denied.is_set():
                return False
            if allow:
                if remember:
                    self._save(ticket.device)
                self._temporary = ticket.device
                ticket.allowed.set()
            else:
                ticket.confirmed = None
                ticket.denied.set()
                if self._temporary == ticket.device:
                    self._temporary = None
                if self._stored == ticket.device:
                    self._forget()
            return True

    def detach(self, ticket):
        with self.lock:
            ticket.denied.set()
            if ticket is self._request:
                if ticket.confirmed and ticket.device in (self._temporary, self._stored):
                    base, seq = ticket.confirmed
                    self._checkpoint = Checkpoint(ticket.device, base, seq, time.monotonic()+60)
                self._request = None

    def revoke(self, *, forget=True):
        with self.lock:
            self._checkpoint = None
            if self._request is not None:
                self._request.confirmed = None
                self._request.denied.set()
            self._temporary = None
            if forget:
                self._forget()


async def serve(reader, writer, receive, send, ticket, backend, authorize, cancelled):
    """Single writer, one in-flight reader, no periodic transfer of clipboard contents.

    A local sequence fence protects a newer host copy from a delayed phone write.
    The wire revision never discloses OS sequence numbers or skipped private changes.
    """
    def gone():
        return ticket.denied.is_set() or cancelled()

    def check():
        if gone() or not ticket.allowed.is_set():
            raise PermissionError()
        authorize()
        if gone():
            raise PermissionError()

    async def change(note, base, seq, fenced):
        if (set(note) != {'type', 'base', 'text', 'html'} or note['type'] != 'put' or
                any(type(note[k]) is not int for k in ('base', 'text', 'html')) or
                not 1 <= note['base'] < 2**31 or not 1 <= note['text'] <= mobile_paste.MAX_TEXT or
                not 0 <= note['html'] <= mobile_paste.MAX_HTML):
            raise ValueError('Invalid clipboard envelope')
        length = note['text']
        payload = await asyncio.wait_for(reader.readexactly(length + note['html']), 12)
        check()
        if note['base'] != base or not seq or fenced:
            return 'conflict', seq
        try:
            data = await asyncio.to_thread(mobile_paste.prepare, payload[:length], payload[length:])
            check()
            _, written = await asyncio.to_thread(backend.write, data, authorize=check, cancelled=gone,
                                                  expected_sequence=seq)
            return 'ok', written
        except PermissionError:
            raise
        except mobile_clipboard.ConflictError:
            # The competing Windows copy has not been announced yet. Keep
            # both local copies, including the phone value pending this ACK.
            return 'conflict', backend.sequence() or seq
        except ValueError:
            return 'invalid', seq
        except OSError:
            return 'busy', seq

    async def monitor():
        # A stalled partial upload and an unresponsive Windows clipboard cannot
        # keep this connection authorized after the input channel disappears.
        while not gone():
            await asyncio.sleep(.15)
        raise PermissionError()

    async def exchange():
        base = None
        seq = None
        fenced = False
        last_ping = last_message = time.monotonic()
        recent = []
        if not ticket.allowed.is_set():
            await send(dict(type='sync_wait'))
        incoming = asyncio.create_task(receive())
        try:
            while not gone():
                if ticket.allowed.is_set() and base is None:
                    check()
                    # Never export history or import an old local clip on enable.
                    seq = backend.sequence()
                    base = ticket.start_revision(seq)
                    await send(dict(type='sync_ready', base=base))
                    ticket.confirmed = (base, seq) if seq else None
                await asyncio.wait({incoming}, timeout=.14)
                if gone():
                    break
                now = time.monotonic()
                if now - last_message > 32:
                    raise asyncio.TimeoutError()
                if incoming.done():
                    note = incoming.result()
                    last_message = now
                    recent = [stamp for stamp in recent if now - stamp < 1]
                    if len(recent) >= 12:
                        raise ValueError('Clipboard command rate exceeded')
                    recent.append(now)
                    if note != {'type':'pong'}:
                        if base is None:
                            raise ValueError('Clipboard not ready')
                        check()
                        result, seq = await change(note, base, seq, fenced)
                        check()
                        if result == 'conflict' and note['base'] == base:
                            fenced = False
                        await send(dict(type='result', result=result))
                        ticket.confirmed = (base, seq) if result == 'ok' and seq else None
                    incoming = asyncio.create_task(receive())
                if now - last_ping >= 8:
                    await send(dict(type='ping'))
                    last_ping = now
                if base is None:
                    continue
                current = backend.sequence()
                if not current or current == seq:
                    continue
                ticket.confirmed = None
                if not seq:
                    seq = current
                    continue
                check()
                try:
                    snapshot = await asyncio.to_thread(backend.read, current, authorize=check, cancelled=gone)
                except PermissionError:
                    raise
                except OSError:
                    continue  # Someone else still has the clipboard open.
                seq = current
                # Skipped content cannot be advertised. Refuse a delayed
                # write based on the previous remote clipboard, then wait
                # for a fresh user copy. Never echo hidden OS metadata.
                fenced = True
                if snapshot is None or snapshot.sequence != current or current != backend.sequence():
                    continue
                if not (0 < len(snapshot.text) <= mobile_paste.MAX_TEXT and len(snapshot.html) <= mobile_paste.MAX_HTML):
                    continue
                check()
                fenced = False
                base = base % (2**31 - 1) + 1
                await send(dict(type='clip', base=base, text=len(snapshot.text), html=len(snapshot.html)))
                check()
                writer.write(snapshot.text + snapshot.html)
                await asyncio.wait_for(writer.drain(), 12)
                ticket.confirmed = (base, seq)
        finally:
            incoming.cancel()
            await asyncio.gather(incoming, return_exceptions=True)

    tasks = (asyncio.create_task(exchange()), asyncio.create_task(monitor()))
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        ticket.denied.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
