"""Windows tray callbacks only enqueue actions; Tk owns all window operations."""

import threading


class TrayIcon:
    def __init__(self, on_action):
        self.on_action = on_action
        self._ready = threading.Event()
        self._icon = None
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name='LANRemote-Tray', daemon=True)
        self._thread.start()

    def _run(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
            image = Image.new('RGBA', (64, 64), '#111d30')
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((8, 10, 56, 45), radius=5, outline='#54d8c8', width=4)
            draw.line((22, 54, 42, 54), fill='#54d8c8', width=4)
            draw.line((32, 45, 32, 54), fill='#54d8c8', width=4)
            self._icon = pystray.Icon('LANRemote', image, 'LAN Remote · 右键打开或退出', pystray.Menu(
                pystray.MenuItem('打开主窗口', lambda: self.on_action('open'), default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem('退出 LAN Remote', lambda: self.on_action('exit'))))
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
