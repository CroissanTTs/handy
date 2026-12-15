"""Home window contract. No Tk interpreter, listener, tray or real devices."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from windows.host import Companion


def test_windows_build_name_matches_the_package():
    from scripts.package_windows import BUILD
    from windows.host_ui import BUILD as display_build
    assert display_build == BUILD


@pytest.mark.parametrize('scale', (1.0, 1.25, 1.5))
@pytest.mark.parametrize('screen', ((800, 650), (1280, 720), (1536, 864), (1920, 1080)))
def test_home_fits_the_screen_before_the_first_resize(scale, screen):
    from windows.host_ui import window_size
    width, height = window_size(*screen, scale)
    assert 740 <= width <= screen[0] - 16
    assert 530 <= height <= screen[1] - 72
    if screen[0] >= 1536:
        assert width >= 920 and height >= 680


def pending(item):
    app = Companion.__new__(Companion)
    app.requests = Mock()
    app.requests.current.return_value = 0
    app.pending = [item]
    app.working = app.approval_prompt = app.closed = app.closing = False
    app.allow_request, app.reject_request = Mock(), Mock()
    app.show_approval_prompt, app.status = Mock(), Mock()
    return app


def test_old_or_invalid_requests_can_only_be_rejected():
    app = pending(dict(id='old', legacy=True))
    app.pair()
    app.show_approval_prompt.assert_not_called()
    app.allow_request.assert_not_called()
    app.cancel_pairing()
    app.reject_request.assert_called_once_with('old')


@pytest.mark.parametrize('item', (dict(id='phone', expires=10**11),
                                   dict(id='pc-test', check='ABCD 1000 2222', expires=10**11)))
def test_manually_reopening_an_approval_requires_review(item):
    app = pending(item)
    app.pair()
    app.allow_request.assert_not_called()
    app.show_approval_prompt.assert_called_once_with(item)
    assert app.approval_prompt


def test_prompt_cannot_authorize_a_different_or_expired_request():
    app = pending(dict(id='phone'))
    app.approval_prompt = True
    app.approval_id = 'phone'
    app.approval_expires = 1
    app.respond_to_request('another', True)
    assert app.approval_prompt
    app.allow_request.assert_not_called()
    app.reject_request.assert_not_called()
    app.respond_to_request('phone', True)
    assert not app.approval_prompt
    app.allow_request.assert_not_called()
    app.reject_request.assert_called_once_with('phone')


def test_busy_or_already_reviewing_cannot_stack_a_second_prompt():
    app = pending(dict(id='pc-test', check='1234 5678 9000', expires=10**11))
    app.working = True
    app.pair()
    app.working, app.approval_prompt = False, True
    app.pair()
    app.show_approval_prompt.assert_not_called()
    app.allow_request.assert_not_called()


def test_stopping_removes_pending_approvals_before_shutdown_finishes():
    app = pending(dict(id='phone'))
    app.home, app.runtime = Mock(), Mock()
    app.background, app.update_requests = Mock(), Mock()
    app.approval_prompt = True
    app.stop()
    assert not app.approval_prompt
    app.update_requests.assert_called_once_with([])
    assert app.background.call_args.kwargs['force'] is True


def test_standalone_pc_displays_the_same_build_and_keeps_seven_minute_limit():
    from windows import host_ui, pc_share
    assert pc_share.BUILD == host_ui.VERSION
    assert pc_share.DURATION == 420


def test_standalone_pc_rejects_mistaken_endpoints():
    from windows.pc_share import endpoints
    addresses = '100.64.0.1', '100.64.0.2'
    assert endpoints(*addresses) == addresses
    for target in ('', '192.0.2.1', addresses[0]):
        with pytest.raises(ValueError):
            endpoints(addresses[0], target)


def test_standalone_pc_review_still_requires_a_live_request_and_reading_time(monkeypatch):
    from windows import pc_share
    app = pc_share.Share.__new__(pc_share.Share)
    app.server, app.review = Mock(), 'pc-example'
    app.deadline, app.delay = 420.0, 1.8
    app.controls, app.code = Mock(), Mock()
    for now in (1.7, 420.0):
        monkeypatch.setattr(pc_share.time, 'monotonic', lambda: now)
        app.decide(True)
    app.server.pc_pairs.decide.assert_not_called()
    monkeypatch.setattr(pc_share.time, 'monotonic', lambda: 1.8)
    app.decide(True)
    app.server.pc_pairs.decide.assert_called_once_with('pc-example', True)
    assert app.review is None


def test_rendered_code_uses_only_the_selected_address_and_pinned_certificate(tmp_path, monkeypatch):
    import hashlib
    from urllib.parse import parse_qs, urlsplit
    import qrcode

    app = Companion.__new__(Companion)
    app.home = Mock()
    app.address = SimpleNamespace(get=lambda: '192.0.2.53')
    app.runtime = SimpleNamespace(data=tmp_path)
    (tmp_path / 'credentials').mkdir()
    (tmp_path / 'credentials/cert.pem').write_text('fixture')
    certificate = b'only this public certificate'
    monkeypatch.setattr('windows.host.ssl.PEM_cert_to_DER_cert', lambda _: certificate)
    make = Mock()
    monkeypatch.setattr(qrcode, 'make', make)
    app.update_qr()
    query = parse_qs(urlsplit(make.call_args.args[0]).query)
    assert query == dict(host=['192.0.2.53'], port=['47989'], fp=[hashlib.sha256(certificate).hexdigest()])
    app.home.paint_qr.assert_called_once_with()
