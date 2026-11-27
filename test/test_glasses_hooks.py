"""Direct glasses hooks: idempotent patcher, Delivery right before toEven, «Очки» button, settings switch."""
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/patch_glasses.py'
RUNNER = ROOT / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali'
MAIN = ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/MainActivity.smali'
MANIFEST = ROOT / 'app-smali/AndroidManifest.xml'
SETTINGS_UI = ROOT / 'src/io/github/ewfefrs/g2snap/automation/EngineSettingsUi.java'
BUILD = ROOT / 'scripts/build-fix.ps1'
GL = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'


def patcher():
    if not SCRIPT.exists():
        raise AssertionError('missing scripts/patch_glasses.py')
    spec = importlib.util.spec_from_file_location('patch_glasses_test', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read(path):
    return path.read_text(encoding='utf-8').replace('\r\n', '\n')


def method(text, name):
    m = re.search(r'^\.method (?:[\w$]+ )*' + re.escape(name) + r'\(.*?^\.end method', text, re.M | re.S)
    if not m:
        raise AssertionError('Missing method: ' + name)
    return m[0]


def unpatch_runner(text):
    """Strip the glasses hooks: reconstructs the pre-hook Runner as a fixture."""
    text = re.sub(r'    # glasses-direct-delivery\n.*?    :glasses_teleprompt\n', '', text, flags=re.S)
    text = re.sub(r'    # glasses-chat-answer\n.*?\n\n', '', text, flags=re.S)
    text = text.replace('    :glasses_direct_success\n', '')
    text = re.sub(r'    # glasses-chat-finish\n.*?    if-nez v3, :glasses_chat_finish\n', '', text, flags=re.S)
    return text.replace('    :glasses_chat_finish\n', '')


class GlassesHooksTest(unittest.TestCase):
    def setUp(self):
        self.mod = patcher()
        self.runner = read(RUNNER)
        self.main = read(MAIN)

    def test_runner_patch_is_idempotent_and_reproducible(self):
        once = self.mod.transform_runner(self.runner)
        self.assertEqual(once, self.mod.transform_runner(once), 'second run changes Runner')
        base = unpatch_runner(once)
        self.assertNotIn('Delivery;', base)
        self.assertEqual(self.mod.transform_runner(base), once, 'patch does not apply from the unhooked Runner')
        self.assertEqual(once.count('glasses/Delivery;->deliver('), 1)
        self.assertEqual(once.count('glasses/Delivery;->chatAnswer('), 1)
        self.assertEqual(once.count('glasses/Delivery;->quietFinish('), 1)

    def test_checkout_already_carries_the_hooks(self):
        self.assertEqual(self.mod.transform_runner(self.runner), self.runner, 'run scripts/patch_glasses.py')
        self.assertEqual(self.mod.transform_main(self.main), self.main, 'run scripts/patch_glasses.py')

    def test_delivery_is_the_last_call_before_to_even(self):
        run = method(self.mod.transform_runner(self.runner), 'run')
        hook = run.index('glasses/Delivery;->deliver(')
        to_even = run.index('Runner;->toEven$default(')
        self.assertLess(hook, to_even)
        between = run[hook:run.rindex('\n', 0, to_even)].splitlines()[1:]
        calls = [l for l in between if 'invoke' in l and 'nullOutSpilledVariable' not in l]
        self.assertEqual(calls, [], 'other calls between Delivery.deliver and toEven: %r' % calls)
        # The direct branch skips Teleprompt and joins the existing success path.
        block = run[run.rindex('# glasses-direct-delivery', 0, hook):to_even]
        self.assertIn('Mode;->EVEN_TEST', block, 'lock commands (EVEN_TEST) must keep going to Teleprompt')
        self.assertIn('if-eqz v3, :glasses_teleprompt', block)
        self.assertIn('goto :glasses_direct_success', block)
        target = run.index('    :glasses_direct_success\n')
        self.assertLess(target, hook, 'direct success must reuse the DEEPSEEK_TEST success branch')
        self.assertIn('Runner;->success(', run[target:run.index('.end method', target)].split(':cond_b')[0])
        # The last-answer save stays before delivery.
        self.assertLess(run.index('Settings;->setLastAnswer('), hook)

    def test_chat_answer_only_on_the_ai_test_branch(self):
        run = method(self.mod.transform_runner(self.runner), 'run')
        chat = run.index('glasses/Delivery;->chatAnswer(')
        branch = run.rindex('Mode;->DEEPSEEK_TEST', 0, chat)
        self.assertNotIn('invoke', run[branch:run.rindex('\n', 0, chat)].split('\n', 1)[1])
        self.assertLess(chat, run.index('    :glasses_direct_success\n'))

    def test_chat_finish_skips_only_the_settings_jump(self):
        finish = method(self.mod.transform_runner(self.runner), 'finish')
        hook = finish.index('glasses/Delivery;->quietFinish(')
        self.assertLess(hook, finish.index('SettingsActivity;'))
        self.assertLess(finish.index('Runner;->openApp(', hook), finish.index('    :glasses_chat_finish\n'))

    def test_main_activity_on_create_adds_the_glasses_button(self):
        once = self.mod.transform_main(self.main)
        self.assertEqual(once, self.mod.transform_main(once))
        create = method(once, 'onCreate')
        self.assertEqual(create.count('glasses/GlassesUiHooks;->attach(Landroid/app/Activity;)V'), 1)
        self.assertLess(create.index('setupTapToFocus()V'), create.index('GlassesUiHooks;->attach('))
        base = once.replace('\n    # glasses-button\n    invoke-static {p0}, Lio/github/ewfefrs/g2snap/glasses/GlassesUiHooks;->attach(Landroid/app/Activity;)V\n', '')
        self.assertEqual(self.mod.transform_main(base), once)

    def test_manifest_has_bluetooth_permissions_once(self):
        text = MANIFEST.read_text(encoding='utf-8')
        once = self.mod.transform_manifest(text)
        self.assertEqual(once, self.mod.transform_manifest(once))
        self.assertEqual(once.count('android.permission.BLUETOOTH_CONNECT"'), 1)
        self.assertIn('android:name="android.permission.BLUETOOTH_SCAN" android:usesPermissionFlags="neverForLocation"', once)
        self.assertEqual(once, text, 'run scripts/patch_glasses.py')

    def test_settings_switch_and_build_wiring(self):
        ui = SETTINGS_UI.read_text(encoding='utf-8')
        self.assertIn('Вывод на очки', ui)
        self.assertIn('"glasses_direct", true', ui)
        self.assertIn('patch_glasses.py', BUILD.read_text(encoding='utf-8'))

    def test_direct_title_does_not_claim_the_glasses_showed_it(self):
        once = self.mod.transform_runner(self.runner)
        self.assertIn(self.mod.smali_string('Ответ передаётся на очки'), once)
        self.assertNotIn(self.mod.smali_string('Ответ на очках (напрямую)'), once)
        old = once.replace(self.mod.smali_string('Ответ передаётся на очки'), self.mod.smali_string('Ответ на очках (напрямую)'))
        self.assertEqual(self.mod.transform_runner(old), once, 'old hook title is not migrated')

    def test_every_failed_connect_reports_failure_explicitly(self):
        link = (GL / 'GlassesLink.java').read_text(encoding='utf-8')
        do_connect = link[link.index('private void doConnect()'):link.index('private void scan(')]
        returns = do_connect.count('return;')
        self.assertEqual(do_connect.count('ui.failed(FAIL_'), returns - 1, 'a failed attempt without failed()')
        service = (GL / 'GlassesService.java').read_text(encoding='utf-8')
        self.assertIn('public void failed(int kind)', service)
        self.assertNotIn('startsWith("Очки не найдены")', service)
        self.assertIn('kind != GlassesLink.FAIL_BLUETOOTH', service, 'connect failures must offer to stop Even')
        self.assertIn('ui::onDisconnected', service[service.index('public void lost()'):])

    def test_chat_and_fallback_state_rules(self):
        d = (GL / 'Delivery.java').read_text(encoding='utf-8')
        failed = d[d.index('public static void failed('):d.index('private static <T> T field(')]
        self.assertNotIn('chatReq = null', failed, 'a chat error would reopen the settings screen')
        self.assertIn('teleprompting = null', failed)
        self.assertIn('TELEPROMPT_STALE_MS', d)
        deliver = d[d.index('public static boolean deliver('):d.index('private static void waitOrTeleprompt(')]
        self.assertLess(deliver.index('releaseForEven('), deliver.index('return false;\n            }\n            if (!GlassesService.permitted'))
        wait = d[d.index('private static void waitOrTeleprompt('):d.index('private static void teleprompt(')]
        self.assertLess(wait.index('releaseForEven('), wait.index('teleprompt(answer, 0)'))

    def test_glasses_classes_exist_with_hook_signatures(self):
        delivery = (GL / 'Delivery.java').read_text(encoding='utf-8')
        self.assertIn('public static boolean deliver(Context ctx, String answer)', delivery)
        self.assertIn('public static void chatAnswer(Object runner, String raw)', delivery)
        self.assertIn('public static boolean quietFinish(Object runner)', delivery)
        self.assertIn('public static void failed(Object runner, Exception error)', delivery)
        hooks = (GL / 'GlassesUiHooks.java').read_text(encoding='utf-8')
        self.assertIn('public static void attach(Activity a)', hooks)
        self.assertIn('com.even.sg', hooks)
        self.assertIn('ACTION_APPLICATION_DETAILS_SETTINGS', hooks)

    def test_glasses_pill_has_no_visible_label(self):
        hooks = (GL / 'GlassesUiHooks.java').read_text(encoding='utf-8')
        code = chr(10).join(l for l in hooks.splitlines() if not l.strip().startswith(('*', '//', '/*')))
        self.assertNotIn('pill.setText(LABEL', code)
        self.assertNotIn('LABEL + "…"', code)
        self.assertEqual(code.count('pill.setText("")'), 2, 'empty text at creation and on every render')
        self.assertIn('pill.setContentDescription(LABEL);', code)
        self.assertIn('static final String LABEL = "Очки";', code)
        render = code[code.index('private void render()'):code.index('private void showStopEven()')]
        self.assertIn('bg.setColor(on ? GREEN : busy ? AMBER : GREY);', render)
        self.assertIn('pill.setOnClickListener(v -> tap());', code)
        self.assertIn('pill.setOnLongClickListener(', code)
        self.assertIn('GlassesService.disconnect(act);', code)
        service = (GL / 'GlassesService.java').read_text(encoding='utf-8')
        self.assertIn('public static void connect(Context c)', service)
        self.assertIn('public static boolean isConnected()', service)
        lifecycle = (ROOT / 'src/io/github/ewfefrs/g2snap/automation/EngineLifecycle.java').read_text(encoding='utf-8')
        self.assertIn('"io.github.ewfefrs.g2snap.glasses.Delivery"', lifecycle)
        self.assertIn('glassesFailed(runner, error);', lifecycle)


if __name__ == '__main__':
    unittest.main()
