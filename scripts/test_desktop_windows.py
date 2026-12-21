"""Portable source checks. AppKit's actual two-window cases run in MacEntryCheck."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'AppleApp' / 'Handy'
UI = (APP / 'HandyApp.swift').read_text(encoding='utf-8')
HOME = (APP / 'ComputerHome.swift').read_text(encoding='utf-8')
MODEL = (APP / 'Remote.swift').read_text(encoding='utf-8')
KEYS = (APP / 'MacKeyboard.swift').read_text(encoding='utf-8')
POINTER = (APP / 'PointerSurface.swift').read_text(encoding='utf-8')
ENTRY = (ROOT / 'scripts' / 'MacEntryCheck.swift').read_text(encoding='utf-8')


class WindowContracts(unittest.TestCase):
    @unittest.skipUnless(shutil.which('swiftc'), 'swiftc is required for the pure Swift action test')
    def test_action_context_without_apple_frameworks(self):
        """Execute the same action test used by the hidden AppKit check."""
        core = ROOT / 'ipad' / 'Sources' / 'OfficeDisplayCore'
        inputs = (core / 'PCSession.swift').read_text(encoding='utf-8')
        # Compile the real message encoder and size validation as well as
        # routing. No Network, CryptoKit or UI calls are needed in this test.
        def declaration(source, head, indent=''):
            """Include the matching top-level declaration, not the next class."""
            start = source.index(indent + head)
            end = source.index('\n' + indent + '}', start) + len(indent) + 2
            return source[start:end]

        message = declaration(inputs, 'extension OfficeWire {')
        inputs = '\n'.join(declaration(inputs, 'public enum ' + name + ':') for name in
                           ('PCStrategy', 'PCDisplayRate', 'PCDisplayResolution', 'PCMode', 'PCInput'))
        wire = (core / 'OfficeWire.swift').read_text(encoding='utf-8')
        # OfficeWire writes the negotiated codec name. Take its actual constants
        # without pulling zlib and the Apple image decoder into this portable test.
        tile = (core / 'PCTileCodec.swift').read_text(encoding='utf-8')
        constants = tile[tile.index('enum PCTileCodec {'):tile.index('    static func unpack(')] + '}'
        recipes = (core / 'ActionRecipe.swift').read_text(encoding='utf-8')
        keys = (core / 'PCKeys.swift').read_text(encoding='utf-8')
        device = (core / 'PCDeviceKind.swift').read_text(encoding='utf-8')
        device = device[:device.index('\n}', device.index('public enum PCDeviceKind:')) + 2]
        keyboard = (core / 'PCKeyboard.swift').read_text(encoding='utf-8')
        keys += '\n' + declaration(keyboard, 'public struct PCKeyLayout:')
        routing = MODEL[MODEL.index('enum RemoteActionPage'):MODEL.index('@MainActor\nfinal class RemoteDisplayFrames')]
        method = declaration(ENTRY, 'private static func checkActionOwnership()', '    ') + '\n'
        wrapper = '''@main struct Check {
    struct Failure: Error { let message: String; init(_ value: String) { message = value } }
    static func main() throws { try checkActionOwnership() }
''' + method + '}'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'InputContextTests.swift'
            binary = Path(tmp) / ('check.exe' if shutil.which('swiftc').endswith('.exe') else 'check')
            contents = ['import Foundation', constants, device, wire, message, inputs, keys, recipes, routing, wrapper]
            source.write_text('\n'.join(contents), encoding='utf-8')
            subprocess.run(['swiftc', '-j', '1', '-parse-as-library', str(source), '-o', str(binary)], check=True, timeout=90)
            subprocess.run([str(binary)], check=True, timeout=15)

    def test_only_the_primary_window_hosts_mac_sharing(self):
        scenes, home = UI.split('struct Home: View', 1)
        self.assertTrue('Window("Handy · Mac", id: "desktop")' in scenes)
        self.assertTrue('WindowGroup("连接电脑"' in scenes and 'Home(controllerOnly: true)' in scenes)
        self.assertIn('@StateObject private var workspace: ControllerWorkspace', home)
        self.assertIn('_workspace = StateObject(wrappedValue: ControllerWorkspace(initial: Remote(preferences: preferences)))', home)
        self.assertIn('remote: workspace.current.remote', home)
        self.assertIn('filePage: workspace.filePage', home)
        workspace = (APP / 'ControllerWorkspace.swift').read_text(encoding='utf-8')
        self.assertIn('filePage = initial.newPage()', workspace)
        self.assertIn('ComputerHome(remote: remote', home)
        self.assertIn('openWindow(id: "controller", value: UUID())', HOME)
        self.assertTrue('if controllerOnly' in home and home.count('MacHome(connected:') == 1)
        self.assertTrue('static let shared' not in MODEL and 'static var session' not in MODEL)

    def test_close_and_resign_are_scoped_to_the_owning_window(self):
        self.assertTrue('NSWindow.willCloseNotification' in UI)
        self.assertTrue('NSWindow.didResignKeyNotification' in UI and 'object: window' in UI)
        self.assertTrue('controllerWindow ===' in UI and 'window.isKeyWindow' in MODEL)
        self.assertTrue('belongsHere(event)' in KEYS and 'belongsHere(event)' in POINTER)
        self.assertTrue('checkWindowIsolation()' in ENTRY)

    def test_action_overlay_has_an_expiring_target_and_never_captures_the_canvas(self):
        self.assertTrue('RemoteActions(remote: remote, token: token' in UI)
        self.assertIn('remote.beginActions(generation: generation)', UI)
        self.assertIn('remote.beginActions(at: .clipboard, generation: generation)', UI)
        self.assertIn('remote.endActions(token: token)', UI)
        self.assertTrue('remote.actionToken == nil' in UI)
        self.assertTrue('func sendActions(' in MODEL and 'RemoteInputContext' in MODEL)
        self.assertTrue('checkActionOwnership()' in ENTRY)

    def test_draft_is_validated_before_it_can_be_cleared(self):
        sender = UI.split('private var textSender: some View', 1)[1].split('private var statistics', 1)[0]
        self.assertNotIn('remote.input(.text(draft))', sender)
        self.assertIn('if try remote.sendDraft(draft, generation: generation)', sender)
        self.assertLess(sender.index('remote.sendDraft('), sender.index('draft = ""'))
        self.assertIn('error.localizedDescription', sender)
        self.assertIn('routing.draftInput(', MODEL)

    def test_file_identity_and_recent_hosts_are_not_replaced_by_another_window(self):
        self.assertTrue('refreshSavedHosts()' in MODEL)
        credentials = MODEL.split('private func validatedCredentials()', 1)[1].split('func clipboard(', 1)[0]
        self.assertIn('let pin = activePin', credentials)
        self.assertIn('try store.pin(address) == pin', credentials)
        self.assertEqual(credentials.count('identity.publicKey.rawRepresentation == activePublicKey'), 2)
        self.assertIn('guard let (pin, identity) = try validatedCredentials()', MODEL)
        self.assertTrue('generation == ' in MODEL and 'routedInput' in UI)


if __name__ == '__main__':
    unittest.main()
