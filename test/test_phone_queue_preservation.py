"""A timed-out phone diagnostic cannot return user files to an engine still running."""
import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class PhoneQueuePreservationTest(unittest.TestCase):
    def exercise(self, collision='', stop_fails=False):
        spec = importlib.util.spec_from_file_location('queue_guard_test', ROOT/'scripts/test-phone-preserved-queue.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        original = 'IMG_123.jpg'
        target = 'files/photos/'+original
        files = {target: b'original photo'}
        running, restored_while_running, commands = [False], [False], []

        def failed_fixture():
            running[0] = True
            if collision == 'probe-collision': files[target] = b'new photo'
            raise RuntimeError('Fixture did not finish within four minutes')

        driver = SimpleNamespace(ADB='adb', main=failed_fixture)
        driver_spec = SimpleNamespace(loader=SimpleNamespace(exec_module=lambda _: None))
        real_spec, real_module = mod.importlib.util.spec_from_file_location, mod.importlib.util.module_from_spec

        def fake_run(command, **kwargs):
            words = list(map(str, command[3:]))
            commands.append(words)
            output, code = '', 0
            if words == ['shell', 'run-as', mod.APP, 'ls', 'files/photos']:
                output = '\n'.join(p.removeprefix('files/photos/') for p in files if p.startswith('files/photos/'))
            elif words[:3] == ['exec-out', 'run-as', mod.APP]: output = '12:00:00.000 Старт: old\n⏱ Итого 2 с\n'
            elif words == ['shell', 'am', 'force-stop', mod.APP]:
                if stop_fails: code = 1
                else: running[0] = False
            elif words[:4] == ['shell', 'run-as', mod.APP, 'sha256sum']:
                output = hashlib.sha256(files[words[4]]).hexdigest()+'  '+words[4]
            elif words[:4] == ['shell', 'run-as', mod.APP, 'mv']:
                source, dest = words[-2:]
                if dest.startswith('files/photos/') and running[0]: restored_while_running[0] = True
                if dest == target and collision == 'race': files[target] = b'new photo'
                if not ('-n' in words and dest in files): files[dest] = files.pop(source)
            elif words[:5] == ['shell', 'run-as', mod.APP, 'test', '-e']:
                code = 0 if words[5] in files else 1
                if words[5] == target and collision.startswith('probe-'): code = 2
            if code and kwargs.get('check'): raise subprocess.CalledProcessError(code, command)
            return subprocess.CompletedProcess(command, code, output.encode(), b'')

        with tempfile.TemporaryDirectory(prefix='g2-queue-guard-') as directory:
            mod.ROOT = Path(directory)
            with patch.object(mod.importlib.util, 'spec_from_file_location', side_effect=lambda name, path: driver_spec if name == 'preserved_phone_io' else real_spec(name, path)), \
                 patch.object(mod.importlib.util, 'module_from_spec', side_effect=lambda s: driver if s is driver_spec else real_module(s)), \
                 patch.object(mod.subprocess, 'run', side_effect=fake_run), \
                 patch.object(mod.sys, 'argv', ['test-phone-preserved-queue.py', '--serial', 'PHONE_SERIAL', '--label', 'timeout']):
                with self.assertRaisesRegex(RuntimeError, 'four minutes'): mod.main()
            self.assertFalse(restored_while_running[0], 'original JPEG was exposed to the still-running diagnostic job')
            result = json.loads((mod.ROOT/'build/repair-oct14/timeout/queue-preservation.json').read_text(encoding='utf-8'))
            self.assertIn(['shell', 'am', 'force-stop', mod.APP], commands)
            return files, result, target

    def test_failed_fixture_stops_owned_process_before_restoring_original_queue(self):
        files, result, target = self.exercise()
        self.assertEqual(files, {target: b'original photo'})
        self.assertEqual(result['restoration_errors'], [])

    def test_failed_probe_does_not_replace_a_colliding_photo(self):
        files, result, target = self.exercise('probe-collision')
        self.assertEqual(files[target], b'new photo', 'failed existence check permitted overwriting another photo')
        self.assertEqual(files[result['holding_directory']+'/IMG_123.jpg'], b'original photo')
        self.assertTrue(result['restoration_errors'])

    def test_unknown_absence_does_not_authorize_restoration(self):
        files, result, target = self.exercise('probe-absent')
        self.assertNotIn(target, files)
        self.assertEqual(files[result['holding_directory']+'/IMG_123.jpg'], b'original photo')
        self.assertTrue(result['restoration_errors'])

    def test_collision_after_probe_does_not_overwrite_a_new_photo(self):
        files, result, target = self.exercise('race')
        self.assertEqual(files[target], b'new photo', 'restoration must use an atomic no-clobber move')
        self.assertEqual(files[result['holding_directory']+'/IMG_123.jpg'], b'original photo')
        self.assertTrue(result['restoration_errors'])

    def test_failed_stop_leaves_original_held_instead_of_exposing_it_to_live_job(self):
        files, result, target = self.exercise(stop_fails=True)
        self.assertNotIn(target, files)
        self.assertEqual(files[result['holding_directory']+'/IMG_123.jpg'], b'original photo')
        self.assertTrue(result['restoration_errors'])


if __name__ == '__main__': unittest.main()
