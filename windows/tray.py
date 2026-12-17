"""Windows tray callbacks only enqueue actions; Tk owns all window operations."""

import threading

from windows import PRODUCT_NAME


def tray_image():
    from PIL import Image
    from windows.visuals import ASSETS
    style = 'dark'
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                 r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            if winreg.QueryValueEx(key, 'SystemUsesLightTheme')[0] == 1:
                style = 'light'
    except (ImportError, OSError):
        pass
    with Image.open(ASSETS/'brand/windows'/f'Handy-tray-{style}.ico') as icon:
        return icon.convert('RGBA')


class TrayIcon:
    def __init__(self, on_action):
        self.on_action = on_action
        self._ready = threading.Event()
        self._icon = None
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name='Handy-Tray', daemon=True)
        self._thread.start()

    def _run(self):
        try:
            import pystray
            self._icon = pystray.Icon(PRODUCT_NAME, tray_image(), 'Handy · 右键打开或退出', pystray.Menu(
                pystray.MenuItem('打开主窗口', lambda: self.on_action('open'), default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem('退出 Handy', lambda: self.on_action('exit'))))
            def setup(icon):
                icon.visible = True
                self._ready.set()
            self._icon.run(setup=setup)
        except Exception:
            self.on_action('tray-error')
        finally:
            self._ready.clear()

    def is_ready(self):
        return self._ready.is_set()

    def stop(self):
        if self._icon is not None:
            self._icon.stop()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
