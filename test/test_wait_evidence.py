"""The real wait harness must reject an incomplete new run, even for negative tests."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class WaitEvidenceTest(unittest.TestCase):
    def exercise(self, mode):
        spec = importlib.util.spec_from_file_location('wait_evidence', ROOT/'scripts/test-wait-emulator.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        clock, reads = [0.0], [0]
        baseline = '12:00:00.000  Старт: old\nГотово: old success\nИтого 2 с\n'
        new_log = '13:00:00.000  Старт: FULL фото=1\n13:00:01.000  Жду ответ ИИ-приложения\n'
        if mode == 'missing-total': new_log += '13:00:02.000  ОШИБКА: ИИ-приложение показало ошибку\n'
        if mode == 'terminal': new_log += '13:00:02.000  ОШИБКА: ИИ-приложение показало ошибку\n13:00:02.100  ⏱ Итого: 2 с\n'
        if mode.startswith('empty-'):
            new_log += ('13:00:01.500  Открываю ИИ-приложение\n'
                        '13:00:02.000  Буфер ещё не готов — повторно читаю без нового нажатия\n'
                        '13:00:03.000  Буфер после «Копировать»: -1 симв., свежий=null\n'
                        '13:00:03.100  ОШИБКА на шаге «Копирую ответ»\n13:00:03.200  ⏱ Итого: 3 с\n')
            if mode == 'empty-no-retry':
                new_log = new_log.replace('13:00:02.000  Буфер ещё не готов — повторно читаю без нового нажатия\n', '')
        if mode == 'old-cleanup': new_log = baseline.replace('Готово: old success\n', '')+'12:00:03.000  ОШИБКА: ИИ-приложение\n⏱ Итого: 3 с\n'

        def adb(*args, **kwargs):
            if args == ('shell', 'getprop', 'ro.kernel.qemu'): return '1\n'
            if args == ('shell', 'pm', 'path', mod.APP): return 'package:/test/base.apk\n'
            if args[:2] == ('shell', 'sha256sum'): return '3'*64+'  /test/base.apk\n'
            if args[:3] == ('shell', 'settings', 'get'): return 'null\n'
            if args == ('exec-out', 'run-as', mod.APP, 'cat', 'shared_prefs/g2snap.xml'): return '<map/>\n'
            if args == ('shell', 'dumpsys', 'accessibility'): return 'Bound services:{Service[label=G2'
            if args == ('exec-out', 'run-as', mod.APP, 'cat', 'files/diag/last-run.log'):
                reads[0] += 1
                return baseline if reads[0] == 1 else new_log
            if args[:2] == ('logcat', '-d'):
                if mode.startswith('empty-'):
                    return ('DSMOCK SEND CLICK 1\nDSMOCK SENT prompt=test\nDSMOCK ANSWER shown\n'
                            'DSMOCK COPY pressed\nDSMOCK COPY remains empty\n')
                return 'CHATMOCK SEND CLICK 1\nCHATMOCK SENT prompt=test\nCHATMOCK ERROR shown\n'
            if args == ('shell', 'run-as', mod.APP, 'ls', 'files/photos'): return 'IMG_123.jpg\n'
            return ''

        with tempfile.TemporaryDirectory(prefix='g2-wait-evidence-') as directory:
            mod.ROOT = Path(directory)
            with patch.object(mod, 'adb', side_effect=adb), \
                 patch.object(mod.time, 'sleep', side_effect=lambda s: clock.__setitem__(0, clock[0]+s)), \
                 patch.object(mod.time, 'monotonic', side_effect=lambda: clock[0]), \
                 patch.object(mod.sys, 'argv', ['test-wait-emulator.py', '--scenario', 'empty-copy' if mode.startswith('empty-') else 'explicit-error', '--label', mode]):
                if mode in ('terminal', 'empty-terminal'): mod.main()
                else:
                    with self.assertRaises(AssertionError, msg='negative fixture without a new terminal run must fail'):
                        mod.main()
            result = json.loads(next(mod.ROOT.rglob('result.json')).read_text(encoding='utf-8'))
            if mode in ('terminal', 'empty-terminal'): self.assertEqual(result['errors'], [])
            else: self.assertTrue(result['errors'], 'failure must be durable in the result, not just console')

    def test_incomplete_new_run_cannot_pass_explicit_error_scenario(self): self.exercise('incomplete')
    def test_error_without_cleanup_total_does_not_count_as_completed(self): self.exercise('missing-total')
    def test_append_to_old_run_cannot_be_a_fresh_failure(self): self.exercise('old-cleanup')
    def test_fresh_terminal_provider_failure_remains_a_valid_negative_test(self): self.exercise('terminal')
    def test_bounded_empty_clipboard_failure_allows_the_required_copy_click(self): self.exercise('empty-terminal')
    def test_empty_clipboard_without_its_native_reread_is_not_verified(self): self.exercise('empty-no-retry')


if __name__ == '__main__': unittest.main()
