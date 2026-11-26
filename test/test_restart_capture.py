"""Exercise the real capture waiter with CameraX producer file transitions."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class RestartCaptureTest(unittest.TestCase):
    def exercise(self, snapshots):
        spec = importlib.util.spec_from_file_location('restart_capture', ROOT/'scripts/test-restart-emulator.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        clock, index = [0.0], [0]
        def adb(*args):
            if args != ('shell', 'run-as', 'owned.app', 'ls', 'files/photos'):
                raise AssertionError('Unexpected external operation: '+repr(args))
            value = snapshots[min(index[0], len(snapshots)-1)]
            index[0] += 1
            return value
        with patch.object(mod.time, 'monotonic', side_effect=lambda: clock[0]), \
             patch.object(mod.time, 'sleep', side_effect=lambda s: clock.__setitem__(0, clock[0]+s)):
            return mod.wait_for_capture(adb, 'owned.app', seconds=1)

    def test_temporary_file_does_not_end_capture_wait(self):
        temporary = 'CameraX12345678-1234-1234-1234-123456789abc.jpg'
        photos, evidence = self.exercise([temporary+'\n', 'IMG_123.jpg\n'])
        self.assertEqual(photos, {'IMG_123.jpg'})
        self.assertEqual(evidence, [[temporary], ['IMG_123.jpg']])

    def test_no_completed_jpeg_is_a_bounded_wait_with_evidence(self):
        temporary = 'CameraX12345678-1234-1234-1234-123456789abc.jpg'
        photos, evidence = self.exercise([temporary+'\n'])
        self.assertEqual(photos, set())
        self.assertEqual(evidence, [[temporary]])


if __name__ == '__main__': unittest.main()
