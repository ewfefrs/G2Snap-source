"""Drawing rules in the prompts: shared fragment, {DRAW_RULES} expansion, Prompts.java, example validity."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import prompt_text  # noqa: E402

GLASSES = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
SOURCES = [GLASSES / n for n in ('Drawing.java', 'DrawParser.java', 'Prompts.java')]
FENCE = re.compile(r'```g2draw\n(.*?)\n```', re.S)


def examples():
    return FENCE.findall(prompt_text.read('draw-rules.txt'))


DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.nio.file.*;
public class PromptsDriver {
    public static void main(String[] a) throws Exception {
        String[] js = new String(Files.readAllBytes(Paths.get(a[0])), "UTF-8").split("\n---\n");
        for (String j : js) {
            Drawing d = DrawParser.parse(j);
            System.out.println("parsed " + (d.threeD ? "3d" : "2d") + " " + d.points.size() + " " + d.plots.size());
        }
        Files.write(Paths.get(a[1]), Prompts.chat("2+2").getBytes("UTF-8"));
        Files.write(Paths.get(a[1] + ".chosen"), Prompts.chatChosen("Сколько будет 2+", "Сколько будет 2+2×2?").getBytes("UTF-8"));
        Files.write(Paths.get(a[1] + ".chosen0"), Prompts.chatChosen(null, "Сколько будет 2+2×2?").getBytes("UTF-8"));
        String custom = new String(Files.readAllBytes(Paths.get(a[2])), "UTF-8");
        String school = new String(Files.readAllBytes(Paths.get(a[3])), "UTF-8");
        Files.write(Paths.get(a[1] + ".photo-custom"), Prompts.photo(custom, 3).getBytes("UTF-8"));
        Files.write(Paths.get(a[1] + ".photo-custom-twice"), Prompts.photo(Prompts.photo(custom, 3), 3).getBytes("UTF-8"));
        Files.write(Paths.get(a[1] + ".photo-school"), Prompts.photo(school, 2).getBytes("UTF-8"));
    }
}
'''


# A custom prompt as saved in Settings on the user's phone (live test 27.11.2026): no drawing rules.
CUSTOM = 'ИЩИ ОТВЕТЫ В ПЕРВУЮ ОЧЕРЕДЬ С ПРОВЕРЕННЫХ ИСТОЧНИКОВ.\nНа фото {N} шт. — реши задания.\nБез Markdown и блоков кода.\n'


class PromptTests(unittest.TestCase):
    def test_school_prompt(self):
        raw = prompt_text.read('school-detailed.txt')
        self.assertIn('{N}', raw)
        self.assertIn('{DRAW_RULES}', raw)
        full = prompt_text.expand('school-detailed.txt')
        for word in ('{N}', 'РИСУНОК', 'g2draw', 'dashed', 'fill', 'bold', 'ТЕСТЫ ПО ЛЮБОМУ ПРЕДМЕТУ', 'ФОРМАТ ДЛЯ ОЧКОВ'):
            self.assertIn(word, full)
        self.assertNotIn('{DRAW_RULES}', full)

    def test_both_prompts_share_rules(self):
        rules = prompt_text.read('draw-rules.txt')
        self.assertIn(rules, prompt_text.expand('school-detailed.txt'))
        chat = prompt_text.expand('chat.txt')
        self.assertIn(rules, chat)
        self.assertIn('g2draw', chat)
        self.assertNotIn('{N}', chat)

    def test_rules_content(self):
        rules = prompt_text.read('draw-rules.txt')
        self.assertIn('Для КАЖДОГО задания, которому нужен рисунок, — свой блок g2draw, сразу после решения этого задания; не больше 4 блоков', rules)
        self.assertNotIn('ОДИН', rules)
        self.assertNotIn('один блок', rules)
        for word in ('после решения', 'dashed', 'bold', 'fill:true', 'view', '{}', 'ln', 'горизонтальная'):
            self.assertIn(word, rules)
        self.assertEqual(len(examples()), 2)
        self.assertIn('В тестовых пунктах (выбор варианта, соответствие, краткий ответ) рисунок не добавляй, даже если в условии есть чертёж.', rules)
        self.assertTrue(rules.splitlines()[1].startswith('Исключение из запрета блоков кода'))
        for word in ('обязано быть ключом в points', 'без висячих запятых', 'обе оси x и y', 'перечисли каждую точку'):
            self.assertIn(word, rules)
        self.assertIn('кроме блока g2draw', prompt_text.expand('school-detailed.txt'))

    def test_patch_engine_injects_expanded_prompt_idempotently(self):
        src = (ROOT / 'app-smali/smali_classes2/io/github/ewfefrs/g2snap/core/Prompt.smali').read_text(encoding='utf-8')
        sys.path.insert(0, str(ROOT / 'scripts'))
        # call school_prompt() on the real smali without running the whole patcher
        code = (ROOT / 'scripts/patch_engine.py').read_text(encoding='utf-8')
        head = code[:code.index('def method(')]
        ns = {'__file__': str(ROOT / 'scripts/patch_engine.py')}
        exec(compile(head, 'patch_engine_head', 'exec'), ns)
        once = ns['school_prompt'](src.replace('\r\n', '\n'))
        self.assertEqual(ns['school_prompt'](once), once)
        self.assertIn('g2draw', once)
        self.assertIn('{N}', once)

    def test_photo_prompt_appends_rules_once(self):
        rules = prompt_text.read('draw-rules.txt')
        custom = prompt_text.photo(CUSTOM, 4)
        self.assertEqual(custom, CUSTOM.replace('{N}', '4').strip() + '\n\n' + rules)
        self.assertTrue(custom.split('\n\n', 1)[1].splitlines()[1].startswith('Исключение из запрета блоков кода'))
        self.assertEqual(prompt_text.photo(custom, 4), custom)
        school = prompt_text.expand('school-detailed.txt')
        self.assertEqual(prompt_text.photo(school, 1).count('```g2draw'), school.count('```g2draw'))
        self.assertNotIn('{N}', prompt_text.photo(school, 1))

    def test_photo_build_is_patched_to_prompts_photo(self):
        smali = (ROOT / 'app-smali/smali_classes2/io/github/ewfefrs/g2snap/core/Prompt.smali').read_text(encoding='utf-8')
        build = smali[smali.index('.method public final build('):]
        build = build[:build.index('.end method')]
        self.assertIn('Lio/github/ewfefrs/g2snap/glasses/Prompts;->photo(Ljava/lang/String;I)Ljava/lang/String;', build)
        self.assertNotIn('replace$default', build)
        sender = (ROOT / 'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Sender.smali').read_text(encoding='utf-8')
        self.assertIn('Lio/github/ewfefrs/g2snap/core/Prompt;->build(Ljava/lang/String;I)Ljava/lang/String;', sender)
        java = GLASSES.joinpath('Prompts.java').read_text(encoding='utf-8')
        self.assertIn('public final class Prompts', java)
        self.assertIn('public static String photo(String template, int photoCount)', java)
        layout = (ROOT / 'app-smali/res/layout/activity_settings.xml').read_text(encoding='utf-8')
        note = '<TextView android:text="К промпту автоматически добавляются правила рисунков для очков" style="@style/Hint" />'
        self.assertEqual(layout.count(note), 1)
        self.assertLess(layout.index('android:id="@id/prompt"'), layout.index(note))
        self.assertLess(layout.index(note), layout.index('@id/btnResetPrompt'))

    def test_prompts_java_is_up_to_date(self):
        self.assertEqual(GLASSES.joinpath('Prompts.java').read_text(encoding='utf-8'), prompt_text.prompts_java())

    def test_examples_and_chat_in_java(self):
        javac, java = jdk()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'src').mkdir()
            drv = tmp / 'src' / 'PromptsDriver.java'
            drv.write_text(DRIVER, encoding='utf-8')
            data = tmp / 'ex.txt'
            data.write_bytes('\n---\n'.join(examples()).encode('utf-8'))
            custom = tmp / 'custom.txt'
            custom.write_bytes(CUSTOM.encode('utf-8'))
            school = tmp / 'school.txt'
            school.write_bytes(prompt_text.expand('school-detailed.txt').encode('utf-8'))
            r = subprocess.run([javac, '-encoding', 'UTF-8', '-d', str(tmp / 'out')] + [str(p) for p in SOURCES] + [str(drv)],
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([java, '-Dfile.encoding=UTF-8', '-cp', str(tmp / 'out'),
                                'io.github.ewfefrs.g2snap.glasses.PromptsDriver', str(data), str(tmp / 'chat.txt'),
                                str(custom), str(school)],
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
            self.assertEqual(r.returncode, 0, r.stderr)
            out = r.stdout.replace('\r\n', '\n')
            self.assertEqual(out, 'parsed 3d 5 0\nparsed 2d 1 1\n')
            chat = (tmp / 'chat.txt').read_bytes().decode('utf-8')
            self.assertEqual(chat, prompt_text.expand('chat.txt') + '\n\nВопрос: 2+2')
            self.assertTrue(chat.endswith('Вопрос: 2+2'))
            chosen = (tmp / 'chat.txt.chosen').read_bytes().decode('utf-8')
            self.assertEqual(chosen, prompt_text.expand('chat.txt') + '\n\nИсходный вопрос: Сколько будет 2+'
                             + '\n\nВыбранный вариант: Сколько будет 2+2×2?'
                             + '\nЭто выбранный вариант — не отвечай ВАРИАНТЫ, сразу реши.')
            self.assertEqual(chosen, prompt_text.chat_chosen('Сколько будет 2+', 'Сколько будет 2+2×2?'))
            chosen0 = (tmp / 'chat.txt.chosen0').read_bytes().decode('utf-8')
            self.assertEqual(chosen0, prompt_text.chat_chosen(None, 'Сколько будет 2+2×2?'))
            self.assertNotIn('Исходный вопрос', chosen0)
            rules = prompt_text.read('draw-rules.txt')
            photo = (tmp / 'chat.txt.photo-custom').read_bytes().decode('utf-8')
            self.assertEqual(photo, prompt_text.photo(CUSTOM, 3))
            self.assertEqual(photo.count(rules), 1)
            self.assertTrue(photo.startswith('ИЩИ ОТВЕТЫ В ПЕРВУЮ ОЧЕРЕДЬ'))
            self.assertIn('На фото 3 шт.', photo)
            self.assertNotIn('{N}', photo)
            self.assertEqual((tmp / 'chat.txt.photo-custom-twice').read_bytes().decode('utf-8'), photo)
            school_photo = (tmp / 'chat.txt.photo-school').read_bytes().decode('utf-8')
            self.assertEqual(school_photo, prompt_text.photo(prompt_text.expand('school-detailed.txt'), 2))
            self.assertEqual(school_photo.count(rules), 1)
            self.assertEqual(school_photo, prompt_text.expand('school-detailed.txt').replace('{N}', '2').strip())

    def test_chat_prompt_clarifies_with_options(self):
        chat = prompt_text.expand('chat.txt')
        self.assertIn('Если вопрос неполный, оборван или неоднозначный — найди в интернете похожие задания, '
                      'которые начинаются так же, и ответь ТОЛЬКО так:\nВАРИАНТЫ:\n1) <краткая формулировка задания, до 120 символов>\n'
                      '2) …\n3) …\nНе решай, пока не выберут. Если вопрос понятен — сразу решай как обычно.', chat)
        self.assertLess(chat.index('ВАРИАНТЫ:'), chat.index('РИСУНОК'))   # before the drawing rules
        self.assertEqual(prompt_text.CHOSEN_NOTE, '\nЭто выбранный вариант — не отвечай ВАРИАНТЫ, сразу реши.')


if __name__ == '__main__':
    unittest.main()
