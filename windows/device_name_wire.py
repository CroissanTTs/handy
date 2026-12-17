"""Small, signed name records carried inside a paired TLS connection.

A name key is independent of the PC control key and TLS certificate. A signed
edit is evidence of authorship, never authority to access a device.
"""
import ipaddress
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from windows import device_names as names, device_profiles

MAX_CARDS = 16
LIFETIME = 7 * 24 * 3600
MAX_CLOCK_AHEAD_MS = 300_000
MAX_DATA = 20_000
MAX_FRAME = 32_768
_ADDRESS_RANGES = tuple(map(ipaddress.ip_network, (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10')))


def shareable_ip(value):
    if not isinstance(value, str) or len(value) > 15:
        return False
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return str(address) == value and any(address in block for block in _ADDRESS_RANGES)


def _check(condition):
    if not condition:
        raise ValueError('设备名称同步数据无效')


def _fields(value, *keys):
    _check(isinstance(value, dict) and value.keys() == set(keys))


def _unique(pairs):
    result = dict(pairs)
    _check(len(result) == len(pairs))
    return result


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def node_id(node):
    _check(isinstance(node, str) and re.fullmatch('[0-9a-f]{64}', node))
    return node


def kind(value):
    _check(isinstance(value, str) and len(value) <= 32)
    return value if value in device_profiles._ALLOWED['pc'] else 'unknown'


def _verify(node, signature, message):
    _check(isinstance(signature, str) and re.fullmatch('[0-9a-f]{128}', signature))
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(node_id(node)))
    try:
        key.verify(bytes.fromhex(signature), message)
    except InvalidSignature:
        raise ValueError('设备名称签名不匹配') from None


def challenge(pin, nonce, server):
    _check(isinstance(nonce, str) and re.fullmatch('[A-Za-z0-9_-]{43}', nonce))
    role = 'server' if server else 'client'
    return f'Handy-name-link-v1\n{node_id(pin)}\n{nonce}\n{role}'.encode()


def check_hello(message, pin, nonce, *, server):
    _fields(message, 'type', 'node', 'proof', 'share', 'kind', 'host')
    _check(message['type'] == 'name_hello' and type(message['share']) is bool
           and type(message['host']) is bool and (not server or message['host']))
    _verify(message['node'], message['proof'], challenge(pin, nonce, server))
    return {**message, 'kind': kind(message['kind'])}


def _edit_message(node, at, name):
    return f'Handy-name-edit-v1\n{node_id(node)}\n{at}\n{names._wire_name(name)}'.encode()


def sign(key, author, node, at, name):
    signature = key.sign(_edit_message(node, at, name))
    return dict(node=node, name=name, at=at, by=author, sig=signature.hex())


def order(record):
    return (record['at'], record['by'], record['sig']) if record else (0, '', '')


def check_edit(record, target, now):
    if record is None:
        return None
    _fields(record, 'node', 'at', 'name', 'by', 'sig')
    at = record['at']
    _check(record['node'] == target and type(at) is int and 0 < at <= now + MAX_CLOCK_AHEAD_MS)
    _verify(record['by'], record['sig'], _edit_message(target, at, record['name']))
    return record


def pack(tag, contents):
    data = encode(contents)
    _check(len(data.encode()) <= MAX_DATA)
    return dict(type=tag, data=data)


def unpack(message, tag):
    _fields(message, 'type', 'data')
    _check(message['type'] == tag and isinstance(message['data'], str)
           and len(message['data'].encode()) <= MAX_DATA)
    try:
        return json.loads(message['data'], object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError('设备名称同步数据层级无效') from None


def decode(message, sender, receiver, shared, now):
    data = unpack(message, 'name_sync')
    _fields(data, 'self', 'peer', 'peers')
    cards = data['peers']
    _check(isinstance(cards, list) and len(cards) <= MAX_CARDS and (shared or not cards))
    seen = {sender, receiver}
    for card in cards:
        _fields(card, 'node', 'ip', 'kind', 'host', 'age', 'hops', 'edit')
        node = node_id(card['node'])
        _check(node not in seen and shareable_ip(card['ip']) and type(card['host']) is bool
               and type(card['age']) is int and 0 <= card['age'] < LIFETIME
               and type(card['hops']) is int and 0 <= card['hops'] <= 2)
        card['kind'] = kind(card['kind'])
        seen.add(node)
        check_edit(card['edit'], node, now)
    check_edit(data['self'], sender, now)
    check_edit(data['peer'], receiver, now)
    return data
