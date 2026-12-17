"""Generate public interoperability vectors from deterministic synthetic identities."""
import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from windows import device_name_wire as wire, device_names, pc_pairing

FIXTURE = Path(__file__).resolve().parents[1] / 'docs/protocol/device-name-v1.json'


def _key(role):
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(
        ('Handy protocol fixture only, no authentication use: ' + role).encode()).digest())


def fixture():
    a, b, c, d, transport = map(_key, ('A','B','C','D','PC'))
    target, author, carrier, extra, public = map(pc_pairing.public_id, (a,b,c,d,transport))
    pin, nonce = '3c'*32, 'A'*42 + 'E'
    now = 1750000000000
    old = wire.sign(a, target, target, now-10000, '工作室')
    new = wire.sign(b, author, target, now-5000, '书房 · Café 🖥')
    own = wire.sign(c, carrier, carrier, now-3000, '平板 C')
    hello = {'type':'hello', 'host':pin, 'nonce':nonce}
    proof = pc_pairing.challenge(pin,nonce,device_names.CODEC,'Test PC')
    auth = dict(type='pc_auth', key=public, name='Test PC', codec=device_names.CODEC,
                signature=transport.sign(proof).hex())
    client = dict(type='name_hello', node=carrier, share=True, host=False, kind='ipad',
                  proof=c.sign(wire.challenge(pin,nonce,False)).hex())
    host = dict(type='name_hello', node=target, share=True, host=True, kind='tower',
                proof=a.sign(wire.challenge(pin,nonce,True)).hex())
    card = dict(node=extra, ip='10.10.7.4', kind='imac', host=True, age=45, hops=1, edit=None)
    sent = wire.pack('name_sync',dict(self=own, peer=new, peers=[card]))
    reply = wire.pack('name_sync',dict(self=new,peer=own,peers=[]))
    confirmation = wire.pack('name_confirm',own)
    return {'schema':1,'alpn':device_names.ALPN,'at':now,'initialHostName':old,
            'authorizedWriter':author, 'transportChallenge':proof.decode(),
            'hello':hello,'auth':auth,'clientHello':client,'serverHello':host,
            'clientSync':sent,'serverSync':reply,'clientConfirm':confirmation,
            'serverDone':{'type':'name_done'}}


def test_replay_cross_platform_name_exchange():
    example=json.loads(FIXTURE.read_text(encoding='utf8'))
    assert fixture()==example
    pin,nonce=example['hello']['host'],example['hello']['nonce']
    control=pc_pairing.verify(example['auth'],pin,nonce).hex()
    signer=wire.check_hello(example['clientHello'],pin,nonce,server=False)['node']
    target=wire.check_hello(example['serverHello'],pin,nonce,server=True)['node']
    assert control!=signer
    packet=wire.decode(example['clientSync'],signer,target,True,example['at'])
    assert packet['peer']['by']==example['authorizedWriter']!=signer
    assert wire.order(packet['peer'])>wire.order(example['initialHostName'])
    reply=wire.decode(example['serverSync'],target,signer,True,example['at'])
    assert reply['self']==packet['peer']
    assert wire.unpack(example['clientConfirm'],'name_confirm')==packet['self']
    assert wire.check_edit(packet['self'], signer, example['at'])==packet['self']


if __name__=='__main__':
    FIXTURE.write_text(json.dumps(fixture(),ensure_ascii=False,indent=2)+'\n',encoding='utf8',newline='\n')
