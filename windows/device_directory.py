"""Pair-scoped address hints and offline edits. This module never opens a socket.

Only an authenticated peer can bind a name key. Discovery rows are entirely
separate from direct bindings, permissions and locally private nicknames.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import time

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from windows import device_name_wire as wire, device_names as names, device_profiles, pc_pairing
from windows.pairing_state import enabled, read_pairing_file

shareable_ip = wire.shareable_ip


@dataclass(frozen=True)
class Candidate:
    ip: str
    name: str
    node: str
    kind: str
    host: bool


def now_ms():
    return time.time_ns() // 1_000_000


def schema(db):
    # DELETE journaling keeps updates atomic across the two Windows editions.
    for sql in (
        'secret(singleton INTEGER PRIMARY KEY CHECK(singleton=1), seed BLOB NOT NULL)',
        'edits(identity TEXT PRIMARY KEY, at INTEGER NOT NULL, record TEXT)',
        'pending(identity TEXT PRIMARY KEY, at INTEGER NOT NULL)',
        'links(identity TEXT PRIMARY KEY, node TEXT, share INTEGER DEFAULT 0, mutual INTEGER DEFAULT 0, '
        'ip TEXT, kind TEXT, host INTEGER, seen INTEGER)',
        'cards(via TEXT, node TEXT, ip TEXT, kind TEXT, host INTEGER, seen INTEGER, hops INTEGER, '
        'record TEXT, PRIMARY KEY(via,node))',
        'aliases(node TEXT PRIMARY KEY, name TEXT NOT NULL)',
    ):
        db.execute('CREATE TABLE IF NOT EXISTS ' + sql)


def _identity(db):
    row = db.execute('SELECT seed FROM secret WHERE singleton=1').fetchone()
    if row is None:
        seed = os.urandom(32)
        db.execute('INSERT INTO secret VALUES (1,?)', (seed,))
    else:
        seed, = row
    key = Ed25519PrivateKey.from_private_bytes(seed)
    return key, pc_pairing.public_id(key)


def trusted(data):
    """Direct identities only. A false value means paired without control."""
    data = Path(data)
    result = {}
    for pin in pc_pairing.read_map(data/'pc-peers.json').values():
        if isinstance(pin, str) and names._PEER.fullmatch('host:' + pin):
            result['host:' + pin] = True
    for public, access in pc_pairing.PcPairs(data).devices().items():
        result['pc:' + public] = access['control']
    state = read_pairing_file(data/'paired-state.json') or {}
    for entry in state.get('root', {}).get('named_devices', []):
        try:
            cert = x509.load_pem_x509_certificate(entry['cert'].encode('ascii'))
        except (KeyError, AttributeError, UnicodeError, ValueError):
            continue
        key = 'mobile:' + hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
        # Like diagnostics.authorized_client_name, a disabled duplicate wins.
        result[key] = result.get(key, True) and enabled(entry)
    return {k: v for k, v in result.items() if v or not k.startswith('mobile:')}


def _require(data, key):
    peers = trusted(data)
    if key not in peers:
        raise PermissionError('请先与这台设备单独授权连接')
    return peers


def _node(db, key):
    item = db.execute('SELECT node FROM links WHERE identity=?', (key,)).fetchone()
    return item[0] if item else None


def _edit(db, key):
    row = db.execute('SELECT record FROM edits WHERE identity=?', (key,)).fetchone()
    return json.loads(row[0]) if row and row[0] else None


def _put(db, key, value, at, record):
    before = names._get(db, key)
    if value != before.name:
        db.execute('INSERT OR REPLACE INTO names VALUES(?,?,?)',
                   (key, value, names._version(before.revision + 1)))
    db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?)',
               (key, at, wire.encode(record) if record else None))


def _related(db, key):
    node = _node(db, key)
    if node is None:
        return [key]
    return [row[0] for row in db.execute('SELECT identity FROM links WHERE node=?', (node,))]


def mark_edit(db, key, name):
    """Preserve the real edit time, even before the first name-key handshake."""
    signing_key, author = _identity(db)
    target = author if key == 'local' else _node(db, key)
    keys = _related(db, key)
    stamp = now_ms()
    for other in keys:
        prior = db.execute('SELECT at FROM edits WHERE identity=?', (other,)).fetchone()
        if prior:
            stamp = max(stamp, prior[0] + 1)
    record = wire.sign(signing_key, author, target, stamp, name) if target else None
    for other in keys:
        _put(db, other, name, stamp, record)
        if key != 'local':
            db.execute('INSERT OR REPLACE INTO pending VALUES(?,?)', (other, stamp))
    return names._get(db, key)


def rename(data, key, name):
    with pc_pairing.LOCK, names._LOCK:
        _require(data, key)
        with names._store(data, write=True) as db:
            current = names._get(db, key)
            return current if current.name == name else mark_edit(db, key, name)


def _accept_edit(db, key, edit):
    if not edit:
        return
    for other in _related(db, key):
        if wire.order(edit) > wire.order(_edit(db, other)):
            _put(db, other, edit['name'], edit['at'], edit)
            db.execute('DELETE FROM pending WHERE identity=?', (other,))


def _offered(db, key):
    return db is not None and db.execute(
        'SELECT 1 FROM links WHERE identity=? AND share=1', (key,)).fetchone() is not None


def sharing(data, key):
    names._peer(key)
    with pc_pairing.LOCK, names._LOCK, names._store(data) as db:
        return _offered(db, key) and key in trusted(data)


def set_sharing(data, key, value):
    names._peer(key)
    if type(value) is not bool:
        raise ValueError('无效的共享设置')
    with pc_pairing.LOCK, names._LOCK:
        _require(data, key)
        with names._store(data, write=True) as db:
            db.execute('INSERT OR IGNORE INTO links(identity) VALUES(?)', (key,))
            db.execute('UPDATE links SET share=? WHERE identity=?', (int(value), key))
            if not value:
                db.execute('UPDATE links SET mutual=0 WHERE identity=?', (key,))
                db.execute('DELETE FROM cards WHERE via=?', (key,))


def forget(data, key):
    """An explicit unpair also forgets the binding and its opt-in."""
    names._peer(key)
    with pc_pairing.LOCK, names._LOCK:
        if not names._exists(Path(data) / names.FILE):
            return
        with names._store(data, write=True) as db:
            node = _node(db, key)
            db.execute('DELETE FROM cards WHERE via=? OR node=?', (key, node))
            for table in ('links', 'edits', 'pending', 'names'):
                db.execute('DELETE FROM ' + table + ' WHERE identity=?', (key,))


def forget_group(data, group):
    if group not in ('mobile', 'pc'):
        raise ValueError('未知的授权范围')
    with pc_pairing.LOCK, names._LOCK:
        if not names._exists(Path(data) / names.FILE):
            return
        with names._store(data, write=True) as db:
            pattern = group + ':%'
            db.execute('DELETE FROM cards WHERE via LIKE ? OR node IN '
                       '(SELECT node FROM links WHERE identity LIKE ?)', (pattern, pattern))
            for table in ('links', 'edits', 'pending', 'names'):
                db.execute('DELETE FROM ' + table + ' WHERE identity LIKE ?', (pattern,))


def _routes(db, trusted_keys):
    return {k for (k,) in db.execute('SELECT identity FROM links WHERE share=1 AND mutual=1')
            if k in trusted_keys}


def _hints(db, peers, now):
    routes = _routes(db, peers)
    cutoff = now - wire.LIFETIME * 1000
    # Retain the freshest address. A newer edit may have arrived on an older route.
    found = {}
    for via, node, ip, kind, host, seen, hops, raw in db.execute(
            'SELECT via,node,ip,kind,host,seen,hops,record FROM cards WHERE seen>? AND seen<=? '
            'ORDER BY seen DESC, hops, node', (cutoff, now)):
        if via in routes:
            item = found.setdefault(node, dict(node=node, ip=ip, kind=kind, host=bool(host),
                                               seen=seen, hops=hops, edit=None))
            if raw:
                item['edit'] = max(item['edit'], json.loads(raw), key=wire.order)
    return found


def last_controller_address(data, public):
    """Offer only a recent, directly authenticated incoming address. Never use discovery cards."""
    try:
        with pc_pairing.LOCK, names._LOCK, names._store(data) as db:
            if db is None or public not in pc_pairing.PcPairs(data).devices():
                return ''
            now = now_ms()
            row = db.execute(
                'SELECT ip FROM links WHERE identity=? AND node IS NOT NULL AND seen>? AND seen<=?',
                ('pc:' + public, now - wire.LIFETIME * 1000, now)).fetchone()
            return row[0] if row and shareable_ip(row[0]) else ''
    except (OSError, ValueError):
        return ''


def discovered(data):
    """No TCP probes, pin lookups on the network or automatic pairing here."""
    with pc_pairing.LOCK, names._LOCK, names._store(data) as db:
        if db is None:
            return []
        peers = trusted(data)
        known = {n for k, n in db.execute('SELECT identity,node FROM links') if k in peers}
        addresses = pc_pairing.read_map(Path(data)/'pc-peers.json')
        return [Candidate(c['ip'], (c['edit'] or {}).get('name', ''), n, c['kind'], c['host'])
                for n, c in _hints(db, peers, now_ms()).items()
                if n not in known and c['ip'] not in addresses]


def alias(data, node):
    wire.node_id(node)
    with names._LOCK, names._store(data) as db:
        if db is not None:
            row = db.execute('SELECT name FROM aliases WHERE node=?', (node,)).fetchone()
            if row:
                return names._wire_name(row[0])
    return ''


def set_alias(data, node, value):
    wire.node_id(node)
    value = names.normalize(value) if value != '' else ''
    with pc_pairing.LOCK, names._LOCK:
        if not any(item.node == node for item in discovered(data)):
            raise ValueError('设备列表已变化，请重新选择')
        with names._store(data, write=True) as db:
            if value:
                db.execute('INSERT OR REPLACE INTO aliases VALUES (?,?)', (node, value))
            else:
                db.execute('DELETE FROM aliases WHERE node=?', (node,))


def _outgoing(db, peers, hints, excluded, now):
    routes = _routes(db, peers)
    # A direct pairing which opted out must not reappear as a relay.
    direct = {}
    for key, node, ip, kind, host, seen in db.execute(
            'SELECT identity,node,ip,kind,host,seen FROM links WHERE node IS NOT NULL '
            'ORDER BY seen DESC'):
        hints.pop(node, None)
        if (key in routes and shareable_ip(ip) and seen is not None
                and 0 <= now - seen <= (wire.LIFETIME - 1)*1000):
            direct.setdefault(node, dict(node=node, ip=ip, kind=kind, host=bool(host),
                                        seen=seen, hops=0, edit=_edit(db, key)))
    out = []
    for card in (*direct.values(), *hints.values()):
        age = (now - card['seen'] + 999) // 1000
        if card['node'] in excluded or card['hops'] > 2 or not 0 <= age < wire.LIFETIME:
            continue
        out.append({k: v for k, v in card.items() if k != 'seen'} | {'age': age})
        if len(out) >= wire.MAX_CARDS:
            break
    return out


class Session:
    """One exchange, initiated after a user session has actually connected."""

    def __init__(self, data, key, ip, pin, nonce, *, server, allow_rename=True):
        names._peer(key)
        if (('host:' + pin != key) if not server else key.startswith('host:')):
            raise ValueError('设备名称连接身份不匹配')
        self.data, self.key, self.ip = Path(data), key, ip
        self.pin, self.nonce, self.server = pin, nonce, server
        self.peer, self.shared = None, False
        self.offered_edit, self.denied = None, False
        self.allow_rename = allow_rename
        with pc_pairing.LOCK, names._LOCK:
            _require(data, key)
            with names._store(data, write=True) as db:
                self.signer, self.node = _identity(db)
                self.offer = _offered(db, key)

    def hello(self):
        signature = self.signer.sign(wire.challenge(self.pin, self.nonce, self.server))
        return dict(type='name_hello', node=self.node, proof=signature.hex(),
                    share=self.shared if self.server else self.offer,
                    kind=wire.kind(device_profiles.local_kind() or 'pc'), host=True)

    def accept(self, hello):
        peer = wire.check_hello(hello, self.pin, self.nonce, server=not self.server)
        node = peer['node']
        if (self.peer or self.node == node or (not self.server and peer['share'] and not self.offer)):
            raise ValueError('设备名称握手无效')
        with pc_pairing.LOCK, names._LOCK:
            _require(self.data, self.key)
            with names._store(self.data, write=True) as db:
                bound = _node(db, self.key)
                if bound not in (None, node):
                    raise PermissionError('设备名称身份已变化，请先核实设备')
                self.shared = peer['share'] and self.offer and _offered(db, self.key)
                if not bound:
                    db.execute('INSERT OR IGNORE INTO links(identity) VALUES(?)', (self.key,))
                    db.execute('UPDATE links SET node=? WHERE identity=?', (node, self.key))
                    # The user may have renamed a paired, offline device before it upgraded.
                    pending = db.execute('SELECT at FROM edits WHERE identity=? AND record IS NULL',
                                         (self.key,)).fetchone()
                    if pending:
                        name = names._get(db, self.key).name
                        signed = wire.sign(self.signer, self.node, node, pending[0], name)
                        _put(db, self.key, name, pending[0], signed)
                    _accept_edit(db, self.key, max((_edit(db, k) for k in _related(db, self.key)),
                                                  key=wire.order))
                    db.execute('DELETE FROM aliases WHERE node=?', (node,))
                self.peer = peer

    def _check(self, db):
        if (not self.peer or not db or _node(db, self.key) != self.peer['node']
                or self.shared and not _offered(db, self.key)):
            raise PermissionError('设备授权或共享设置已变化')

    def packet(self):
        with pc_pairing.LOCK, names._LOCK, names._store(self.data) as db:
            self._check(db)
            peers, now = _require(self.data, self.key), now_ms()
            hints = _hints(db, peers, now)
            target = self.peer['node']
            # A forwarded change remains provisional until its target validates
            # the original author. Never turn a local alias into a signed edit.
            proposal = max(_edit(db, self.key), hints.get(target, {}).get('edit'), key=wire.order)
            self.offered_edit = proposal
            cards = _outgoing(db, peers, hints, {self.node, target}, now) if self.shared else []
            return wire.pack('name_sync', dict(self=_edit(db, 'local'), peer=proposal, peers=cards))

    def _acknowledge(self, db, actual):
        # Only the target's direct reply can reject an outstanding proposal.
        # A delayed response cannot discard an edit made after the request.
        sent = self.offered_edit
        if sent is None or sent['by'] != self.node:
            return
        for key in _related(db, self.key):
            if (_edit(db, key) != sent or not db.execute(
                    'DELETE FROM pending WHERE identity=? AND at=?', (key, sent['at'])).rowcount):
                continue
            if wire.order(actual) < wire.order(sent):
                self.denied = True
                if actual is not None:
                    _put(db, key, actual['name'], actual['at'], actual)
                else:
                    db.execute('DELETE FROM edits WHERE identity=?', (key,))
                    db.execute('DELETE FROM names WHERE identity=?', (key,))

    def receive(self, message):
        if self.peer is None:
            raise ValueError('请先完成设备名称握手')
        now = now_ms()
        data = wire.decode(message, self.peer['node'], self.node, self.shared, now)
        with pc_pairing.LOCK, names._LOCK:
            peers = _require(self.data, self.key)
            with names._store(self.data, write=True) as db:
                self._check(db)
                if not self.server:
                    self._acknowledge(db, data['self'])
                _accept_edit(db, self.key, data['self'])
                proposed = data['peer']
                if proposed and self.allow_rename:
                    # Linking C to A does not give C, or any friend of C, the
                    # power to vouch for B. Resolve the writer using A's grants.
                    writers = {k for (k,) in db.execute(
                        'SELECT identity FROM links WHERE node=?', (proposed['by'],))}
                    if proposed['by'] == self.node or any(peers.get(k) for k in writers):
                        _accept_edit(db, 'local', proposed)
                db.execute('UPDATE links SET mutual=?,ip=?,kind=?,host=?,seen=? WHERE identity=?',
                           (int(self.shared), self.ip if shareable_ip(self.ip) else '',
                            self.peer['kind'], int(self.peer['host']), now, self.key))
                db.execute('DELETE FROM cards WHERE via=? OR seen<=?',
                           (self.key, now - wire.LIFETIME*1000))
                for item in data['peers']:
                    db.execute('INSERT INTO cards VALUES (?,?,?,?,?,?,?,?)',
                               (self.key, item['node'], item['ip'], item['kind'], int(item['host']),
                                now - item['age']*1000, item['hops'] + 1,
                                wire.encode(item['edit']) if item['edit'] else None))
                db.execute('DELETE FROM cards WHERE rowid IN (SELECT rowid FROM cards '
                           'ORDER BY seen DESC, hops, node LIMIT -1 OFFSET 256)')

    def confirmation(self):
        with pc_pairing.LOCK, names._LOCK, names._store(self.data) as db:
            self._check(db)
            _require(self.data, self.key)
            return wire.pack('name_confirm', _edit(db, 'local'))

    def confirm(self, message):
        record = wire.unpack(message, 'name_confirm')
        with pc_pairing.LOCK, names._LOCK:
            _require(self.data, self.key)
            with names._store(self.data, write=True) as db:
                self._check(db)
                wire.check_edit(record, self.peer['node'], now_ms())
                self._acknowledge(db, record)
                _accept_edit(db, self.key, record)
        return {'type': 'name_done'}
