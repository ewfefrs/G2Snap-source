"""A failed camera preflight must keep initialization evidence, not just old success."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class ScreenOffEvidenceTest(unittest.TestCase):
    def exercise_missing_capture(self, require_awake=False):
        spec = importlib.util.spec_from_file_location('screen_off_evidence', ROOT/'scripts/test-screen-off.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory(prefix='g2-screen-evidence-') as directory:
            mod.ROOT = Path(directory)
            clock = [0.0]
            cleared = [False]
            awake = [True]
            tap_states = []

            def sleep(seconds):
                clock[0] += seconds
                if seconds == 5: awake[0] = False  # Slow cold startup exhausted natural idle.

            def adb(*args, **kwargs):
                words = list(args)
                if words == ['shell', 'getprop', 'ro.kernel.qemu']: return '1\n'
                if words == ['shell', 'dumpsys', 'window', 'policy']: return '  secure=false\n'
                if words == ['shell', 'dumpsys', 'power']: return 'mWakefulness='+('Awake' if awake[0] else 'Asleep')+'\n'
                if words == ['shell', 'input', 'keyevent', 'KEYCODE_WAKEUP']: awake[0] = True; return ''
                if words[:3] == ['shell', 'input', 'tap']: tap_states.append(awake[0]); return ''
                if words[:3] == ['shell', 'settings', 'get']: return 'null\n'
                if words == ['exec-out', 'run-as', mod.APP, 'cat', mod.PREFS]: return '<map/>\n'
                if words == ['shell', 'pm', 'path', mod.APP]: return 'package:/test/base.apk\n'
                if words[:2] == ['shell', 'sha256sum']: return '7'*64+'  /test/base.apk\n'
                if words == ['shell', 'dumpsys', 'accessibility']: return 'Bound services:{Service[label=G2'
                if words == ['logcat', '-c']:
                    cleared[0] = True
                    return ''
                if words[:2] == ['logcat', '-d']:
                    return 'CAPTURE_NOT_READY\n' if cleared[0] else 'INIT_CAMERA_FAILURE\n'
                if kwargs.get('binary'): return b'\x89PNG\r\n\x1a\n'
                return ''

            with patch.object(mod, 'adb', side_effect=adb), \
                 patch.object(mod.time, 'sleep', side_effect=sleep), \
                 patch.object(mod.time, 'monotonic', side_effect=lambda: clock[0]), \
                 patch.object(mod.sys, 'argv', ['test-screen-off.py', '--label', 'camera-failed']):
                with self.assertRaisesRegex(AssertionError, 'Actual camera capture'):
                    mod.main()
            out = Path(directory)/'build/screen-off/camera-failed'
            self.assertTrue((out/'result.json').exists(), 'failed preflight must produce a non-passing result')
            result = json.loads((out/'result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['phase'], 'capture')
            self.assertEqual(result['apk_sha256'], '7'*64)
            self.assertIn('Actual camera capture', result['error'])
            self.assertIn('INIT_CAMERA_FAILURE', (out/'camera-before-capture.log').read_text(encoding='utf-8'))
            self.assertIn('CAPTURE_NOT_READY', (out/'camera-at-failure.log').read_text(encoding='utf-8'))
            if require_awake:
                self.assertTrue(tap_states and all(tap_states), 'Camera preflight must not inject taps into an asleep display')

    def test_missing_capture_records_failure_and_keeps_pre_clear_camera_logs(self):
        self.exercise_missing_capture()

    def test_slow_startup_cannot_make_capture_preflight_tap_a_sleeping_screen(self):
        self.exercise_missing_capture(require_awake=True)

    def test_sleep_timeline_starts_at_completed_photo_not_early_shutter_tap(self):
        spec = importlib.util.spec_from_file_location('screen_off_delayed_capture', ROOT/'scripts/test-screen-off.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory(prefix='g2-capture-clock-') as directory:
            mod.ROOT = Path(directory)
            clock, photo_at = [0.0], [None]

            def adb(*args, **kwargs):
                words = list(args)
                if words == ['shell', 'getprop', 'ro.kernel.qemu']: return '1\n'
                if words == ['shell', 'dumpsys', 'window', 'policy']: return '  secure=false\n'
                if words == ['shell', 'dumpsys', 'power']:
                    asleep = photo_at[0] is not None and clock[0] >= photo_at[0] + 10
                    return 'mWakefulness='+('Asleep' if asleep else 'Awake')+'\n'
                if words[:3] == ['shell', 'settings', 'get']: return 'null\n'
                if words == ['exec-out', 'run-as', mod.APP, 'cat', mod.PREFS]: return '<map/>\n'
                if words == ['shell', 'pm', 'path', mod.APP]: return 'package:/test/base.apk\n'
                if words[:2] == ['shell', 'sha256sum']: return '7'*64+'  /test/base.apk\n'
                if words == ['shell', 'dumpsys', 'accessibility']: return 'Bound services:{Service[label=G2'
                if words == ['shell', 'input', 'tap', '540', '2180']: photo_at[0] = clock[0] + 4; return ''
                if words == ['shell', 'run-as', mod.APP, 'ls', 'files/photos']:
                    return 'IMG_2000000000000.jpg\n' if photo_at[0] is not None and clock[0] >= photo_at[0] else ''
                finished = photo_at[0] is not None and clock[0] >= photo_at[0] + 27
                if words == ['exec-out', 'run-as', mod.APP, 'cat', 'files/diag/last-run.log']:
                    return '13:00:00.000 Старт: фото=1\nГотово: Ответ в Teleprompt\n' if finished else 'old run'
                if words[:2] == ['logcat', '-d']:
                    return ('2000000025.000 CHATMOCK SENT prompt=test\nEVENMOCK body=Ответ: 42|Не видно: —\n') if finished else ''
                if kwargs.get('binary'): return b'\x89PNG\r\n\x1a\n'
                return ''

            with patch.object(mod, 'adb', side_effect=adb), \
                 patch.object(mod.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0]+seconds)), \
                 patch.object(mod.time, 'monotonic', side_effect=lambda: clock[0]), \
                 patch.object(mod.sys, 'argv', ['test-screen-off.py', '--label', 'delayed-photo', '--natural-idle']):
                mod.main()
            out = Path(directory)/'build/screen-off/delayed-photo'
            result = json.loads((out/'result.json').read_text(encoding='utf-8'))
            timeline = json.loads((out/'timeline.json').read_text(encoding='utf-8'))
            self.assertEqual(result['status'], 'passed')
            self.assertGreaterEqual(result['capture_wait_seconds'], 4)
            self.assertLess(result['capture_wait_seconds'], 4.3)
            self.assertLess(timeline[0]['seconds_after_capture'], .1)
            self.assertGreaterEqual(result['sleep_after_capture_seconds'], 9.8)
            self.assertLessEqual(result['sleep_after_capture_seconds'], 11)


if __name__ == '__main__':
    unittest.main()
