"""Lifecycle hooks must leave a failed chat intact without skipping run cleanup."""
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali'
SCRIPT = ROOT / 'scripts/patch_lifecycle.py'
AUTO = 'Lio/github/ewfefrs/g2snap/automation/'


def transform(text):
    if not SCRIPT.exists():
        return text  # The existing runner is the regression fixture before the hook exists.
    spec = importlib.util.spec_from_file_location('patch_lifecycle_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.transform_runner(text)


def method(text, name):
    match = re.search(r'^\.method (?:\w+ )*' + re.escape(name) + r'\(.*?^\.end method', text, re.M | re.S)
    if not match:
        raise AssertionError('Missing method: ' + name)
    return match[0]


class LifecycleWiringTest(unittest.TestCase):
    def setUp(self):
        self.original = RUNNER.read_text(encoding='utf-8').replace('\r\n', '\n')
        self.patched = transform(self.original)

    def test_failed_finish_returns_before_navigation(self):
        finish = method(self.patched, 'finish')
        guard = finish.find('EngineLifecycle;->allowFinish(')
        self.assertGreaterEqual(guard, 0, 'failed runs still reach new-chat/Home cleanup')
        self.assertLess(guard, finish.find('instance-of'), 'guard runs after navigation can suspend')
        blocked = finish[guard:finish.index('\n    :lifecycle_finish_continue', guard)]
        self.assertIn('return-object', blocked, 'failed finish must return to outer resource cleanup')

    def test_failure_and_success_record_per_runner_outcome(self):
        failure = method(self.patched, 'failure')
        success = method(self.patched, 'success')
        self.assertIn('EngineLifecycle;->failed(', failure, 'failure is not recorded before finish')
        self.assertIn('EngineLifecycle;->delivered(', success, 'only confirmed success should permit finish')

    def test_error_report_is_blocked_before_any_even_automation(self):
        report = method(self.patched, 'reportOnGlasses')
        guard = report.find('EngineLifecycle;->suppressErrorReport(')
        self.assertGreaterEqual(guard, 0, 'failure still creates an ERROR script in Even')
        self.assertLess(guard, report.find('instance-of'))
        self.assertIn('return-object', report[guard:report.index('\n    :lifecycle_report_continue', guard)])

    def test_previous_generation_is_checked_before_new_chat_click(self):
        locate = method(self.patched, 'newChat$lambda$0')
        guard = locate.find('EngineLifecycle;->checkNewChat(')
        self.assertGreaterEqual(guard, 0, 'new chat can discard an ongoing previous request')
        self.assertLess(guard, locate.find('Runner;->locate('))

    def test_run_finally_cleanup_remains_unchanged(self):
        run = method(self.patched, 'run')
        self.assertEqual(run, method(self.original, 'run'))
        for release in ('Blackout;->hide()V', 'ScreenKeeper;->release()Z', 'SnapService;->cpuRelease()V'):
            self.assertIn(release, run)

    def test_screen_preparation_is_checked_before_coroutine_dispatch(self):
        screen = method(self.patched, 'ensureScreen')
        hook = screen.find('FixRecovery;->prepare(')
        self.assertGreaterEqual(hook, 0, 'initial unlock wait is not visibly cancellable')
        self.assertLess(hook, screen.find('instance-of'))
        self.assertIn('invoke-static/range {p0 .. p1}', screen[:screen.find('instance-of')])

    def test_failure_after_fresh_chat_is_checked_before_home(self):
        finish = method(self.patched, 'finish')
        fresh = finish.find('Runner;->freshDeepSeekChat(')
        home = finish.find('Settings;->getReturnToApp()', fresh)
        self.assertIn('EngineLifecycle;->allowNavigation(', finish[fresh:home],
                      'a failed fresh-chat check must not be followed by App/Home navigation')

    def test_reapplying_hooks_is_idempotent(self):
        self.assertEqual(transform(self.patched), self.patched)


if __name__ == '__main__':
    unittest.main()
