import subprocess
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from windows.approval import ApprovalInbox


def test_actual_java_request_decrypts_in_windows_companion(tmp_path):
    java = Path('C:/Program Files/Java/jdk-21/bin')
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path = tmp_path/'private.pem'
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public = tmp_path/'public.der'
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
    subprocess.run([str(java/'javac.exe'), '-encoding', 'UTF-8', '-d', str(tmp_path),
                    'android/app/src/main/java/com/limelight/control/ApprovalRequest.java',
                    'tests/java/ApprovalRequestTest.java'], check=True, capture_output=True)
    output = subprocess.run([str(java/'java.exe'), '-Dfile.encoding=UTF-8', '-cp', str(tmp_path),
                             'ApprovalRequestTest', str(public)], check=True, capture_output=True, encoding='utf-8')
    inbox = ApprovalInbox(key_path, clock=lambda: 1000)
    view = inbox.review({'id': 'b'*32, 'name': output.stdout.strip(), 'address': '192.0.2.21'})
    assert view['name'] == '我的安卓' and view['expires'] == 1180
