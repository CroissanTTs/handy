"""Headless checks for the receiver lab. No sampling thresholds or Tk windows."""

import unittest
from types import SimpleNamespace
from PIL import ImageChops
from windows.pc_desktop import Decoder
from tests.pc_receiver_fixture import Frame, deliveries, gradient, motion, read_mark, video_due, video_plane
from tests.pc_receiver_replay import Receiver, echo, send_action, stages


class FixtureTests(unittest.TestCase):
    def test_clocked_pattern_and_mark(self):
        due = [video_due(i) for i in range(71)]
        self.assertEqual(due[0], 0.0)
        self.assertEqual(due[31], 31 * 0.225)
        self.assertLess(due[-1], 16)
        self.assertTrue(all(b > a for a, b in zip(due, due[1:])))
        image = video_plane(gradient(), 137, 71)
        self.assertEqual(read_mark(image), 71)
        x, y = 86, 114
        sx, sy = (x - 137) % 240, (y - 137 // 3) % 135
        self.assertEqual(
            image.getpixel((8 * x + 7, 8 * y)), ((5 * sx + sy) & 255, (4 * sy + sx) & 255, (sx + sy) & 255)
        )

    def test_delivery_includes_headers_and_serialization(self):
        frames = [Frame(i, 0.0, 0, b"H", (b"x" * 995,)) for i in (1, 2)]
        a, b = [t for t, _ in deliveries(frames, 10_000)]
        self.assertAlmostEqual(a, 0.0028)
        self.assertAlmostEqual(b, 0.0036)

    def test_copy_replay_and_exact_reverse(self):
        from tests.pc_receiver_fixture import document, write_mark

        for name, step in (("scroll", 32), ("fine", 4)):
            scene = motion(name)
            decoder = Decoder(source_platform="macos")
            for frame in scene.frames:
                value, image, _ = decoder.decode(frame.kind, frame.chunks[0])
                self.assertEqual(read_mark(image), frame.mark)
                self.assertEqual(value, frame.seq)
                if frame.mark in (1, 24, 25, 48):
                    expected = document(min(frame.mark, 48 - frame.mark) * step)
                    write_mark(expected, frame.mark)
                    self.assertIsNone(ImageChops.difference(expected, image).getbbox())

    def test_window_bytes_and_peak_exclude_the_warm_up(self):
        from tests.pc_receiver_replay import byte_counts

        rows = [
            dict(frame=Frame(i + 1, t, 0, b"H", (b"x" * (n - 5),)), due=t)
            for i, (t, n) in enumerate([(-0.1, 6000), (0, 300), (0.8, 400), (1.0, 500), (2.0, 1000)])
        ]
        self.assertEqual(byte_counts(rows, 2), (1200, 900))

    def test_queue_preserves_input_edges(self):
        desk = Receiver({})
        for name, values in (("scroll", [120, -120]), ("fine", [-10, 10]), ("space", [39, 37])):
            for value in values:
                send_action(desk, name, value)
        self.assertFalse(desk._held)

    def test_p95_is_one_matched_observation(self):
        actions = [(video_due(i), 120) for i in range(71)]
        scene = SimpleNamespace(name="video", actions=actions, frames=[])
        rows = []
        for i, (at, _) in enumerate(actions, 1):
            frame = Frame(2 * i, at + 0.008, i, b"F", ())
            scene.frames.append(frame)
            t = at + 0.012
            row = dict(
                observed=i,
                changed=True,
                frame=frame,
                due=t,
                received=t,
                start=t + 0.001,
                decoded=t + 0.002,
                queued=t + 0.003,
                gate=0.001,
                take=t + 0.004,
                draw=t + 0.004 + i * 0.001,
                idle=t + 0.005 + i * 0.001,
                ack=t + 0.006 + i * 0.001,
            )
            rows.extend((row, dict(row, changed=False)))
        result = echo(scene, rows, [at for at, _ in actions], 0.0)
        self.assertEqual(
            (
                result["matched"],
                result["rank"],
                result["tail_input"],
                result["tail_sequence"],
                result["model_to_hidden_upload_ms"],
            ),
            (71, 68, 68, 136, 84.0),
        )
        self.assertEqual(result["tail_parts_ms"]["hidden_upload"], 68.0)
        delayed = [at for at, _ in actions]
        delayed[0] += 0.010
        late = echo(scene, rows, delayed, 0.0)
        self.assertEqual(late["late_dispatches"], 1)
        self.assertNotIn("dispatch_to_hidden_upload_ms", late)
        with self.assertRaises(ValueError):
            stages(dict(rows[0], ack=-1))
        with self.assertRaises(ValueError):
            echo(scene, rows[:-2], [at for at, _ in actions], 0.0)


if __name__ == "__main__":
    unittest.main()
