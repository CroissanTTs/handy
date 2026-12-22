"""A-069: a video estimate never publishes partial tiles or changes the predictor."""
from contextlib import closing
from hashlib import sha256
from unittest.mock import patch
import random

import pytest
from PIL import Image

from tests.test_pc_motion_probe import pc
from tests.test_office_delta import Decoder
from windows.office_delta import FrameChange, TILE, TileEncoder
from windows.office_video import H264Encoder


def scene(seed, size=(643, 363)):
    return Image.frombytes("RGB", size, random.Random(seed).randbytes(size[0] * size[1] * 3))


def test_expensive_analysis_stops_compressing_after_the_actual_threshold(monkeypatch):
    initial, film = scene(1, (1280, 720)), scene(2, (1280, 720))
    encoder = pc()
    try:
        monkeypatch.setattr(H264Encoder, "encode", lambda _, image: sha256(image.tobytes()).digest())
        encoder.encode(Image.new("RGB", film.size), now=0)
        assert encoder.encode(initial, now=.1)[0][0] == b'H'
        analysis = encoder._cost_tiles
        analysis._patch(film, (0, 0, TILE, TILE))
        assert encoder._large_png_cost(film, FrameChange(initial, film)) == 0
        expected = encoder._copy_tiles(analysis)
        expected.encode(film, change=FrameChange(expected.previous, film))
        original = Image.Image.save
        with patch.object(Image.Image, "save", autospec=True, side_effect=original) as compress:
            packets = encoder.encode(film, now=.75)
        assert len(packets) == 1 and packets[0][0] == b'H'
        assert packets[0][1].endswith(sha256(film.tobytes()).digest())
        assert compress.call_count <= 4
        assert list(analysis.cache.items()) == list(expected.cache.items())
        assert encoder.previous is analysis.previous
    finally:
        encoder.close()


@pytest.mark.parametrize("kind", ["dense", "palette", "repeat", "mixed", "edge", "cache"])
def test_saturated_measure_preserves_exact_cost_below_cap_and_cache_order_above(kind):
    old = scene(7)
    new = scene(8, old.size)
    exact, probe = TileEncoder(), TileEncoder()
    if kind in ("palette", "repeat"):
        new = Image.new("RGB", old.size, "#619140")
        if kind == "repeat":
            block = scene(4, (64, 64))
            for y in range(0, new.height, TILE):
                for x in range(0, new.width, TILE):
                    new.paste(block, (x, y))
    if kind == "mixed":
        new.paste(old.crop((0, 0, 512, 320)))
    if kind == "edge":
        new = old.copy()
        new.putpixel((642, 362), (231, 132, 116))
        new.putpixel((0, 0), (12, 64, 96))
    for enc in (exact, probe):
        enc.previous = old
        enc.dictionary = True
        if kind == "cache":
            for y in range(0, new.height, TILE):
                for x in range(0, new.width, TILE):
                    enc._patch(new, (x, y, min(x + TILE, new.width), min(y + TILE, new.height)), compact=True)
        else:
            enc._patch(new, (0, 0, TILE, TILE), compact=True)
    change = FrameChange(old, new)
    size = sum(map(len, exact.encode(new, change=change)))
    assert probe.video_tile_cost(new, change) == min(32768, size)
    for name in ("cache", "patterns", "sources", "destinations"):
        assert getattr(probe, name) == getattr(exact, name)
    assert list(probe.cache.items()) == list(exact.cache.items())


@pytest.mark.parametrize("cached", [False, True])
def test_first_movie_after_a_preview_does_not_build_a_whole_screen_of_throwaway_png(monkeypatch, cached):
    encoder = pc()
    film = scene(37, (1280, 720))
    film.paste((12, 12, 12), (0, 0, TILE, TILE))
    try:
        monkeypatch.setattr(H264Encoder, 'encode', lambda _, image: sha256(image.tobytes()).digest())
        assert encoder.encode(Image.new("RGB", film.size), now=0)[0][0] == b'V'
        assert encoder.lossy and not encoder.video_encoder
        probe = encoder._cost_tiles
        if cached:
            probe._patch(film, (0, 0, TILE, TILE))
        assert encoder._large_png_cost(film, FrameChange(encoder.previous, film)) < 128000
        original = Image.Image.save
        with patch.object(Image.Image, "save", autospec=True, side_effect=original) as save:
            packets = encoder.encode(film, now=.1)
        assert len(packets) == 1 and packets[0][0] == b'H' and packets[0][1][1] & 1
        assert save.call_count <= 25
    finally:
        encoder.close()


@pytest.mark.parametrize("count", [4, 5, 6, 7, 9, 10, 11, 12])
def test_private_probe_counts_all_headers_before_cutoff(count):
    size = (704, 384)
    old = Image.new("RGB", size, "black")
    image = old.copy()
    image.paste(scene(87, (min(count, 11) * 64, 64)))
    if count == 12:
        image.paste(scene(89, (64, 64)), (0, 64))
    image.putpixel((703, 383), (127, 127, 127))
    change = FrameChange(old, image)
    exact, probe = TileEncoder(), TileEncoder()
    exact.previous = probe.previous = old
    chunks = exact.encode(image, change=change)
    if count >= 6:
        assert len(chunks) >= 2
    assert probe.video_tile_cost(image, change, 128000) == min(128000, sum(map(len, chunks)))


@pytest.mark.parametrize("fail_at", [0, 1, 2])
def test_capped_analysis_matches_complete_tiling_even_on_avc_failure(monkeypatch, fail_at):
    size = (704, 386)
    old = Image.new("RGB", size, "#7d7b7a")
    first, second = scene(44, size), scene(45, size)
    # A flat overlay weakens the sample below the initial video threshold.
    # Repeating the second overlay also exercises a cached probe in video.
    first.paste((1, 1, 1), (0, 0, TILE, TILE))
    second.paste((9, 9, 9), (0, 0, TILE, TILE))
    fail = (None, first, second)[fail_at]

    def h264(_, image):
        if image is fail:
            raise ValueError("synthetic encoder failure")
        return sha256(image.tobytes()).digest()

    def complete(tiles, image, change, limit):
        return sum(map(len, tiles.encode(image, change=change)))

    monkeypatch.setattr(H264Encoder, "encode", h264)
    with closing(pc()) as original, closing(pc()) as candidate:
        for when, picture in ((0, old), (.10, first), (.78, second)):
            if picture is second and not original.video_failed:
                for enc in (original, candidate):
                    enc._cost_tiles._patch(second, (0, 0, TILE, TILE))
            with patch.object(TileEncoder, "video_tile_cost", complete):
                expected = original.encode(picture, now=when)
            result = candidate.encode(picture, now=when)
            assert result == expected
            assert original.diagnostics() == candidate.diagnostics()
            assert list(original._cost_tiles.cache.items()) == list(candidate._cost_tiles.cache.items())
            if picture is fail:
                assert candidate.video_failed and all(k == b"F" for k, _ in result)
                assert Decoder().apply([body for _, body in result]).tobytes() == picture.tobytes()
            elif picture is not old and not original.video_failed:
                assert result[0][0] == b"H"
        assert candidate.video_failed is bool(fail_at)


def test_saturated_cache_replacement_remains_exact_with_a_colliding_lookup(monkeypatch):
    old = Image.new("RGB", (640, 384), "black")
    new = scene(11, old.size)
    exact, probe = TileEncoder(), TileEncoder()
    exact.previous = probe.previous = old
    change = FrameChange(old, new)
    lookup = TileEncoder._lookup

    def collide(self, image, box):
        tile, raw, key, _ = lookup(self, image, box)
        if box[1] >= 64:
            key = (64, 64, b"one slot")
        return tile, raw, key, self.cache.get(key)

    monkeypatch.setattr(TileEncoder, "_lookup", collide)
    for tiles in (exact, probe):
        tiles._patch(old, (0, 64, TILE, TILE * 2), compact=True)
    exact.encode(new, change=change)
    assert probe.video_tile_cost(new, change) == 32768
    assert list(exact.cache.items()) == list(probe.cache.items())
    assert exact.sources == probe.sources and exact.destinations == probe.destinations
    last = (576, 320, 640, 384)
    different = (512, 320, 576, 384)
    assert probe._patch(new, last, references_only=True) is not None
    assert probe._patch(new, different, references_only=True) is None


@pytest.mark.parametrize("path", ["legacy", "mobile", "lower_rate", "small", "lossless", "scroll"])
def test_private_probe_stays_out_of_other_canvases_and_scroll_copies(monkeypatch, path):
    def unexpected(*args, **kwargs):
        pytest.fail("PC video cost probe must not intercept " + path)

    monkeypatch.setattr(TileEncoder, "video_tile_cost", unexpected)
    monkeypatch.setattr(H264Encoder, "encode", lambda _, image: sha256(image.tobytes()).digest())
    with closing(pc(rate=2048 if path == "lower_rate" else 4096)) as enc:
        if path == "legacy":
            enc.pc_cadence = enc.dict_tiles = False
        if path == "mobile":
            enc.pc_tiles = enc.pc_cadence = False
            enc.mobile_tiles = True
        size = 704, 448
        before = scene(41, size) if path == "scroll" else Image.new("RGB", size, "white")
        assert enc.encode(before, now=0)[0][0] == b'V'
        after = scene(42, size)
        after.paste((7, 70, 2), (0, 0, TILE, TILE))
        if path == "small":
            after = before.copy()
            after.putpixel((81, 23), (31, 32, 33))
        elif path == "scroll":
            after.paste(before.crop((0, 80, 704, 448)), (0, 0))
            assert FrameChange(before, after).scroll is not None
        elif path == "lossless":
            assert enc.encode(before, now=.60)[0][0] == b'F'
            assert not enc.lossy
        enc.encode(after, now=.75)
