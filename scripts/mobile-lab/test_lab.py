"""Offline checks for the timing and evidence rules. No simulator or host."""
import unittest

from measures import LinkClock, percentile, report, validate, packet_window, live_background


class Measurements(unittest.TestCase):
    def test_app_switch_is_bound_to_the_same_simulator_and_process(self):
        import asyncio
        from pathlib import Path
        import tempfile
        from unittest.mock import AsyncMock, Mock, patch
        from run import BUNDLE, return_from_simulator_app

        def launched(message):
            return Mock(returncode=0, communicate=AsyncMock(return_value=(message.encode(), None)))

        original = BUNDLE + ': 123'
        with tempfile.TemporaryDirectory() as tmp, patch('run.active_peer') as peer, \
                patch('run.asyncio.create_subprocess_exec') as spawn, patch('run.asyncio.sleep'):
            folder = Path(tmp)
            (folder/'away').touch()
            def exercise():
                asyncio.run(return_from_simulator_app(folder, 'private', folder, original))

            peer.return_value = ('other',)
            with self.assertRaisesRegex(RuntimeError, 'Simulator changed'):
                exercise()
            spawn.assert_not_called()
            peer.side_effect = [('private',), ('other',)]
            spawn.side_effect = [launched('settings')]
            with self.assertRaisesRegex(RuntimeError, 'Simulator changed'):
                exercise()
            self.assertEqual(spawn.call_count, 1)
            peer.side_effect = None
            peer.return_value = ('private',)
            spawn.side_effect = [launched('settings'), launched(BUNDLE + ': 124')]
            with self.assertRaisesRegex(RuntimeError, 'relaunched'):
                exercise()
            spawn.side_effect = [launched('settings'), launched(original)]
            exercise()
            self.assertEqual([c.args[3:] for c in spawn.call_args_list[-2:]],
                             [('private', 'com.apple.Preferences'), ('private', BUNDLE)])

    def test_cancelled_suspension_resumes_only_its_own_test_child(self):
        import asyncio
        import signal
        from unittest.mock import Mock, call, patch
        from hidden import suspend_client
        client = Mock(returncode=None)
        marker = Mock()
        with patch('hidden.asyncio.sleep', side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(suspend_client(client, marker, 17))
        self.assertEqual(client.send_signal.call_args_list, [call(signal.SIGSTOP), call(signal.SIGCONT)])
        marker.touch.assert_not_called()
        client.reset_mock()
        client.returncode = 0
        with self.assertRaises(RuntimeError):
            asyncio.run(suspend_client(client, marker, 5))
        client.send_signal.assert_not_called()

    def test_simulator_return_needs_a_new_picture_and_a_single_media_pause(self):
        from run import app_return_report, run
        host = dict(pauses=1, resumes=1, paused_samples=0)
        app = dict(app_return=[10, 25.2, 25.32], accepted=[9, 25.3, 27],
                   sequences=[8, 9, 1], layers=[[25.24, 8], [25.33, 9], [27.01, 1]])
        self.assertEqual(app_return_report(host, app), dict(away_ms=15200, picture_ms=100,
                                                            input_ms=120, layer_ms=130))
        for change in [dict(pauses=0), dict(pauses=2), dict(resumes=0), dict(paused_samples=1)]:
            with self.assertRaises(ValueError):
                app_return_report(dict(host, **change), app)
        for change in [dict(app_return=[10, 10.2, 10.3]), dict(app_return=[10, 25.2, 25.25]),
                       dict(app_return=[10, float('nan'), 26]), dict(accepted=[9, 14, 25.3]),
                       dict(sequences=[8, 8, 1]), dict(layers=[[25.32, 8], [27.01, 1]]),
                       dict(layers=[[25.21, 9]]), dict(layers=[])]:
            with self.assertRaises(ValueError):
                app_return_report(host, dict(app, **change))
        for case in ('new', 'window', 'dispose', 'full60'):
            with self.assertRaises(ValueError):
                run(None, 'phone', case, app_return=True)

    def test_synthetic_periodic_idr_is_independent_of_wire_reset_and_header_bytes(self):
        from measures import synthetic_idr
        # A reset starts a new canvas. Later IDRs may reuse that same canvas.
        for version, offset in enumerate((19, 23, 27, 31), start=1):
            for start in (b'\0\0\1', b'\0\0\0\1'):
                samples = start + b'\x67sps' + start + b'\x68pps' + start
                for reset in (0, 1):
                    for header in (0x65, 0x45, 0x41):
                        body = samples + bytes([header]) + b'picture'
                        packet = bytes([version, 2 | reset]) + b'\0\0\1\x65' + bytes(offset - 10)
                        packet += len(body).to_bytes(4, 'big') + body
                        self.assertEqual(synthetic_idr(packet), header != 0x41)
                        with self.assertRaises(ValueError):
                            synthetic_idr(packet[:-1])

    def test_video_stalls_join_the_same_decoded_pairs_and_exclude_window_edges(self):
        from measures import video_gap_pairs
        frames = [(8, 2.01, 0.9), (9, 2.05, 1.1), (10, 2.09, 0.8), (11, 2.105, 0.6)]
        sent = {n: {'sent': t, 'size': n * 100} for n, t in
                [(8, 1.980), (9, 1.997), (10, 2.038), (11, 2.057)]}
        rx = {8: 2.009, 9: 2.049, 10: 2.089, 11: 2.104}
        sent[9]['idr'] = True
        sent[11]['idr'] = True
        report = video_gap_pairs(frames, sent, rx)
        self.assertEqual((report['idr'], report['idr_over_30ms']), (2, 1))
        self.assertEqual(report['over_30ms'], 2)
        self.assertEqual(report['also_sent_over_30ms'], 1)
        self.assertEqual(report['also_received_over_30ms'], 2)
        self.assertEqual(report['longest_after_regular_send'],
                         dict(send_ms=17, receive_ms=40, complete_ms=40, work_ms=1.1, bytes=900))
        self.assertNotIn('also_received_over_30ms', video_gap_pairs(frames, sent))
        self.assertIsNone(video_gap_pairs(frames[1:], sent)['longest_after_regular_send'])
        self.assertEqual(video_gap_pairs(frames[:1], sent)['over_30ms'], 0)

    def test_color_study_does_not_change_the_shipping_decoder_or_its_raster_pool(self):
        from build import CORE, with_color_study
        path = CORE / 'PCVideo.swift'
        original = path.read_text()
        altered = with_color_study(original)
        self.assertEqual(path.read_text(), original)
        self.assertNotIn('StudyOutput', original)
        before = lambda body: body.split('final class PCVideoDecoder {', 1)[0]
        self.assertEqual(before(altered), before(original))
        self.assertIn('output: StudyOutput = StudyOutput(.reference)', altered)
        self.assertEqual(altered.count('output.format'), 2)
        self.assertEqual(altered.count('output.planes'), 1)
        self.assertEqual(altered.count('self.output.flags'), 1)
        self.assertEqual(altered.count('output.image(surface.pixels, fallback: rgb)'), 1)
        # A changed decoder must fail at generation, before an alternate
        # can accidentally be timed as the production path.
        for line in set(original.splitlines()) - set(altered.splitlines()):
            with self.subTest(line=line):
                for broken in (original.replace(line, ''), original + '\n' + line):
                    with self.assertRaises(ValueError):
                        with_color_study(broken)

    def test_video_peaks_include_setup_separately_and_ignore_the_tail(self):
        from measures import video_peaks
        # The burst straddles two aligned buckets. Exactly one second
        # between transfers means they cannot share a half-open window.
        lane = [(0, 800_000), (2, 100_000), (2.875, 300_000),
                (3, 400_000), (4, 1), (18, 1_000_000)]
        self.assertEqual(video_peaks(lane, 2, 18), (700, 800))
        self.assertEqual(video_peaks(lane[:-1], 2, 18), (700, 800))
        self.assertEqual(video_peaks([(1.9, 700_000), (2, 100_500)], 2, 18),
                         (100.5, 800.5))

    def test_video_peaks_require_measurements_in_the_window(self):
        from measures import video_peaks
        for lane in ([], [(1, 3)], [(2.3, 8)], [(0, 1), (2, 3), (1, 4)],
                     [(1, 3), (2, -1)], [(1, 5), (float('nan'), 2), (3, 8)]):
            with self.subTest(lane=lane), self.assertRaises(ValueError):
                video_peaks(lane, 2, 18)

    def test_controller_preference_only_allowed_for_a_continuous_motion_scene(self):
        from measures import controller_limit
        from run import run
        self.assertIsNone(controller_limit('new', None))
        for scene in ('full60', 'scroll60', 'drag60'):
            for name, rate in (('auto', 0), ('30', 30), ('60', 60)):
                self.assertEqual(controller_limit(scene, name), rate)
        for scene, name, skip in [('new', 'auto', False), ('link', '30', False), ('full60', '60', True),
                                  ('full60', '120', False), ('coding', '60', False)]:
            with self.subTest(scene=scene), self.assertRaises(ValueError):
                run(None, 'pad', scene, refresh=name, drop_one=skip)

    def test_only_the_thirty_frame_controller_can_request_eager_comparison(self):
        from measures import controller_limit
        self.assertEqual(controller_limit('full60', '30', eager=True), 30)
        for rate in (None, 'auto', '60'):
            with self.assertRaises(ValueError):
                controller_limit('full60', rate, eager=True)

    def test_receiver_usage_requires_matched_controller_callbacks(self):
        from measures import receiver_usage
        callbacks = {1: 12, 3: 14, 5: 18, 8: 30, 9: 31}
        samples = [[3, 1000, 400, 10, 40, 23], [8, 5000, 4000400, 3010, 1040, 223]]
        self.assertEqual(receiver_usage(callbacks, samples),
                         dict(callbacks=2, seconds=16, cpu_ms=4, instructions=3000, cycles=1000,
                              p_cycles_percent=20, process_mj=4, mj_per_callback=2))
        missing = [[3, 1000, 0, 10, 40, 23], [8, 5000, 0, 3010, 1040, 223]]
        self.assertNotIn('process_mj', receiver_usage(callbacks, missing))
        for bad in ([], samples[:1], samples[::-1], [*samples, samples[1]],
                    [samples[0], [9, *samples[1][1:]]], [[1, *samples[0][1:]], samples[1]],
                    [samples[0], [8, 999, 4000400, 3010, 1040, 223]],
                    [samples[0], [8, 5000, 4000400, 3010, 1040, 1024]],
                    [samples[0], [8, True, 4000400, 3010, 1040, 223]]):
            with self.assertRaises(ValueError):
                receiver_usage(callbacks, bad)

    def test_sender_usage_matches_real_video_writes(self):
        from measures import sender_usage
        packets = [[t, 10, kind] for t, kind in zip([12, 14, 16, 18, 30, 31], "VHHFHH")]
        samples = [[2, 1000, 400, 10, 40, 23], [5, 5000, 4000400, 3010, 1040, 223]]
        self.assertEqual(sender_usage(packets, samples, [2, 3, 5, 6], False),
                         dict(writes=3, video_frames=2, pooled_frames=2, copy_video=False,
                              seconds=16, cpu_ms=4, instructions=3000, cycles=1000,
                              p_cycles_percent=20, process_mj=4, mj_per_write=1.3333))
        self.assertEqual(sender_usage(packets, samples, [], True)['pooled_frames'], 0)
        for invalid in (None, [1], [4], [5, 3], [3, 3], [0], [7], [True], [3.0]):
            with self.assertRaises(ValueError):
                sender_usage(packets, samples, invalid, False)
        for flag in (True, 0, None):
            with self.assertRaises(ValueError):
                sender_usage(packets, samples, [3], flag)
        with self.assertRaises(ValueError):
            sender_usage(packets, [[1, *samples[0][1:]], samples[1]], [], False)

    def test_copy_control_is_limited_to_smooth_sender_trials(self):
        from clock_loop import measure
        import asyncio
        for scene, refresh, skip in [('coding', '60', False), ('full60', '30', False),
                                     ('full60', None, True), ('scroll60', None, False)]:
            with self.assertRaises(ValueError):
                asyncio.run(measure(None, None, scene, refresh=refresh, drop_one=skip, copy_video=True))

    def test_ordinary_tile_comparison_only_gates_one_narrow_scroll_guard(self):
        from build import with_tile_switch
        gate = 'if !earlyEdit, !recentVideo, regions.count >= 12,'
        self.assertEqual(with_tile_switch("A\n" + gate + "\nB"),
                         "A\nif !LabVideo.ordinaryTiles, " + gate[3:] + "\nB")
        for invalid in ["", gate + gate]:
            with self.assertRaises(ValueError):
                with_tile_switch(invalid)

    def test_offset_comparison_disables_only_the_previous_displacement(self):
        from build import with_offset_switch
        token = "let hint = committedScroll.flatMap"
        result = with_offset_switch("A " + token + " { } B")
        self.assertEqual(result, "A let hint = (LabVideo.freshOffset ? nil : committedScroll).flatMap { } B")
        for invalid in ["", token + token]:
            with self.assertRaises(ValueError):
                with_offset_switch(invalid)

    def test_language_summary_requires_both_orders_and_identical_reference_frames(self):
        from column_result import compare
        control = dict(width=1366, height=768, pitch=5504, samples=120, warmup=12, decoded=132,
                       scroll=120, reused_offsets=100, exposed_rows=900, full_height=False, stride=True,
                       source='scroll60', pixels='a' * 64, stream='b' * 64, wire_bytes_including_warmup=127180)
        batches = []
        for order in ['abba', 'baab', 'baab', 'abba']:
            batches.append([dict(control, column_calls=140, language='swift' if c == 'a' else 'rust',
                                 mJ=3 if i in (0, 3) else 2, cpu_ms=1 if c == 'a' else 0.75, p95_ms=1.5,
                                 million_instructions=7, performance_core_share=0.9)
                            for i, c in enumerate(order)])
        result = compare(control, batches)
        self.assertEqual(result['cpu_ms']['rust_change_pct'], -25)
        self.assertEqual(result['mJ']['rust_change_pct'], 0)
        self.assertEqual(result['mJ']['swift'], 2.5)
        self.assertEqual(result['mJ']['batch_change_pct'][1], 50)
        for bad in [batches[:3], [batches[0]] * 4, [batches[0][1:]] + batches[1:]]:
            with self.assertRaises(ValueError):
                compare(control, bad)
        for key, value in [('language', 'rust'), ('column_calls', 0), ('column_calls', 141),
                           ('decoded', 131), ('reused_offsets', 0), ('pixels', 'f' * 64),
                           ('width', 1370), ('mJ', 0), ('cpu_ms', float('nan')),
                           ('performance_core_share', 1.1), ('full_height', True)]:
            first = [dict(batches[0][0], **{key: value})] + batches[0][1:]
            with self.assertRaises(ValueError, msg=key):
                compare(control, [first] + batches[1:])
        with self.assertRaises(ValueError):
            compare(dict(control, stream='e' * 64), batches)

    def test_language_switch_only_wraps_the_current_column_scan_in_an_isolated_copy(self):
        from build import CORE, with_column_switch
        original = CORE / 'MacFrameEncoder.swift'
        source = original.read_text()
        start = '        private func changedColumns(from base: Bitmap, rows: Range<Int>? = nil) -> Range<Int> {'
        end = '            return min(left, right)..<right'
        altered = with_column_switch(source)
        self.assertEqual(source, original.read_text())
        self.assertNotIn('LabColumns', source)
        before, after = source.split(start)
        self.assertTrue(altered.startswith(before + start))
        self.assertTrue(altered.endswith(after))
        self.assertEqual(altered.count('LabColumns.chooseRust()'), 1)
        self.assertEqual(altered.count('LabColumns.scan('), 1)
        self.assertIn('withExtendedLifetime((self, base))', altered)
        self.assertIn('pixels, base.pixels, width, height, rowBytes, base.rowBytes, rows', altered)
        for invalid in ['', altered, source + source, source.replace(start, ''),
                        source.replace(end, ''), source.replace('} else if right == 0 {', '} else {')]:
            with self.assertRaises(ValueError):
                with_column_switch(invalid)

    def test_scroll_scan_control_keeps_the_verified_offset_and_checks_the_switch_once(self):
        from build import CORE, with_scan_switch
        source = (CORE / 'MacFrameEncoder.swift').read_text()
        current = 'let rows = scroll.exposedRows ?? (0..<height)'
        patch = 'let source = inside && moved.contains(y) ? y + scroll.offset : y'
        result = with_scan_switch(source)
        self.assertNotIn('LabVideo.fullHeight', source)
        self.assertEqual(result.count('LabVideo.fullHeight'), 1)
        self.assertEqual(result.count(current), 1)
        self.assertEqual(result.count(patch), 2)
        old = result.split('func fullHeightResiduals(', 1)[1].split('func tile(', 1)[0]
        self.assertIn('let rows = 0..<height', old)
        self.assertIn('if scroll.exposedRows != nil && inside && moved.contains(y) { continue }', old)
        method = result.split('func residuals(', 1)[1].split('func fullHeightResiduals(', 1)[0]
        self.assertLess(method.index('LabVideo.fullHeight'), method.index('for y in rows'))
        self.assertNotIn('continue }', method)
        for invalid in ['', result, source + source, source.replace(current, ''), source.replace(patch, '')]:
            with self.assertRaises(ValueError):
                with_scan_switch(invalid)

    def test_write_report_computes_both_orders_without_requiring_a_saving(self):
        from write_result import compare
        common = dict(source='scroll60', width=1366, height=768, pitch=5504, stride=True,
                      warmup=12, samples=120, decoded=33, scroll=30, video=0, unchanged=90,
                      stream='e' * 64, pixels='1' * 64, wire_bytes_including_warmup=8000,
                      ordinary_tiles=False, fresh_offset=False, reused_offsets=26, rescan=False,
                      lossless_updates=0, lossless_bytes=0, cpu_ms=2, p95_ms=3, million_instructions=5, performance_core_share=1)
        batches = [[dict(common, force_write=c == 'a', skipped_writes=0 if c == 'a' else 30,
                         mJ=2 if c == 'a' else energy) for c in order]
                   for order, energy in [('abba', 1), ('baab', 4)]]
        result = compare('write', batches)
        self.assertEqual(result['mJ']['batch_change_pct'], [-50, 100])
        self.assertEqual(result['mJ']['change_pct'], 25)
        self.assertEqual(result['skipped_writes'], 30)
        fallback = [[dict(r, scroll=26, reused_offsets=14, lossless_updates=4, lossless_bytes=904)
                     for r in group] for group in batches]
        self.assertEqual(compare('write', fallback)['skipped_writes'], 30)
        for changes in (dict(lossless_updates=3), dict(lossless_bytes=0), dict(scroll=25)):
            with self.assertRaises(ValueError):
                compare('write', [[dict(r, **changes) for r in group] for group in fallback])
        for bad in [batches[::-1], batches[:1], [batches[0]] * 2]:
            with self.assertRaises(ValueError):
                compare('write', bad)
        for key, value in [('pitch', 5464), ('decoded', 32), ('unchanged', 91), ('force_write', 1),
                           ('skipped_writes', 30), ('stream', 'd' * 64), ('source', 'full60'),
                           ('mJ', 0), ('p95_ms', float('inf')), ('performance_core_share', 1.1)]:
            damaged = [dict(batches[0][0], **{key: value})] + batches[0][1:]
            with self.assertRaises(ValueError, msg=key):
                compare('write', [damaged, batches[1]])
        # Invalid values repeated in every row must not become a valid control.
        for mode, key, value in [('blink', 'repair_packets', -1), ('write', 'pixels', 'x' * 64),
                                 ('write', 'pitch', 5400), ('write', 'samples', True)]:
            with self.assertRaises(ValueError, msg=key):
                compare(mode, [[dict(r, **{key: value}) for r in group] for group in batches])

    def test_write_report_checks_repairs_and_only_allows_hardware_bitstream_variation(self):
        from write_result import compare
        common = dict(source='scroll60', width=1366, height=768, pitch=5504, stride=True,
                      warmup=12, samples=120, decoded=68, scroll=0, video=0, unchanged=58,
                      stream='e' * 64, pixels='1' * 64, wire_bytes_including_warmup=8000,
                      ordinary_tiles=False, fresh_offset=False, reused_offsets=0, repair_packets=6,
                      cpu_ms=2, p95_ms=3, mJ=1, million_instructions=5, performance_core_share=0.5)
        batches = [[dict(common, force_write=c == 'a', skipped_writes=0 if c == 'a' else 64)
                    for c in order] for order in ('abba', 'baab')]
        self.assertEqual(compare('blink', batches)['skipped_writes'], 64)
        for group in batches:
            for row in group:
                row['repair_packets'] += 1
        with self.assertRaises(ValueError):
            compare('blink', batches)
        for group in batches:
            for row in group:
                del row['repair_packets']
                row.update(source='full60', video=120, decoded=132, unchanged=0, skipped_writes=0)
        batches[1][2]['stream'] = 'd' * 64
        self.assertFalse(compare('full60', batches)['same_stream'])
        batches[1][2]['pixels'] = '2' * 64
        with self.assertRaises(ValueError):
            compare('full60', batches)
        # At width 1440 the production scroll policy can send 8 of 120
        # continuous updates as ordinary tiles. All 132 samples must decode.
        for group in batches:
            for row in group:
                row.update(source='scroll60', width=1440, height=900, pitch=5760, video=0, scroll=112,
                           stream='e' * 64, pixels='1' * 64, reused_offsets=92)
        self.assertEqual(compare('scroll60', batches)['skipped_writes'], 0)
        batches[1][2]['scroll'] = 120
        with self.assertRaises(ValueError):
            compare('scroll60', batches)

    def test_capture_study_requires_native_input_and_never_disables_validation(self):
        from build import CORE, with_capture_switch
        original = (CORE / 'MacFrameEncoder.swift').read_text()
        result = with_capture_switch(original)
        self.assertEqual(result.replace('!LabVideo.requirePool, ', ''), original)
        self.assertEqual(result.count('LabVideo.requirePool'), 1)
        for invalid in ['', result, original + original, original.replace('Bitmap(borrowing:', 'Bitmap(drawing:')]:
            with self.assertRaises(ValueError):
                with_capture_switch(invalid)

    def test_padded_pool_study_bypasses_only_the_temporary_pool_request(self):
        from build import CORE, with_pool_switch
        source = (CORE / 'MacFrameEncoder.swift').read_text()
        alternate = with_pool_switch(source)
        self.assertEqual(alternate.replace('!LabVideo.forceCopy, ', ''), source)
        self.assertEqual(alternate.count('LabVideo.forceCopy'), 1)
        for invalid in ['', alternate, source + source, source.replace('makeFullSurface()', 'other()')]:
            with self.assertRaises(ValueError):
                with_pool_switch(invalid)

    def test_padded_pool_study_counts_owned_submissions_and_requires_consistent_decoded_edges(self):
        from write_result import compare
        common = dict(source='full60', width=1661, height=1080, pitch=6656, stride=True, force_write=False,
                      warmup=12, samples=120, decoded=132, scroll=0, video=120, unchanged=0, skipped_writes=0,
                      stream='a' * 64, pixels='e' * 64, wire_bytes_including_warmup=954321, captured=0,
                      ordinary_tiles=False, fresh_offset=False, reused_offsets=0, performance_core_share=0.5,
                      p95_ms=6.1, mJ=1, million_instructions=5, unmodified=True)
        batches = [[dict(common, force_copy=c == 'a', pooled=0 if c == 'a' else 120, cpu_ms=2 if c == 'a' else 1)
                    for c in order] for order in ('abba', 'baab')]
        batches[1][2]['stream'] = 'b' * 64
        report = compare('pool-full60', batches)
        self.assertEqual(report['cpu_ms'], dict(copy=2, pool=1, change_pct=-50, batch_change_pct=[-50, -50]))
        self.assertFalse(report['same_stream'])
        for key, wrong in [('pixels', 'b' * 64), ('unmodified', False), ('pooled', 119), ('captured', 1),
                           ('force_copy', True), ('pitch', 6644), ('force_write', True), ('wire_bytes_including_warmup', 100)]:
            altered = [[dict(r) for r in group] for group in batches]
            altered[0][1][key] = wrong
            with self.assertRaises(ValueError, msg=key):
                compare('pool-full60', altered)

    def test_capture_study_counts_all_hardware_submissions_and_checks_pixels(self):
        from write_result import compare
        common = dict(source='full60', width=1920, height=1080, pitch=7680, stride=True, force_write=False,
                      warmup=12, samples=120, decoded=132, scroll=0, video=120, unchanged=0, skipped_writes=0,
                      stream='e' * 64, pixels='1' * 64, wire_bytes_including_warmup=9000,
                      ordinary_tiles=False, fresh_offset=False, reused_offsets=0, performance_core_share=0.5,
                      p95_ms=6.1, mJ=1, million_instructions=5, unmodified=True)
        batches = [[dict(common, require_pool=c == 'a', captured=0 if c == 'a' else 120,
                         pooled=120 if c == 'a' else 0, cpu_ms=2 if c == 'a' else 1)
                    for c in order] for order in ('abba', 'baab')]
        batches[0][1]['stream'] = '2' * 64
        report = compare('capture-full60', batches)
        self.assertEqual(report['cpu_ms'], dict(pool=2, capture=1, change_pct=-50, batch_change_pct=[-50, -50]))
        self.assertFalse(report['same_stream'])
        for key, wrong in [('pixels', 'b' * 64), ('unmodified', False), ('pooled', 1), ('captured', 119),
                           ('require_pool', True), ('pitch', 8192), ('force_write', True), ('video', 119)]:
            row = batches[1][3]
            old, row[key] = row[key], wrong
            with self.assertRaises(ValueError, msg=key):
                compare('capture-full60', batches)
            row[key] = old
        for group in batches:
            for row in group:
                row['pitch'] = 8192
        with self.assertRaises(ValueError):
            compare('capture-full60', batches)

    def test_native_write_study_only_blocks_arming_and_counts_proven_duplicates(self):
        from build import CORE, with_write_switch
        source = (CORE / "MacFrameEncoder.swift").read_text()
        altered = with_write_switch(source)
        self.assertNotIn("LabVideo", source)
        self.assertEqual(altered.count("LabVideo.forceWrite"), 1)
        self.assertEqual(altered.count("!LabVideo.compareCanvasWrites, let reference = Bitmap(reading:"), 1)
        self.assertIn("LabVideo.forceWrite", altered.split("func rememberIdenticalSurface()", 1)[1])
        self.assertEqual(altered.count("skippedWrites += 1"), 1)
        self.assertIn("skippedWrites += 1", altered.split("case .unchanged:", 1)[1].split("case .copied", 1)[0])
        for invalid in ["", altered, source + source, source.replace("case .unchanged:", ""),
                        source.replace("changes: &nativeChanges", "")]:
            with self.assertRaises(ValueError):
                with_write_switch(invalid)

    def test_repeat_control_only_omits_verified_equivalence(self):
        from build import CORE, with_repeat_switch
        source = (CORE / "MacFrameEncoder.swift").read_text()
        label = "if !LabVideo.rescan { previousImage = picture.image }"
        result = with_repeat_switch(source)
        self.assertEqual(result.count(label), 1)
        self.assertEqual(result.replace(label, "previousImage = picture.image"), source)
        self.assertIn(label, result.split("func rememberIdenticalSurface()", 1)[1].split("scratch =", 1)[0])
        for invalid in ["", result, source + source]:
            with self.assertRaises(ValueError):
                with_repeat_switch(invalid)

    def test_canvas_comparison_does_not_change_offsets_or_region_checks(self):
        from build import with_canvas_switch
        token = 'if !freshImport, !changed, sx == dx, let next = scrolled('
        self.assertEqual(with_canvas_switch('before ' + token + 'after', 'LabVideo'),
                         'before if !LabVideo.inPlace, !freshImport, !changed, sx == dx, let next = scrolled(after')
        for invalid in ['', token + token]:
            with self.assertRaises(ValueError):
                with_canvas_switch(invalid, 'WindowSink')

    def test_capture_comparison_requires_only_the_requested_variable(self):
        from clock_loop import measure
        import asyncio
        for case in [dict(capture="1366x768", refresh=None), dict(capture="1366x768", refresh="30"),
                     dict(capture="1280x720", refresh="60", copy_video=True),
                     dict(capture="1280x720", refresh="60", ordinary_tiles=True, composite=True),
                     dict(capture="1x1", refresh="60"), dict(composite=True, refresh="60"),
                     dict(capture="1366x768", refresh="60", ordinary_tiles=True, fresh_offset=True),
                     dict(capture="1366x768", refresh="60", composite=True, fresh_offset=True),
                     dict(capture="1366x768", refresh="60", in_place=True, fresh_offset=True),
                     dict(in_place=True, refresh="60"),
                     dict(fresh_offset=True, refresh="60"), dict(ordinary_tiles=True, refresh="60")]:
            with self.assertRaises(ValueError):
                asyncio.run(measure(None, None, "scroll60", **case))
        with self.assertRaises(ValueError):
            asyncio.run(measure(None, None, "full60", capture="1366x768", refresh="60", ordinary_tiles=True))
        with self.assertRaises(ValueError):
            asyncio.run(measure(None, None, "drag60", capture="1920x1080", refresh="60", fresh_offset=True))
        with self.assertRaises(ValueError):
            asyncio.run(measure(None, None, "full60", capture="1920x1080", refresh="60", in_place=True))

    def test_capture_receipt_must_match_both_peers_and_the_selected_policy(self):
        from clock_loop import verify_capture
        receipt = dict(width=1366, height=768, pitch=5504, policy="native")
        host, client = dict(capture=receipt), dict(capture=[1366, 768])
        self.assertEqual(verify_capture(host, client, "1366x768", "native"), receipt)
        self.assertIsNone(verify_capture({}, {}, None, "native"))
        for a, b, size, policy in [
                (host, client, None, "native"), ({}, client, "1366x768", "native"),
                (host, {}, "1366x768", "native"), (host, client, "1366x768", "composite"),
                (host, client, "1366x768", "fresh"),
                (host, client, "1280x720", "native"), (host, dict(capture=[1366, 720]), "1366x768", "native"),
                (dict(capture={**receipt, "pitch": 1}), client, "1366x768", "native")]:
            with self.assertRaises(ValueError):
                verify_capture(a, b, size, policy)

    def test_hidden_video_layout_rejects_unmatched_or_unsafe_runs(self):
        import asyncio
        from clock_loop import measure, mobile_video_receipt
        for layout, view in (('phone', [750, 382]), ('pad', [1210, 777])):
            data = dict(hidden_mobile=layout, viewport_pt=view, refresh_limit=0, fallback=False)
            self.assertEqual(mobile_video_receipt(layout, data), view)
            for change in (dict(hidden_mobile='desktop'), dict(viewport_pt=view[::-1]), dict(fallback=True),
                           dict(refresh_limit=30), dict(refresh_limit=False), dict(fallback=None)):
                with self.assertRaises(ValueError):
                    mobile_video_receipt(layout, dict(data, **change))

        for options in [dict(hidden_mobile='phone'), dict(click_echo=True, hidden_mobile='pad', refresh='60'),
                        dict(cycle_keyboard=True, click_echo=True, refresh='auto'),
                        dict(click_echo=True, hidden_mobile='tablet', refresh='auto'),
                        dict(click_echo=True, refresh='60', capture='1280x720'),
                        dict(click_echo=True, refresh='auto', copy_video=True), dict(click_echo=True),
                        dict(click_echo=True, refresh='auto', scene='drag60')]:
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, 'Click echo|hidden'):
                asyncio.run(measure(None, None, **dict({'scene': 'full60'}, **options)))

    def test_keyboard_gaps_are_classified_by_the_transition_that_started_the_interval(self):
        from measures import keyboard_windows
        actions = [1 + i*.393 for i in range(40)]
        frames = [i*.01 for i in range(1800) if not 0.99 < i*.01 < 1.06]
        result = keyboard_windows(actions, frames)
        self.assertEqual(result['open']['peak_ms'], 70)
        self.assertEqual(result['open']['over_40ms'], 1)
        for step in ('bar', 'collapse', 'expand', 'close'):
            self.assertEqual(result[step]['peak_ms'], 10)
        for missing in (actions[:-1], list(reversed(actions)), [0, *actions[1:]], [*actions[:-1], 18],
                        [float('nan'), *actions[1:]], [1.3, *actions[1:]]):
            with self.assertRaises(ValueError):
                keyboard_windows(missing, frames)

    def test_hidden_keyboard_counts_all_rounds_and_checks_memory_before_comparing(self):
        from measures import keyboard_samples
        sample = dict(keyboard_transitions=40, keyboard_layout_ms=[12.25]*40,
                      footprint_bytes=[(38+i)*1048576 for i in range(9)])
        result = keyboard_samples(sample, True)
        self.assertEqual(result['sampled_mib'], [38, 39, 40, 41, 42, 43, 44, 45, 46])
        self.assertEqual(result['cycles'], 8)
        self.assertEqual(result['open_layout_ms'], [12.25]*8)
        self.assertEqual(keyboard_samples(dict(sample, keyboard_transitions=0, keyboard_layout_ms=[]), False)['cycles'], 0)
        for change in (dict(keyboard_transitions=39), dict(keyboard_transitions=False),
                       dict(keyboard_layout_ms=None), dict(keyboard_layout_ms=[5]*39),
                       dict(keyboard_layout_ms=[True]*40), dict(keyboard_layout_ms=[float('nan')]*40),
                       dict(keyboard_layout_ms=[0]*40), dict(keyboard_layout_ms=[201]*40),
                       dict(footprint_bytes=[1] * 8), dict(footprint_bytes=[0] * 9),
                       dict(footprint_bytes=[True] * 9), dict(footprint_bytes=None)):
            with self.assertRaises(ValueError):
                keyboard_samples(dict(sample, **change), True)

    def test_video_clicks_match_the_first_correct_decoded_frame(self):
        from measures import video_clicks
        sent = [12.2 + i * .393 for i in range(40)]
        applied = [t + .003 for t in sent]
        arrivals = [11., *(v for t in sent for v in (t + .010, t + .039)), 28.1]
        frames = dict(enumerate(arrivals, 1))
        captures = {n: t - .022 for n, t in frames.items()}
        marks = [0, *(v for i in range(40) for v in (i, i + 1)), 40]
        packets = [[t - .015, 100, 'H'] for t in arrivals]

        def check(send=sent, release=applied, codes=marks, starts=captures, media=packets):
            return video_clicks(send, release, codes, starts, frames, media, 12., 28.)

        result = check()
        self.assertEqual(result['clicks'], 40)
        self.assertEqual(result['submit_to_host_ms'], [3., 3., 3.])
        self.assertEqual(result['host_to_capture_ms'], [14., 14., 14.])
        self.assertEqual(result['submit_to_callback_ms'], [39., 39., 39.])
        self.assertEqual(result['at_least_30ms'], 40)
        for bad in [dict(send=None), dict(send=sent[:-1]), dict(release=applied[1:]),
                    dict(send=[11.9, *sent[1:]]), dict(send=[True, *sent[1:]]),
                    dict(release=[float('nan'), *applied[1:]]),
                    dict(release=[sent[0] - .001, *applied[1:]]),
                    dict(starts={**captures, 3: sent[0] + .002}),
                    dict(media=[*packets[:2], [12.21, 100, 'V'], *packets[3:]]),
                    dict(codes=marks[:-1]), dict(codes=[1, *marks[1:]]),
                    dict(codes=[0, 0, True, *marks[3:]]), dict(codes=[0, 1, *marks[2:]]),
                    dict(codes=[0, 0, 2, *marks[3:]]), dict(codes=[*marks[:-1], 39]),
                    dict(codes=[*marks[:-2], 39, 39])]:
            with self.subTest(bad=list(bad)), self.assertRaises(ValueError):
                check(**bad)

    def test_controller_callback_rates_skip_only_coalesced_frames(self):
        from measures import controller_window
        times = [10, 11.5, 12, 12.5, 13, 13.6, 14]
        frames = list(enumerate(times, 1))
        # 4 and 6 are decoded but superseded before their main-actor deadline.
        shown = [(n, t) for n, t in frames if n not in (4, 6)]
        host = dict(source_hz=60, fps_limit=60, pairs=1, reviews=1, streams=1, texts=1,
                    clicks=0, incorrect=0, fallback=False, pauses=0, video_skips=0,
                    packets=[[t, 110, 'H' if n > 1 else 'V'] for n, t in frames],
                    starts=[[n, t-.005] for n, t in frames],
                    receipts=[[n, t+.020] for n, t in shown])
        client = dict(split=True, refresh_limit=30, sequences=[n for n, _ in shown],
                      controller_decode=[[n, t+.010, 1.5] for n, t in frames],
                      times=[t+.016 for _, t in shown])
        lane = [(t+.025, 150) for t in times]

        def check(h=host, c=client, value=30):
            return controller_window(value, h, c, lane, lane, begin=2, end=4)

        row = check()
        self.assertEqual((row['pixels_s'], row['decoded_s'], row['accepted_s']), (2, 2, 1))
        self.assertEqual(row['opening_callbacks'], [
            dict(sequence=1, kind='V', packet_bytes=110, since_first_capture_ms=21.0, decode_ms=1.5),
            dict(sequence=2, kind='H', packet_bytes=110, since_first_capture_ms=1521.0, decode_ms=1.5)])
        # With a skipped callback do not report the second decoded packet as displayed.
        thinner = dict(client, sequences=[1, 3, 5, 7], times=[times[n-1]+.016 for n in (1, 3, 5, 7)])
        fewer = check(dict(host, receipts=[item for item in host['receipts'] if item[0] != 2]), thinner)
        self.assertEqual(fewer['opening_callbacks'][1]['sequence'], 3)
        self.assertEqual(fewer['opening_callbacks'][1]['since_first_capture_ms'], 2021.0)
        self.assertEqual((row['coalesced'], row['peak_down_kB_s']), (2, .3))
        self.assertEqual(row['decode_ms'], [1.5, 1.5])
        self.assertNotIn('avc', row)  # Historical sink, no separate measurements.
        stages = [[n, n / 10, (8 - n) / 20] for n in range(2, 8)]
        costs = check(c=dict(client, video_stages=stages))['avc']
        # Include images 4 and 6, which were decoded but never handed to the UI.
        # Exclude 2 and 7 outside the decode window, and V packet 1.
        self.assertEqual(costs, dict(frames=4, vt_ms=[.4, .6], rgb_ms=[.15, .25],
                                     mean_vt_ms=.45, mean_rgb_ms=.175))
        for bad in (None, stages[:-1], stages[1:], list(reversed(stages)), [[1, 0, 0], *stages],
                    [[2, 0], *stages[1:]], [[2, 1, .25], *stages[1:-1], [6, 1, .25]],
                    [[2, 0, float('nan')], *stages[1:]], [[2, -1, 0], *stages[1:]],
                    [[2, .8, .8], *stages[1:]], [[2, True, 0], *stages[1:]]):
            with self.assertRaises(ValueError):
                check(c=dict(client, video_stages=bad))
        # The fourth column is a deferred RGB completion time. Zero means a
        # native surface was superseded. It cannot appear in the callback log.
        late = [[2, .2, .3], [3, .3, .25, 12.012], [4, .4, 0, 0], [5, .5, .15],
                [6, .6, 0, 0], [7, .7, .05]]
        costs = check(c=dict(client, video_stages=late))['avc']
        self.assertEqual(costs, dict(frames=4, vt_ms=[.4, .6], rgb_ms=[.15, .25],
                                     mean_vt_ms=.45, mean_rgb_ms=.2, deferred=3, avoided=2,
                                     converted=2, rgb_work_ms=.4))
        for n, bad in [(3, [3, .3, 0, 0]), (3, [3, .3, .1, 12.017]),
                       (3, [3, .3, .25, 12.0101]), (3, [3, 1.6, .1, 12.012]),
                       (4, [4, .4, .5, 0]), (4, [4, .4, 0, False]),
                       (4, [4, .4, 0, float('nan')]), (4, [4, .4, 0, 0, 0])]:
            with self.assertRaises(ValueError):
                check(c=dict(client, video_stages=[*late[:n-2], bad, *late[n-1:]]))
        for other in (0, 60):
            with self.assertRaises(ValueError):
                check(c=dict(client, video_stages=late, refresh_limit=other), value=other)
        # The same delivered sequences must contribute to every stage of the budget.
        # Slow superseded frames and out-of-window samples can still affect decode_ms.
        work = [[t-.001, 1, 3] if n in (3, 5) else [t-.001, 3, 1] for n, t in frames]
        staged = check(h=dict(host, times=work))['mean_callback_ms']
        self.assertEqual(staged, dict(frames=2, source=1, encode=3, delivery=9.5,
                                      decode=1.5, handoff=6, total=21))
        for bad in (work[:-1], [*work[:2], [12, 1, 3], *work[3:]],
                    [[10, -1, 6], *work[1:]], [[10, 2, float('inf')], *work[1:]]):
            with self.assertRaises(ValueError):
                check(h=dict(host, times=bad))
        with self.assertRaises(ValueError):
            check(h=dict(host, times=work), c=dict(client, controller_decode=[
                [n, t+.010, 12] for n, t in frames]))
        self.assertEqual(row['capture_to_callback_ms'], [21, 21])
        self.assertEqual(row['capture_to_ack_ms'], [25, 25])
        self.assertEqual(row['newer_decode_lead_ms'], dict(count=0, over_4ms=0, maximum=0))
        # The next sequence already completed decode before the older callback.
        # Count the lead from that first newer picture, without assigning its ACK.
        busy = [10.016, 11.516, 12.516, 13.612, 14.016]
        delivery = [[n, t + .004] for n, t in zip(client['sequences'], busy, strict=True)]
        stale = check(h=dict(host, receipts=delivery), c=dict(client, times=busy))
        self.assertEqual(stale['newer_decode_lead_ms'], dict(count=2, over_4ms=1, maximum=6))
        self.assertEqual(row['decode_to_callback_ms'], [6, 6])
        self.assertEqual(row['first_gap_over_40ms']['coalesced'], 1)
        self.assertEqual(row['first_gap_over_40ms']['edge'], 1)
        self.assertIsNone(row['worst_adjacent_gap_ms'])
        dense = dict(host, receipts=[[n, t+.020] for n, t in frames])
        whole = dict(client, sequences=[n for n, _ in frames], times=[t+.016 for _, t in frames])
        all_frames = check(h=dense, c=whole)
        self.assertEqual(all_frames['first_gap_over_40ms']['capture'], 3)
        self.assertEqual(all_frames['worst_adjacent_gap_ms']['kinds'], 'HH')
        self.assertEqual(all_frames['worst_adjacent_gap_ms']['capture'], 600)
        self.assertEqual(all_frames['worst_adjacent_gap_ms']['callback'], 600)
        self.assertEqual(all_frames['worst_adjacent_gap_ms']['source_offsets'], [3000, 3600])
        slow = dict(whole, controller_decode=[[n, t+.010, 6.25 if t == 13.6 else 1.5] for n, t in frames])
        gap = check(h=dense, c=slow)['worst_adjacent_gap_ms']
        self.assertEqual(gap['decode_costs'], [1.5, 6.25])
        self.assertEqual(gap['decode_start'], 595.25)
        self.assertEqual(gap['decode'], 600)
        # A stationary synthetic window can yield consecutive captures with no
        # new content. Keep the observed gap but expose work between the writes.
        with_idle = check(h=dict(dense, unchanged=[[5, 12.8], [6, 13.1], [6, 13.2]]), c=whole)
        longest = with_idle['worst_adjacent_gap_ms']
        self.assertEqual(longest['callback'], 600)
        self.assertEqual(longest['unchanged_samples'], 2)
        self.assertEqual(longest['max_sample_gap_ms'], 395)
        self.assertEqual(all_frames['stalls_40ms'], with_idle['stalls_40ms'])
        for bad in ([[5, 13.1]], [[6, 13.7]], [[6, 13.2], [6, 13.1]], [[6, float('nan')]],
                    [[True, 12.8]], [[9, 15]], [[6, 13.1], [6, 13.1]]):
            with self.assertRaises(ValueError):
                check(h=dict(dense, unchanged=bad), c=whole)
        self.assertNotIn('rendered_s', row)
        deltas = dict(host, packets=[[t, 110, 'F'] for t in times])
        for scene in ('scroll60', 'drag60'):
            change = controller_window(30, deltas, client, lane, lane, begin=2, end=4, scene=scene)
            self.assertEqual((change['scene'], change['video']), (scene, 0))
            tiles = controller_window(30, deltas, dict(client, video_stages=[]), lane, lane,
                                      begin=2, end=4, scene=scene)
            self.assertNotIn('avc', tiles)
        with self.assertRaises(ValueError):
            check(h=deltas)
        for value in (0, 60):
            self.assertEqual(check(c=dict(client, refresh_limit=value), value=value)['refresh_limit'], value)
        for stream in ((lane, []), ([], lane)):
            with self.assertRaises(ValueError):
                controller_window(30, host, client, *stream, begin=2, end=4)
        for invalid in (dict(pairs=2), dict(pauses=1), dict(fallback=True), dict(video_skips=1), dict(packets=[]),
                        dict(receipts=host['receipts'][:2]), dict(starts=host['starts'][1:]),
                        dict(receipts=host['receipts'][:3] + [[4, 12.52]] + host['receipts'][3:])):
            with self.subTest(host=invalid.keys()), self.assertRaises(ValueError):
                check(h=dict(host, **invalid))
        for invalid in (dict(refresh_limit=60), dict(split=False), dict(sequences=[1, 2, 3, 3, 7]),
                        dict(sequences=[1, 2, 4, 5, 7]), dict(sequences=[]), dict(sequences=[1]), dict(times=[]),
                        dict(controller_decode=client['controller_decode'][:-1]),
                        dict(controller_decode=[[1, 10.010, float('nan')]] + client['controller_decode'][1:])):
            with self.subTest(client=invalid.keys()), self.assertRaises(ValueError):
                check(c=dict(client, **invalid))
        with self.assertRaises(ValueError):
            check(c=dict(client, refresh_limit=120), value=120)

    def test_pointer_roundtrip_matches_coordinates_and_keeps_merged_moves_visible(self):
        from measures import pointer_window
        times = [10 + n/4 for n in range(21)]
        moves = [(n, t-.008) for n, t in enumerate(times[1:], 1)]
        applied = [(n, t+.003) for n, t in moves]
        echoes = [(n, t+.020) for n, t in moves if n != 10]
        host = dict(source_hz=60, fps_limit=60, pairs=1, reviews=1, streams=1, texts=1,
                    clicks=0, incorrect=0, fallback=False, applied=applied,
                    packets=[(10, 300, 'V')]+[(t-.012, 24, 'F') for _, t in echoes])
        client = dict(split=True, moves=moves, echoes=echoes)
        lane = [(t, 250) for t in times]

        def check(h=host, c=client):
            return pointer_window(h, c, lane, lane, begin=2, end=4)
        result = check()
        self.assertEqual(result['input_echo_ms'], [20, 20])
        self.assertEqual(result['input_host_ms'], [3, 3])
        self.assertEqual(result['moves_s'], 4)
        self.assertEqual(result['cursor_echo_s'], 3.5)
        self.assertEqual(result['coalesced'], 1)
        self.assertEqual(result['pixels_s'], 0)
        self.assertEqual(result['max_cursor_gap_ms'], 500)
        self.assertNotIn('accepted_s', result)
        self.assertNotIn('max_gap_ms', result)
        for invalid in [dict(applied=applied[1:]), dict(incorrect=1), dict(clicks=1),
                        dict(fps_limit=30), dict(packets=host['packets'][:-10])]:
            with self.subTest(invalid=invalid.keys()), self.assertRaises(ValueError):
                check(h=dict(host, **invalid))
        for invalid in [dict(moves=moves[::-1]), dict(echoes=echoes[:8]+echoes[7:]),
                        dict(echoes=echoes[:-10]), dict(echoes=[(1, 10.24)]+echoes[1:]), dict(split=False)]:
            with self.subTest(invalid=invalid.keys()), self.assertRaises(ValueError):
                check(c=dict(client, **invalid))

    def test_motion_window_counts_encrypted_traffic_and_matches_by_sequence(self):
        from measures import motion_window
        times = [10 + n/4 for n in range(21)]
        ids = list(range(1, len(times)+1))
        host = dict(source_hz=60, fps_limit=60, pairs=1, reviews=1, streams=1, texts=1, clicks=0,
                    incorrect=0, fallback=False, hardware=True, skipped=2, peak=3,
                    packets=[(t, 500, 'H') for t in times], headers=[[n, 1] for n in ids],
                    times=[(t-.001, 2, 4) for t in times],
                    starts=[(n, t-.007) for n, t in zip(ids, times)],
                    receipts=[(n, t+.025) for n, t in zip(ids, times)])
        client = dict(split=True, times=[t+.013 for t in times], sequences=ids,
                      decode=[(n, 3.5) for n in ids])
        down = [(t, 1000) for t in times] + [(12.99, 360000), (13.01, 360000)]
        down.sort()
        up = [(t+.015, 100) for t in times]

        def check(h=host, c=client, d=down):
            return motion_window('full60', h, c, d, up, begin=2, end=4)
        result = check()
        self.assertEqual(result['capture_decode_ms'], [20, 20])
        self.assertEqual(result['capture_ack_ms'], [32, 32])
        self.assertEqual(result['decode_ms'], [3.5, 3.5])
        self.assertEqual(result['decoded_s'], 4)
        self.assertEqual(result['down_kB_s'], 364)
        self.assertEqual(result['peak_down_kB_s'], 724)
        self.assertEqual(result['first_capture_decode_ms'], 20)
        self.assertEqual(result['startup_max_decode_gap_ms'], 250)

        def verify_drop(h, scene='full60'):
            return motion_window(scene, h, client, down, up, begin=2, end=4, drop_one=True)
        one = dict(host, video_skips=1, first_skip_after=1, keyframes=[1], copies=[])
        self.assertEqual(verify_drop(one)['forced_video_skip'], 1)
        self.assertNotIn('forced_video_skip', check(one))
        with self.assertRaises(ValueError):
            verify_drop(one, 'drag60')
        for invalid in [dict(video_skips=0), dict(video_skips=2), dict(first_skip_after=2),
                        dict(fallback=True), dict(keyframes=[1, 2]), dict(keyframes=[]),
                        dict(receipts=host['receipts'][2:]),
                        dict(packets=[host['packets'][0], (times[1], 500, 'V')] + host['packets'][2:])]:
            with self.assertRaises(ValueError):
                verify_drop(dict(one, **invalid))

        self.assertEqual(result['session_peak_down_kB_s'], 724)
        leading = check(d=[(9.97, 850000)] + down)
        self.assertEqual(leading['session_peak_down_kB_s'], 854)
        self.assertEqual(leading['peak_down_kB_s'], 724)
        trailing = check(d=down + [(15.25, 850000)])
        self.assertEqual(trailing['session_peak_down_kB_s'], 853)
        self.assertEqual(trailing['peak_down_kB_s'], 724)
        frozen = client['times'].copy()
        frozen[8] += .1
        late_ack = host['receipts'].copy()
        late_ack[8] = (9, frozen[8]+.012)
        self.assertEqual(check(h=dict(host, receipts=late_ack), c=dict(client, times=frozen))
                         ['startup_max_decode_gap_ms'], 350)
        with self.assertRaises(ValueError):
            check(c=dict(client, times=[9.99]+client['times'][1:]))
        self.assertEqual(result['decode_gap_ms'], [250, 250])
        self.assertEqual(result['packet_bytes'], [500, 500, 500])
        self.assertEqual(result['stalls_40ms'], 7)
        self.assertEqual(result['stall_at_64KiB'], 0)
        burst = host['packets'].copy()
        burst[11] = (burst[11][0], 92000, 'H')
        expanded = check(h=dict(host, packets=burst))
        self.assertEqual(expanded['packet_bytes'], [500, 92000, 92000])
        self.assertEqual(expanded['stall_at_64KiB'], 2)
        details = check(h=dict(host, packets=burst, keyframes=[1, 12], copies=[],
                               sleeps=[[12.1, 7, 0.4], [12.2, 8, 3], [14, 3, 4]]))
        self.assertEqual(details['keyframes'], 1)
        self.assertEqual(details['key_max_bytes'], 92000)
        self.assertEqual(details['late_over_sixth'], 1)
        self.assertEqual(details['wake_late_ms'], [0.4, 3])
        self.assertEqual(details['work_over_period'], 0)
        with self.assertRaises(ValueError):
            check(h=dict(host, keyframes=[1, 1], copies=[]))
        self.assertNotIn('accepted_s', result)
        for invalid in [dict(fps_limit=30), dict(texts=0), dict(fallback=True),
                        dict(receipts=host['receipts'][11:]), dict(starts=host['starts'][11:]),
                        dict(headers=host['headers'][1:]), dict(packets=host['packets'][:-9])]:
            with self.subTest(invalid=invalid.keys()), self.assertRaises(ValueError):
                check(h=dict(host, **invalid))
        for invalid in [dict(sequences=ids[:-1]), dict(times=client['times'][:-9]),
                        dict(sequences=ids[:10] + ids[9:20]), dict(decode=client['decode'][1:]),
                        dict(split=False)]:
            with self.subTest(invalid=invalid.keys()), self.assertRaises(ValueError):
                check(c=dict(client, **invalid))
        for lane in [[], down[:-6], [(12, -1)]+down, down[::-1], [(float('nan'), 100)] + down]:
            with self.assertRaises(ValueError):
                check(d=lane)

    def test_windows_fixture_requires_the_two_exact_pointer_positions_per_click(self):
        from windows_link import validate_events
        events = []
        for first, second in [(17, 67), (18, 9)]:
            for down, order in [(True, [first, second]), (False, [second, first])]:
                events.extend(dict(type='key', code=key, down=down) for key in order)
        for key in (0x11d, 0x12a, 0x138, 91, 0x19d, 0x136, 0x1b8, 92):
            events.extend(dict(type='key', code=key, down=state) for state in (True, False))
        # The mapped right Ctrl shares right Win with right Command. The
        # second position stays held through V and the first Esc marker.
        for code, down in [(0x11d, True), (92, True), (0x11d, False),
                           (0x12f, True), (0x12f, False),
                           (0x101, True), (0x101, False), (92, False),
                           (0x12a, True), (0x101, True), (0x101, False), (0x12a, False)]:
            events.append(dict(type='key', code=code, down=down))
        movement = len(events)
        events.append(dict(type='move_abs', x=974, y=533))
        for button in (1, 3, 1):
            events.append(dict(type='text', text='Handy 端侧合成校验'))
            for down in (True, False):
                events += [dict(type='move_abs', x=32, y=32), dict(type='button', button=button, down=down)]
        validate_events(events)
        for wrong in (dict(type='move', dx=14, dy=-7), dict(type='move_abs', x=974, y=547),
                      dict(type='move_abs', x=973, y=533), dict(type='move_abs', x=974, y=534)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                validate_events(events[:movement] + [wrong] + events[movement+1:])
        with self.assertRaises(ValueError) as mismatch:
            validate_events(events[:movement] + [dict(type='text', text='private payload')])
        self.assertIn(f'event {movement}', str(mismatch.exception))
        self.assertNotIn('private payload', str(mismatch.exception))
        early_release = events.copy()
        marker = early_release.index(dict(type='key', code=0x101, down=True))
        up = early_release.index(dict(type='key', code=92, down=False), marker)
        early_release.insert(up-2, early_release.pop(up))
        with self.assertRaises(ValueError):
            validate_events(early_release)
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

    def test_pc_video_breaks_out_captures_budget_decode_acks_and_jpeg(self):
        from measures import pc_video_window
        ts = [100+i/4 for i in range(79)]
        ids = list(range(1, len(ts)+1))
        stats = [dict(sequence=i, capture=t-.01, captured=t-.008, attempt=t-.006,
                      sent=t, size=115_000, kind='V', budget_ms=4, drain_ms=2)
                 for i, t in zip(ids, ts)]
        client = dict(times=[t+.012 for t in ts], sequences=ids, split=True,
                      decode=[[n, 3] for n in ids])
        lane = [(t, 125_000) for t in ts]
        receipts = [[t+.02, .026*1000] for t in ts]

        def measure(**changes):
            args = dict(strategy='office', units=stats, captures=ts, client=client, down=lane,
                        up=[(t, 100) for t in ts], feedback=receipts, peak=1)
            return pc_video_window(**dict(args, **changes))

        result = measure()
        self.assertEqual((result['jpeg'], result['video'], result['delta']), (64, 0, 0))
        self.assertEqual((result['decoded_s'], result['pixels_s'], result['capture_s']), (4, 4, 4))
        self.assertEqual(result['media_kB_s'], 460)
        # A first fragment can precede the end of a multi-part frame. Use
        # actual fragment bytes and keep a single completed picture count.
        fragments = [(ts[0]-.1, 60_000, 'V'), (ts[0], 55_000, 'V')]
        fragments += [(t, 115_000, 'V') for t in ts[1:]]
        fragments[9] = (ts[8], 105_000, 'V')
        fragments += [(ts[8]-.075, 10_000, 'V')]
        sample = measure(fragments=sorted(fragments))
        self.assertEqual(sample['media_kB_s'], 460)
        self.assertEqual(sample['fragments'], 65)
        self.assertEqual(sample['first_picture_offset_ms'], 100)
        self.assertEqual(sample['max_gap_ms'], 250)
        with self.assertRaises(ValueError):
            measure(fragments=fragments[::-1])
        self.assertEqual(result['peak_down_kB_s'], 500)
        self.assertEqual(result['capture_decode_ms'], [22, 22])
        self.assertEqual(result['send_ack_ms'], [26, 26])
        self.assertEqual(result['budget_ms'], [4, 4])
        self.assertEqual(result['capture_ms'], [2, 2])
        self.assertEqual(result['max_gap_ms'], 250)
        self.assertNotIn('layer', result)
        # Do not silently omit an actual fallback or report only the faster packets.
        movie = [dict(p, kind='H') if p['sequence'] % 2 == 0 else p for p in stats]
        self.assertEqual(measure(units=movie, strategy='auto')['video'], 32)
        for invalid in [dict(units=movie), dict(units=stats[:-11]), dict(feedback=[]),
                        dict(up=[]), dict(peak=0), dict(strategy='invalid'), dict(captures=[]),
                        dict(client=dict(client, sequences=ids[1:])),
                        dict(client=dict(client, decode=[[n, -1] for n in ids])),
                        dict(client=dict(client, split=False)),
                        dict(units=[dict(stats[0], capture=105), *stats[1:]]),
                        dict(units=[*stats[:20], dict(stats[20], sequence=20), *stats[21:]])]:
            with self.assertRaises(ValueError):
                measure(**invalid)

    def test_pc_phase_requires_consistent_negotiation_and_host_counts(self):
        from types import SimpleNamespace
        from windows_clock import phase_counts
        trial = SimpleNamespace(announced=True, active=True, hints=40,
                                phase=SimpleNamespace(valid=35, shifts=[(1.0, 1000), (2.0, 2000)]))
        self.assertEqual(phase_counts(trial, "on", 40),
                         dict(mode="on", announced=True, received=40, valid=35, adjustments=2))
        trial.phase.valid = 0
        trial.phase.shifts = []
        self.assertEqual(phase_counts(trial, "on", 40)["adjustments"], 0)
        for mode, seen in [("on", 39), ("off", 40), ("unknown", 40)]:
            with self.assertRaises(ValueError):
                phase_counts(trial, mode, seen)
        trial.announced = False
        trial.hints = 0
        self.assertEqual(phase_counts(trial, "off", 0),
                         dict(mode="off", announced=False, received=0, valid=0, adjustments=0))
        trial.active = False
        with self.assertRaises(ValueError):
            phase_counts(trial, "off", 0)
        trial.active = trial.announced = True
        trial.hints = 17
        for accepted, corrections in [(18, []), (15, [(1., 1000)]), (16, [(1., 4001)])]:
            trial.phase.valid, trial.phase.shifts = accepted, corrections
            with self.assertRaises(ValueError):
                phase_counts(trial, "on", 17)

    def test_source_cadence_separates_repeat_skipped_input_and_encoder_failure(self):
        from windows_clock import source_cadence
        # The first and last writes straddle the measurement window. A second
        # arrival of tick 121 repeats it, and 134 -> 136 visits the same RGB frame.
        stamps = [10 + n/60 for n in (0, 119.8, 120.1, 121.3, 121.7, 134.1, 136.1, 137.1, 138.1, 139.1, 1079.5, 1081)]
        def packet(n, ts=None):
            return dict(capture=stamps[n], kind='H', sent=ts or stamps[n]+.001)
        packets = [packet(1, 12.001), packet(2), packet(3), packet(5), packet(9), packet(10, 28.02)]
        calls = [(stamps[n], n != 7) for n in (1, 2, 3, 5, 7, 9, 10)]
        out = source_cadence(stamps, packets, calls, 10)
        self.assertEqual((out['captures'], out['same_tick'], out['same_frame_new_tick']), (9, 1, 1))
        self.assertEqual(out['changed_no_attempt'], 1)
        self.assertEqual((out['encode_attempts'], out['encode_failures']), (6, 1))
        self.assertEqual((out['written_captures'], out['writes'], out['sent_in_window']), (5, 5, 5))
        self.assertEqual((out['from_before'], out['after_window']), (1, 1))
        self.assertEqual((out['repeat_no_write'], out['changed_no_write']), (2, 2))
        self.assertEqual(out['encoded_no_write'], 0)
        for bad in [stamps[:-1], stamps[::-1], stamps+[stamps[-1]], [float('nan')]+stamps[1:]]:
            with self.subTest(bad=bad[-1]), self.assertRaises(ValueError):
                source_cadence(bad, packets, calls, 10)
        for bad in [calls[1:], calls+[(12.5, True)], calls+[(stamps[9], 1)]]:
            with self.assertRaises(ValueError):
                source_cadence(stamps, packets, bad, 10)
        with self.assertRaises(ValueError):
            source_cadence(stamps, [dict(capture=stamps[3], kind='H', sent=11)], calls, 10)

    def test_source_cadence_does_not_hide_present_work_on_a_repeat(self):
        from windows_clock import source_cadence
        times = [10, 11.995, 12.005, 12.01, 12.03, 28.2]
        frames = [dict(capture=times[3], sent=12.011, kind='H')]
        calls = [(times[3], True), (times[4], True)]
        counts = source_cadence(times, frames, calls, 10)
        self.assertEqual(counts['same_tick'], 1)
        self.assertEqual(counts['repeat_no_write'], 0)
        self.assertEqual(counts['encoded_no_write'], 1)
        self.assertEqual(counts['changed_no_attempt'], 1)

    def test_probe_counts_real_encoder_results_and_restores_original_even_if_aborted(self):
        from windows_clock import observe_encoder
        from types import SimpleNamespace
        class Codec:
            def _encode(self, frame):
                if frame is None:
                    raise LookupError('input')
                return frame

        film = SimpleNamespace(captures=[1.1])
        original = Codec._encode
        codec = Codec()
        with self.assertRaises(LookupError):
            with observe_encoder(film, Codec) as calls:
                self.assertEqual(codec._encode(b'data'), b'data')
                film.captures.append(1.2)
                codec._encode(None)
        self.assertIs(Codec._encode, original)
        self.assertEqual(calls, [(1.1, True), (1.2, False)])

    def test_source_cadence_rejects_unreviewed_probes(self):
        import subprocess
        import sys
        from pathlib import Path
        checker = Path(__file__).resolve().parents[1] / 'check-apple-windows.py'
        base = [sys.executable, '-I', '-B', str(checker), '--source-cadence']
        for extra in [[], ['--rc15-video-mobile', 'unused', 'view', '--rc15-8'],
                      ['--rc15-video', 'unused', 'auto', '--prepared-motion', '--rc15-8'],
                      ['--rc15-video-mobile', 'unused', 'office', '--prepared-motion', '--rc15-8'],
                      ['--rc15-video-mobile', 'unused', 'auto', '--prepared-motion', '--rc15-7']]:
            with self.subTest(extra=extra):
                result = subprocess.run(base+extra, text=True, capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 2)
                self.assertIn('--source-cadence requires', result.stderr)

    def test_mobile_names_need_an_explicit_compatible_loopback(self):
        from pathlib import Path
        import subprocess
        import sys
        checker = Path(__file__).resolve().parents[1] / 'check-apple-windows.py'
        base = [sys.executable, '-I', '-B', str(checker), '--pc-names']
        for flags in (['--rc15', '--rc15-8'],
                      ['--rc15-video-mobile', 'unused', 'auto', '--prepared-motion', '--rc15-5'],
                      ['--rc15-video-mobile', 'unused', 'office', '--prepared-motion', '--rc15-8'],
                      ['--rc15-video', 'unused', 'auto', '--prepared-motion', '--rc15-6']):
            with self.subTest(flags=flags):
                result = subprocess.run(base + flags, text=True, capture_output=True, timeout=4)
                self.assertEqual(result.returncode, 2)
                self.assertIn('--pc-names requires', result.stderr)

    def test_mobile_directory_evidence_is_bound_to_one_live_desktop(self):
        from windows_clock import confirmed_directory
        events = ['ack', 'device-name-v1', 'name_hello', 'name_sync', 'name_confirm', 'name_done']
        client = dict(directory_verified=True)
        valid = (events, client, "苹果样例", "ipad", "ipad")
        self.assertEqual(confirmed_directory(*valid), dict(exchanges=1, after_ack=True, mutual=True))
        for bad in (events[1:], events[:-1], events + events, events[1:2] + ['ack'] + events[2:]):
            with self.assertRaises(ValueError):
                confirmed_directory(bad, *valid[1:])
        for args in ((events, {}, *valid[2:]), (events, dict(directory_verified=1), *valid[2:]),
                     (events, client, "旧名称", "ipad", "ipad"), (*valid[:4], "iphone")):
            with self.assertRaises(ValueError):
                confirmed_directory(*args)

    def test_pc_status_comes_from_the_same_host_report(self):
        from windows_clock import confirmed_status
        reports = [("jpeg", "first_frame", 0), ("h264", "motion_cost", 58)]
        client = {"host_status": dict(status_codec="h264", reason="motion_cost", fps=58)}
        self.assertEqual(confirmed_status(client, reports), client["host_status"])
        # A report after the final frame may already have been sent by the host.
        client = {"host_status": dict(status_codec="jpeg", reason="first_frame", fps=0)}
        self.assertEqual(confirmed_status(client, reports)["fps"], 0)
        for invalid in [None, {}, dict(status_codec="jpeg", reason="motion_cost", fps=0),
                        dict(status_codec="jpeg", reason="first_frame", fps=False),
                        dict(status_codec="jpeg", reason="first_frame", fps=0, unknown="unknown")]:
            with self.assertRaises(ValueError):
                confirmed_status({"host_status": invalid}, reports)
        for bad in [("h264", "future", 9), ("invalid", "motion_cost", 9),
                    ("jpeg", "office", 61), ("png", "office", -1), ("png", "office", 1.0)]:
            value = dict(zip(("status_codec", "reason", "fps"), bad))
            with self.assertRaises(ValueError):
                confirmed_status({"host_status": value}, [bad])
        with self.assertRaises(ValueError):
            confirmed_status({}, reports)

    def test_pc_acks_clear_older_frames_in_the_same_batch(self):
        from windows_clock import acknowledge
        pending = {7: 13.1, 9: 13.2, 11: 13.4}
        self.assertAlmostEqual(acknowledge(pending, 9, 13.5), 300)
        self.assertEqual(pending, {11: 13.4})
        for stale in (7, 9, 10, 15):
            with self.assertRaises(ValueError):
                acknowledge(pending, stale, 13.6)
        self.assertEqual(pending, {11: 13.4})

    def test_single_drop_disallows_unrelated_scenes_and_prepared_sources_before_boot(self):
        from run import run
        for action, prepared in [('new', False), ('link', False), ('drag60', False), ('full60', True)]:
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, 'single encoder skip'):
                run(None, 'pad', action, prepared=prepared, drop_one=True)

    def test_smaller_rasters_require_the_prepared_apple_video_and_matching_receipt(self):
        from run import run, prepared_raster
        for scene, ready, height in [('link', True, 720), ('full60', False, 900),
                                     ('full60', True, 0), ('full60', True, 899),
                                     ('full60', True, 1440)]:
            with self.subTest(scene=scene, height=height), self.assertRaises(ValueError):
                run(None, 'phone', scene, prepared=ready, prepared_height=height)
        for h, w in [(1080, 1920), (900, 1600), (720, 1280)]:
            self.assertEqual(prepared_raster(h, {'raster': [w, h]}), [w, h])
            for app in [{}, {'raster': [h, w]}, {'raster': [w+1, h]}]:
                with self.subTest(height=h, client=app), self.assertRaises(ValueError):
                    prepared_raster(h, app)

    def test_prepared_source_requires_the_same_sixteen_rgb_images_on_both_hosts(self):
        from measures import prepared_source
        from run import run
        digest = '3e38d03ed6908c4a97083f53745b9aab7710c8ebb4912d76e7a1e2e74f53a7cc'
        self.assertEqual(prepared_source('full60', True, digest),
                         {'source': 'windows-prepared-16-v1', 'source_rgb_sha256': digest})
        self.assertEqual(prepared_source('full60', False, None), {})
        for scene, request, value in [('drag60', True, digest), ('full60', False, digest),
                                      ('full60', True, None), ('full60', True, '0'*64)]:
            with self.assertRaises(ValueError):
                prepared_source(scene, request, value)
        for action in ('new', 'link', 'trial60', 'scroll60', 'dispose'):
            with self.assertRaises(ValueError):
                run(None, 'pad', action, prepared=True)

    def test_pc_startup_counts_capture_work_and_never_invents_preview_ack(self):
        from measures import pc_startup_origin
        self.assertEqual(pc_startup_origin(10, 10.110, 1, (10.350, 1)),
                         {'write_ms': 110, 'ack_ms': 350, 'ack_offset': 0})
        self.assertEqual(pc_startup_origin(10, 10.125, 2, (10.505, 3)),
                         {'write_ms': 125, 'ack_ms': 505, 'ack_offset': 1})
        for capture, sent, ack in [(11, 10, (12, 1)), (10, 11, (10.9, 1)),
                                   (10, 11, (11.8, 0)), (10, 11, None),
                                   (10, 11, (float('inf'), 2))]:
            with self.assertRaises(ValueError):
                pc_startup_origin(capture, sent, 1, ack)

    def test_pc_prepared_motion_uses_thirty_ticks_without_repeated_endpoints(self):
        from windows_clock import Film
        self.assertEqual([Film.prepared_index(t) for t in range(32)],
                         list(range(16)) + list(range(14, 0, -1)) + [0, 1])

    def test_prepared_stop_matches_pixels_and_receipts_in_both_clients(self):
        from measures import pc_motion_delivery
        def unit(seq, kind, start):
            return dict(sequence=seq, kind=kind, capture=start, sent=start+.020, size=128)
        units = [unit(1, 'V', 1), unit(2, 'H', 1.1), unit(5, 'H', 18.99), unit(6, 'H', 19.2),
                 unit(7, 'F', 19.6), unit(8, 'H', 20.5)]
        client = dict(sequences=[1, 2, 5, 6, 7, 8], times=[1.03, 1.15, 19.12, 19.24, 19.64, 20.54],
                      terminal=[6, 7])
        def run(units=units, ack=((19.68, 7),), **changes):
            return pc_motion_delivery(units, dict(client, **changes), 19.1, 20.4, ack)
        self.assertEqual(run(), dict(preview_video_ms=120, first_video_ms=20,
                                     stop_capture_ms=100, stop_delivery_ms=140, stop_ack_ms=580))
        # A mobile callback can coalesce the first video. Never assign it a timestamp by position.
        self.assertEqual(run(accepted=client['times'], times=None), run())
        for extra in [dict(terminal=[]), dict(terminal=[5, 6, 7]), dict(terminal=[6]),
                      dict(terminal=[6, 7, 8]), dict(ack=[]), dict(ack=[(19.4, 5)]),
                      dict(ack=[(19.15, 6)]), dict(ack=[(float('nan'), 7)]),
                      dict(units=[unit(1, 'H', 1), *units[1:]])]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                run(**extra)

    def test_presentation_gaps_match_the_same_pair_on_every_clock(self):
        from measures import presentation_gaps
        # Six synthetic video units. Their IDs need not be consecutive.
        ids = [1, 10, 20, 25, 40, 57, 88]
        stamps = [1.960, 2.010, 2.025, 2.040, 2.055, 2.070, 2.085]
        def stage(delay, omit=()):
            return [(n, t + delay) for n, t in zip(ids, stamps) if n not in omit]
        path = dict(capture=stage(0), sent=stage(.001), received=stage(.002),
                    decoded=stage(.003), accepted=stage(.004, [20]))
        # Accepted 40 is never seen on the sampled model. The copy holds
        # 25 across an extra tick while the model already shows 57.
        model = [(1.99, 1), (2.018, 10), (2.033, 10), (2.048, 25),
                 (2.063, 25), (2.078, 57), (2.093, 88), (2.11, 88)]
        copy = [(t, n if n != 57 else 25) for t, n in model]
        result = presentation_gaps(path, model, copy, 2, 2.1)
        # Exact 30 ms is not a long interval. Only 25 -> 88 is over.
        self.assertEqual(result['over_30ms'], 1)
        self.assertEqual(result['edges'], 0)
        self.assertEqual(result['pairs'], 1)
        self.assertEqual(result['with_intermediate']['accepted'], 1)
        self.assertEqual(result['with_intermediate']['model'], 1)
        self.assertEqual(result['worst']['pair'], [25, 88])
        self.assertEqual(result['worst']['intermediate']['sent'], 2)
        self.assertEqual(result['worst']['intermediate']['model'], 1)
        self.assertEqual(result['worst']['interval_ms']['presentation'], 45)
        self.assertEqual(result['worst']['interval_ms']['received'], 45)
        self.assertEqual(result['worst']['longest_tick_ms'], 15)
        self.assertEqual(result['max_tick_over_30ms'], 0)
        self.assertEqual(result['first_missing']['model'], 1)
        self.assertEqual(result['first_long_adjacent']['presentation'], 1)

    def test_presentation_gaps_separate_clock_delays_and_partial_samples(self):
        from measures import presentation_gaps
        signal = [(7, 1.98), (8, 2.001), (12, 2.017), (15, 2.034)]
        path = dict(capture=signal, sent=signal, received=signal,
                    decoded=signal, accepted=signal)
        model = [(1.99, 7), (2.001, 8), (2.017, 12), (2.051, 15), (2.10, 15)]
        # The observation before begin and the unclosed tail must not
        # masquerade as complete pairs. The copy can show an image missing
        # on the model timeline when the sample happens between commits.
        copy = [(t, n) for t, n in model]
        model[2] = (2.017, 15)
        # A later model can legitimately precede an older presentation copy.
        signal[-1] = (15, 2.017)
        result = presentation_gaps(path, model, copy, 2, 2.09)
        self.assertEqual((result['over_30ms'], result['edges'], result['pairs']), (2, 1, 1))
        self.assertEqual(result['max_tick_over_30ms'], 1)
        self.assertEqual(result['missing_model_pairs'], 1)
        self.assertIsNone(result['worst']['interval_ms']['model'])
        self.assertEqual(result['worst']['interval_ms']['sent'], 0)
        self.assertEqual(result['worst']['longest_tick_ms'], 34)
        self.assertEqual(result['worst']['pair'], [12, 15])
        for index in (0, 1, 3):
            partial = copy[:]
            partial[index] = (partial[index][0], -1)
            self.assertIsNone(presentation_gaps(path, model, partial, 2, 2.09))
        with self.assertRaises(ValueError):
            presentation_gaps(dict(path, sent=signal[:-1]), model, copy, 2, 2.09)
        with self.assertRaises(ValueError):
            presentation_gaps(dict(path, received=[*signal, signal[-1]]), model, copy, 2, 2.09)

    def test_presentation_gaps_do_not_turn_coalescing_into_sender_stalls(self):
        from measures import presentation_gaps
        ids = [1, 3, 7, 12]
        times = [1.97, 2.001, 2.017, 2.033]
        sent = list(zip(ids, times))
        accepted = [sent[0], sent[1], sent[-1]]
        path = dict(capture=sent, sent=sent, received=sent, decoded=sent, accepted=accepted)
        sampled = [(1.998, 1), (2.006, 3), (2.022, 3), (2.038, 12), (2.054, 12)]
        result = presentation_gaps(path, sampled, sampled, 2, 2.05)
        self.assertEqual(result['first_long_adjacent']['accepted'], 1)
        self.assertEqual(result['first_missing']['accepted'], 1)
        self.assertEqual(result['first_long_adjacent']['capture'], 0)
        self.assertEqual(result['first_long_adjacent']['sent'], 0)
        self.assertEqual(result['with_intermediate']['decoded'], 1)
        self.assertEqual(result['with_intermediate']['accepted'], 0)
        stalled = [(1.99, 1), (2.02, 1), (2.05, 1)]
        static = presentation_gaps(path, stalled, stalled, 2, 2.05)
        self.assertEqual((static['pairs'], static['edges'], static['over_30ms']), (0, 1, 1))
        self.assertIsNone(static['worst'])
        with self.assertRaises(ValueError):
            presentation_gaps(path, sampled, [*sampled[:2], (2.022, 12), *sampled[3:]], 2, 2.05)
        with self.assertRaises(ValueError):
            presentation_gaps(path, sampled, [*sampled[:1], (2.007, 3), *sampled[2:]], 2, 2.05)

    def test_presentation_gaps_identify_late_arrival_independently_of_key_order(self):
        from measures import presentation_gaps
        # The network gap opens only after the send. Display callbacks
        # are still regular, and there is no missing intermediate picture.
        sent = [(1, 1.97), (3, 2.001), (12, 2.017)]
        received = [(1, 1.98), (3, 2.002), (12, 2.034)]
        path = dict(accepted=received, decoded=received, received=received,
                    sent=sent, capture=sent)
        shown = [(1.99, 1), (2.004, 3), (2.020, 3), (2.036, 12), (2.052, 12)]
        result = presentation_gaps(path, shown, shown, 2, 2.05)
        self.assertEqual((result['pairs'], result['edges'], result['over_30ms']), (1, 0, 1))
        self.assertEqual(result['first_long_adjacent']['received'], 1)
        self.assertEqual(result['first_missing']['none'], 1)
        self.assertEqual(result['max_tick_over_30ms'], 0)
        self.assertEqual(result['worst']['interval_ms']['sent'], 16)
        self.assertEqual(result['worst']['interval_ms']['received'], 32)
        regular = dict.fromkeys(path, sent)
        shown[2] = (2.020, 12)
        perfect = presentation_gaps(regular, shown, shown, 2, 2.05)
        self.assertEqual(perfect['over_30ms'], 0)
        self.assertIsNone(perfect['worst'])

    def test_presentation_gaps_reject_invalid_picture_clocks_and_foreign_ids(self):
        from measures import presentation_gaps
        events = [(1, 1.97), (3, 2.001), (12, 2.017)]
        path = dict.fromkeys(('capture', 'sent', 'received', 'decoded', 'accepted'), events)
        shown = [(1.99, 1), (2.004, 3), (2.020, 12), (2.052, 12)]
        for pair in ((float('nan'), 2.01), (3.5, 2.01), (4, float('inf')),
                     (4, 2.01), (4, 1.95), (4, -1)):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                extra = [*events[:2], pair, events[-1]]
                presentation_gaps(dict(path, received=extra), shown, shown, 2, 2.05)
        with self.assertRaises(ValueError):
            presentation_gaps(path, shown[:-1], shown, 2, 2.05)
        with self.assertRaises(ValueError):
            presentation_gaps(path, shown, shown, 2, 2.07)

    def test_pc_video_counts_simulator_layer_images_separately_from_ui_callbacks(self):
        from measures import pc_video_window
        ts = [50+i/10 for i in range(200)]
        ids = list(range(1, len(ts)+1))
        units = [dict(sequence=i, capture=t-.004, captured=t-.003, attempt=t-.002, sent=t,
                      size=16_000, kind='H', budget_ms=0, drain_ms=1) for i, t in zip(ids, ts)]
        app = dict(device='pad', split=True, dictionary=True, resumed=False, accepted=[t+.012 for t in ts],
                   sequences=ids, decode=[[t+.008, n, 3] for t, n in zip(ts, ids)],
                   received=[[t+.005, n] for t, n in zip(ts, ids)])
        # A held image across every other screen tick.
        app['layers'] = [[t+.015, i if i%2 else i-1] for t, i in zip(ts, ids)]
        lane = [(t, 20_000) for t in ts]
        def measure(client):
            return pc_video_window('auto', units, ts, client, lane, lane,
                                   [[t+.020, 22] for t in ts], 2)
        result = measure(app)
        hidden = dict(app, hidden_pad=True, viewport_pt=[1210, 777])
        with self.assertRaises(ValueError):
            measure(hidden)
        del hidden['layers']
        transport = measure(hidden)
        self.assertEqual(transport['measurement'], 'windows-pc-catalyst-hidden')
        self.assertEqual(transport['capture_callback_ms'], [16, 16])
        self.assertEqual(transport['max_callback_gap_ms'], 100)
        self.assertEqual(transport['callback_stalls_40ms'], 160)
        self.assertNotIn('keyboard', transport)
        shifted = dict(hidden, accepted=[t+(.058 if i == 50 else .012) for i, t in enumerate(ts)])
        self.assertEqual(measure(shifted)['max_callback_gap_ms'], 146)
        self.assertEqual(measure(shifted)['max_decode_gap_ms'], 100)
        self.assertEqual(measure(shifted)['max_gap_ms'], 100)
        cycling = dict(hidden, keyboard_transitions=40, keyboard_layout_ms=[11]*40,
                       keyboard_at=[51.7+i*.393 for i in range(40)],
                       footprint_bytes=[10*1048576]*9)
        self.assertEqual(measure(cycling)['keyboard']['transitions']['open']['over_40ms'], 8)
        self.assertEqual(measure(cycling)['keyboard']['sampled_mib'], [10]*9)
        for change in (dict(keyboard_transitions=0), dict(footprint_bytes=[]), dict(keyboard_at=[])):
            with self.assertRaises(ValueError):
                measure(dict(cycling, **change))
        self.assertNotIn('layer', transport)
        self.assertNotIn('presentation_layer', transport)
        phone = dict(hidden, device='phone', hidden_pad=False, hidden_phone=True, viewport_pt=[750, 382])
        for change in (dict(hidden_pad=True), dict(device='pad'), dict(viewport_pt=[1210, 777]),
                       dict(viewport_pt=[382, 750]), dict(layers=[]), dict(presentation_layers=[])):
            with self.assertRaises(ValueError):
                measure(dict(phone, **change))
        self.assertEqual(measure(phone), dict(transport, device='phone', viewport_pt=[750, 382]))
        self.assertEqual(result['accepted_s'], 10)
        self.assertEqual(result['decoded_s'], 10)
        self.assertEqual(result['received_s'], 10)
        self.assertEqual(result['send_stalls_30ms'], 160)
        self.assertEqual(result['receive_stalls_30ms'], 160)
        self.assertEqual(result['decode_stalls_30ms'], 160)
        self.assertEqual(result['layer']['layer_stalls_30ms'], 80)
        self.assertEqual(result['max_receive_gap_ms'], 100)
        self.assertEqual(result['capture_receive_ms'], [9, 9])
        self.assertEqual(result['layer']['distinct_s'], 5)
        self.assertEqual(result['capture_decode_ms'], [12, 12])
        self.assertEqual(result['layer']['capture_layer_ms'], [19, 19])
        self.assertNotIn('presentation_layer', result)
        observed = [[t, max(1, (i-1)//4*4+1)] for (t, _), i in zip(app['layers'], ids)]
        separate = measure(dict(app, presentation_layers=observed))
        self.assertEqual(separate['layer'], result['layer'])
        self.assertEqual(separate['presentation_layer']['distinct_s'], 2.5)
        self.assertEqual(separate['presentation_layer']['matched_percent'], 100)
        self.assertEqual(separate['presentation_layer']['capture_layer_ms'], [19, 19])
        gaps = separate['presentation_gaps']
        self.assertEqual(gaps['over_30ms'], separate['presentation_layer']['layer_stalls_30ms'])
        self.assertEqual(gaps['pairs'] + gaps['edges'], gaps['over_30ms'])
        self.assertEqual(gaps['first_missing']['model'], gaps['pairs'])
        self.assertEqual(gaps['with_intermediate']['accepted'], gaps['pairs'])
        # Never infer presentation from the model tree or from a display-link count.
        partial = [row[:] for row in observed]
        partial[80][1] = -1
        unknown = measure(dict(app, presentation_layers=partial))
        self.assertIsNone(unknown['presentation_layer']['distinct_s'])
        self.assertIsNone(unknown['presentation_gaps'])
        self.assertIsNone(unknown['presentation_layer']['capture_layer_ms'])
        self.assertLess(unknown['presentation_layer']['matched_percent'], 100)
        self.assertEqual(unknown['layer']['distinct_s'], 5)
        missing = measure(dict(app, presentation_layers=[[t, -1] for t, _ in observed]))
        self.assertIsNone(missing['presentation_layer']['distinct_s'])
        self.assertEqual(missing['presentation_layer']['matched_percent'], 0)
        # Both series must use exactly the same callbacks.
        for other in [observed[:-1], [[t+.001, seq] for t, seq in observed],
                      [[t, i] for (t, _), i in zip(app['layers'], ids)]]:
            with self.assertRaises(ValueError):
                measure(dict(app, presentation_layers=other))
        self.assertEqual(result['startup_pair']['gaps_ms'], [100, 100, 100, 100, 100])
        self.assertEqual(result['startup_pair']['codec'], ['H', 'H'])
        self.assertIsNone(result['transition']['preview_ms'])
        self.assertEqual(result['transition']['first_h_ms'], [0, 5, 8, 12, 15])
        for invalid in [dict(app, resumed=True), dict(app, dictionary=False),
                        dict(app, received=app['received'][:-1]),
                        dict(app, received=[[t+.009, n] for t, n in zip(ts, ids)]),
                        dict(app, received=app['received'][1:] + [app['received'][-1]]),
                        dict(app, layers=[]), dict(app, decode=[])]:
            with self.assertRaises(ValueError):
                measure(invalid)

    def test_preview_and_first_video_do_not_depend_on_longest_gap_or_layer_coalescing(self):
        from measures import startup_transition
        # First H was received and decoded but replaced before the display tick.
        # A longer gap at the end must stop at the two second boundary.
        packets = {1: (10., 150000, "V"), 2: (10.08, 20000, "H"),
                   3: (10.10, 1100, "H"), 4: (12., 1200, "H")}
        app = dict(accepted=[10.15, 10.2, 10.22, 12.1], sequences=[1, 2, 3, 4],
                   received=[[10.11, 1], [10.17, 2], [10.20, 3], [12.05, 4]],
                   decode=[[10.14, 1, 0], [10.18, 2, 0], [10.21, 3, 0], [12.08, 4, 0]],
                   layers=[[10.16, 1], [10.21, 1], [10.24, 3], [12.15, 4]])
        detail = startup_transition(app, packets, 10., 12.)
        self.assertEqual(detail['preview_ms'], [0, 110, 140, 150, 160])
        self.assertEqual(detail['first_h_ms'], [80, 170, 180, 200, None])
        self.assertEqual(detail['first_change_ms'], 240)
        self.assertEqual(detail['max_layer_gap_ms'], 1760)
        self.assertEqual(detail['max_ui_gap_ms'], 1780)
        self.assertEqual(detail['first_video_layer_ms'], 240)
        skipped = dict(app, layers=[[10.21, 2], [10.24, 3], [12.15, 4]])
        self.assertEqual(startup_transition(skipped, packets, 10., 12.)['preview_ms'][-1], None)
        office = startup_transition(app, {n: (t, size, 'F') for n, (t, size, _) in packets.items()}, 10., 12.)
        self.assertIsNone(office['preview_ms'])
        self.assertIsNone(office['first_h_ms'])
        self.assertIsNone(office['first_video_layer_ms'])

    def test_startup_isolates_same_two_ui_frames_across_stages(self):
        from measures import startup_pair
        # A skipped UI frame and the longest interval crossing the stable window.
        # The following larger gap begins after the cutoff and must not count.
        app = dict(accepted=[10.10, 10.2, 10.8, 11.65], sequences=[1, 2, 4, 5],
                   decode=[[t, n, 2] for n, t in enumerate(
                       [10.07, 10.18, 10.48, 10.79, 11.58], 1)],
                   received=[[t, n] for n, t in enumerate([10.06, 10.16, 10.46, 10.77, 11.56], 1)])
        packets = {n: (t, n * 400, 'V' if n < 3 else 'H')
                   for n, t in enumerate([10.04, 10.14, 10.44, 10.73, 11.54], 1)}
        starts = dict(enumerate([10, 10.1, 10.4, 10.7, 11.5], 1))
        detail = startup_pair(app, starts, packets, 10.5)
        self.assertEqual(detail['gaps_ms'], [600, 590, 610, 610, 600])
        self.assertEqual(detail['bytes'], [800, 1600])
        self.assertEqual(detail['codec'], ['V', 'H'])
        self.assertEqual(detail['skipped'], 1)
        self.assertEqual(detail['ui_index'], 2)
        with self.assertRaises(ValueError):
            startup_pair(dict(app, received=app['received'][:3]), starts, packets, 10.5)
        with self.assertRaises(ValueError):
            startup_pair(dict(app, sequences=[1, 2, 2, 5]), starts, packets, 10.5)
        with self.assertRaises(ValueError):
            startup_pair(app, starts, packets, 12)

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
        host = dict(reviews=1, pairs=1, streams=3, texts=3, clicks=3, incorrect=0, ack=[[1, 5]],
                    pauses=3, resumes=3, paused_samples=0)
        client = dict(case='phone', runtime='hidden-catalyst', split=True, pinned=True, resumed=True, background=True,
                      sizes=[[402, 778], [750, 382]], colors=[2, 0, 0, 0, 1, 1, 0])
        client['platform'] = 'macos'
        client['displayPause'] = True
        client['returnUS'] = {key: [100, 1000, 1200] for key in ('approval', 'opening', 'overlay', 'foreground', 'tab')}
        client['returnUS']['overlay'] = [100, 0, 102]
        client['focusUS'] = 220
        for changes in (dict(returnUS={}), dict(focusUS=True), dict(focusUS=-1),
                        dict(returnUS=dict(client['returnUS'], overlay=[100, 1200, 1400])),
                        dict(returnUS=dict(client['returnUS'], tab=[100, 1200, 1000])),
                        dict(returnUS=dict(client['returnUS'], opening=[100, 1000, -1])),
                        dict(returnUS=dict(client['returnUS'], foreground=[100, 1000, False]))):
            with self.assertRaises(ValueError):
                check_evidence('phone', host, dict(client, **changes), 7)
        for changes in (dict(pauses=1, resumes=1), dict(pauses=4, resumes=4), dict(resumes=1), dict(paused_samples=1)):
            with self.assertRaises(ValueError):
                check_evidence('phone', dict(host, **changes), client, 7)
        with self.assertRaises(ValueError):
            check_evidence('phone', host, dict(client, displayPause=False), 7)
        check_evidence('phone', host, client, 7)
        check_evidence('phone', dict(host, pauses=2, resumes=2), client, 7)
        parked = dict(client, returnUS=dict(client['returnUS'], suspended=[130, 900, 1100]))
        live = dict(host, pauses=4, resumes=4)
        cold = dict(live, streams=4, resumes=3)
        self.assertIn('suspended=', check_evidence('phone', live, parked, 7, suspended=5))
        self.assertIn('suspended=', check_evidence('phone', cold, parked, 9, suspended=17))
        for report, sample, links, seconds in [
                (live, client, 7, 5), (live, parked, 7, 17), (cold, parked, 7, 17),
                (cold, parked, 9, 5), (cold, parked, 9, 18), (cold, parked, 9, 0),
                (dict(cold, resumes=4), parked, 9, 17), (dict(cold, pairs=2), parked, 9, 17),
                (dict(cold, paused_samples=1), parked, 9, 17), (live, parked, 7, 0)]:
            with self.assertRaises(ValueError):
                check_evidence('phone', report, sample, links, suspended=seconds)
        with self.assertRaises(ValueError):
            check_evidence('phone', host, dict(client, background=False), 7)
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
        self.assertEqual(row['max_layer_gap_ms'], 40)
        self.assertEqual(row['layer_stalls_40ms'], 0)
        frozen = layer_window([1], [1], [[1.99, 1], [2, 1], [2.1, 1]], 2, 2.1)
        self.assertEqual(frozen['max_layer_gap_ms'], 100)
        self.assertEqual(frozen['layer_stalls_40ms'], 1)
        self.assertEqual(row['matched_percent'], 100)
        self.assertEqual(row['to_layer_ms'], [10, 20])
        traced = layer_window(times, [1, 2, 3, 4, 5], samples, 2, 2.1,
                              starts={n: t-.008 for n, t in enumerate(times, 1)})
        self.assertEqual(traced['capture_layer_ms'], [18, 28])
        with self.assertRaises(ValueError):
            layer_window(times, [1, 2, 3, 4, 5], samples, 2, 2.1, starts={1: 1})

    def test_layer_coverage_never_substitutes_acceptance_for_missing_content(self):
        from measures import layer_window
        samples = [[1.95, 1], [2, -1], [2.05, 1], [2.1, 2]]
        row = layer_window([1, 2.07], [1, 2], samples, 2, 2.1)
        self.assertEqual(row['matched_percent'], 50)
        self.assertIsNone(row['max_layer_gap_ms'])
        self.assertIsNone(row['layer_stalls_40ms'])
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

    def test_source_clock_and_negotiated_cadence_are_independent(self):
        from run import CASES
        host = dict(pairs=1, reviews=1, streams=1, texts=1, clicks=0, incorrect=0,
                    source_hz=60, fps_limit=30)
        client = dict(split=True, dictionary=True, echo_ms=[], arrive_ms=[], resumed=False,
                      viewport_pt=[[844, 355]], device='phone')
        for name, cap in [('source60', 30), ('trial60', 60), ('scroll60', 60), ('drag60', 60), ('full60', 60)]:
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
                   resumed=True, verified_resume=True, recover_ms=1230, attempts=1, viewport_pt=[[834, 1150], [1150, 834]])
        validate('link', 'pad', host, app)
        for key, value in [('arrive_ms', [80, 60]), ('echo_ms', [63.1]),
                           ('viewport_pt', [[834, 1150], [834, 1150]]),
                           ('attempts', 0), ('recover_ms', 0), ('resumed', False), ('verified_resume', False)]:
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

    def test_clicks_on_smooth_desktop_require_the_real_clock_and_all_echoes(self):
        host = dict(pairs=1, reviews=1, streams=1, texts=1, clicks=81, incorrect=0, source_hz=60, fps_limit=60)
        app = dict(split=True, dictionary=True, echo_ms=[26.0]*81, arrive_ms=[17.0]*81, resumed=False,
                   viewport_pt=[[1210, 777]], device='pad')
        validate('echo60', 'pad', host, app)
        for key, value in [('fps_limit', 30), ('source_hz', 30), ('clicks', 80)]:
            with self.assertRaises(ValueError):
                validate('echo60', 'pad', dict(host, **{key: value}), app)
        from measures import click_delivery
        sent = [1.0 + i / 2 for i in range(81)]
        up = [t + .003 for t in sent]
        self.assertEqual(click_delivery(sent, up, app['arrive_ms']), [3, 3, 3])
        for wrong in [up[1:], up[:-1] + [sent[-1] + .018], up[:20] + [float('nan')] + up[21:],
                      up[:10] + [up[9]] + up[11:], up[::-1]]:
            with self.assertRaises(ValueError):
                click_delivery(sent, wrong, app['arrive_ms'])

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
