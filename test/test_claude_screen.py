"""Live test 2 (27.11.2026): never drive a Claude Code session; never tap Claude's disclaimer line."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from test_provider_signals import ROOT, PKG
from test_monitor_runtime import FAKES as MONITOR_FAKES, PLATFORM as MONITOR_PLATFORM

FIX = ROOT / 'test' / 'fixtures'
COPY_START = FIX / 'claude-2026-11-27' / 'copy-start.txt'
FAIL_0806 = FIX / 'claude-2026-11-27' / 'fail-0806.txt'
PASTE = FIX / 'claude-2026-11-26' / 'paste-not-confirmed.txt'
AUTO = ROOT / 'src' / PKG / 'automation'
JBR = Path('C:/Program Files/Android/Android Studio/jbr/bin')

SCREEN_PROBE = r'''package io.github.ewfefrs.g2snap.automation;
import java.nio.file.*;import java.util.*;import java.util.regex.*;
public final class ScreenProbe {
 static int checks;
 static void check(boolean ok,String what){checks++;if(!ok)throw new AssertionError(what);}
 static final Pattern LINE=Pattern.compile("^( *)(\\S+)(?: id=\\S+)?(?: text=\"(.*?)\")?(?: desc=\"(.*?)\")? \\[(-?\\d+),(-?\\d+),(-?\\d+),(-?\\d+)\\](.*)$");
 static List<ClaudePopups.Node> dump(String path)throws Exception{
  List<ClaudePopups.Node> out=new ArrayList<>();List<ClaudePopups.Node> stack=new ArrayList<>();
  for(String line:Files.readAllLines(Paths.get(path),java.nio.charset.StandardCharsets.UTF_8)){
   Matcher m=LINE.matcher(line);if(!m.matches())continue;int depth=m.group(1).length()/2;String f=m.group(9);
   ClaudePopups.Node x=new ClaudePopups.Node(null,m.group(3)==null?null:m.group(3).replace("\\n","\n"),m.group(4),
    Integer.parseInt(m.group(5)),Integer.parseInt(m.group(6)),Integer.parseInt(m.group(7)),Integer.parseInt(m.group(8)),
    !f.contains("hidden"),f.contains("CLICK"),true,f.contains("EDIT"),f.contains("SCROLL"));
   while(stack.size()>depth)stack.remove(stack.size()-1);
   if(!stack.isEmpty())x.parent=stack.get(stack.size()-1);stack.add(x);out.add(x);}
  return out;}
 static ClaudePopups.Node add(List<ClaudePopups.Node> l,ClaudePopups.Node parent,String text,String desc,int t,int b,boolean click){
  ClaudePopups.Node x=new ClaudePopups.Node(null,text,desc,0,t,600,b,true,click,true,false,false);x.parent=parent;l.add(x);return x;}
 static String box(ClaudePopups.Node n){return n==null?"null":"["+n.left+","+n.top+","+n.right+","+n.bottom+"] "+n.desc+"/"+n.text;}
 public static void main(String[] a)throws Exception{
  String copyStart=a[1],fail=a[2],paste=a[3];
  switch(a[0]){
   case "kinds":{
    check(ClaudeScreen.kind(dump(copyStart))==ClaudeScreen.Kind.CHAT,"copy-start (successful photo job) is CHAT: "+ClaudeScreen.kind(dump(copyStart)));
    check(ClaudeScreen.kind(dump(paste))==ClaudeScreen.Kind.CHAT,"paste-not-confirmed is CHAT: "+ClaudeScreen.kind(dump(paste)));
    check(ClaudeScreen.kind(dump(fail))==ClaudeScreen.Kind.CODE_SESSION,"fail-0806 is CODE_SESSION: "+ClaudeScreen.kind(dump(fail)));
    // Each Code marker alone turns a chat screen into CODE_SESSION.
    for(String[] m:new String[][]{{null,"Меню сессии"},{null,"Показать использование"},{null,"Добавить контекст"},{"1 выполняющаяся задача",null},
      {"3 выполняющиеся задачи",null},{"2 running tasks",null},{null,"Session menu"},{null,"Add context"},{null,"Show usage"}}){
     List<ClaudePopups.Node> l=dump(copyStart);add(l,l.get(0),m[0],m[1],300,400,true);
     check(ClaudeScreen.kind(l)==ClaudeScreen.Kind.CODE_SESSION,"marker makes CODE_SESSION: "+Arrays.toString(m));}
    // Normal-chat controls that Claude 1.26 shares with Code are not markers.
    List<ClaudePopups.Node> l=new ArrayList<>();ClaudePopups.Node r=add(l,null,null,null,0,2316,false);
    for(String d:new String[]{"Подключенный компьютер","Новая сессия","Зажмите и говорите","Открыть меню"})add(l,r,null,d,100,200,true);
    check(ClaudeScreen.kind(l)==ClaudeScreen.Kind.OTHER,"shared controls without a field: OTHER");
    ClaudePopups.Node field=new ClaudePopups.Node(null,null,null,0,2088,900,2223,true,true,true,true,false);field.parent=r;l.add(field);
    check(ClaudeScreen.kind(l)==ClaudeScreen.Kind.OTHER,"a field without a chat control: OTHER, not CHAT");
    add(l,r,null,"Добавить файлы и другое",2088,2223,true);
    check(ClaudeScreen.kind(l)==ClaudeScreen.Kind.CHAT,"field + «Добавить файлы и другое»: CHAT");
    // Chat text that merely mentions a marker inside a long answer is not a marker.
    l=dump(copyStart);add(l,l.get(0),"Откройте «Меню сессии» и нажмите «Добавить контекст».",null,300,400,false);
    check(ClaudeScreen.kind(l)==ClaudeScreen.Kind.CHAT,"answer text mentioning markers stays CHAT");
    check(ClaudeScreen.kind(new ArrayList<>())==ClaudeScreen.Kind.OTHER,"empty: OTHER");
    break;}
   case "new-chat-button":{
    ClaudePopups.Node b=ClaudeScreen.newChatButton(dump(copyStart),2316);
    check(b!=null&&"Новая сессия".equals(b.desc)&&b.clickable,"CHAT: top-bar «Новая сессия» "+box(b));
    check(ClaudeScreen.newChatButton(dump(paste),2316)!=null,"paste-not-confirmed: «Новая сессия» in a CHAT");
    check(ClaudeScreen.newChatButton(dump(fail),2316)==null,"Code session: no new-chat button");
    List<ClaudePopups.Node> l=dump(copyStart);add(l,l.get(0),null,"Меню сессии",2171,2305,true);
    check(ClaudeScreen.newChatButton(l,2316)==null,"«Новая сессия» next to a Code marker is never tapped");
    break;}
   case "drawer":{
    ClaudePopups.Node d=ClaudeScreen.drawerButton(dump(fail));
    check(d!=null&&"Открыть меню".equals(d.desc)&&d.clickable,"Code session: «Открыть меню» "+box(d));
    check(ClaudeScreen.chatEntry(dump(fail))==null,"no chat entry on the Code screen itself");
    // A drawer: session/Code entries are never taken, exact «Новый чат» wins over «Чаты».
    List<ClaudePopups.Node> l=new ArrayList<>();ClaudePopups.Node r=add(l,null,null,null,0,2316,false);
    add(l,r,"Новая сессия",null,100,200,true);add(l,r,"Claude Code",null,200,300,true);add(l,r,"Код",null,300,400,true);
    ClaudePopups.Node w=add(l,r,null,null,400,500,true);add(l,w,"Новый чат",null,400,450,false);add(l,w,"Code",null,450,500,false);
    ClaudePopups.Node chats=add(l,r,"Чаты",null,500,600,true);
    ClaudeScreen.Entry e=ClaudeScreen.chatEntry(l);
    check(e!=null&&e.target==chats&&!e.newChat,"«Новый чат» inside a Code control is skipped; «Чаты» taken: "+(e==null?null:box(e.target)));
    ClaudePopups.Node fresh=add(l,r,"Новый чат",null,600,700,true);
    e=ClaudeScreen.chatEntry(l);
    check(e!=null&&e.target==fresh&&e.newChat,"plain «Новый чат» first");
    for(String s:new String[]{"Новая сессия","Claude Code","Код","Начать новую сессию","New session","code"})check(ClaudeScreen.forbidden(s),"forbidden: "+s);
    for(String s:new String[]{"Новый чат","Чаты","New chat"})check(!ClaudeScreen.forbidden(s),"allowed: "+s);
    break;}
   case "disclaimer":{
    List<ClaudePopups.Node> l=dump(copyStart);
    List<int[]> areas=ClaudeScreen.disclaimerAreas(l);
    boolean wrapper=false;for(int[] x:areas)if(Arrays.equals(x,new int[]{45,1897,828,2032}))wrapper=true;
    check(wrapper,"the disclaimer's clickable wrapper is an unsafe area");
    check(ClaudeScreen.overlapsDisclaimer(areas,473,1900,608,2000),"a jump control over the disclaimer overlaps it");
    check(!ClaudeScreen.overlapsDisclaimer(areas,17,1761,118,1896),"the Copy row above it does not");
    check(ClaudeScreen.insideDisclaimer(areas,540,1960)&&!ClaudeScreen.insideDisclaimer(areas,540,1800),"point test");
    check(ClaudeScreen.disclaimerTopAt(areas,540)==1897,"guard line above the disclaimer: "+ClaudeScreen.disclaimerTopAt(areas,540));
    for(String s:new String[]{"Claude — это ИИ, который может ошибаться.","Claude can make mistakes. Please double-check responses.","Claude is AI and can make mistakes."})
     check(ClaudeScreen.disclaimer(s),"disclaimer: "+s);
    check(!ClaudeScreen.disclaimer("Ответ: 8√3."),"answer text");
    break;}
   case "messages":{
    check(ClaudeScreen.isCodeModeMessage(ClaudeScreen.CODE_MODE),"code-mode message");
    check(ClaudeScreen.CODE_MODE.equals("Claude открыт в режиме Code — откройте обычный чат в приложении Claude"),"wording");
    check(!ClaudeScreen.isCodeModeMessage("Лимит Claude исчерпан"),"other message");
    break;}
   default:throw new AssertionError(a[0]);}
  System.out.println(checks+" checks passed");
 }
}'''

COPY_PROBE = r'''package io.github.ewfefrs.g2snap.automation;
import java.util.*;import io.github.ewfefrs.g2snap.core.*;import kotlin.coroutines.*;
public final class CopySafetyProbe {
 static final String C="com.anthropic.claude";
 static int checks;
 static void check(boolean ok,String what){checks++;if(!ok)throw new AssertionError(what);}
 static class Result implements Continuation<Object>{boolean done;Object value;
  public kotlinx.coroutines.Job job=kotlinx.coroutines.JobKt.Job((kotlinx.coroutines.Job)null);
  public CoroutineContext getContext(){return job;}
  public void resumeWith(Object x){if(done)throw new AssertionError("resumed twice");done=true;value=x;}}
 static UiNode u(String text,String desc,int l,int t,int r,int b,boolean click){
  UiNode x=new UiNode(text,t,b-t);x.desc=desc;x.pkg=C;x.clickable=click;x.getBounds().l=l;x.getBounds().r=r;return x;}
 /** copy-start.txt shape: conversation scroll, answer, Copy row, the clickable disclaimer, composer. */
 static UiSnapshot screen(boolean scroll,UiNode jump){
  List<UiNode> ns=new ArrayList<>();
  UiNode sc=u("",null,0,0,1080,2037,false);sc.scrollable=scroll;ns.add(sc);
  UiNode answer=u("Ответ: 8√3.",null,57,1332,302,1404,false);answer.parent=sc;ns.add(answer);
  UiNode copyW=u("",null,17,1761,118,1896,true);copyW.parent=sc;ns.add(copyW);
  UiNode copy=u(null,"Копировать сообщение",28,1772,141,1885,false);copy.parent=copyW;ns.add(copy);
  UiNode discW=u("",null,45,1897,828,2032,true);discW.parent=sc;ns.add(discW);
  UiNode disc=u("Claude — это ИИ, который может ошибаться.",null,56,1938,817,1990,false);disc.parent=discW;ns.add(disc);
  if(jump!=null){jump.parent=sc;ns.add(jump);}
  UiNode in=u("",null,206,2088,739,2223,false);in.editable=true;ns.add(in);
  UiSnapshot s=new UiSnapshot(ns.toArray(new UiNode[0]));s.topPkg=C;return s;}
 static Throwable failure(Object v){try{kotlin.ResultKt.throwOnFailure(v);return null;}catch(Throwable t){return t;}}
 public static void main(String[] a)throws Exception{
  switch(a[0]){
   case "jump-over-disclaimer":{
    // A synthetic «Прокрутить вниз» control lying on the disclaimer line (the 08:06:57 tap).
    Runner r=new Runner();r.snapshot=screen(true,u(null,"Прокрутить вниз",473,1900,608,2000,true));
    Result out=new Result();ProviderAnswer.copy(r,C,"",null,out);android.os.Handler.drive(()->out.done);
    check(r.actorClicks==0,"the jump over the disclaimer is never clicked/tapped: "+r.actorClicks);
    check(android.view.accessibility.AccessibilityNodeInfo.clicks==0,"no ACTION_CLICK either");
    check(r.gestures>0&&r.maxGestureStart<1897,"the conversation is scrolled from above the disclaimer: "+r.maxGestureStart);
    check(r.copies==1&&out.value instanceof String,"answer copied: "+out.value);
    break;}
   case "jump-preferred-scroll":{
    // A jump control away from the disclaimer: Claude still scrolls instead of tapping it.
    Runner r=new Runner();r.snapshot=screen(true,u(null,"Прокрутить вниз",473,1600,608,1700,true));
    Result out=new Result();ProviderAnswer.copy(r,C,"",null,out);android.os.Handler.drive(()->out.done);
    check(r.actorClicks==0,"no coordinate tap on a jump control: "+r.actorClicks);
    check(r.gestures>0&&r.maxGestureStart<1897,"scrolled above the disclaimer: "+r.maxGestureStart);
    check(r.copies==1,"copied: "+out.value);
    break;}
   case "jump-action-only":{
    // Without a scrollable conversation a safe jump is used — by ACTION_CLICK on its own node.
    Runner r=new Runner();r.snapshot=screen(false,u(null,"Прокрутить вниз",473,1600,608,1700,true));
    Result out=new Result();ProviderAnswer.copy(r,C,"",null,out);android.os.Handler.drive(()->out.done);
    check(r.actorClicks==0,"never Actor.click (its tap fallback): "+r.actorClicks);
    check(android.view.accessibility.AccessibilityNodeInfo.clicks>0,"ACTION_CLICK used");
    break;}
   case "background-once":{
    Runner r=new Runner();r.snapshot=screen(true,null);r.covered=true;
    int[] calls={0};
    ProviderAnswer.foreground=(runner,pkg)->{calls[0]++;check(C.equals(pkg),"brings Claude back");runner.covered=false;runner.snapshot.topPkg=C;return "возвращаю Claude";};
    Result out=new Result();ProviderAnswer.copy(r,C,"",null,out);android.os.Handler.drive(()->out.done);
    check(calls[0]==1,"brought back exactly once: "+calls[0]);
    check(r.copies==1&&out.value instanceof String,"copy continues after coming back: "+out.value+" done="+out.done+" copies="+r.copies+" covered="+r.covered);
    // Still hidden after the one attempt: no second relaunch.
    Runner r2=new Runner();r2.snapshot=screen(true,null);r2.covered=true;calls[0]=0;
    ProviderAnswer.foreground=(runner,pkg)->{calls[0]++;return "возвращаю Claude";};
    Result out2=new Result();ProviderAnswer.copy(r2,C,"",null,out2);
    android.os.Handler.drive(()->out2.done);
    check(calls[0]==1,"only one bring-back per copy: "+calls[0]);
    check(r2.copies==0,"nothing copied while hidden");
    break;}
   default:throw new AssertionError(a[0]);}
  System.out.println(checks+" checks passed");
 }
}'''


def classpath(bin_dir):
    cache = Path(os.environ['USERPROFILE']) / '.gradle/caches/modules-2/files-2.1'

    def newest(group, name):
        jars = [p for p in (cache / group / name).glob(f'*/*/{name}-*.jar') if p.name == f'{name}-{p.parent.parent.name}.jar']
        return max(jars, key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()])
    return os.pathsep.join(map(str, [bin_dir, newest('org.jetbrains.kotlin', 'kotlin-stdlib'),
                                     newest('org.jetbrains.kotlinx', 'kotlinx-coroutines-core-jvm')]))


def compile_all(bin_dir, sources, cp):
    files = []
    for name, value in sources.items():
        path = bin_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding='utf-8')
        files.append(str(path))
    return files


class ClaudeScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-claude-screen-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin = Path(cls.temp.name)
        files = compile_all(cls.bin, {PKG + 'automation/ScreenProbe.java': SCREEN_PROBE}, None)
        files += [str(AUTO / f'{n}.java') for n in ('ClaudeScreen', 'ClaudePopups', 'ProviderPolicy')]
        r = subprocess.run([str(JBR / 'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-d', str(cls.bin), *files],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode:
            raise AssertionError(r.stdout + r.stderr)

    def probe(self, scenario):
        r = subprocess.run([str(JBR / 'java.exe'), '-Dfile.encoding=UTF-8', '-cp', str(self.bin),
                            'io.github.ewfefrs.g2snap.automation.ScreenProbe', scenario, str(COPY_START), str(FAIL_0806), str(PASTE)],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_fixture_kinds_chat_chat_code(self): self.probe('kinds')
    def test_new_session_only_on_a_chat_screen(self): self.probe('new-chat-button')
    def test_drawer_path_never_takes_session_or_code_entries(self): self.probe('drawer')
    def test_disclaimer_is_an_unsafe_tap_area(self): self.probe('disclaimer')
    def test_code_mode_message(self): self.probe('messages')

    def test_fixtures_are_the_device_evidence(self):
        code = FAIL_0806.read_text(encoding='utf-8')
        for needle in ('desc="Меню сессии"', 'desc="Показать использование"', 'desc="Добавить контекст"',
                       'text="1 выполняющаяся задача"', 'text="G2Snap-source"'):
            self.assertIn(needle, code)
        chat = COPY_START.read_text(encoding='utf-8')
        for needle in ('desc="Новая сессия"', 'desc="Подключенный компьютер"', 'desc="Добавить файлы и другое"',
                       'text="Claude — это ИИ, который может ошибаться."'):
            self.assertIn(needle, chat)


class ClaudeGuardWiringTest(unittest.TestCase):
    """Android-side wiring (source level): the gate runs before typing and taps only via ClaudeScreen."""

    def setUp(self):
        self.claude = (AUTO / 'ProviderClaude.java').read_text(encoding='utf-8')

    def test_new_chat_step_is_gated_for_claude(self):
        rec = (AUTO / 'FixRecovery.java').read_text(encoding='utf-8')
        step = rec[rec.index('public static Object step('):rec.index('public static void prepare(Runner r, Continuation cont)')]
        self.assertIn('if ("Новый чат".equals(title)) fn = ProviderClaude.newChatStep(r, fn);', step)
        can = rec[rec.index('private boolean canRecover('):rec.index('private Object recoverThenRetry(')]
        self.assertLess(can.index('ProviderClaude.isCodeMode(m)'), can.index('used[0]++'))
        gate = self.claude[self.claude.index('private static final class ChatGate'):self.claude.index('Claude turns a long committed')]
        self.assertIn('LIMIT_MS = 8000', gate)
        self.assertIn('throw new Runner.StepFailed(ClaudeScreen.CODE_MODE);', gate)
        self.assertIn('ClaudeScreen.chatEntry(nodes)', gate)
        self.assertIn('ClaudeScreen.drawerButton(nodes)', gate)
        # The original step (which taps «Новая сессия») runs only on a CHAT screen.
        self.assertLess(gate.index('if (kind == ClaudeScreen.Kind.CHAT)'), gate.index('runOriginal();'))
        self.assertNotIn('dispatchGesture', gate)
        self.assertNotIn('tap(', gate.replace('TAP_GAP_MS', '').replace('tappedAt', ''))
        self.assertIn('FixVision.log(r, "Нажимаю «', gate)

    def test_prompt_entry_checks_chat_before_cleanup_and_paste(self):
        run = self.claude[self.claude.index('@Override public void run()', self.claude.index('class PromptEntry')):
                          self.claude.index('private void clean(')]
        code = run.index('ClaudeScreen.Kind.CODE_SESSION')
        self.assertLess(code, run.index('clean(stale, now); return;'))
        self.assertLess(code, run.index('fieldHasPrompt(root)'))
        last = run.rindex('ClaudeScreen.kind(popupNodes(root)) != ClaudeScreen.Kind.CHAT')
        self.assertLess(last, run.index('c.commitText(prompt'))
        self.assertLess(run.index('pastedBefore = ', last), run.index('c.commitText(prompt'))

    def test_new_session_fallback_is_gated_on_chat(self):
        ui = (AUTO / 'ProviderUi.java').read_text(encoding='utf-8')
        new = ui[ui.index('public static UiNode newChat('):ui.index('public static Finder.Attachments attachments(')]
        self.assertIn('if (ProviderPolicy.CLAUDE.equals(pkg)) return claudeNewChat(s, pkg);', new)
        self.assertIn('ClaudeScreen.newChatButton(', new)

    def test_code_mode_reaches_the_glasses_as_is(self):
        delivery = (ROOT / 'src' / PKG / 'glasses' / 'Delivery.java').read_text(encoding='utf-8')
        failed = delivery[delivery.index('public static void failed('):]
        self.assertLess(failed.index('ClaudeScreen.isCodeModeMessage(reason)) message = reason;'), failed.index('g.error(message)'))
        guards = (AUTO / 'FixGuards.java').read_text(encoding='utf-8')
        self.assertIn('if (ClaudeScreen.isCodeModeMessage(reason)) return reason;', guards)

    def test_bring_back_hook_is_installed(self):
        self.assertIn('ProviderAnswer.foreground = new ProviderAnswer.Foreground()', self.claude)
        self.assertIn('getLaunchIntentForPackage(pkg)', self.claude[self.claude.index('static String bringToFront('):])


class ClaudeCopySafetyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-claude-copy-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin = Path(cls.temp.name)
        cls.cp = classpath(cls.bin)
        fakes = dict(MONITOR_FAKES)
        fakes.pop('automation/MonitorProbe.java')
        runner = fakes['automation/Runner.java']
        fakes['automation/Runner.java'] = runner.replace(
            'public int page,copies;', 'public int page,copies,actorClicks,gestures;public float maxGestureStart;')
        actor = fakes['automation/Actor.java']
        actor = actor.replace('public Object click(LiveSnapshot l,io.github.ewfefrs.g2snap.core.UiNode n,kotlin.coroutines.Continuation c){return r.ackJump;}',
                              'public Object click(LiveSnapshot l,io.github.ewfefrs.g2snap.core.UiNode n,kotlin.coroutines.Continuation c){r.actorClicks++;return r.ackJump;}')
        actor = actor.replace('  a.r.page=1;return true;',
                              '  a.r.gestures++;a.r.maxGestureStart=Math.max(a.r.maxGestureStart,p.startY);a.r.page=1;return true;')
        assert actor != fakes['automation/Actor.java']
        fakes['automation/Actor.java'] = actor
        fakes['automation/CopySafetyProbe.java'] = COPY_PROBE
        files = compile_all(cls.bin, {**{PKG + k: v for k, v in fakes.items()}, **MONITOR_PLATFORM}, None)
        files += [str(AUTO / f'{n}.java') for n in ('ProviderMonitor', 'ProviderSignals', 'ProviderAnswer', 'ProviderPolicy',
                                                    'AnswerStatePolicy', 'ClaudePopups', 'ClaudeScreen')]
        r = subprocess.run([str(JBR / 'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-cp', cls.cp, '-d', str(cls.bin), *files],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode:
            raise AssertionError(r.stdout + r.stderr)

    def probe(self, scenario):
        r = subprocess.run([str(JBR / 'java.exe'), '-Dfile.encoding=UTF-8', '-cp', self.cp,
                            'io.github.ewfefrs.g2snap.automation.CopySafetyProbe', scenario],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_jump_over_the_disclaimer_is_never_tapped(self): self.probe('jump-over-disclaimer')
    def test_claude_scrolls_instead_of_tapping_a_jump(self): self.probe('jump-preferred-scroll')
    def test_jump_without_scroll_uses_action_click_only(self): self.probe('jump-action-only')
    def test_backgrounded_claude_is_brought_back_once(self): self.probe('background-once')


if __name__ == '__main__':
    unittest.main()
