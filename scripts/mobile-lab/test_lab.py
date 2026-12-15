"""Offline checks for the timing and evidence rules. No simulator or host."""
import unittest

from measures import LinkClock, percentile, report, validate, packet_window, live_background


class Measurements(unittest.TestCase):
    def test_full_video_uses_the_published_two_to_ten_second_interval(self):
        from measures import full_video_window
        packets = [(100, 500, 'V'), (102, 800, 'H'), (109.5, 900, 'H'), (110, 1200, 'H'),
                   (119, 1400, 'H')]
        row = full_video_window(packets, [(102, 4000), (110, 8000)], [(105, 160)],
                                [102.1, 110, 119], [(102.3, 4), (110, 85)])
        self.assertEqual(row['window'], [2, 10])
        self.assertEqual((row['pixels_s'], row['accepted_s'], row['ack_s']), (.25, .125, .125))
        self.assertEqual((row['down_kB_s'], row['up_kB_s'], row['ack_ms']), (.5, .02, [4, 4]))
        with self.assertRaises(ValueError):
            full_video_window(packets, [(102, 4000)], [], [102.1, 119], [(110, 85)])

    def test_serialization_shared_by_both_channels(self):
        line = LinkClock(4, 10000)
        # At 10 Mbit/s, 1250 bytes take one millisecond plus 2 ms one-way.
        self.assertAlmostEqual(line.due(1250, 90), 90.003)
        self.assertAlmostEqual(line.due(1250, 90), 90.004)
        self.assertAlmostEqual(line.due(1250, 91), 91.003)
        self.assertAlmostEqual(LinkClock(180, 1600).due(200, 1), 1.091)
        self.assertAlmostEqual(LinkClock(4, 0).due(1250, 1), 1.002)
        for rtt, kbps in [(-1, 10), (1, -1), (1501, 0), (0, 50001)]:
            with self.assertRaises(ValueError):
                LinkClock(rtt, kbps)

    def test_windows_and_pixels_not_heartbeat_or_pointer(self):
        packets = [[100, 2500, "V"], [102, 24, "F"], [102.2, 1000, "F"],
                   [102.5, 1200, "H"], [103, 1000, "V"]]
        self.assertEqual(packet_window(packets, 2, 3),
                         dict(pixels_s=2.0, media_kB_s=2.224, video=1, cursor=1, max_gap_ms=500.0))
        with self.assertRaises(ValueError):
            packet_window(packets, 3, 3)
        self.assertEqual(percentile(range(1, 82), .95), 77)
        self.assertIsNone(percentile([], .5))

    def test_traffic_includes_both_streams_in_half_open_window(self):
        packets = [[10, 2000, "V"], [12, 512, "F"], [13, 512, "F"], [14, 512, "F"]]
        row = report(packets, [(11, 50), (12, 1000), (12.01, 500), (14, 99)], [(12, 60)],
                     [10, 12.2, 13.4, 14.2], 2, 4)
        self.assertEqual([row[k] for k in ('pixels_s', 'accepted_s', 'down_kB_s', 'up_kB_s')],
                         [1, 1, .75, .03])
        with self.assertRaises(ValueError):
            report(packets[:-1], [], [], [], 2, 4)

    def test_live_background_requires_received_in_window_video(self):
        packets = [[100, 1000, 'V'], [110, 64, 'F'], [112, 3000, 'H'], [115, 64, 'H']]
        app = {'liveSeq': 3, 'liveImage': '1'*64, 'sequences': [1, 2, 3, 4]}
        self.assertTrue(live_background(packets, app, '1'*64))
        self.assertFalse(live_background(packets, app, '2'*64))
        for bad in [{'liveSeq': i} for i in (0, 1, 2, 4, 5)] + [
                {'liveImage': 'x'}, {'sequences': [1, 2, 4]}]:
            with self.assertRaises(ValueError):
                live_background(packets, {**app, **bad}, '1'*64)

    def test_link_requires_two_paints_and_both_orientations(self):
        host = dict(pairs=1, reviews=1, streams=2, texts=2, clicks=2, incorrect=0)
        app = dict(split=True, dictionary=True, device='pad', echo_ms=[63.1, 70], arrive_ms=[51, 50],
                   resumed=True, recover_ms=1230, attempts=1, viewport_pt=[[834, 1150], [1150, 834]])
        validate('link', 'pad', host, app)
        for key, value in [('arrive_ms', [80, 60]), ('echo_ms', [63.1]),
                           ('viewport_pt', [[834, 1150], [834, 1150]]),
                           ('attempts', 0), ('recover_ms', 0), ('resumed', False)]:
            with self.assertRaises(ValueError):
                validate('link', 'pad', host, dict(app, **{key: value}))
        with self.assertRaises(ValueError):
            validate('link', 'pad', dict(host, reviews=2), app)

    def test_bad_wire_data_is_never_a_frame(self):
        for item in [[1, 45, 'Z'], [1, 4, 'H'], [1, 15, 'F'], [0, 30, 'H']]:
            with self.assertRaises(ValueError):
                packet_window([[.1, 1800, 'V'], item], 0, 2)

    def test_missing_or_nonmonotonic_samples_are_rejected(self):
        packets = [[10, 2000, 'V'], [11, 320, 'F'], [12, 256, 'F']]
        for times in [[10, 12, 11, 13], [10, 11], [10, float('nan')], []]:
            with self.assertRaises(ValueError):
                report(packets, [[11, 340]], [[11, 60]], times, 0, 2)

    def test_incomplete_or_misleading_evidence_is_rejected(self):
        host = dict(pairs=1, reviews=1, streams=1, texts=1, clicks=81, incorrect=0)
        client = dict(split=True, dictionary=True, echo_ms=[15.0]*81, arrive_ms=[10.0]*81, resumed=False,
                      viewport_pt=[[844, 355]], device='phone')
        validate('echo', 'phone', host, client)
        for key, value in [('pairs', 2), ('streams', 0), ('incorrect', 1), ('clicks', 80), ('texts', 0)]:
            with self.assertRaises(ValueError):
                validate('echo', 'phone', dict(host, **{key: value}), client)
        for key, value in [('device', 'pad'), ('split', False), ('dictionary', False), ('echo_ms', []),
                           ('echo_ms', [float("nan")]*81)]:
            with self.assertRaises(ValueError):
                validate('echo', 'phone', host, dict(client, **{key: value}))
        with self.assertRaises(ValueError):
            validate('link', 'phone', host, client)


if __name__ == "__main__":
    unittest.main()
