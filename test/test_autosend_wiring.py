"""Countdown may sleep the display, but must keep CPU and cancellation cleanup."""
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
AUTO = 'Lio/github/ewfefrs/g2snap/automation/'
SMALI = ROOT / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation'
SCRIPT = ROOT / 'scripts/patch_autosend.py'


def transform(name, text):
    if not SCRIPT.exists():
        return text  # Existing executable code is the pre-fix regression fixture.
    spec = importlib.util.spec_from_file_location('patch_autosend_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, name)(text)


def method(text, name):
    match = re.search(r'^\.method (?:\w+ )*' + re.escape(name) + r'\(.*?^\.end method', text, re.M | re.S)
    if not match:
        raise AssertionError('Missing method: ' + name)
    return match[0]


class AutoSendWiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_auto = (SMALI / 'SnapService$autoSend$auto$1.smali').read_text(encoding='utf-8')
        cls.original_runner = (SMALI / 'Runner.smali').read_text(encoding='utf-8')
        cls.service = (SMALI / 'SnapService.smali').read_text(encoding='utf-8')

    def setUp(self):
        self.auto = transform('transform_countdown', self.original_auto)
        self.runner = transform('transform_runner', self.original_runner)
        self.body = method(self.auto, 'invokeSuspend')

    def test_countdown_allows_idle_screen_off(self):
        self.assertNotIn('ScreenKeeper;->hold()Z', self.body,
                         'countdown still prevents the display from sleeping')
        self.assertNotIn('ScreenKeeper;->release()Z', self.body,
                         'countdown must not release a hold owned by the Runner')
        self.assertNotIn('SnapService;->getKeeper()', self.body)

    def test_cpu_is_held_and_released_on_normal_and_exception_paths(self):
        self.assertEqual(self.body.count('SnapService;->cpuHold()V'), 1)
        self.assertEqual(self.body.count('SnapService;->cpuRelease()V'), 2)
        self.assertLess(self.body.index('SnapService;->cpuRelease()V'),
                        self.body.index('return-object', self.body.index(':cond_2')))
        catch = self.body[self.body.index(':goto_2'):]
        self.assertLess(catch.index('SnapService;->cpuRelease()V'), catch.index('throw v2'))

    def test_cancellation_is_checked_before_detaching_job_or_sending(self):
        boundary = self.body[self.body.index('    :cond_1\n'):self.body.index('    :cond_2\n')]
        check = boundary.find('JobKt;->ensureActive(Lkotlinx/coroutines/Job;)V')
        self.assertGreaterEqual(check, 0, 'expired cancelled timer can still hand off to Sender')
        self.assertLess(check, boundary.index('SnapService;->access$setAutoJob$p'))
        self.assertLess(check, boundary.index('Sender;->sendPhotos('))
        self.assertIn('invoke-static {v5}, Lkotlinx/coroutines/JobKt;->ensureActive', boundary)

    def test_cancelled_delay_and_replacement_countdown_keep_existing_guards(self):
        resume = self.body[self.body.index(':pswitch_0'):self.body.index(':pswitch_1')]
        self.assertIn('ResultKt;->throwOnFailure', resume)
        self.assertIn('.catchall', resume)
        for branch in ('if-ne v2, v5, :cond_4', 'if-ne v5, v4, :cond_6'):
            self.assertIn(branch, self.body, 'old timer must not clear a replacement countdown')
        cancel = method(self.service, 'cancelAutoSend')
        self.assertIn('Job;->cancel$default', cancel)
        self.assertIn('JobBus;->getAutoSend()', cancel)

    def test_existing_countdown_ticks_and_zero_second_send_remain(self):
        self.assertIn('if-lez v4, :cond_1', self.body)
        self.assertIn('const-wide/16 v7, 0x3e8', self.body)
        self.assertIn('DelayKt;->delay', self.body)
        self.assertIn('add-int/lit8 v2, v2, -0x1', self.body)
        self.assertIn('goto :goto_0', self.body)
        self.assertEqual(self.body.count('Sender;->sendPhotos('), 1)
        self.assertNotIn('AlarmManager', self.body)

    def test_unlock_wait_has_clear_message_and_original_timeout(self):
        screen = method(self.runner, 'ensureScreen')
        self.assertIn('Телефон заблокирован — разблокируйте его для продолжения', screen)
        self.assertIn('const-wide/32 v2, 0x124f80', screen, '20-minute unlock wait changed')
        self.assertIn('const-wide/16 v4, 0x3e8', screen)
        secure = screen[screen.index('    :cond_6\n'):screen.index('    :pswitch_data_0\n')]
        self.assertIn('Blackout;->hide()', secure)
        self.assertNotIn('WakeActivity', secure, 'secure PIN wait must not wake the display')
        self.assertNotIn('JobState', screen, 'unlock prompt must not replace the current step')

    def test_runner_resource_cleanup_and_other_methods_unchanged(self):
        self.assertEqual(method(self.runner, 'run'), method(self.original_runner, 'run'))
        self.assertEqual(method(self.runner, 'capture'), method(self.original_runner, 'capture'))
        run = method(self.runner, 'run')
        for keep in ('ScreenKeeper;->hold()Z', 'ScreenKeeper;->release()Z',
                     'SnapService;->cpuRelease()V', 'Blackout;->hide()V'):
            self.assertIn(keep, run)

    def test_coroutine_labels_and_handlers_do_not_change(self):
        def control(text):
            return [line.strip() for line in re.findall(
                r'^\s*(?::[\w_]+|\.catchall[^\n]+|\.packed-switch[^\n]*|\.end packed-switch)\s*$', text, re.M)]
        self.assertEqual(control(self.auto), control(self.original_auto))
        self.assertEqual(control(self.runner), control(self.original_runner))

    def test_reapply_is_idempotent(self):
        self.assertEqual(transform('transform_countdown', self.auto), self.auto)
        self.assertEqual(transform('transform_runner', self.runner), self.runner)
        original = (ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali').read_text(encoding='utf-8')
        settings = transform('transform_settings', original)
        self.assertEqual(transform('transform_settings', settings), settings)

    def test_preference_guard_reaches_existing_cleanup_inside_try(self):
        boundary = self.body[self.body.index('    :cond_1\n'):self.body.index('    :cond_2\n')]
        check = boundary.index('Settings;->getAutoSend()Z')
        self.assertLess(check, boundary.index('SnapService;->access$setAutoJob$p'))
        self.assertIn('if-eqz v6, :cond_2', boundary)
        self.assertLess(self.body.index('    :try_start_2\n'), self.body.index('# autosend-preference-before-send'))
        self.assertLess(self.body.index('# autosend-preference-before-send'), self.body.index('    :try_end_2\n'))
        self.assertIn('SnapService;->cpuRelease()V', self.body[self.body.index('    :cond_2\n'):])


if __name__ == '__main__':
    unittest.main()
