"""Device names use an independent, pinned, authenticated TLS channel. Synthetic identities only."""
import base64
import json
import time
from concurrent.futures import ThreadPoolExecutor
import os
import socket
import subprocess

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding
import pytest

from tests.test_android_pc import host, java
from tests.test_live_ime import CONTROL, ROOT, compile_java, java_tool
from tests.test_office_server import b64, identity, receive, send
from windows import device_name_wire as wire


@pytest.fixture(scope="module")
def names_java(java, tmp_path_factory):
    target = tmp_path_factory.mktemp("device-names")
    prefs = target/"SharedPreferences.java"
    prefs.write_text("""package android.content;
        import java.util.*;
        public class SharedPreferences {
            private final Map<String,Object> state = new LinkedHashMap<>();
            public Map<String,?> getAll() { return new LinkedHashMap<>(state); }
            public boolean contains(String key) { return state.containsKey(key); }
            public String getString(String key,String def) { return (String)state.getOrDefault(key,def); }
            public long getLong(String key,long def) { return (long)state.getOrDefault(key,def); }
            public boolean getBoolean(String key,boolean def) { return (boolean)state.getOrDefault(key,def); }
            public Editor edit() { return new Editor(); }
            public class Editor {
                private final Map<String,Object> staged = new LinkedHashMap<>();
                public Editor putString(String k,String v){ staged.put(k,v);return this; }
                public Editor putLong(String k,long v){ staged.put(k,v);return this; }
                public Editor putBoolean(String k,boolean v){ staged.put(k,v);return this; }
                public Editor remove(String k){ staged.put(k,null);return this; }
                public void apply(){
                    staged.forEach((k,v)->{if (v==null) state.remove(k); else state.put(k,v);});
                }
            }
        }""", encoding="utf8")
    compile_java(target, [prefs, CONTROL/"DeviceNameLink.java", CONTROL/"DeviceNameIdentity.java",
                          CONTROL/"DeviceNameSync.java", CONTROL/"DeviceNameBook.java",
                          ROOT/"tests/android/DeviceNameProbe.java"], ["-cp", java])
    return [java_tool("java"), "-ea", "-cp", str(target)+os.pathsep+java,
            "com.limelight.control.DeviceNameProbe"]


def test_name_grammar_and_negotiation(names_java):
    subprocess.run(names_java, check=True, timeout=10)


def test_android_reads_and_forwards_the_public_windows_apple_fixture(names_java):
    sample = json.loads((ROOT/"docs/protocol/device-name-v1.json").read_text("utf8"))
    host, server, client = (sample[key] for key in ("hello", "serverHello", "clientHello"))
    vector = [str(sample["at"]), host["host"], host["nonce"], server["node"], server["proof"],
              client["node"], sample["authorizedWriter"], sample["clientSync"]["data"],
              sample["serverSync"]["data"]]
    result = subprocess.run([*names_java, "fixture"], input=("\n".join(vector)+"\n").encode(),
                            check=True, stdout=subprocess.PIPE, timeout=10)
    relay = wire.decode(wire.pack("name_sync", json.loads(result.stdout)), client["node"],
                        server["node"], True, sample["at"])
    expected = json.loads(sample["clientSync"]["data"])
    expected["peers"][0]["hops"] += 1
    assert relay == expected


@pytest.mark.parametrize("mode", ["mobile", "pc", "legacy", "wrong", "serverProof"])
def test_name_exchange(names_java, tmp_path, mode):
    tls, fingerprint = host(tmp_path, "server")
    if mode != "legacy":
        tls.set_alpn_protocols(["handy-name-v1"])
    client, cert = identity()
    if mode == "mobile":
        (tmp_path/"client.der").write_bytes(cert.public_bytes(serialization.Encoding.DER))
        (tmp_path/"client.pk8").write_bytes(client.private_bytes(
            serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    with socket.socket() as server, ThreadPoolExecutor(1) as pool:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(7)
        task = pool.submit(subprocess.run, [*names_java, mode, tmp_path, str(server.getsockname()[1])],
                           check=True, timeout=18)
        raw, _ = server.accept()
        raw.settimeout(6)
        with tls.wrap_socket(raw, server_side=True) as peer:
            if mode == "legacy":
                assert not peer.selected_alpn_protocol()
                assert not peer.recv(1)
                task.result()
                return
            assert peer.selected_alpn_protocol() == "handy-name-v1"
            nonce = b64(os.urandom(32))
            send(peer, dict(type="hello", host="0"*64 if mode == "wrong" else fingerprint, nonce=nonce))
            if mode == "wrong":
                assert not peer.recv(1)
                task.result()
                return
            kind, auth = receive(peer)
            assert kind == b"J" and auth["codec"] == "device-name-v1"
            if mode == "mobile":
                assert auth["type"] == "auth"
                assert auth["cert"] == b64(cert.public_bytes(serialization.Encoding.DER))
                challenge = f"LRO1\n{fingerprint}\n{nonce}\ndevice-name-v1".encode()
                signature = base64.urlsafe_b64decode(auth["signature"]+"==")
                cert.public_key().verify(signature, challenge, padding.PKCS1v15(), hashes.SHA256())
            else:
                assert auth["type"] == "pc_auth"
                challenge = f"LRPC1\n{fingerprint}\n{nonce}\ndevice-name-v1\n{auth['name']}".encode()
                public = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(auth["key"]))
                public.verify(bytes.fromhex(auth["signature"]), challenge)
            _, hello = receive(peer)
            assert wire.check_hello(hello, fingerprint, nonce, server=False) == hello
            assert hello["type"] == "name_hello" and hello["kind"] == "android"
            assert hello["share"] and not hello["host"] and hello["node"] != auth.get("key")
            client = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(hello["node"]))
            challenge = f"Handy-name-link-v1\n{fingerprint}\n{nonce}\n".encode()
            client.verify(bytes.fromhex(hello["proof"]), challenge+b"client")
            signing = ed25519.Ed25519PrivateKey.generate()
            node = signing.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
            nonce_proof = signing.sign(challenge+(b"server" if mode != "serverProof" else b"client"))
            send(peer, dict(type="name_hello", kind="pc", node=node, share=True, host=True, proof=nonce_proof.hex()))
            if mode == "serverProof":
                assert not peer.recv(1)
            else:
                _, sent = receive(peer)
                assert sent["type"] == "name_sync"
                data = wire.decode(sent, hello["node"], node, True, int(time.time()*1000))
                for key, target in (("self", hello["node"]), ("peer", node)):
                    edit = data[key]
                    assert edit["node"] == target and edit["by"] == hello["node"]
                    message = f"Handy-name-edit-v1\n{target}\n{edit['at']}\n{edit['name']}".encode()
                    client.verify(bytes.fromhex(edit["sig"]), message)
                now = int(time.time()*1000)
                target = hello["node"]
                proof = signing.sign(f"Handy-name-edit-v1\n{target}\n{now}\n新名称".encode())
                edit = dict(node=target, name="新名称", at=now, by=node, sig=proof.hex())
                card = dict(node="a"*64, ip="192.168.1.4", host=True, kind="mac", age=1, hops=0, edit=None)
                send(peer, wire.pack("name_sync", dict(self=data["peer"], peer=edit, peers=[card])))
                _, done = receive(peer)
                assert done["type"] == "name_confirm" and json.loads(done["data"]) == edit
                assert wire.check_edit(wire.unpack(done, "name_confirm"), target, now) == edit
                send(peer, dict(type="name_done"))
        task.result()
