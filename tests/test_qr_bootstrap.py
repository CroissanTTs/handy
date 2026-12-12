from types import SimpleNamespace

from windows.host import Companion


def test_first_launch_never_renders_unpinned_qr(tmp_path, monkeypatch):
    import qrcode
    def forbidden(*args, **kwargs):
        raise AssertionError('QR must wait for the host certificate')
    monkeypatch.setattr(qrcode, 'make', forbidden)
    app = Companion.__new__(Companion)
    states = []
    app.runtime = SimpleNamespace(data=tmp_path)
    app.address = SimpleNamespace(get=lambda: '192.0.2.20')
    app.qr_label = SimpleNamespace(configure=lambda **kwargs: states.append(kwargs))
    app.status = SimpleNamespace(set=lambda value: None)
    app.update_qr()
    assert states[-1]['image'] == ''
    assert (tmp_path/'connection.json').exists()


def test_address_edit_removes_previous_qr_and_rejects_invalid_copy(tmp_path):
    app = Companion.__new__(Companion)
    states, clipboard, messages = [], [], []
    app.runtime = SimpleNamespace(data=tmp_path)
    app.qr_image = object()
    app.address = SimpleNamespace(get=lambda: 'https://wrong')
    app.qr_label = SimpleNamespace(configure=lambda **kwargs: states.append(kwargs))
    app.status = SimpleNamespace(set=messages.append)
    app.root = SimpleNamespace(clipboard_clear=clipboard.clear, clipboard_append=clipboard.append)

    app.address_edited()
    assert app.qr_image is None and states[-1]['image'] == ''
    app.update_qr()
    assert states[-1]['image'] == '' and '无法生成二维码' in messages[-1]
    app.copy_address()
    assert not clipboard
    app.address.get = lambda: ' 192.0.2.20 '
    app.copy_address()
    assert clipboard == ['192.0.2.20']
