"""A-B and C-D are already paired. Discovery shares no credentials or rights."""
from copy import deepcopy
import pytest

from windows import device_directory as directory, device_names as names, pc_pairing


class Machines:
    def __init__(self, root):
        self.path = [root/letter for letter in 'ABCD']
        self.pin = ['%064x' % (i+1) for i in range(4)]
        self.addr = ['100.75.0.'+str(i+1) for i in range(4)]
        self.key = [pc_pairing.public_id(pc_pairing.identity(p)) for p in self.path]
        self.host = ['host:'+p for p in self.pin]
        self.pc = ['pc:'+key for key in self.key]
        for p, tag in zip(self.path, 'ABCD'):
            names.rename_local(p, tag, 0)

    def trust(self, client, host, share=True, control=True):
        book = self.path[client]/'pc-peers.json'
        pc_pairing.write_map(book, {**pc_pairing.read_map(book), self.addr[host]:self.pin[host]})
        pairs = pc_pairing.PcPairs(self.path[host])
        pairs._store(pc_pairing.read_map(pairs.path), self.key[client], 'PC', pc_pairing.Access(control=control))
        if share:
            directory.set_sharing(self.path[client], self.host[host], True)
            directory.set_sharing(self.path[host], self.pc[client], True)

    def sessions(self, client, host):
        args = self.pin[host], 'n'*43
        a = directory.Session(self.path[client], self.host[host], self.addr[host], *args, server=False)
        b = directory.Session(self.path[host], self.pc[client], self.addr[client], *args, server=True)
        b.accept(a.hello())
        a.accept(b.hello())
        return a, b

    def sync(self, client, host):
        a, b = self.sessions(client, host)
        b.receive(a.packet())
        a.receive(b.packet())
        b.confirm(a.confirmation())
        return a, b


@pytest.fixture
def network(tmp_path, monkeypatch):
    monkeypatch.setattr(directory.device_profiles, 'local_kind', lambda:'tower')
    return Machines(tmp_path)


@pytest.mark.parametrize('a_connects_first', [True, False])
def test_b_edits_offline_c_carries_original_update_back_to_a_after_authorization(network, a_connects_first):
    n = network
    a, b, c, _ = n.path
    n.trust(1,0)
    n.sync(1,0)
    n.trust(1,2)
    names.rename_peer(b,n.host[0],'书房 · A')
    assert names.local(a).name == 'A' and not directory.discovered(c)
    n.sync(1,2)
    item, = directory.discovered(c)
    assert (item.ip,item.name,item.host) == (n.addr[0],'书房 · A',True)
    assert not pc_pairing.read_map(c/'pc-peers.json') and names.label(c,n.host[0]) == ''
    directory.set_alias(c,item.node,'仅此电脑可见')
    assert directory.alias(c,item.node)=='仅此电脑可见'
    with pytest.raises(PermissionError):
        names.rename_peer(c,n.host[0],'假装已配对')
    n.sync(1,2)
    assert names.label(b,n.host[0])=='书房 · A'
    x,y = (0,2) if a_connects_first else (2,0)
    n.trust(x,y)
    n.sync(x,y)
    assert names.local(a).name=='书房 · A'
    assert names.label(c,n.pc[0] if a_connects_first else n.host[0])=='书房 · A'
    assert n.addr[0] not in [r.ip for r in directory.discovered(c)]
    n.sync(1,0)
    assert names.local(a).name=='书房 · A'


def test_last_explicit_edit_wins_and_receipt_never_advances_its_time(network,monkeypatch):
    n=network
    a,b,c,_=n.path
    start = directory.now_ms()
    monkeypatch.setattr(directory, 'now_ms', lambda:start+10)
    n.trust(1,0)
    n.trust(2,0)
    n.sync(1,0)
    n.sync(2,0)
    names.rename_peer(b,n.host[0],'早期记录')
    monkeypatch.setattr(directory, 'now_ms', lambda:start+20)
    names.rename_peer(c,n.host[0],'最后修改')
    n.sync(2,0)
    monkeypatch.setattr(directory, 'now_ms', lambda:start+80000)
    n.sync(1,0)
    assert names.local(a).name=='最后修改'
    assert names.label(b,n.host[0])=='最后修改'
    names.rename_local(a,'本机刚改的名称',names.local(a).revision)
    n.sync(2,0)
    assert names.label(c,n.host[0])=='本机刚改的名称'


def test_ab_cd_merge_by_address_and_new_pairs_are_still_required(network):
    n=network
    n.trust(0,1)
    n.trust(2,3)
    n.trust(0,2)
    before=[(pc_pairing.read_map(p/'pc-peers.json'),pc_pairing.read_map(p/'pc-authorized.json')) for p in n.path]
    n.sync(0,1)
    n.sync(2,3)
    n.sync(0,2)
    n.sync(0,1)
    n.sync(2,3)
    assert set(r.ip for r in directory.discovered(n.path[1]))=={n.addr[2],n.addr[3]}
    assert set(r.ip for r in directory.discovered(n.path[3]))=={n.addr[0],n.addr[1]}
    assert [(pc_pairing.read_map(p/'pc-peers.json'),pc_pairing.read_map(p/'pc-authorized.json')) for p in n.path]==before
    # B cannot modify D, nor can a single discovery toggle add a grant.
    with pytest.raises(PermissionError):
        directory.set_sharing(n.path[1],n.host[3],True)
    with pytest.raises(PermissionError):
        pc_pairing.PcPairs(n.path[3]).require(bytes.fromhex(n.key[1]))


def test_sharing_is_optional_bilateral_and_separate_from_names(network):
    n=network
    n.trust(1,0)
    n.sync(1,0)
    n.trust(1,2,share=False)
    directory.set_sharing(n.path[1],n.host[2],True)
    n.sync(1,2)
    assert names.label(n.path[1],n.host[2])=='C'
    assert not directory.discovered(n.path[2])
    directory.set_sharing(n.path[2],n.pc[1],True)
    n.sync(1,2)
    assert len(directory.discovered(n.path[2]))==1
    directory.set_sharing(n.path[2],n.pc[1],False)
    assert not directory.discovered(n.path[2])


def test_revoked_writer_cannot_rename_via_relay(network):
    n=network
    n.trust(1,0)
    n.sync(1,0)
    n.trust(1,2)
    names.rename_peer(n.path[1],n.host[0],'撤销后不能应用')
    n.sync(1,2)
    pc_pairing.PcPairs(n.path[0]).remove(n.key[1])
    n.trust(0,2)
    n.sync(0,2)
    assert names.local(n.path[0]).name=='A'


def test_signed_node_proof_and_edits_cannot_be_retargeted(network):
    import json
    n=network
    n.trust(1,0)
    b,a=n.sessions(1,0)
    proof=deepcopy(b.hello())
    proof['node']='b'*64
    with pytest.raises(ValueError):
        a.accept(proof)
    payload=b.packet()
    value=json.loads(payload['data'])
    value['self']['name']='bad'
    with pytest.raises(ValueError):
        a.receive({**payload,'data':json.dumps(value)})
    assert names.label(n.path[0],n.pc[1])==''


@pytest.mark.parametrize('ip', ['host.example','127.0.0.1','100.63.255.255','100.128.0.1',
                                 '0.0.0.0','10.1.2.3:5','172.32.4.5','8.8.8.8','224.3.2.1','169.254.1.1'])
def test_discovery_only_carries_numeric_private_and_overlay_addresses(ip):
    assert not directory.shareable_ip(ip)
    for v in ('192.168.1.2','10.1.2.3','172.16.4.5','100.64.0.1','100.127.255.254'):
        assert directory.shareable_ip(v)


def test_offline_before_first_upgrade_and_both_roles_for_same_node(network):
    n=network
    n.trust(0,1,share=False)
    names.rename_peer(n.path[0],n.host[1],'先编辑，再连接')
    assert names.local(n.path[1]).name == 'B'
    n.sync(0,1)
    assert names.local(n.path[1]).name == '先编辑，再连接'
    n.trust(1,0,share=False)
    n.sync(1,0)
    names.rename_peer(n.path[0],n.pc[1],'两条已验证的配对')
    assert names.label(n.path[0],n.host[1]) == '两条已验证的配对'
    n.sync(0,1)
    assert names.local(n.path[1]).name == '两条已验证的配对'


def test_revocation_drops_share_flag_and_cannot_reappear_on_repair(network):
    n = network
    n.trust(0,1)
    n.trust(0,2)
    n.sync(0,2)
    n.sync(0,1)
    b=n.path[1]
    assert directory.sharing(b,n.pc[0]) and directory.discovered(b)
    pair=pc_pairing.PcPairs(b)
    pair.remove(n.key[0])
    assert not directory.sharing(b,n.pc[0]) and not directory.discovered(b)
    n.trust(0,1,share=False)
    n.sync(0,1)
    assert not directory.sharing(b,n.pc[0]) and not directory.discovered(b)
    directory.set_sharing(b,n.pc[0],True)
    n.sync(0,1)
    pair.revoke()
    n.trust(0,1,share=False)
    assert not directory.sharing(b,n.pc[0]) and not directory.discovered(b)


def test_a_card_is_not_renewed_by_relay_or_a_local_alias(network,monkeypatch):
    n=network
    n.trust(0,1)
    n.trust(0,2)
    n.trust(2,3)
    start=directory.now_ms()
    monkeypatch.setattr(directory, 'now_ms',lambda:start)
    n.sync(0,1)
    n.sync(0,2)
    c, d=n.path[2:]
    item, = directory.discovered(c)
    directory.set_alias(c,item.node,'私人代号')
    monkeypatch.setattr(directory,'now_ms',lambda:start+604798500)
    n.sync(2,3)
    assert [i.name for i in directory.discovered(d) if i.node==item.node] == ['B']
    monkeypatch.setattr(directory,'now_ms',lambda:start+604800000)
    assert item.node not in {i.node for i in directory.discovered(d)}
    assert item.node not in {i.node for i in directory.discovered(c)}


def test_read_only_cannot_publish_and_a_later_explicit_edit_survives_inflight_reply(network):
    n=network
    n.trust(0,1,control=False)
    n.sync(0,1)
    a,b,*_=n.path
    names.rename_peer(a,n.host[1],'不得更名')
    n.sync(0,1)
    assert names.local(b).name == 'B'
    assert names.label(a,n.host[1]) == 'B'
    n.trust(0,1,control=True)
    names.rename_peer(a,n.host[1],'首次提交')
    sender,host=n.sessions(0,1)
    host.receive(sender.packet())
    names.rename_peer(a,n.host[1],'稍后再改')
    sender.receive(host.packet())
    assert names.label(a,n.host[1])=='稍后再改'
    n.sync(0,1)
    assert names.local(b).name=='稍后再改'


def test_inflight_opt_out_and_payload_errors_are_atomic(network):
    import json
    n=network
    n.trust(0,1)
    n.trust(0,2)
    n.sync(0,1)
    a,c=n.sessions(0,2)
    p=a.packet()
    body=json.loads(p['data'])
    card,=body['peers']
    for changes in ({'hops':3},{'hops':True},{'age':604800},{'age':-1},{'host':1},
                    {'ip':'8.8.8.8'},{'node':a.node},{'node':c.node},{'extra':True}):
        data={**body,'peers':[{**card,**changes}]}
        with pytest.raises(ValueError):
            c.receive({**p,'data':json.dumps(data)})
    with pytest.raises(ValueError):
        c.receive({**p,'data':'{"peer":null,"peer":null,"peers":[],"self":null}'})
    assert not directory.discovered(n.path[2])
    assert not names.label(n.path[2],n.pc[0])
    directory.set_sharing(n.path[2],n.pc[0],False)
    with pytest.raises(PermissionError):
        c.receive(p)
    assert not directory.discovered(n.path[2])
