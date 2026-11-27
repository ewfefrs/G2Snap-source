"""Claude composer and new-chat recognition on the real 26.11.2026 failure dump (S23 Ultra)."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_provider_signals import ROOT, PKG
from test_provider_ui_runtime import FAKES as UI_FAKES

DUMP = ROOT / 'test' / 'fixtures' / 'claude-2026-11-26' / 'paste-not-confirmed.txt'
COPY_START = ROOT / 'test' / 'fixtures' / 'claude-2026-11-27' / 'copy-start.txt'
CODE = ROOT / 'test' / 'fixtures' / 'claude-2026-11-27' / 'fail-0806.txt'
SOURCE = ROOT / 'src' / PKG / 'automation' / 'ProviderClaude.java'

PROBE = r'''package io.github.ewfefrs.g2snap.automation;
import java.nio.file.*;import java.util.*;import java.util.regex.*;import io.github.ewfefrs.g2snap.core.*;
public class ClaudeProbe {
 static final class N {String cls,text,desc;int[] b;boolean click,edit,scroll,visible=true;N parent;List<N> kids=new ArrayList<>();}
 static final ClaudeComposer.Tree<N> T=new ClaudeComposer.Tree<N>(){
  public int childCount(N n){return n.kids.size();}public N child(N n,int i){return n.kids.get(i);}
  public CharSequence text(N n){return n.text;}public CharSequence desc(N n){return n.desc;}public int[] bounds(N n){return n.b;}
  public boolean visible(N n){return n.visible;}public boolean clickable(N n){return n.click;}public boolean enabled(N n){return true;}
  public boolean editable(N n){return n.edit;}public boolean scrollable(N n){return n.scroll;}};
 static final Pattern LINE=Pattern.compile("^( *)(\\S+)(?: id=\\S+)?(?: text=\"(.*?)\")?(?: desc=\"(.*?)\")? \\[(-?\\d+),(-?\\d+),(-?\\d+),(-?\\d+)\\](.*)$");
 static List<N> all=new ArrayList<>();
 /** Parses the G2 Snap screen dump (two spaces per level) into a tree. */
 static N parse(String path)throws Exception{
  N root=null;List<N> stack=new ArrayList<>();all.clear();
  for(String line:Files.readAllLines(Paths.get(path),java.nio.charset.StandardCharsets.UTF_8)){
   Matcher m=LINE.matcher(line);if(!m.matches())continue;
   N n=new N();int depth=m.group(1).length()/2;n.cls=m.group(2);
   n.text=m.group(3)==null?null:m.group(3).replace("\\n","\n");n.desc=m.group(4);
   n.b=new int[]{Integer.parseInt(m.group(5)),Integer.parseInt(m.group(6)),Integer.parseInt(m.group(7)),Integer.parseInt(m.group(8))};
   String f=m.group(9);n.click=f.contains("CLICK");n.edit=f.contains("EDIT");n.scroll=f.contains("SCROLL");n.visible=!f.contains("hidden");
   while(stack.size()>depth)stack.remove(stack.size()-1);
   if(stack.isEmpty()){root=n;}else{n.parent=stack.get(stack.size()-1);n.parent.kids.add(n);}
   stack.add(n);all.add(n);}
  return root;}
 static void check(boolean ok,String what){if(!ok)throw new AssertionError(what);}
 static String box(int[] b){return Arrays.toString(b);}
 static N remove(N root,String text){for(N n:all)if(text.equals(n.text)){N card=n.parent;card.parent.kids.remove(card);}return root;}
 public static void main(String[] a)throws Exception{String mode=a[0],dump=a[1];
  if(mode.equals("new-session")||mode.equals("code-session")){
   parse(dump);List<UiNode> nodes=new ArrayList<>();Map<N,UiNode> map=new HashMap<>();
   for(N n:all){UiNode u=new UiNode(n.desc,"android.view."+n.cls,n.b[0],n.b[1],n.b[2],n.b[3]);u.text=n.text;u.pkg="com.anthropic.claude";
    u.clickable=n.click;u.editable=n.edit;u.visible=n.visible;u.parent=map.get(n.parent);map.put(n,u);nodes.add(u);}
   UiNode hit=ProviderUi.claudeNewChat(new UiSnapshot(nodes.toArray(new UiNode[0])),"com.anthropic.claude");
   if(mode.equals("code-session")){check(hit==null,"no new-chat button in a Claude Code session, got "+(hit==null?null:hit.getDesc()));return;}
   check(hit!=null&&"Новая сессия".equals(hit.getDesc()),"«Новая сессия» must be Claude's new chat, got "+(hit==null?null:hit.getDesc()));
   for(String s:new String[]{"Новая сессия","новая  сессия","New session","Начать новую сессию","Новый чат"})check(ProviderPolicy.claudeNewChat(s),s);
   for(String s:new String[]{"Открыть меню","Другие действия","Подключенный компьютер","Сессии"})check(!ProviderPolicy.claudeNewChat(s),s);
  }else if(mode.equals("composer-card")){
   N root=parse(dump);List<ClaudeComposer.Card<N>> cards=ClaudeComposer.composerCards(T,root);
   check(cards.size()==1,"one composer card expected, got "+cards.size());
   check(Arrays.equals(cards.get(0).card.b,new int[]{68,1676,338,1946}),"composer card bounds "+box(cards.get(0).card.b));
   check("Удалить".equals(cards.get(0).remove.desc)&&cards.get(0).remove.click,"card remove control");
   check(ClaudeComposer.cardBelowConversation(T,root),"card below the conversation scroll");
   check(ClaudeComposer.sendEnabled(T,root),"Отправить is enabled");
  }else if(mode.equals("history-only")){
   N root=remove(parse(dump),"Вставленное содержимое");
   check(ClaudeComposer.composerCards(T,root).isEmpty(),"history «Вставленный текст» is not a composer card");
   check(!ClaudeComposer.cardBelowConversation(T,root),"history card is inside the conversation scroll");
   check(ClaudeComposer.isPasted("Вставленный текст"),"history label is still a pasted label");
  }else if(mode.equals("two-line-label")){
   N root=parse(dump);
   for(N n:all)if("Вставленное содержимое".equals(n.text))n.text=" Вставленное\nсодержимое ";
   check(ClaudeComposer.composerCards(T,root).size()==1,"two-line label must match");
   for(String s:new String[]{"Вставленное\nсодержимое","Вставленное\u00A0содержимое","  вставленный\r\n текст ","Pasted\ncontent","PASTED TEXT","Вставлённое содержимое"})
    check(ClaudeComposer.isPasted(s),"normalised label: "+s);
   check(!ClaudeComposer.isPasted("Вставленное"),"partial label");
  }else if(mode.equals("photo-and-text")){
   // Claude 1.261021.51 composer row (05.11.2026): photo card and text card, each with its own «Удалить».
   N root=new N();root.cls="View";root.b=new int[]{0,0,1080,2400};
   N row=kid(root,"View",48,1719,1032,2007);
   N photo=kid(row,"View",72,1719,360,2007);photo.click=true;N img=kid(photo,"View",72,1719,360,2007);img.desc="Предпросмотр прикрепленного изображения";
   N t1=kid(row,"View",234,1701,378,1845);t1.click=true;N d1=kid(t1,"View",270,1737,342,1809);d1.desc="Удалить";
   N txt=kid(row,"View",396,1719,684,2007);txt.click=true;N lab=kid(txt,"TextView",420,1873,660,1983);lab.text="Вставленное содержимое";
   N t2=kid(row,"View",558,1701,702,1845);t2.click=true;N d2=kid(t2,"View",594,1737,666,1809);d2.desc="Удалить";
   N field=kid(root,"EditText",87,2019,993,2163);field.edit=true;
   List<ClaudeComposer.Card<N>> cards=ClaudeComposer.composerCards(T,root);
   check(cards.size()==1&&cards.get(0).card==txt,"only the text card counts");
   check(cards.get(0).remove==t2,"the text card's own Delete, never the photo's");
  }else throw new AssertionError(mode);
 }
 static N kid(N p,String cls,int l,int t,int r,int b){N n=new N();n.cls=cls;n.b=new int[]{l,t,r,b};n.parent=p;p.kids.add(n);return n;}
}'''


class ClaudeComposerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-claude-composer-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin = Path(cls.temp.name)
        jbr = Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.java = str(jbr / 'java.exe')
        files = []
        fakes = {k: v for k, v in UI_FAKES.items() if k.startswith('core/')}
        fakes['automation/ClaudeProbe.java'] = PROBE
        for name, value in fakes.items():
            path = cls.bin / 'src' / PKG / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding='utf-8')
            files.append(str(path))
        for name in ('ProviderUi', 'ProviderSignals', 'ProviderPolicy', 'ClaudeComposer', 'ClaudePopups', 'ClaudeScreen'):
            files.append(str(ROOT / 'src' / PKG / 'automation' / f'{name}.java'))
        r = subprocess.run([str(jbr / 'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.bin), *files],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode:
            raise AssertionError(r.stdout + r.stderr)

    def probe(self, scenario, dump=DUMP):
        r = subprocess.run([self.java, '-Dfile.encoding=UTF-8', '-cp', str(self.bin),
                            'io.github.ewfefrs.g2snap.automation.ClaudeProbe', scenario, str(dump)],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_new_session_button_is_claude_new_chat(self): self.probe('new-session')
    def test_new_session_button_on_copy_start_chat(self): self.probe('new-session', COPY_START)
    def test_no_new_chat_button_in_a_code_session(self): self.probe('code-session', CODE)
    def test_composer_card_with_delete_counts(self): self.probe('composer-card')
    def test_history_pasted_text_card_is_not_composer(self): self.probe('history-only')
    def test_two_line_and_whitespace_labels_match(self): self.probe('two-line-label')
    def test_text_card_takes_its_own_delete_not_the_photo_delete(self): self.probe('photo-and-text')

    def test_stale_composer_card_is_removed_before_the_single_paste(self):
        src = SOURCE.read_text(encoding='utf-8')
        run = src[src.index('@Override public void run()', src.index('class PromptEntry')):src.index('private void clean(')]
        pre = run[:run.index('if (committedAt == 0)') + 3500]
        self.assertLess(run.index('ClaudeComposer.composerCards(TREE, root);'), run.index('c.commitText(prompt'))
        self.assertLess(run.index('clean(stale, now); return;'), run.index('c.commitText(prompt'))
        self.assertEqual(src.count('c.commitText('), 1, 'the prompt is committed in exactly one place')
        self.assertIn('committedAt = now;', pre)
        clean = src[src.index('private void clean('):src.index('private void ok(')]
        self.assertIn('CLEAN_MS', clean)
        self.assertIn('remove.performAction(AccessibilityNodeInfo.ACTION_CLICK)', clean)
        self.assertIn('throw new Runner.StepFailed', clean)

    def test_timeout_accepts_composer_card_with_enabled_send(self):
        src = SOURCE.read_text(encoding='utf-8')
        tail = src[src.index('if (now - committedAt > CONFIRM_MS)'):]
        self.assertLess(tail.index('ClaudeComposer.sendEnabled(TREE, root)'), tail.index('throw new Runner.StepFailed'))
        self.assertIn('cardBelowConversation(TREE, root)', tail[:tail.index('throw new Runner.StepFailed')])

    def test_fixture_is_the_device_evidence(self):
        text = DUMP.read_text(encoding='utf-8')
        for needle in ('Button desc="Новая сессия"', 'TextView text="Вставленное содержимое"',
                       'TextView text="Вставленный текст"', 'Button desc="Удалить"', 'Button desc="Отправить"'):
            self.assertIn(needle, text)


if __name__ == '__main__':
    unittest.main()
