"""Replay transformed setter/handoff instructions against controlled preferences.

This narrow interpreter executes emitted branches/registers and observable calls.
It is not ART: Android lifecycle, dex verification and coroutine scheduling still
need the main agent's APK/device checks. Unknown instructions fail closed.
"""
import importlib.util
from pathlib import Path
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
AUTO = ROOT/'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation'
SETTINGS = ROOT/'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali'
spec = importlib.util.spec_from_file_location('autosend_behavior_patch', ROOT/'scripts/patch_autosend.py')
patch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch)


def method(text, name):
    return re.search(r'^\.method [^\n]*\b'+re.escape(name)+r'\(.*?^\.end method', text, re.M|re.S)[0]


class Cancelled(Exception):
    pass


class Replay:
    def __init__(self, enabled=True, active=True, service=True):
        self.enabled = enabled
        self.active = active
        self.has_service = service
        self.job = object()
        self.auto_job = self.job
        self.sends = 0
        self.cancels = 0
        self.writes = []
        self.regs = {'p0': 'settings', 'p1': {'service': 'service'}, 'v3': None, 'v5': self.job}

    def execute(self, code):
        lines = [s.strip() for s in code.splitlines() if s.strip() and not s.strip().startswith(('.', '#'))]
        labels = {line: i for i, line in enumerate(lines) if line.startswith(':')}
        pc = 0
        result = None
        while pc < len(lines):
            line = lines[pc]
            pc += 1
            if line.startswith(':') or line == 'nop':
                continue
            m = re.fullmatch(r'if-(eqz|nez) (\w+), (:\w+)', line)
            if m:
                zero = not self.regs[m[2]]
                if zero == (m[1] == 'eqz'):
                    pc = labels[m[3]]
                continue
            m = re.fullmatch(r'(?:move-result(?:-object)?) (\w+)', line)
            if m:
                self.regs[m[1]] = result
                continue
            m = re.fullmatch(r'const/(?:4|16) (\w+), (0x[0-9a-f]+)', line)
            if m:
                self.regs[m[1]] = int(m[2], 16)
                continue
            m = re.fullmatch(r'iget-object (\w+), (\w+), .*->([^:]+):.*', line)
            if m:
                self.regs[m[1]] = 'service' if m[3] == 'this$0' else 'delegate'
                continue
            m = re.fullmatch(r'sget-object (\w+), .*', line)
            if m:
                self.regs[m[1]] = 'static'
                continue
            m = re.fullmatch(r'aget-object (\w+), \w+, \w+', line)
            if m:
                self.regs[m[1]] = 'property'
                continue
            m = re.fullmatch(r'new-instance (\w+), .*Settings;', line)
            if m:
                self.regs[m[1]] = 'settings'
                continue
            m = re.fullmatch(r'invoke-[\w/-]+ \{([^}]+)\}, .*->([^ (]+)\(.*', line)
            if m:
                regs = m[1].split(', ')
                name = m[2]
                if name == 'ensureActive':
                    assert self.regs[regs[0]] is self.job
                    if not self.active:
                        raise Cancelled()
                elif name == '<init>':
                    assert [self.regs[r] for r in regs] == ['settings', 'service']
                elif name == 'getAutoSend':
                    assert self.regs[regs[0]] == 'settings'
                    result = self.enabled
                elif name == 'setValue':
                    self.enabled = bool(self.regs[regs[-1]])
                    self.writes.append(self.enabled)
                elif name == 'getInstance':
                    result = 'service' if self.has_service else None
                elif name == 'cancelAutoSend':
                    assert self.regs[regs[0]] == 'service'
                    assert self.writes == [False], 'timer cancelled before preference was saved'
                    self.active = False
                    self.auto_job = None
                    self.cancels += 1
                elif name == 'access$setAutoJob$p':
                    assert self.regs[regs[0]] == 'service'
                    self.auto_job = self.regs[regs[1]]
                elif name == 'sendPhotos':
                    assert self.regs[regs[-1]] == 'service'
                    self.sends += 1
                    result = None
                else:
                    raise AssertionError('unhandled call: '+line)
                continue
            if line.startswith('check-cast '):
                continue
            if line == 'return-void':
                return
            raise AssertionError('unhandled instruction: '+line)


class AutoSendBehaviorTest(unittest.TestCase):
    def handoff(self, replay, text=None):
        if text is None:
            text = patch.transform_countdown((AUTO/'SnapService$autoSend$auto$1.smali').read_text(encoding='utf-8'))
        body = method(text, 'invokeSuspend')
        # Include the normal-cleanup label: the disabled branch must reach it.
        block = body[body.index('    :cond_1\n'):body.index('    :cond_2\n')+len('    :cond_2\n')]
        # Error UI is irrelevant for a successful send; exercise through its null-result branch.
        block = block[:block.index('    if-eqz v2, :cond_2')+len('    if-eqz v2, :cond_2')]+'\n    :cond_2\n'
        replay.execute(block)

    def setter(self, replay, enabled):
        original = SETTINGS.read_text(encoding='utf-8')
        transform = getattr(patch, 'transform_settings', lambda text: text)
        replay.regs['p1'] = enabled
        replay.execute(method(transform(original), 'setAutoSend'))

    def test_disabled_preference_blocks_send_without_detaching_the_job(self):
        r = Replay(enabled=False)
        self.handoff(r)
        self.assertEqual(r.sends, 0)
        self.assertIs(r.auto_job, r.job)

    def test_enabled_preference_hands_off_exactly_once(self):
        r = Replay()
        self.handoff(r)
        self.assertEqual(r.sends, 1)
        self.assertIsNone(r.auto_job)

    def test_cancelled_job_never_reaches_send_even_when_enabled(self):
        r = Replay(active=False)
        with self.assertRaises(Cancelled):
            self.handoff(r)
        self.assertEqual(r.sends, 0)
        self.assertIs(r.auto_job, r.job)

    def test_disabling_saves_then_cancels_pending_countdown(self):
        r = Replay()
        self.setter(r, False)
        self.assertEqual(r.writes, [False])
        self.assertEqual(r.cancels, 1)
        self.assertFalse(r.active)
        self.assertIsNone(r.auto_job)

    def test_enabling_does_not_cancel_or_start_a_countdown(self):
        r = Replay()
        self.setter(r, True)
        self.assertEqual(r.writes, [True])
        self.assertEqual(r.cancels, 0)
        self.assertEqual(r.sends, 0)

    def test_disabling_without_connected_service_still_saves(self):
        r = Replay(service=False)
        self.setter(r, False)
        self.assertEqual(r.writes, [False])
        self.assertEqual(r.cancels, 0)

    def test_apply_installs_both_guards_in_a_supplied_checkout(self):
        with tempfile.TemporaryDirectory(prefix='g2snap-autosend-patch-') as directory:
            root = Path(directory)
            countdown = root/'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/SnapService$autoSend$auto$1.smali'
            settings = root/'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali'
            auto = (AUTO/countdown.name).read_text(encoding='utf-8')
            original = SETTINGS.read_text(encoding='utf-8')
            # Main may already have applied the scripts in the shared checkout.
            auto = re.sub(r'    # autosend-preference-before-send\n.*?\n\n', '', auto, flags=re.S)
            original = re.sub(r'    # autosend-cancel-on-disable\n.*?    :autosend_setting_done\n\n', '', original, flags=re.S)
            for path, text in ((countdown, auto), (settings, original)):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')
            patch.apply(root, include_runner=False)
            r = Replay()
            r.regs['p1'] = False
            r.execute(method(settings.read_text(encoding='utf-8'), 'setAutoSend'))
            self.assertEqual(r.cancels, 1, 'apply omitted the settings hook')
            r = Replay(enabled=False)
            self.handoff(r, countdown.read_text(encoding='utf-8'))
            self.assertEqual(r.sends, 0, 'apply omitted the handoff guard')
            first = (countdown.read_bytes(), settings.read_bytes())
            patch.apply(root, include_runner=False)
            self.assertEqual(first, (countdown.read_bytes(), settings.read_bytes()))


if __name__ == '__main__':
    unittest.main()
