"""Diagnostic provenance must not turn a stale phone log into a passing new run."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
OLD='12:00:00.001  Старт: режим=FULL, фото=1, Android 33\n12:00:02.000  Готово: Ответ в Teleprompt\n12:00:02.000  ⏱ Итого 2 с\n'


class DeviceEvidenceTest(unittest.TestCase):
    def module(self):
        spec=importlib.util.spec_from_file_location('device_repair_evidence',ROOT/'scripts/device-repair-check.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

    def test_cleanup_append_cannot_be_mistaken_for_a_new_success(self):
        mod=self.module()
        self.assertFalse(mod.fresh_run(OLD,OLD+'12:00:07.000  Новый чат не найден\n'))

    def test_new_start_header_distinguishes_new_terminal_run(self):
        mod=self.module()
        self.assertTrue(mod.fresh_run(OLD,OLD.replace('12:00:00.001','12:01:00.001')))
        self.assertTrue(mod.fresh_run('',OLD))
        self.assertFalse(mod.fresh_run(OLD,'Готово: Ответ в Teleprompt\nИтого 2 с'))

    def exercise(self,locked):
        mod=self.module()
        with tempfile.TemporaryDirectory(prefix='g2-evidence-') as directory:
            mod.ROOT=Path(directory)
            def run(args,**kwargs):
                words=list(map(str,args[3:]));data=''
                if words==['shell','run-as',mod.APP,'ls','files/diag']:data='last-run.log\n'
                elif words==['exec-out','run-as',mod.APP,'cat','files/diag/last-run.log']:data=OLD
                elif words==['shell','pm','path',mod.APP]:data='package:/test/base.apk\n'
                elif words[:2]==['shell','sha256sum']:data='a'*64+'  /test/base.apk\n'
                elif words==['shell','dumpsys','window']:data='isKeyguardShowing=true' if locked else ''
                return subprocess.CompletedProcess(args,0,stdout=data.encode('utf-8'),stderr=b'')
            argv=['device-repair-check.py','--label','provenance']
            if locked:argv+=['--fixture',str(Path(directory)/'test.jpg')]
            with patch.object(mod.subprocess,'run',side_effect=run),patch.object(mod.sys,'argv',argv):
                if locked:
                    with self.assertRaisesRegex(RuntimeError,'Unlock'):mod.main()
                else:mod.main()
            output=Path(directory)/'build/repair-oct14/provenance'
            self.assertEqual((output/'last-run.log').read_text(encoding='utf-8'),OLD)
            self.assertTrue((output/'run-evidence.json').exists(),'collection/failure must record whether this run actually started')
            return json.loads((output/'run-evidence.json').read_text(encoding='utf-8'))

    def test_collection_with_old_success_is_explicitly_not_a_new_run(self):
        evidence=self.exercise(False)
        self.assertEqual(evidence['status'],'collected-only')
        self.assertFalse(evidence['current_run'])
        self.assertFalse(evidence['run_attempted'])
        self.assertEqual(evidence['installed_apk_sha256'],'a'*64)

    def test_locked_phone_cannot_attribute_old_success_to_installed_build(self):
        evidence=self.exercise(True)
        self.assertEqual(evidence['status'],'failed')
        self.assertEqual(evidence['phase'],'screen-preflight')
        self.assertFalse(evidence['run_attempted'])
        self.assertFalse(evidence['current_run'])
        self.assertIn('Unlock',evidence['error'])


if __name__=='__main__':unittest.main()
