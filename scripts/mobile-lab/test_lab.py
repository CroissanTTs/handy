"""Offline checks for the timing and evidence rules. No simulator or host."""
import unittest

from measures import LinkClock, percentile, report, validate, packet_window, live_background


class Measurements(unittest.TestCase):
    def test_windows_fixture_requires_the_two_exact_pointer_positions_per_click(self):
        from windows_link import validate_events
        events = []
        for button in (1, 3, 1):
            events.append(dict(type='text', text='Handy 端侧合成校验'))
            for down in (True, False):
                events += [dict(type='move_abs', x=32, y=32), dict(type='button', button=button, down=down)]
        validate_events(events)
        for sequence in [events[:-1], events + [events[-1]], events[:5] + events[:5] + events[10:]]:
            with self.assertRaises(ValueError):
                validate_events(sequence)
        for i in range(len(events)):
            with self.subTest(i=i), self.assertRaises(ValueError):
                validate_events(events[:i] + [dict(type='text', text='stale')] + events[i+1:])

    def test_loopback_proof_never_resolves_a_mismatched_or_ambiguous_review(self):
        import asyncio
        import hashlib
        from pathlib import Path
        import tempfile
        from unittest.mock import Mock
        from windows_clock import match_pair
        pair = Mock()
        pair.decide.return_value = True
        receiver = Mock(host='127.0.0.1', pc_pairs=pair, mobile_clipboard=None, fps=60, pc_split=True)
        endpoint = receiver, None, None, [], [], None, None
        item = dict(id='sample', address='127.0.0.1', check='synthetic')
        with tempfile.TemporaryDirectory() as tmp:
            proof = Path(tmp)/'proof'
            proof.write_bytes(hashlib.sha256(b'one|synthetic').digest())
            for rows in [[dict(item, address='example.invalid')], [dict(item, check='wrong')], [item, item]]:
                pair.reviews.return_value = rows
                with self.assertRaises(ValueError):
                    asyncio.run(match_pair(endpoint, Mock(returncode=None), 'one', proof))
            pair.reviews.return_value = [item]
            with self.assertRaises(ValueError):
                asyncio.run(match_pair(endpoint, Mock(returncode=None), 'old', proof))
            for i in (3, 4):
                endpoint[i].append('early')
                with self.assertRaises(ValueError):
                    asyncio.run(match_pair(endpoint, Mock(returncode=None), 'one', proof))
                endpoint[i].clear()
            pair.decide.assert_not_called()
            asyncio.run(match_pair(endpoint, Mock(returncode=None), 'one', proof))
            pair.decide.assert_called_once_with('sample', True)

    def test_windows_clock_keeps_pc_ack_and_decode_distinct(self):
        from measures import windows_clock
        packets = [[5, 40, 'V'], [7, 600, 'F'], [10, 1200, 'F'], [23, 900, 'F'], [23.5, 600, 'F']]
        data = dict(split=True, times=[5.1, 7.1, 10.1, 23.1, 23.6])
        feedback = [[5.2, 50], [7.2, 12], [10.3, 17], [23.2, 90]]
        down, up = [(7.1, 2000)], [(10.3, 120)]

        def measure(**changes):
            args = dict(hz=60, packets=packets, feedback=feedback, client=data, down=down, up=up, peak=2)
            return windows_clock(**dict(args, **changes))

        row = measure()
        self.assertEqual((row['pixels_s'], row['decoded_s'], row['ack_s']), (.125, .125, .125))
        self.assertEqual(row['ack_ms'], [12, 17])
        self.assertEqual(row['media_kB_s'], .113)
        self.assertEqual(row['scene'], 'source60')
        self.assertEqual(measure(hz=30)['scene'], 'coding')
        self.assertEqual(measure(feedback=feedback[:2])['ack_s'], .062)
        for wrong in [dict(hz=45), dict(peak=0), dict(down=[]), dict(up=[]),
                      dict(client=dict(data, split=False)), dict(client=dict(data, times=[4, 9, 24])),
                      dict(client=dict(data, times=[5.1, 7.1, 10.1])), dict(packets=packets[:3]),
                      dict(feedback=[]), dict(feedback=[[8, -1]]), dict(feedback=[[9, float('nan')]]),
                      dict(feedback=[[9, 1], [8, 3]]), dict(feedback=[[9, 1], [float('nan'), 1]]),
                      dict(packets=[packets[0], [7, 24, 'F'], *packets[2:]]),
                      dict(packets=[packets[0], [7, 98, 'H'], *packets[2:]])]:
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                measure(**wrong)

    def test_hidden_link_requires_the_same_saved_host_and_correct_visible_replies(self):
        from hidden import check_evidence
        host = dict(reviews=1, pairs=1, streams=3, texts=3, clicks=3, incorrect=0, ack=[[1, 5]])
        client = dict(case='phone', runtime='hidden-catalyst', split=True, pinned=True, resumed=True,
                      sizes=[[402, 778], [750, 382]], colors=[2, 0, 0, 0, 1, 1, 0])
        client['platform'] = 'macos'
        check_evidence('phone', host, client, 7)
        check_evidence('phone', host, dict(client, platform='windows'), 7, platform='windows')
        with self.assertRaises(ValueError):
            check_evidence('phone', host, client, 7, platform='windows')
        check_evidence('pad', host, dict(client, case='pad', sizes=[[834, 1153], [1210, 777]]), 7)
        for changes in (dict(reviews=2), dict(pairs=2), dict(streams=2), dict(texts=4),
                        dict(clicks=2), dict(incorrect=1), dict(ack=[])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check_evidence('phone', dict(host, **changes), client, 7)
        for changes in (dict(case='pad'), dict(runtime='simulator'), dict(colors=[2, 0, 1]),
                        dict(split=False), dict(pinned=False), dict(resumed=False),
                        dict(sizes=[[402, 778], [402, 778]])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                check_evidence('phone', host, dict(client, **changes), 7)
        with self.assertRaises(ValueError):
            check_evidence('phone', host, client, 6)

    def test_window_separates_negotiation_decode_and_two_outside_masks(self):
        from measures import region_window
        packets = [[10, 3000, 'V'], [12, 200, 'F'], [18, 128, 'V'], [19, 400, 'H'],
                   [21, 380, 'H'], [25, 140, 'V'], [26, 88, 'F']]
        box = [832, 320, 704, 448]
        host = dict(packets=packets, source_hz=30, fps_limit=30, reviews=1, pairs=1, texts=1, streams=1,
                    incorrect=0, fallback=False, peak=2, skipped=0, clicks=0, repairs=2,
                    times=[[19, 1, 3], [21, 1, 2]], ack=[[19.2, 30], [21.3, 32]],
                    headers=[[1, 1], [2, 1], [3, 2, *box], [4, 3, *box], [5, 3, *box], [6, 2, *box], [7, 1]])
        sample = dict(inside=0, margin=0, outside=0)
        client = dict(split=True, view=False, times=[t+.125 for t, _, _ in packets],
                      decode=[[n, .1*n] for n in range(1, 8)], before=dict(sequence=2, **sample),
                      live=dict(sequence=5, inside=150, margin=127, outside=0), last=dict(sequence=7, **sample))
        def calculate(mode='both'):
            return region_window('window', mode, False, host, client, [(19, 450)], [(20, 70)])

        row = calculate()
        self.assertEqual((row['H3'], row['V2'], row['H1']), (2, 2, 0))
        self.assertEqual((row['outside_aligned'], row['outside_material']), (0, 127))
        self.assertEqual(row['decoded_s'], .333)
        self.assertEqual(row['ack_ms'], [30, 32])
        self.assertEqual(row['decode_ms'], [.4, .5])
        for mode in ('host', 'sink', 'off'):
            with self.assertRaises(ValueError):
                calculate(mode)
        for obj, key, wrong in [(host, 'texts', 0), (client, 'view', True), (client['live'], 'sequence', 7),
                                (host['headers'][4], 3, 319), (client['decode'][2], 0, 4),
                                (client['live'], 'outside', 1), (client['live'], 'inside', 0)]:
            saved, obj[key] = obj[key], wrong
            with self.assertRaises(ValueError, msg=str(key)):
                calculate()
            obj[key] = saved
        client['view'], host['texts'] = True, 0
        old = dict(host, headers=[[n, 1] for n in range(1, 8)])
        legacy = region_window('window', 'host', True, old, client, [(19, 450)], [(20, 70)])
        self.assertEqual((legacy['H1'], legacy['H3'], legacy['V2']), (2, 0, 0))

    def test_headless_clock_turns_measured_delays_into_half_open_aggregates(self):
        from measures import headless_window
        packets = [[10.0, 5120, 'V'], [11.8, 99, 'F'], [12.0, 100, 'F'], [13.2, 120, 'F'],
                   [14.0, 130, 'F'], [14.5, 130, 'F']]
        host = dict(packets=packets, source_hz=60, fps_limit=30, reviews=1, pairs=1, texts=1, streams=1,
                    incorrect=0, fallback=False, peak=1, skipped=1, clicks=0,
                    times=[[11.79, 1, 3], [11.99, 2, 5], [12.4, 4, 7], [13.9, 2, 4], [14.0, 50, 1]],
                    sleeps=[[11.9, 30, 10], [12, 25, 4], [13, 26, 9], [14.0, 10, 80]],
                    ack=[[12.1, 6], [13.3, 8]])
        client = dict(split=True, times=[10.01, 12.01, 13.22, 14.1])
        report = headless_window('source60', host, client, begin=2, end=4)
        self.assertEqual(report['pixels_s'], 1)
        self.assertEqual(report['decoded_s'], 1)
        self.assertEqual(report['capture_ms'], [2, 4])
        self.assertEqual(report['encode_ms'], [4, 7])
        self.assertEqual(report['wake_late_ms'], [4, 9])
        self.assertEqual(report['late_over_sixth'], 1)
        self.assertEqual(report['work_over_period'], 0)
        self.assertEqual(report['ack_ms'], [6, 8])
        self.assertNotIn('accepted_s', report)
        for bad in [dict(fps_limit=60), dict(source_hz=30), dict(sleeps=[]), dict(ack=[]),
                    dict(times=[[12, -2, 3]]), dict(sleeps=[[12, 15, float('nan')]]),
                    dict(incorrect=1), dict(texts=0), dict(streams=2), dict(fallback=True),
                    dict(packets=packets[:4])]:
            with self.subTest(values=bad), self.assertRaises(ValueError):
                headless_window('source60', dict(host, **bad), client, begin=2, end=4)
        for bad in [dict(split=False), dict(times=[10.01, 13]), dict(times=[10, 12, 11, 15])]:
            with self.subTest(values=bad), self.assertRaises(ValueError):
                headless_window('source60', host, dict(client, **bad), begin=2, end=4)
        for scene in ('coding', 'trial60', 'link'):
            with self.subTest(scene=scene), self.assertRaises(ValueError):
                headless_window(scene, host, client, begin=2, end=4)

    def test_display_link_counts_unique_layer_contents_not_ticks_or_callbacks(self):
        from measures import layer_window
        # Sequence 1 was already visible at the start, 3 was coalesced, 5
        # reached the layer exactly at the excluded end of the window.
        times = [1, 2.01, 2.02, 2.04, 2.08]
        samples = [[1.99, 1], [2, 1], [2.02, 2], [2.04, 2], [2.06, 4], [2.08, 4], [2.1, 5]]
        row = layer_window(times, [1, 2, 3, 4, 5], samples, 2, 2.1)
        self.assertEqual(row['ticks_s'], 50)
        self.assertEqual(row['distinct_s'], 20)
        self.assertEqual(row['matched_percent'], 100)
        self.assertEqual(row['to_layer_ms'], [10, 20])

    def test_layer_coverage_never_substitutes_acceptance_for_missing_content(self):
        from measures import layer_window
        samples = [[1.95, 1], [2, -1], [2.05, 1], [2.1, 2]]
        row = layer_window([1, 2.07], [1, 2], samples, 2, 2.1)
        self.assertEqual(row['matched_percent'], 50)
        self.assertIsNone(row['distinct_s'])
        self.assertIsNone(row['to_layer_ms'])

    def test_layer_requires_a_known_baseline_immediately_before_the_window(self):
        from measures import layer_window
        # Without the last pre-window tick we cannot tell if the first image
        # in the interval was already on the layer.
        before = [[1.94, 1], [1.98, -1]]
        samples = [*before, [2, 2], [2.05, 2], [2.1, 2]]
        row = layer_window([1, 1.99], [1, 2], samples, 2, 2.1)
        self.assertEqual(row['matched_percent'], 100)
        self.assertFalse(row['baseline_known'])
        self.assertIsNone(row['distinct_s'])
        self.assertIsNone(row['to_layer_ms'])

    def test_layer_timeline_rejects_truncation_reordering_and_unknown_images(self):
        from measures import layer_window
        with self.assertRaises(ValueError):
            layer_window([1, 2.01], [1, 2], [[1.99, 1], [2, 1], [2.02, 1]], 2, 2.1)
        for part in [[[2, 2], [2.04, 1]], [[2, 4], [2.02, 1]],
                     [[2, 1], [2.02, 2], [2.04, 1]], [[2, 1], [2.02, 2], [2.02, 2]],
                     [[2, 1], [float('nan'), 1]], [[2, 1], [2.04, 2.5]]]:
            with self.subTest(samples=part), self.assertRaises(ValueError):
                layer_window([1, 2.01], [1, 2], [[1.99, 1], *part, [2.10, 2]], 2, 2.1)

    def test_high_refresh_keeps_the_product_limit_distinct_from_the_experiment(self):
        from run import CASES
        host = dict(pairs=1, reviews=1, streams=1, texts=1, clicks=0, incorrect=0,
                    source_hz=60, fps_limit=30)
        client = dict(split=True, dictionary=True, echo_ms=[], arrive_ms=[], resumed=False,
                      viewport_pt=[[844, 355]], device='phone')
        for name, cap in [('source60', 30), ('trial60', 60)]:
            self.assertEqual(CASES[name], (18.5, 2, 18))
            measured = dict(host, fps_limit=cap)
            validate(name, 'phone', measured, client)
            missing = measured.copy()
            del missing['fps_limit']
            for stale in [dict(measured, source_hz=30), dict(measured, fps_limit=90-cap), missing, {}]:
                with self.assertRaises(ValueError):
                    validate(name, 'phone', stale, client)
        with self.assertRaises(ValueError):
            validate('coding', 'phone', host, client)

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
        host = dict(pairs=1, reviews=1, streams=2, texts=2, clicks=2, incorrect=0, source_hz=30, fps_limit=30)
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
        host = dict(pairs=1, reviews=1, streams=1, texts=1, clicks=81, incorrect=0, source_hz=30, fps_limit=30)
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


class RegionComparison(unittest.TestCase):
    def test_motion_probe_checks_each_region_and_distinguishes_full_fallback(self):
        from region import verify_moving
        for fallback in (True, False):
            count = 6 if fallback else 9
            result = dict(base_errors=0, repaired_errors=0, regional=count, standard_rejected=count,
                          full_after_motion=9-count, outside=[0]*count,
                          changed_inside=[230400]*count, repair_packets=7)
            verify_moving(result, fallback)
            for invalid in [dict(standard_rejected=0), dict(full_after_motion=0 if fallback else 3),
                            dict(outside=[]), dict(outside=[0]*(count-1)+[1]), dict(regional=count-1),
                            dict(changed_inside=[230400]*(count-1)+[0]), dict(repair_packets=0),
                            dict(base_errors=1), dict(repaired_errors=1)]:
                with self.assertRaises(ValueError):
                    verify_moving({**result, **invalid}, fallback)

    def test_offline_probe_requires_each_mask_and_the_final_repair(self):
        from region import verify
        report = dict(base_errors=0, repaired_errors=0, standard_rejected=9, repair_packets=1,
                      changed_inside=[230000] * 9,
                      H3=[[80000, 0, 0] for _ in range(8)], V2=[81000, 0, 0])
        verify(report)
        for change in [dict(base_errors=1), dict(repaired_errors=1), dict(standard_rejected=8),
                       dict(H3=report['H3'][:-1]), dict(H3=[[42, 1, 0]] * 8), dict(repair_packets=0),
                       dict(changed_inside=[0] * 9), dict(changed_inside=[230401] * 9),
                       dict(changed_inside=[1] * 8),
                       dict(V2=[84993, 0, 0]), dict(V2=[0, 0, 1]), dict(V2=[0, 0])]:
            with self.assertRaises(ValueError):
                verify({**report, **change})


class SimulatorSelection(unittest.TestCase):
    def test_alternate_host_reuses_art_and_refuses_ambiguous_directories(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import build
        import run
        with tempfile.TemporaryDirectory() as tmp, patch.object(build, 'ROOT', Path(tmp).resolve()):
            first = build.ROOT/'.tmp/mobile-lab-first'
            second = build.ROOT/'.tmp/mobile-lab-second'
            for root in (first, second):
                root.mkdir(mode=0o700, parents=True)
                (root/'scene.json').write_text('{"source": 30}')
                for name in ('host', 'host60'):
                    (root/name).touch(mode=0o700)
            choose = run.measurement_host
            self.assertEqual(choose(first, 'source60', None), first/'host')
            self.assertEqual(choose(first, 'trial60', second), second/'host60')
            self.assertEqual(choose(first, 'link', second), second/'host')
            for scene, root in [('install', second), ('dispose', second), ('weak', first)]:
                with self.assertRaises(ValueError):
                    choose(first, scene, root)
            (second/'device').touch()
            with self.assertRaises(ValueError):
                choose(first, 'coding', second)
            (second/'device').unlink()
            (second/'host60').unlink()
            (second/'host60').symlink_to(first/'host60')
            with self.assertRaises(ValueError):
                choose(first, 'trial60', second)
            (second/'scene.json').write_text('{"source": 60}')
            with self.assertRaises(ValueError):
                choose(first, 'coding', second)

    def test_new_device_refuses_an_unrelated_active_simulator(self):
        from unittest.mock import patch
        from pathlib import Path
        import json, tempfile, run
        with tempfile.TemporaryDirectory() as tmp:
            unrelated = {"name": "Other project", "state": "Booted"}
            reply = json.dumps({"devices": {"runtime": [unrelated]}})
            with patch.object(run, "sim", return_value=reply) as child:
                with self.assertRaises(RuntimeError):
                    run.new(Path(tmp), "pad")
                child.assert_called_once_with("list", "devices", "--json")

    def test_windows_peer_can_only_use_the_single_running_owned_simulator(self):
        from unittest.mock import patch
        from pathlib import Path
        from uuid import uuid4
        import json, tempfile, run
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            identifier = str(uuid4()).upper()
            (folder / "device").write_text(json.dumps({"id": identifier, "kind": "pad"}))
            own = dict(name=run.label(folder, "pad"), udid=identifier, state="Booted",
                       deviceTypeIdentifier=run.device_type("pad"))
            for devices in [[dict(own, name="another device")], [dict(own, state="Shutdown")],
                            [dict(own, deviceTypeIdentifier=run.device_type("phone"))],
                            [own, dict(own, name="other", udid=str(uuid4()).upper())]]:
                with patch.object(run, "sim", return_value=json.dumps({"devices": {run.RUNTIME: devices}})):
                    with self.assertRaises((ValueError, RuntimeError)):
                        run.active_peer(folder)
            with patch.object(run, "sim", return_value=json.dumps({"devices": {run.RUNTIME: [own]}})):
                self.assertEqual(run.active_peer(folder), (identifier, "pad"))

    def test_reused_lab_is_idle_while_another_simulator_is_starting(self):
        from pathlib import Path
        from unittest.mock import patch
        from uuid import uuid4
        import json, tempfile, run
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            identifier = str(uuid4()).upper()
            (folder / "device").write_text(json.dumps({"id": identifier, "kind": "pad"}))
            own = dict(name=run.label(folder, "pad"), udid=identifier, state="Booted",
                       deviceTypeIdentifier=run.device_type("pad"))
            other = dict(udid=str(uuid4()).upper(), state="Booting")
            reply = json.dumps({"devices": {run.RUNTIME: [own], "other runtime": [other]}})
            for action in ("boot", "install", "link"):
                with self.subTest(action=action), patch.object(run, "sim", return_value=reply) as child:
                    with self.assertRaisesRegex(RuntimeError, "another simulator"):
                        run.run(folder, "pad", action)
                    self.assertTrue(all(call.args == ("list", "devices", "--json")
                                        for call in child.call_args_list))
            # Disposing the lab must stay possible without touching the other device.
            with patch.object(run, "sim", return_value=reply) as child, patch("builtins.print"):
                run.run(folder, "pad", "dispose")
                self.assertEqual([call.args for call in child.call_args_list], [
                    ("list", "devices", "--json"), ("shutdown", identifier), ("delete", identifier)])
                self.assertFalse((folder / "device").exists())


if __name__ == "__main__":
    unittest.main()
