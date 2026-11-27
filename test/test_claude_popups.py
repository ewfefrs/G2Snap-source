"""Claude pop-ups and limit messages (27.11.2026): ClaudePopups policy, answer signals, fail-fast wiring."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from test_provider_signals import ROOT, PKG
from test_monitor_runtime import FAKES as MONITOR_FAKES, PLATFORM

DUMP = ROOT / 'test' / 'fixtures' / 'claude-2026-11-26' / 'paste-not-confirmed.txt'
AUTO = ROOT / 'src' / PKG / 'automation'

PROBE = r'''package io.github.ewfefrs.g2snap.automation;
import java.nio.file.*;import java.util.*;import java.util.regex.*;import io.github.ewfefrs.g2snap.core.*;
import kotlin.coroutines.*;
public final class PopupProbe {
 static int checks;
 static void check(boolean ok,String what){checks++;if(!ok)throw new AssertionError(what);}
 // ---- pure ClaudePopups on node lists ----
 static List<ClaudePopups.Node> list=new ArrayList<>();
 static ClaudePopups.Node n(ClaudePopups.Node parent,String text,String desc,int l,int t,int r,int b,boolean click){
  ClaudePopups.Node x=new ClaudePopups.Node(null,text,desc,l,t,r,b,true,click,true,false,false);x.parent=parent;list.add(x);return x;}
 static ClaudePopups.Node root(){list=new ArrayList<>();return n(null,null,null,0,0,1080,2316,false);}
 /** A card: title, optional close (label on a clickable wrapper), optional action button. */
 static ClaudePopups.Node card(ClaudePopups.Node parent,String title,String close,String action){
  ClaudePopups.Node c=n(parent,null,null,56,404,1024,967,false);
  n(c,title,null,101,540,878,660,false);
  if(close!=null){ClaudePopups.Node w=n(c,null,null,861,432,996,567,true);n(w,null,close,872,443,985,556,false);}
  if(action!=null){ClaudePopups.Node w=n(c,null,null,101,810,979,945,true);n(w,action,null,441,847,640,907,false);}
  return c;}
 static ClaudePopups.Kind kind(String title,String close,String action){ClaudePopups.Node r=root();card(r,title,close,action);return ClaudePopups.classify(list);}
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
 static void fixture(String path)throws Exception{
  List<ClaudePopups.Node> all=dump(path);ClaudePopups.Scan s=ClaudePopups.scan(all);
  check(s.kind==ClaudePopups.Kind.DISMISSABLE,"notification banner is DISMISSABLE, got "+s.kind);
  check(s.dismiss!=null&&s.dismiss.clickable&&Arrays.equals(new int[]{s.dismiss.left,s.dismiss.top,s.dismiss.right,s.dismiss.bottom},new int[]{861,432,996,567}),"dismiss is «Закрыть»'s clickable wrapper");
  check("закрыть".equals(s.dismissText),"dismiss label «Закрыть»: "+s.dismissText);
  check(s.message==null,"no limit message for a banner");
  for(ClaudePopups.Node x:all)if("Включить".equals(x.text))check(!s.members.isEmpty()&&s.members.contains(x)&&s.dismiss!=x&&s.dismiss!=x.parent,"«Включить» belongs to the pop-up but is never the dismiss");
  for(ClaudePopups.Node x:all)if(x.text!=null&&x.text.startsWith("11\n"))check(!s.members.contains(x),"the answer is not part of the pop-up");
 }
 static void variants(){
  String[] dismissable={"Получайте уведомления об ответах Claude","Вы приближаетесь к недельному лимиту","Осталось 3 сообщения до 18:00",
   "Осталось 5 сообщений","You're approaching your weekly limit","2 messages remaining until 6 PM","1 message left","Что нового в Claude",
   "What's new","Попробуйте Claude Pro","Upgrade to Claude Pro","Вам нравится Claude?","Enjoying Claude?","Get notified when Claude responds"};
  for(String t:dismissable){check(kind(t,"Закрыть","Включить")==ClaudePopups.Kind.DISMISSABLE,"DISMISSABLE: "+t);}
  String[] limit={"Вы достигли лимита сообщений до 18:00","Лимит исчерпан. Он сбросится в 18:00","Вы исчерпали лимит",
   "You've reached your usage limit","Usage limit reached","You’re out of free messages until 6:00 PM","You've hit your limit · resets 5pm",
   "Осталось 0 сообщений до 18:00","Сообщения будут доступны снова в 18:00","You've run out of messages"};
  for(String t:limit)check(kind(t,null,"Оформить Pro")==ClaudePopups.Kind.LIMIT_REACHED,"LIMIT_REACHED: "+t);
  for(String t:limit)check(kind(t,"Закрыть",null)==ClaudePopups.Kind.LIMIT_REACHED,"LIMIT_REACHED even with a close: "+t);
  // Warnings never become a limit, even without a close button or Send.
  for(String t:new String[]{"Вы приближаетесь к недельному лимиту","Осталось 3 сообщения до 18:00","3 messages remaining until 6:00 PM"})
   check(kind(t,null,null)==ClaudePopups.Kind.DISMISSABLE,"a warning is never LIMIT_REACHED: "+t);
  // Ordinary answer text is not a pop-up.
  for(String t:new String[]{"Ответ: 11","Что нового в физике XX века","The car is approaching at 20 m/s","Предел (лимит) функции при x→0 равен 1","Upgrade to version 2 of the formula"}){
   ClaudePopups.Node r=root();ClaudePopups.Node scroll=n(r,null,null,0,0,1080,1600,false);
   ClaudePopups.Node scrollNode=new ClaudePopups.Node(null,null,null,0,0,1080,1600,true,false,true,false,true);scrollNode.parent=r;list.add(scrollNode);
   n(scrollNode,t,null,57,1205,1021,1349,false);
   check(ClaudePopups.classify(list)==ClaudePopups.Kind.NONE,"answer text is not a pop-up: "+t);}
  check(ClaudePopups.classify(new ArrayList<>())==ClaudePopups.Kind.NONE,"empty screen");
 }
 /** Text in the conversation scroll: a message bubble with Copy / Share controls, or an in-chat card. */
 static ClaudePopups.Node scroll(){ClaudePopups.Node r=root();ClaudePopups.Node x=new ClaudePopups.Node(null,null,null,0,0,1080,1608,true,false,true,false,true);x.parent=r;list.add(x);return x;}
 static void bubble(ClaudePopups.Node sc,String text,int top){
  ClaudePopups.Node b=n(sc,null,null,0,top,1080,top+330,false);n(b,text,null,57,top,1021,top+140,false);
  ClaudePopups.Node row=n(b,null,null,56,top+150,662,top+285,false);
  for(String d:new String[]{"Копировать сообщение","Поделиться","Озвучить","Повторить"}){ClaudePopups.Node w=n(row,null,null,17,top+150,118,top+285,true);n(w,null,d,28,top+160,141,top+270,false);}}
 static void sendButton(boolean enabled){ClaudePopups.Node x=new ClaudePopups.Node(null,null,"Отправить",950,2150,1060,2260,true,true,enabled,false,false);x.parent=list.get(0);list.add(x);}
 static void conversation(){
  String[] texts={"Вы достигли лимита сообщений до 18:00","Что делать, если вы достигли лимита?","Вы приближаетесь к недельному лимиту",
   "Осталось 3 сообщения до 18:00","Получайте уведомления об ответах Claude","Usage limit reached"};
  for(String t:texts)for(int send=0;send<3;send++){
   ClaudePopups.Node sc=scroll();bubble(sc,"Привет",40);bubble(sc,t,400);
   if(send==1)sendButton(true);else if(send==2)sendButton(false);
   ClaudePopups.Scan s=ClaudePopups.scan(list);
   check(s.kind==ClaudePopups.Kind.NONE&&s.message==null&&s.dismiss==null,"message bubble «"+t+"» (send "+send+") is NONE, got "+s.kind);}
  // A bubble without any controls (the user's own prompt) is never a pop-up either.
  ClaudePopups.Node sc=scroll();ClaudePopups.Node b=n(sc,null,null,0,400,1080,560,false);n(b,"Вы достигли лимита сообщений до 18:00",null,300,400,1021,560,false);
  check(ClaudePopups.classify(list)==ClaudePopups.Kind.NONE,"user prompt bubble is NONE");
  // An in-chat card with a pop-up action of its own still counts.
  sc=scroll();card(sc,"Вы достигли лимита сообщений до 18:00",null,"Оформить Pro");
  check(ClaudePopups.classify(list)==ClaudePopups.Kind.LIMIT_REACHED,"in-chat limit card with «Оформить Pro»");
  sc=scroll();card(sc,"Вы приближаетесь к недельному лимиту","Закрыть",null);
  check(ClaudePopups.classify(list)==ClaudePopups.Kind.DISMISSABLE&&ClaudePopups.dismissButton(list)!=null,"in-chat warning card with «Закрыть»");
  // Outside the scroll (a dialog / bottom sheet over the chat) the text counts as before.
  sc=scroll();bubble(sc,"Привет",40);ClaudePopups.Node sheet=n(list.get(0),null,null,0,1700,1080,2100,false);n(sheet,"Вы достигли лимита сообщений до 18:00",null,40,1750,1040,1850,false);
  check(ClaudePopups.classify(list)==ClaudePopups.Kind.LIMIT_REACHED,"limit sheet outside the conversation");
 }
 static void messages(){
  String[][] cases={{"Вы достигли лимита сообщений до 18:00","Лимит Claude исчерпан до 18:00"},
   {"You're out of free messages until 6:00 PM","Лимит Claude исчерпан до 18:00"},
   {"You've hit your limit · resets 5pm","Лимит Claude исчерпан до 17:00"},
   {"Usage limit reached","Лимит Claude исчерпан"},
   {"Лимит исчерпан до 9.30","Лимит Claude исчерпан до 09:30"}};
  for(String[] c:cases){ClaudePopups.Node r=root();card(r,c[0],null,"Upgrade");
   check(c[1].equals(ClaudePopups.limitMessage(list)),"message for «"+c[0]+"»: "+ClaudePopups.limitMessage(list));
   check(ClaudePopups.isLimitMessage(ClaudePopups.limitMessage(list)),"limit prefix");}
  // The time in a separate line of the same card.
  ClaudePopups.Node r=root();ClaudePopups.Node c=card(r,"Вы достигли лимита сообщений",null,"Оформить Pro");n(c,"Новые сообщения будут доступны в 18:00",null,101,680,878,780,false);
  check("Лимит Claude исчерпан до 18:00".equals(ClaudePopups.limitMessage(list)),"time from the card: "+ClaudePopups.limitMessage(list));
  check(ClaudePopups.dismissButton(list)==null,"a reached limit is never dismissed");
  r=root();card(r,"Осталось 3 сообщения до 18:00","Закрыть",null);
  check(ClaudePopups.limitMessage(list)==null,"a warning has no limit message");
 }
 static void forbidden(){
  for(String f:new String[]{"Включить","Оформить","Upgrade","Subscribe","Купить","Продолжить с Pro","Оформить Pro","Upgrade to Pro","Turn on","Разрешить","Оценить"}){
   check(!ClaudePopups.dismissLabel(f),"never a dismiss label: "+f);
   ClaudePopups.Node r=root();card(r,"Получайте уведомления об ответах Claude",f,null);
   check(ClaudePopups.dismissButton(list)==null,"no dismiss when the only control is «"+f+"»");}
  for(String d:new String[]{"Закрыть","Не сейчас","Позже","Понятно","ОК","OK","Got it","Not now","Dismiss","Close","×","Отмена"}){
   ClaudePopups.Node r=root();card(r,"Что нового в Claude",d,"Включить");ClaudePopups.Node b=ClaudePopups.dismissButton(list);
   check(b!=null&&b.clickable&&b.left==861,"dismiss «"+d+"»");}
  // «Закрыть» whose clickable target also holds «Оформить Pro» is not a close button.
  ClaudePopups.Node r=root();ClaudePopups.Node c=card(r,"Попробуйте Claude Pro",null,null);
  ClaudePopups.Node w=n(c,null,null,101,810,979,945,true);n(w,"Закрыть",null,120,820,300,900,false);n(w,"Оформить Pro",null,400,820,900,900,false);
  check(ClaudePopups.dismissButton(list)==null,"a close label inside an upgrade control is not taken");
  // A «Закрыть» elsewhere on the screen (outside the pop-up) is never used.
  r=root();ClaudePopups.Node banner=n(r,null,null,56,404,1024,700,false);n(banner,"Получайте уведомления об ответах Claude",null,101,540,878,660,false);
  ClaudePopups.Node other=n(r,null,null,0,1800,200,1900,true);n(other,null,"Закрыть",0,1800,200,1900,false);
  check(ClaudePopups.dismissButton(list)==null,"«Закрыть» of another panel is not the banner's");
 }
 // ---- ProviderSignals / monitor / copy with Claude pop-ups ----
 static final String C="com.anthropic.claude";
 static class Result implements Continuation<Object>{boolean done;Object value;long completedAt;
  public kotlinx.coroutines.Job job=kotlinx.coroutines.JobKt.Job((kotlinx.coroutines.Job)null);
  public CoroutineContext getContext(){return job;}
  public void resumeWith(Object x){if(done)throw new AssertionError("resumed twice");done=true;completedAt=android.os.SystemClock.now;value=x;}}
 static UiNode u(String text,int y,boolean click){UiNode x=new UiNode(text,y);x.pkg=C;x.clickable=click;return x;}
 /** A finished Claude answer with its Copy and empty composer, plus an optional pop-up card below the Copy. */
 static UiSnapshot claude(String popup,String close){
  List<UiNode> ns=new ArrayList<>();ns.add(u("Ответ: 11",800,false));ns.add(u("Копировать",1000,true));
  UiNode screen=u("",0,false);screen.getBounds().b=2400;ns.add(screen);
  if(popup!=null){UiNode card=u("",1500,false);card.getBounds().b=1800;card.parent=screen;UiNode t=u(popup,1550,false);t.parent=card;ns.add(card);ns.add(t);
   if(close!=null){UiNode w=u("",1520,true);w.parent=card;UiNode l=u(null,1520,false);l.desc=close;l.parent=w;ns.add(w);ns.add(l);}}
  UiNode in=u("",2200,false);in.editable=true;ns.add(in);
  UiSnapshot s=new UiSnapshot(ns.toArray(new UiNode[0]));s.topPkg=C;return s;}
 static Throwable failure(Object v){try{kotlin.ResultKt.throwOnFailure(v);return null;}catch(Throwable t){return t;}}
 static void signals(){
  ProviderSignals plain=ProviderSignals.read(claude(null,null),C,"");
  check(plain.completedCopy&&plain.popup==ClaudePopups.Kind.NONE&&plain.limitMessage==null,"plain Claude answer");
  ProviderSignals warn=ProviderSignals.read(claude("Осталось 3 сообщения до 18:00",null),C,"");
  check(warn.completedCopy,"a limit warning under the answer must not block completion");
  check(warn.digest.equals(plain.digest),"warning text is not answer content: "+warn.digest);
  check(warn.popup==ClaudePopups.Kind.DISMISSABLE&&warn.limitMessage==null,"warning: DISMISSABLE, no limit");
  ProviderSignals promo=ProviderSignals.read(claude("Получайте уведомления об ответах Claude","Закрыть"),C,"");
  check(promo.completedCopy&&promo.digest.equals(plain.digest),"notification banner is not answer content: "+promo.digest);
  ProviderSignals lim=ProviderSignals.read(claude("Вы достигли лимита сообщений до 18:00",null),C,"");
  check("Лимит Claude исчерпан до 18:00".equals(lim.limitMessage),"limit message on the signals: "+lim.limitMessage);
  UiSnapshot other=claude("Вы достигли лимита сообщений до 18:00",null);for(UiNode x:other.getNodes())x.pkg="com.openai.chatgpt";other.topPkg="com.openai.chatgpt";
  check(ProviderSignals.read(other,"com.openai.chatgpt","").limitMessage==null,"pop-up rules are Claude-only");
 }
 static void waitLimit()throws Exception{
  Runner r=new Runner();Result out=new Result();r.snapshot=claude("Вы достигли лимита сообщений до 18:00",null);
  ProviderMonitor.waitForAnswer(r,C,null,null,out);android.os.Handler.drive(()->out.done);
  Throwable t=failure(out.value);
  check(t instanceof Runner.StepFailed&&"Лимит Claude исчерпан до 18:00".equals(t.getMessage()),"wait fails with the limit: "+out.value);
  check(out.completedAt<1000,"fails fast, not after the idle timeout: "+out.completedAt);
  check("Лимит Claude исчерпан до 18:00".equals(ClaudePopups.limit(r)),"limit recorded for this job");
  check(r.copies==0,"nothing copied");
  // Any later observation of this job fails at once, even on a clean screen.
  Result copy=new Result();r.snapshot=claude(null,null);ProviderAnswer.copy(r,C,"",null,copy);android.os.Handler.drive(()->copy.done);
  check(failure(copy.value) instanceof Runner.StepFailed&&r.copies==0,"copy after the limit fails without copying");
  check(ClaudePopups.limit(new Runner())==null,"a new job (new Runner) starts clean");
 }
 static void sendLimit()throws Exception{
  Runner r=new Runner();Result sent=new Result();
  try{ProviderMonitor.beforeSend(r,claude("You're out of free messages until 6:00 PM",null),C);check(false,"beforeSend must refuse to send");}
  catch(Throwable t){check(t instanceof Runner.StepFailed&&"Лимит Claude исчерпан до 18:00".equals(t.getMessage()),"beforeSend throws the limit: "+t);}
  r.snapshot=claude(null,null);ProviderMonitor.confirmSent(r,C,"",null,0L,0,sent);android.os.Handler.drive(()->sent.done);
  check(failure(sent.value) instanceof Runner.StepFailed,"send confirmation after the limit fails at once");
 }
 static void warningReady()throws Exception{
  Runner r=new Runner();Result out=new Result();r.snapshot=claude("Вы приближаетесь к недельному лимиту",null);
  ProviderMonitor.waitForAnswer(r,C,null,null,out);android.os.Handler.drive(()->out.done);
  check(out.value instanceof UiSnapshot,"a warning never fails the wait and the answer becomes READY: "+out.value);
  check(ClaudePopups.limit(r)==null,"warning is not a limit");
  Result copy=new Result();ProviderAnswer.copy(r,C,"",r.snapshot,copy);android.os.Handler.drive(()->copy.done);
  check(r.copies==1&&copy.value instanceof String,"the answer is copied once via the Copy button: "+copy.value);
 }
 public static void main(String[] a)throws Exception{
  switch(a[0]){
   case "fixture":fixture(a[1]);break;
   case "variants":variants();break;
   case "messages":messages();break;
   case "conversation":conversation();break;
   case "forbidden":forbidden();break;
   case "signals":signals();break;
   case "wait-limit":waitLimit();break;
   case "send-limit":sendLimit();break;
   case "warning-ready":warningReady();break;
   default:throw new AssertionError(a[0]);}
  System.out.println(checks+" checks passed");
 }
}'''


class ClaudePopupsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-claude-popups-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin = Path(cls.temp.name)
        jbr = Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.java = str(jbr / 'java.exe')
        cache = Path(os.environ['USERPROFILE']) / '.gradle/caches/modules-2/files-2.1'

        def newest(group, name):
            jars = [p for p in (cache / group / name).glob(f'*/*/{name}-*.jar') if p.name == f'{name}-{p.parent.parent.name}.jar']
            return max(jars, key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()])
        cls.cp = os.pathsep.join(map(str, [cls.bin, newest('org.jetbrains.kotlin', 'kotlin-stdlib'),
                                          newest('org.jetbrains.kotlinx', 'kotlinx-coroutines-core-jvm')]))
        fakes = dict(MONITOR_FAKES)
        fakes.pop('automation/MonitorProbe.java')
        fakes['automation/PopupProbe.java'] = PROBE
        files = []
        for name, value in {**{PKG + k: v for k, v in fakes.items()}, **PLATFORM}.items():
            path = cls.bin / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding='utf-8')
            files.append(str(path))
        for name in ('ProviderMonitor', 'ProviderSignals', 'ProviderAnswer', 'ProviderPolicy', 'AnswerStatePolicy', 'ClaudePopups', 'ClaudeScreen'):
            files.append(str(AUTO / f'{name}.java'))
        r = subprocess.run([str(jbr / 'javac.exe'), '--release', '11', '-encoding', 'UTF-8', '-cp', cls.cp, '-d', str(cls.bin), *files],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode:
            raise AssertionError(r.stdout + r.stderr)

    def probe(self, *args):
        r = subprocess.run([self.java, '-Dfile.encoding=UTF-8', '-cp', self.cp, 'io.github.ewfefrs.g2snap.automation.PopupProbe', *args],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    # ClaudePopups policy
    def test_fixture_notification_banner_is_dismissable_with_close(self): self.probe('fixture', str(DUMP))
    def test_russian_and_english_variants_are_classified(self): self.probe('variants')
    def test_limit_message_for_glasses_with_time(self): self.probe('messages')
    def test_limit_text_inside_the_conversation_is_not_a_popup(self): self.probe('conversation')
    def test_dismiss_never_picks_forbidden_buttons(self): self.probe('forbidden')

    # Answer detection and fail-fast on the real monitor / copy state machines
    def test_popup_text_is_not_answer_content(self): self.probe('signals')
    def test_limit_reached_fails_the_wait_fast_and_later_steps(self): self.probe('wait-limit')
    def test_limit_reached_blocks_send(self): self.probe('send-limit')
    def test_limit_warning_never_fails_and_answer_is_copied_via_copy_button(self): self.probe('warning-ready')

    # Engine wiring (Android-side code, source level)
    def test_capture_hook_closes_popups_rate_limited_during_a_job(self):
        claude = (AUTO / 'ProviderClaude.java').read_text(encoding='utf-8')
        guards = (AUTO / 'FixGuards.java').read_text(encoding='utf-8')
        self.assertIn('ProviderClaude.onCapture(live);', guards)
        on = claude[claude.index('public static void onCapture(LiveSnapshot live)'):]
        self.assertLess(on.index('popups(live, s);'), on.index('newChatOption(s, ProviderPolicy.CLAUDE)'))
        popups = claude[claude.index('static void popups('):claude.index('interface Click')]
        self.assertIn('instanceof JobState.Running', popups)
        self.assertIn('ProviderPolicy.CLAUDE.equals(((UiWindow) s.getWindows().get(0)).getPackageName())', popups)
        act = claude[claude.index('static int act('):claude.index('static List<ClaudePopups.Node> popupNodes(')]
        self.assertIn('DISMISS_GAP_MS', act)
        self.assertIn('static final long DISMISS_GAP_MS = 1500;', claude)
        self.assertLess(act.index('lastDismissAt = now;'), act.index('click.click(scan.dismiss)'))
        self.assertIn('FixVision.log(r, line)', act)
        self.assertIn('ClaudePopups.markLimit(r, scan.message)', act)

    def test_prompt_entry_handles_popups_before_pasting(self):
        claude = (AUTO / 'ProviderClaude.java').read_text(encoding='utf-8')
        run = claude[claude.index('@Override public void run()', claude.index('class PromptEntry')):claude.index('private void clean(')]
        self.assertLess(run.index('popup(root, now)'), run.index('c.commitText(prompt'))
        popup = claude[claude.index('private boolean popup('):claude.index('private AccessibilityNodeInfo claudeRoot()')]
        self.assertIn('throw new Runner.StepFailed(', popup)

    def test_limit_disables_recovery_and_fails_every_later_step(self):
        rec = (AUTO / 'FixRecovery.java').read_text(encoding='utf-8')
        step = rec[rec.index('public static Object step('):rec.index('public static void prepare(Runner r, Continuation cont)')]
        self.assertIn('ClaudePopups.limit(r)', step)
        self.assertLess(step.index('ClaudePopups.limit(r)'), step.index('return withRecovery('))
        self.assertIn('new Runner.StepFailed(limit)', step)
        can = rec[rec.index('private boolean canRecover('):rec.index('private Object recoverThenRetry(')]
        self.assertLess(can.index('ClaudePopups.isLimitMessage(m)'), can.index('used[0]++'))

    def test_limit_text_reaches_the_glasses_as_is(self):
        delivery = (ROOT / 'src' / PKG / 'glasses' / 'Delivery.java').read_text(encoding='utf-8')
        failed = delivery[delivery.index('public static void failed('):]
        self.assertLess(failed.index('ClaudePopups.isLimitMessage(reason)) message = reason;'), failed.index('g.error(message)'))
        guards = (AUTO / 'FixGuards.java').read_text(encoding='utf-8')
        text = guards[guards.index('public static String glassesText('):]
        self.assertIn('if (ClaudePopups.isLimitMessage(reason)) return reason;', text[:300])

    def test_chat_jobs_copy_through_the_copy_button(self):
        answer = (AUTO / 'ProviderAnswer.java').read_text(encoding='utf-8')
        self.assertIn('ProviderPolicy.CLAUDE.equals(p)', answer[answer.index('private static boolean strict('):])
        self.assertIn('accept(runner.copyAnswerOriginal(pkg, signature, s, this));', answer)
        patch = (ROOT / 'scripts' / 'patch_engine.py').read_text(encoding='utf-8')
        self.assertIn('ProviderAnswer;->copy(', patch)


if __name__ == '__main__':
    unittest.main()
