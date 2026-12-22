"""Add proposed A-067 messages only to the private RC 32 loopback fixture.

No changes to TLS, signature checks, existing grants, or the real Windows checkout.
The Python test supplies the entire new clipboard operation in memory.
"""
from pathlib import Path
import tempfile


def adapt(peer):
    if (peer.resolve() != peer or peer.parent != Path(tempfile.gettempdir()).resolve()
            or not peer.name.startswith("handy-loopback-")):
        raise ValueError("Expected a new private loopback archive")

    def change(filename, before, after):
        path = peer / "windows" / filename
        source = path.read_text(encoding="utf-8")
        if path.resolve() != path or source.count(before) != 1:
            raise ValueError("Unexpected clipboard fixture source")
        path.write_text(source.replace(before, after), encoding="utf-8")

    # Sign and verify the new channel with the existing input parent requirement.
    change("pc_pairing.py", "_SESSION_CHANNELS = ('input-v1',",
           "_SESSION_CHANNELS = ('input-v1', 'clipboard-sync-v1',")
    change("pc_pairing.py", "'clipboard-v1', 'device-name-v1',",
           "'clipboard-v1', 'clipboard-sync-v1', 'device-name-v1',")
    change("pc_client.py", "if (codec == 'input-v1') != (session is not None):",
           "if (codec in ('input-v1', 'clipboard-sync-v1')) != (session is not None):")
    change("pc_client.py", "if split or codec in ('adaptive-v4', 'input-v1'):",
           "if split or codec in ('adaptive-v4', 'input-v1', 'clipboard-sync-v1'):")
    change("pc_desktop.py", "'clipboard-text-read-v1', 'clipboard-runs-v1',",
           "'clipboard-sync-v1', 'clipboard-text-read-v1', 'clipboard-runs-v1',")
    change("office_server.py", "clipboard = pc and auth['codec'] == 'clipboard-v1'",
           "clipboard = pc and auth['codec'] in ('clipboard-v1', 'clipboard-sync-v1')")
    change("office_server.py", "features.append('clipboard-input-v1')",
           "features.extend(['clipboard-input-v1', 'clipboard-sync-v1'])")
    # Keep the original signed-in desktop, ACL, input, pause and revocation checks.
    change("office_server.py", """                    operation = pc_clipboard.serve(self.data, writer, receive, send, authorize,
                                                   check_active=check_active, authorize_styled=authorize_styled)""",
           """                    if auth['codec'] == 'clipboard-sync-v1':
                        authorize_styled()
                        lane = self._split_sessions.get(auth['session'])
                        if (alpn != pc_pairing.PC_SPLIT_ALPN or visit or selected_visit_name
                                or self.pc_pairs.temporary_guest or lane is None
                                or lane.cert != cert or source.split is not lane or not source.split_control
                                or not lane.ready.is_set() or self.host != '127.0.0.1'
                                or 'clipboard-sync-v1' not in source.pc_ready['capabilities']):
                            raise _SessionError(-8, 'No sync preview')
                        operation = self._clipboard_preview(receive, send, authorize_styled)
                    else:
                        operation = pc_clipboard.serve(self.data, writer, receive, send, authorize,
                                                       check_active=check_active, authorize_styled=authorize_styled)""")
    print("A-067 preview only. In-memory text endpoints. Not an installed Windows feature.", flush=True)
