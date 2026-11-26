"""Regression checks for the executable smali hooks, not the jadx reference copy."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class EngineWiringTest(unittest.TestCase):
    maxDiff = 300
    def test_saved_character_limit_cannot_cut_a_solution(self):
        settings = (ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali').read_text(encoding='utf-8')
        getter = re.search(r'\.method public final getMaxChars\(\)I.*?\.end method', settings, re.S)[0]
        self.assertNotIn('getValue', getter, 'old saved max_chars still truncates solutions')
        self.assertIn('const/4 v0, 0x0', getter)
    def test_detailed_default_does_not_truncate_at_three_thousand(self):
        settings = (ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali').read_text(encoding='utf-8')
        default = re.search(r'const-string v1, "max_chars"\s+const/(?:4|16) v2, (0x\w+)', settings)
        self.assertIsNotNone(default)
        self.assertEqual(int(default[1], 16), 0, 'fresh installations truncate the detailed default prompt')
    def test_settings_property_names_are_not_translated(self):
        settings = (ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/SettingsActivity.smali').read_text(encoding='utf-8')
        self.assertTrue('"pkgDeepSeek"' in settings)
        self.assertTrue('"pkgИИ-приложение"' not in settings)

    def test_gallery_expected_count_survives_coroutine_copy(self):
        loop = (ROOT / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner$waitPhotos$result$1.smali').read_text(encoding='utf-8')
        self.assertTrue(loop.count('->$expectedCount:I') >= 3, 'actual attachment count missing from coroutine')
        self.assertIn('photosVisible(Ljava/lang/String;IIII)Z', loop)

    def test_upload_can_still_block_send_after_legacy_deadline(self):
        runner = (ROOT / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali').read_text(encoding='utf-8')
        press = re.search(r'\.method static final pressSend\$lambda\$0\(.*?\.end method', runner, re.S)[0]
        self.assertIn('ProviderUi;->uploadBlocked', press)

    def test_immediate_auto_send_is_not_clamped_to_five_seconds(self):
        settings = (ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali').read_text(encoding='utf-8')
        constructor = settings[settings.index('    # "auto-send-range"'):] if '    # "auto-send-range"' in settings else settings[settings.index('    .line 47\n'):]
        match = re.search(r'const/4 v3, (0x\w+)', constructor)
        self.assertEqual(int(match[1], 16), 0, 'auto send still forces a minimum delay')

    def test_upload_timeout_uses_the_selected_provider(self):
        runner = (ROOT / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali').read_text(encoding='utf-8')
        wait = re.search(r'\.method private final waitPhotos\(.*?\.end method', runner, re.S)[0]
        self.assertTrue('ProviderPreferences;->uploadWait' in wait, 'upload timeout still hardcoded')

    def test_quiet_range_keeps_its_shared_sixty_second_register(self):
        settings = (ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali').read_text(encoding='utf-8')
        start = settings.index('const-string v3, "auto_send_sec"')
        end = settings.index('const-string v0, "search_off"', start)
        part = settings[start:end]
        last_v4 = re.findall(r'const/16 v4, (0x\w+)', part)[-1]
        self.assertEqual(int(last_v4, 16), 60, 'shared upper bound was overwritten by auto-send default')

    def test_calibration_is_scoped_to_the_selected_app(self):
        settings = (ROOT / 'app-smali/smali_classes5/io/github/ewfefrs/g2snap/Settings.smali').read_text(encoding='utf-8')
        for name in ('signature', 'learned', 'setSignature', 'setLearned'):
            method = re.search(r'\.method public final ' + name + r'\(.*?\.end method', settings, re.S)[0]
            self.assertIn('ProviderPreferences;', method, name)


if __name__ == '__main__':
    unittest.main()
