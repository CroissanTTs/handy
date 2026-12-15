"""Real Java to Python signed clipboard sessions over ephemeral TLS loopback."""
from pathlib import Path
import subprocess

from tests.test_android_mobile_clipboard import mobile_clipboard_platform
from tests.test_live_ime import java_tool
from tests.test_office_server import service
from tests.test_office_split import open_screen, input_socket
from tests.test_mobile_sync import enable
from tests.test_pc_remote import wait_for


def test_java_clipboard_output_and_push_pull(service):
    project = Path(__file__).resolve().parents[1]
    root = service[-1]
    classes = root / 'classes'
    classes.mkdir()
    source = project/'android/app/src/main/java/com/limelight/control'
    subprocess.run([java_tool('javac'),'-encoding','UTF-8','-d',classes,
                    *mobile_clipboard_platform(classes),
                    *(source/f'{name}.java' for name in ['OfficeAuth','FileTransfer','MobileSyncLink','ClipboardReturn']),
                    project/'tests/java/MobileSyncTest.java',project/'tests/java/ClipboardReturnTest.java'],
                   check=True, timeout=38)
    subprocess.run([java_tool('java'),'-cp',classes,'com.limelight.control.ClipboardReturnTest'],
                   check=True, timeout=12)
    host, memory = enable(service)
    screen, nonce = open_screen(service)
    with screen, input_socket(service, nonce):
        values = []
        service[4][0].output = lambda content, *_: values.append(content) or 'copied'
        with subprocess.Popen([java_tool('java'),'-cp', classes,'com.limelight.control.MobileSyncTest',
                               root, str(host.port), nonce], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                wait_for(lambda: process.poll() is not None or host.clipboard_grants.current(), seconds=10)
                if process.poll() is None:
                    assert host.clipboard_grants.decide(host.clipboard_grants.current(), allow=True)
                    wait_for(lambda: process.poll() is not None or memory.writes, seconds=6)
                if process.poll() is None:
                    assert len(values) == 1 and values[0].html
                    assert values[0].unicode.decode('utf-16-le') == '测试🙂\0'
                    assert memory.writes[0].unicode.decode('utf-16-le') == '中文🙂\0'
                    assert memory.writes[0].html and '<i>中文🙂</i>'.encode() in memory.writes[0].html
                    memory.value, memory.html = '来回剪贴板🙂'.encode(), '<b>来回剪贴板🙂</b>'.encode()
                    memory.current += 1
                    wait_for(lambda: process.poll() is not None or len(memory.writes) == 2, seconds=6)
                if process.poll() is None:
                    assert memory.writes[1].unicode.decode('utf-16-le') == 'done\0'
                    host.clipboard_grants.revoke()
                out, err = process.communicate(timeout=8)
                assert process.returncode == 0 and out.strip() == b'OK', err.decode(errors='replace')
            finally:
                if process.poll() is None:
                    process.terminate()


def test_crossed_clipboard_updates_preserve_local_copies(tmp_path):
    from tests.test_live_ime import CONTROL, ROOT, compile_java, java_tool
    compile_java(tmp_path, [CONTROL/'MobileSyncLink.java', CONTROL/'OfficeAuth.java',
                            ROOT/'tests/java/MobileSyncOrderTest.java'])
    proc = subprocess.run([java_tool('java'), '-cp',tmp_path,'com.limelight.control.MobileSyncOrderTest'],
                          stdout=subprocess.PIPE, check=True, timeout=15)
    assert proc.stdout.strip() == b'OK'
