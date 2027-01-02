"""Opt-in rendering and layout checks with private, offscreen Tk windows.

Run python -m tests.pc_hub_smoke on Windows. No computer discovery, sockets,
native input, clipboard, user files or screen capture. The only PNGs are made by
printing each invisible synthetic window into its own in-memory bitmap.
"""
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from tests.host_home_smoke import PrivateDialog, invisible, render
from windows import host_ui, pc_ui
from windows.office_budget import ALLOWED_RATES
from windows.pc_client import FilePage, FileRoot, Location


def widgets(parent, skip=None):
    for child in parent.winfo_children():
        if child is not skip and not (isinstance(skip, tuple) and child in skip):
            yield child
            yield from widgets(child, skip)


def validate(window, screen, *, rows=1, skip=None):
    window.update()
    width, height = window.winfo_width(), window.winfo_height()
    assert width <= screen[0]-24 and height <= screen[1]-88, window.winfo_geometry()
    for child in widgets(window, skip):
        if isinstance(child, (ttk.Button, ttk.Checkbutton)) and child.winfo_manager():
            assert child.winfo_ismapped(), child['text']
            assert child.winfo_width() >= child.winfo_reqwidth(), (child['text'], child.winfo_width(), child.winfo_reqwidth())
            assert child.winfo_height() >= child.winfo_reqheight(), child['text']
        if isinstance(child, ttk.Treeview):
            items = child.get_children()
            if items:
                bounds = child.bbox(items[min(len(items),rows)-1])
                assert bounds and bounds[1]+bounds[3] <= child.winfo_height(), (window.title(), bounds, child.winfo_height())


def show(window, name, screen, rows=1):
    window.deiconify()
    window.update()
    print(name, window.winfo_geometry(), flush=True)
    render(window, name)
    validate(window, screen, rows=rows)


def action_layout(viewer, screen, suffix):
    from windows import pc_actions
    with patch.object(pc_actions.pc_combo, 'Favorites') as book, \
            patch.object(pc_actions.voice_input, 'available', return_value=True), \
            patch.object(pc_actions.Actions, 'poll'):
        book.return_value.read.return_value = {'插入示例': '按键 CTRL+S\n等待 250\n文字 已保存'}
        viewer.desktop.receiver.platform = 'macos'
        action = pc_actions.open_actions(viewer)
        editor = action.source
        action.window.deiconify()
        for minimum in (False, True):
            if minimum:
                action.window.geometry('%dx%d' % action.window.minsize())
            for index, name in enumerate(('combo', 'draft')):
                action.select_tab(index)
                validate(action.window, screen, skip=tuple(page for i, page in enumerate(action.pages) if i != index))
                field = action.draft if index else editor
                assert field.winfo_height() >= 68, (screen, field.winfo_geometry())
                if not minimum and suffix in ('', '-compact'):
                    render(action.window, 'viewer-'+name+suffix)
        scroll, = [w for w in action.draft.master.winfo_children() if isinstance(w, ttk.Scrollbar)]
        assert not scroll.winfo_ismapped()
        action.draft.insert('1.0', '多行文字\n' * 90)
        action.window.update()
        assert scroll.winfo_ismapped()
        action.draft.yview_moveto(1)
        action.window.update()
        assert action.draft.yview()[1] == 1
        action.discard()
        action.window.update()
        assert not scroll.winfo_ismapped()
        action.draft.insert('1.0', '文字草稿')
        action.select_tab(0)
        action.select_tab(1)
        assert action.draft.get('1.0','end-1c') == '文字草稿'
        book.return_value.change.assert_not_called()
        assert not action.recorder and not viewer.desktop.commands.qsize()
        action.close()
        assert viewer.actions_panel is None


def session_layout(hub, screen, suffix):
    """A planted pointer and a synthetic still. No native handler or live peer."""
    from windows import pc_viewer
    from windows.pc_desktop import Desktop, ReceiverFeatures, configuration

    for control in (True, False):
        peer = Mock(address='192.0.2.25')
        desk = Desktop(peer)
        desk.receiver = ReceiverFeatures(dict(platform='windows' if control else 'macos',
                                              capabilities=['input', 'clipboard-v1', 'files-v2'] if control else []))
        desk.status['remote_cursor'] = True
        with patch.object(pc_viewer, 'WindowMessages'), patch.object(pc_viewer.Viewer, 'poll'):
            viewer = pc_viewer.Viewer(hub, desk, SimpleNamespace(peer=peer), configuration())
            assert viewer.cross_keys == viewer.clip_option.get() == control
            viewer.window.deiconify()
            viewer.frame = (1, Image.new('RGB', (1280, 720), '#243744'), (672, 355, True))
            viewer.info.set('1280 × 720    PNG    显示 30 fps  ▴')
            for w, h in ((480,270), (600,340), (720,440), (1024,550), (1210,670), (480,270)):
                viewer.window.geometry(f'{w}x{h}')
                viewer.window.update()
                viewer.paint()
                viewer.window.update()
                bar = viewer.toolbar
                controls = [c for c in bar.winfo_children()
                            if isinstance(c, (tk.Menubutton, ttk.Menubutton, ttk.Button)) and c.winfo_manager()]
                for c in controls:
                    assert c.winfo_ismapped(), c['text']
                    assert c.winfo_width() >= c.winfo_reqwidth(), (w, c['text'], c.winfo_geometry(), c.winfo_reqwidth())
                assert viewer.canvas.winfo_height() >= h//2
                assert controls[0]['text'] == '断开'
                assert viewer.full_button.winfo_x()+viewer.full_button.winfo_width()+8 <= controls[0].winfo_x()
                left = sorted(controls, key=lambda c: c.winfo_x())
                assert left[0]['text'].startswith('画面') and left[-2:] == [viewer.full_button, controls[0]]
                assert (str(left[1]['state']) != 'disabled') == control
                assert (str(left[2]['state']) != 'disabled') == control
                assert any(c['text'] in ('快捷操作', '操作') for c in left) == control
                file_button, = [c for c in left if c['text'].startswith('文件')]
                assert file_button.instate(['disabled']) == (not control)
                for c in left:
                    if isinstance(c, (tk.Menubutton, ttk.Menubutton)):
                        assert isinstance(c.nametowidget(c['menu']), tk.Menu)
                assert viewer.canvas.itemcget(viewer.marker, 'state') == 'normal'
                bounds = viewer.bounds()
                viewer.diagnostics.set(True)
                viewer.window.update()
                assert viewer.metrics.winfo_ismapped() and viewer.bounds() == bounds
                assert viewer.metrics.winfo_x() >= 0 and viewer.metrics.winfo_y() >= 0, (
                    suffix, w, viewer.metrics.winfo_geometry(), bounds)
                if not suffix and control and w in (480, 1210):
                    render(viewer.window, f'viewer-{w}-metrics')
                viewer.diagnostics.set(False)
                viewer.window.update()
                assert not viewer.metrics.winfo_ismapped() and viewer.bounds() == bounds
                if not suffix and w in (480, 1210):
                    render(viewer.window, f"viewer-{w}-{'control' if control else 'view'}")
                viewer.full_button.configure(text='退出全屏')
            if control:
                action_layout(viewer, screen, suffix)
            viewer.close()


def check(scale, screen, suffix):
    with patch.object(tk.Tk, 'readprofile', lambda *_: None):
        root = tk.Tk()
    invisible(root)
    errors = []
    root.report_callback_exception = lambda _t, error, _tb: errors.append(error)
    root.tk.call('tk', 'scaling', scale * 4 / 3)
    try:
        with patch.object(tk, 'Toplevel', PrivateDialog), \
                patch.object(tk.Misc, 'focus_set'), \
                patch.object(tk.Misc, 'winfo_screenwidth', return_value=screen[0]), \
                patch.object(tk.Misc, 'winfo_screenheight', return_value=screen[1]), \
                patch.object(pc_ui, 'launch', side_effect=AssertionError('no worker')), \
                patch.object(pc_ui, 'Peer', side_effect=AssertionError('no peer')), \
                patch.object(pc_ui, 'WindowMessages'), \
                patch.object(pc_ui.pc_pairing, 'read_map', return_value={}) as book, \
                patch.object(pc_ui.pc_pairing, 'PcPairs') as pairs:
            width, height = host_ui.window_size(*screen, scale)
            theme = host_ui.Theme(root, min(scale, max(1, width/850), max(1, height/620), 1.25))
            assert root.handy_theme is theme
            hub = pc_ui.Hub(root, Path('synthetic-only'), [], search=False)
            hub.window.deiconify()
            root.update()
            assert hub.empty_hint.winfo_ismapped()
            assert hub.tile_button.instate(['disabled'])
            assert hub.rate.get() == 4096 and not hub.adapt.get()
            assert tuple(map(int, hub.rate_box['values'])) == ALLOWED_RATES
            assert hub.rate_box.instate(['readonly'])
            if not suffix:
                show(hub.window, 'hub-empty', screen)

            first = '192.0.2.22'
            second = '192.0.2.35'
            for ip, platform in ((first, 'windows'), (second, 'macos')):
                hub.viewers[ip] = SimpleNamespace(interactive=ip==first, desktop=SimpleNamespace(
                    receiver=SimpleNamespace(platform=platform)))
            book.return_value = {'192.0.2.41': {}}
            hub.nearby = [first, second, '192.0.2.50']
            hub.refresh()
            root.update()
            assert not hub.empty_hint.winfo_ismapped() and not hub.tile_button.instate(['disabled'])
            hub.devices.selection_set(hub.devices.get_children()[1])
            root.update()
            assert hub.address.get() == second and hub.connect_button['text'] == '切换到桌面'
            with patch.object(hub, 'start') as action:
                assert hub.devices.bind('<Return>')
                hub._open_selected(None)
                action.assert_called_once_with('desktop')
            hub.address.set('192.0.2.50')
            root.update()
            assert not hub.devices.selection()
            hub.note.set('已连接到 192.0.2.22，可继续添加电脑。')
            show(hub.window, 'hub'+suffix, screen, 2)
            assert hub.entry.winfo_width() > theme.u(210)
            hub.recover_button.configure(text='重新授权并连接')
            hub.recover_button.pack(side='left', padx=(6, 0))
            hub.note.set('对方未授权此桌面。请确认已开启共享，点击「重新授权并连接」后在两端核对。')
            hub.window.geometry('%dx%d' % hub.window.minsize())
            validate(hub.window, screen)
            hub._clear_offer()
            hub.nearby = ['192.0.2.' + str(i) for i in range(100,180)]
            hub.refresh()
            root.update()
            assert hub.devices.yview()[1] < 1.
            hub.devices.yview_moveto(1)
            root.update()
            assert hub.devices.yview()[0] > 0 and hub.devices.yview()[1] == 1.
            hub.nearby.clear()
            book.return_value.clear()
            hub.window.geometry(f'{width}x{height}')
            hub.refresh()
            root.update()
            assert hub.devices.yview() == (0., 1.), (hub.devices.yview(), hub.devices.winfo_geometry())

            roots = (FileRoot('transfer', '传输目录', True), FileRoot('V', '资料盘', True))
            path = Location('V', ('项目', '设计评审'))
            page = FilePage(path, roots, [('参考素材', None), ('演示文档.pdf', 1929409),
                                         ('标志草案.svg', 1850), ('配色表.txt', 288)], False, True)
            hub.files(first, page)
            files = hub.transfers[first]
            files.items.selection_set(('file1','file2'))
            root.update()
            assert files.selected_names() == ['演示文档.pdf', '标志草案.svg']
            files.add_btn.invoke()
            assert len(files.queued) == 2
            files.stage_upload((Path('更新说明.md'),))
            assert not files.upload_btn.instate(['disabled']) and not files.download_btn.instate(['disabled'])
            show(files.window, 'hub-files'+suffix, screen, 2)
            files.window.geometry('%dx%d' % files.window.minsize())
            files.source.set('本地上传文件' * 25 + '.md')
            files.receipt.set('系统已确认目标文件名，' + '示例文件' * 22 + '.md')
            files.download_btn.configure(text='下载所选 (100)…')
            files.queue_btn.configure(text='下载清单 (9999)')
            validate(files.window, screen)
            files.display(FilePage(path, (FileRoot('V','资料盘', False),), [('工作区', None)], False, False))
            validate(files.window, screen)
            assert files.upload_btn.instate(['disabled']) and '只读' in files.note.get()
            files.close()
            assert not hub.transfers

            pairs.return_value.devices.return_value = {
                'a'*64: dict(name='书房电脑', view=True, control=True, files=True, clipboard=False),
                'b'*64: dict(name='设计室 Mac', view=True, control=False, files=False, clipboard=False)}
            pc_ui.trusted_pcs(root, Path('synthetic-only'))
            trusted, = [w for w in root.winfo_children() if isinstance(w, PrivateDialog) and w is not hub.window]
            show(trusted, 'hub-trusted'+suffix, screen, 2)
            tree, = [w for w in widgets(trusted) if isinstance(w, ttk.Treeview)]
            tree.selection_set('a'*64)
            edit, = [w for w in widgets(trusted) if isinstance(w, ttk.Button) and w['text']=='修改权限']
            if suffix:
                pairs.return_value.devices.return_value['a'*64]['name'] = '工作室'*21
            edit.invoke()
            dialog, = [w for w in trusted.winfo_children() if isinstance(w, PrivateDialog)]
            assert dialog.grabbed
            show(dialog, 'hub-permissions'+suffix, screen)
            dialog.destroy()
            pairs.return_value.update_access.assert_not_called()
            pairs.return_value.remove.assert_not_called()
            trusted.destroy()
            hub.viewers.clear()
            session_layout(hub, screen, suffix)
            hub.close()
            assert not errors, errors
    finally:
        root.destroy()


if __name__ == '__main__':
    check(1, (1920,1080), '')
    check(1.25, (1536,864), '-125')
    check(1.5, (1280,720), '-150')
    check(1.5, (800,650), '-compact')
