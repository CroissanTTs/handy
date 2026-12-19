"""Private, transparent test widgets with fabricated devices. No real settings."""
from pathlib import Path
import tempfile
import tkinter as tk
from unittest.mock import patch

from PIL import Image, ImageColor
from tests import host_home_smoke as surface
from tests.test_picture_profiles import paired, WIN, MAC, ONE, TWO
from windows import visuals as v
from windows.host_ui import Theme


def run():
    from windows.picture_editor import PictureEditor
    with patch.object(tk.Tk, 'readprofile', lambda *_: None), tempfile.TemporaryDirectory() as work:
        data = Path(work)
        p = paired(data)
        for scale, mode in ((1, 'dark'), (1.25, 'light'), (1.5, 'dark')):
            # Tk image elements belong to one interpreter. The real app owns
            # one Theme for its lifetime and changes its palette in place.
            root = tk.Tk()
            surface.invisible(root)
            root.deiconify()
            messages = []
            root.report_callback_exception = lambda *args: messages.append(args)
            try:
                v.set_mode('dark' if mode == 'light' else 'light')
                theme = Theme(root, scale)
                theme.change(mode)
                for address, pin in ((WIN, ONE), (MAC, TWO)):
                    before = p.select(data, address, pin)
                    saved = []
                    with patch.object(tk, 'Toplevel', surface.PrivateDialog):
                        editor = PictureEditor(root, theme, data, before,
                                               '工作室 · 设计用电脑' * 10, lambda: saved.append(True))
                    w = editor.window
                    w.deiconify()
                    root.update()
                    assert bool(editor.size) == (address == WIN)
                    assert not editor.extra.winfo_ismapped()
                    editor.toggle_more()
                    root.update()
                    assert editor.extra.winfo_ismapped()
                    for widget in [editor.mode, editor.save_button, editor.more, *editor.options]:
                        assert widget.winfo_ismapped() and widget.winfo_width() > 30
                        x, y = widget.winfo_rootx()-w.winfo_rootx(), widget.winfo_rooty()-w.winfo_rooty()
                        assert 0 <= x and x + widget.winfo_width() <= w.winfo_width()
                        assert 0 <= y and y + widget.winfo_height() <= w.winfo_height()
                    editor.mode.current(2)
                    if editor.size:
                        editor.size.current(3)
                    editor.options[1].invoke()
                    root.update()
                    if address == WIN:
                        surface.render(w, f'picture-{mode}-{scale}')
                        with Image.open(surface.OUT / f'picture-{mode}-{scale}.png') as frame:
                            button = editor.save_button
                            left = button.winfo_rootx() - w.winfo_rootx()
                            top = button.winfo_rooty() - w.winfo_rooty()
                            bg = ImageColor.getrgb(str(v.ACCENT))
                            assert sum(frame.getpixel((x, y)) == bg
                                       for x in range(left, left + button.winfo_width())
                                       for y in range(top, top + button.winfo_height())) > 200, mode
                    assert p.select(data, address, pin) == before
                    editor.save_button.invoke()
                    root.update()
                    assert not w.winfo_exists() and saved == [True] and not messages
                    expected = p.Preference('office', (1440,1080) if address == WIN else None, 30)
                    assert p.select(data, address, pin).value == expected
                    assert p.save(data, p.select(data, address, pin), p.Preference())
            finally:
                root.destroy()
        print('6/6 device, scaling and palette checks passed')


if __name__ == '__main__':
    run()
