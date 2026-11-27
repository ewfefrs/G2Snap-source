"""Replay the real send/copy state machines; fake only Android scheduling and UI I/O."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from test_provider_signals import FAKES as OBSERVATION_FAKES, ROOT, PKG


FAKES = dict(OBSERVATION_FAKES)
FAKES.pop('automation/ObservationProbe.java')
FAKES['core/Bounds.java'] = '''package io.github.ewfefrs.g2snap.core;
public final class Bounds {
 public int l=40,t,r=1040,b;
 public Bounds(int top,int bottom){t=top;b=bottom;}
 public int getLeft(){return l;} public int getRight(){return r;}
 public int getTop(){return t;} public int getBottom(){return b;}
 public int getCenterX(){return (l+r)/2;} public int getCenterY(){return (t+b)/2;}
}'''
FAKES['core/UiNode.java'] = FAKES['core/UiNode.java'].replace(
    'boolean visible=true, clickable, editable;', 'boolean visible=true, clickable, editable, scrollable;'
).replace('getScrollable(){return false;}', 'getScrollable(){return scrollable;}')
FAKES['core/UiSnapshot.java'] = FAKES['core/UiSnapshot.java'].replace(
    'private final List<UiNode> nodes;', 'public int promptCount; private final List<UiNode> nodes;')
FAKES['core/Finder.java'] = '''package io.github.ewfefrs.g2snap.core;
public final class Finder {
 public static Finder INSTANCE=new Finder();
 public int promptsInChat(UiSnapshot s,String p,String t){return s.promptCount;}
}'''
FAKES['core/AnswerExtractor.java'] = '''package io.github.ewfefrs.g2snap.core;
public final class AnswerExtractor {
 public String complete(UiSnapshot s,String p,String t){return "fragment";}
 public String extract(UiSnapshot s,String p,String t){return "fragment";}
}'''
FAKES['Settings.java'] = '''package io.github.ewfefrs.g2snap;
public final class Settings { public int getAnswerTimeoutSec(){return 30;} }'''
FAKES['automation/Runner.java'] = '''package io.github.ewfefrs.g2snap.automation;
import io.github.ewfefrs.g2snap.core.*;
import kotlin.coroutines.Continuation;
public final class Runner {
 public static void access$dump(Runner r,UiSnapshot s,String label){}
 public io.github.ewfefrs.g2snap.Settings settings=new io.github.ewfefrs.g2snap.Settings();
 public Actor act=new Actor(this);
 public UiSnapshot snapshot;
 public long captureDelay,copyDelay; public kotlinx.coroutines.Job pendingJob;
 public int page,copies; public boolean covered,scrollFails,copyTooEarly,staleJump,ackJump,newerBelowCopy,ambiguousScroll,failExtraSwipe,footerAppears;
 public static Object access$capture(Runner r,Continuation c){
  UiSnapshot s=r.snapshot;
  if(r.scrollFails){
   UiNode container=new UiNode("",240);container.pkg="com.deepseek.chat";container.scrollable=true;container.getBounds().b=2000;
   UiNode answer=new UiNode(r.page==0?"Old answer above the final response":"Answer: 42 full final response",500);answer.pkg=container.pkg;
   UiNode copy=new UiNode("Copy",1000);copy.pkg=container.pkg;copy.clickable=true;
   UiNode input=new UiNode("",2200);input.pkg=container.pkg;input.editable=true;
   UiNode jump=new UiNode("Scroll to bottom",1700);jump.pkg=container.pkg;jump.clickable=true;
   UiNode newer=new UiNode("New prompt or incomplete reasoning below old Copy",1500);newer.pkg=container.pkg;
   if(r.page==0&&r.footerAppears)s=new UiSnapshot(container,answer,input);
   else if(r.page==0&&r.newerBelowCopy)s=new UiSnapshot(answer,copy,newer,input);
   else s=r.staleJump?new UiSnapshot(container,answer,copy,input,jump):new UiSnapshot(container,answer,copy,input);
  }
  if(r.covered)s.topPkg="com.other";
  Object result=new LiveSnapshot(s);
  if(r.captureDelay>0&&c!=null){
   r.pendingJob=(kotlinx.coroutines.Job)c.getContext().get(kotlinx.coroutines.Job.Key);
   new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(()->c.resumeWith(result),r.captureDelay);
   return kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED();
  }
  return result;
 }
 public Object copyAnswerOriginal(String p,String t,UiSnapshot s,Continuation c){
  copies++;copyTooEarly=scrollFails&&page==0;
  if(copyDelay>0){pendingJob=(kotlinx.coroutines.Job)c.getContext().get(kotlinx.coroutines.Job.Key);
   new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(()->c.resumeWith("Answer: 42 full final response"),copyDelay);
   return kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED();}
  return "Answer: 42 full final response";
 }
 public static final class SendCheck {
  public final boolean confirmed; public SendCheck(String unsent,boolean c){confirmed=c;}
 }
 public static final class StepFailed extends Exception {public StepFailed(String m){super(m);}}
}'''
FAKES['automation/FixVision.java'] = '''package io.github.ewfefrs.g2snap.automation;
public final class FixVision {
 public static <T>T field(Object o,String n){try{return (T)o.getClass().getField(n).get(o);}catch(Exception e){return null;}}
 public static void log(Runner r,String m){}
}'''
FAKES['automation/LiveSnapshot.java'] = '''package io.github.ewfefrs.g2snap.automation;
import io.github.ewfefrs.g2snap.core.*;
public final class LiveSnapshot {
 private final UiSnapshot s; public LiveSnapshot(UiSnapshot s){this.s=s;}
 public UiSnapshot getSnap(){return s;}
 public android.view.accessibility.AccessibilityNodeInfo info(UiNode n){return new android.view.accessibility.AccessibilityNodeInfo();}
}'''
FAKES['automation/Actor.java'] = '''package io.github.ewfefrs.g2snap.automation;
public final class Actor {
 private final Runner r;public Actor(Runner r){this.r=r;}
 public Object scroll(android.view.accessibility.AccessibilityNodeInfo n,boolean f,kotlin.coroutines.Continuation c){
  if(r.ambiguousScroll)throw new AssertionError("generic forward action can leave the conversation");return false;}
 public Object can(android.view.accessibility.AccessibilityNodeInfo n,int action,kotlin.coroutines.Continuation c){return false;}
 public Object click(LiveSnapshot l,io.github.ewfefrs.g2snap.core.UiNode n,kotlin.coroutines.Continuation c){return r.ackJump;}
 public static Object access$gesture(Actor a,android.graphics.Path p,long duration,kotlin.coroutines.Continuation c){
  if(a.r.failExtraSwipe || a.r.footerAppears&&a.r.page==1)throw new AssertionError("extra swipe past completed footer leaves the chat");
  if(p.startY>2000||p.endY<240)throw new AssertionError("gesture leaves conversation");
  a.r.page=1;return true;
 }
}'''
FAKES['automation/JobState.java'] = '''package io.github.ewfefrs.g2snap.automation;
public class JobState {public static final class Running extends JobState {
 public Running(String m,int i,int t){} public int getIndex(){return 1;}public int getTotal(){return 1;}
}}'''
FAKES['automation/JobBus.java'] = '''package io.github.ewfefrs.g2snap.automation;
public final class JobBus {
 public static JobBus INSTANCE=new JobBus();public State getState(){return new State();}
 public static class State {public JobState getValue(){return null;}public void setValue(JobState s){}}
}'''
PLATFORM = {
 'android/os/SystemClock.java': '''package android.os; public final class SystemClock {
 public static long now;public static long elapsedRealtime(){return now;}}
''',
 'android/os/Looper.java': '''package android.os; public final class Looper {public static Looper getMainLooper(){return new Looper();}}''',
 'android/os/Handler.java': '''package android.os;
import java.util.*;
public final class Handler {
 static class Event implements Comparable<Event>{long at;Runnable r;Event(long a,Runnable x){at=a;r=x;}public int compareTo(Event e){return Long.compare(at,e.at);}}
 static PriorityQueue<Event> q=new PriorityQueue<>();
 public Handler(Looper l){} public boolean post(Runnable r){return postDelayed(r,0);}
 public boolean postDelayed(Runnable r,long d){q.add(new Event(SystemClock.now+d,r));return true;}
 public void removeCallbacks(Runnable r){q.removeIf(e->e.r==r);}
 public static void drive(java.util.function.BooleanSupplier done){int n=0;while(!done.getAsBoolean()&&!q.isEmpty()&&n++<1000){Event e=q.remove();SystemClock.now=e.at;e.r.run();}}
}''',
 'android/graphics/Path.java': '''package android.graphics;public final class Path {
 public float startY,endY;public void moveTo(float x,float y){startY=y;}public void lineTo(float x,float y){endY=y;}}
''',
 'android/view/accessibility/AccessibilityNodeInfo.java': '''package android.view.accessibility;
 public class AccessibilityNodeInfo {
 public static final int ACTION_CLICK=16; public static int clicks;
 public boolean performAction(int action){if(action==ACTION_CLICK)clicks++;return true;}
 public java.util.List<AccessibilityAction> getActionList(){return java.util.Collections.emptyList();}
 public static class AccessibilityAction {
 public static AccessibilityAction ACTION_SCROLL_DOWN=new AccessibilityAction();public int getId(){return 16908346;}
 }
 }''',
}
FAKES['automation/MonitorProbe.java'] = '''package io.github.ewfefrs.g2snap.automation;
import io.github.ewfefrs.g2snap.core.*;
import kotlin.coroutines.*;
public final class MonitorProbe {
 static final String P="com.deepseek.chat";
 static class Result implements Continuation<Object>{boolean done;Object value;long completedAt;
 public kotlinx.coroutines.Job job=kotlinx.coroutines.JobKt.Job((kotlinx.coroutines.Job)null);
 public CoroutineContext getContext(){return job;}
 public void resumeWith(Object x){if(done)throw new AssertionError("resumed twice");done=true;completedAt=android.os.SystemClock.now;value=x;}}
 static UiNode node(String text,int y,boolean button){UiNode n=new UiNode(text,y);n.pkg=P;n.clickable=button;return n;}
 static UiSnapshot screen(String text,boolean draft,boolean send,int copies){
 java.util.List<UiNode> ns=new java.util.ArrayList<>();
 ns.add(node(text,500,false));
 for(int i=0;i<copies;i++)ns.add(node("Copy",1000+i*70,true));
 UiNode input=node(draft?"test prompt":"",2200,false);input.editable=true;ns.add(input);
 ns.add(node(send?"Send":"Перейти на голос",2300,true));return new UiSnapshot(ns.toArray(new UiNode[0]));}
 static void baseline(Runner r,UiSnapshot s)throws Exception {
 try{ProviderMonitor.class.getMethod("beforeSend",Runner.class,UiSnapshot.class,String.class).invoke(null,r,s,P);}
 catch(NoSuchMethodException oldVersion){}
 }
 static void confirm(String mode)throws Exception {
 Runner r=new Runner();Result out=new Result();
 boolean old=mode.equals("old-answer");
 baseline(r,screen("Previous answer",true,true,1));
 r.snapshot=screen(old?"Previous answer":mode.equals("short")?"Ответ: 42":"Answer: 42, the complete new answer",false,false,1);
 if(mode.equals("nested-toolbar")){
 java.util.List<UiNode> ns=new java.util.ArrayList<>(r.snapshot.getNodes());
 UiNode voice=node("",2300,true),description=node("Начать голосовой разговор",2300,false);
 description.ancestor=voice;ns.add(voice);ns.add(description);r.snapshot=new UiSnapshot(ns.toArray(new UiNode[0]));
 }
 ProviderMonitor.confirmSent(r,P,"test prompt",java.util.Collections.emptyList(),0L,0,out);
 android.os.Handler.drive(()->out.done);
 if(old){if(out.value instanceof Runner.SendCheck)throw new AssertionError("old Copy falsely confirmed new send");return;}
 if(!(out.value instanceof Runner.SendCheck))throw new AssertionError("instant complete answer not confirmed: "+out.value);
 if(android.os.SystemClock.now>=3000)throw new AssertionError("instant completion needlessly waited");
 Result answer=new Result();ProviderMonitor.waitForAnswer(r,P,null,null,answer);
 android.os.Handler.drive(()->answer.done);
 if(!(answer.value instanceof UiSnapshot))throw new AssertionError("confirmed instant answer rejected by next wait: "+answer.value);
 }
 static void oldCopyBelowSubmission()throws Exception {
 Runner r=new Runner();baseline(r,screen("Previous answer",true,true,1));
 UiSnapshot current=screen("Previous answer",false,false,1);
 java.util.List<UiNode> nodes=new java.util.ArrayList<>(current.getNodes());
 nodes.add(node("New submitted prompt or partial reasoning",1500,false));
 r.snapshot=new UiSnapshot(nodes.toArray(new UiNode[0]));r.snapshot.promptCount=1;
 Result sent=new Result();ProviderMonitor.confirmSent(r,P,"test prompt",java.util.Collections.emptyList(),0L,0,sent);
 android.os.Handler.drive(()->sent.done);
 if(!(sent.value instanceof Runner.SendCheck))throw new AssertionError("visible new prompt did not confirm send");
 Result answer=new Result();ProviderMonitor.waitForAnswer(r,P,null,null,answer);android.os.Handler.drive(()->answer.done);
 if(answer.value instanceof UiSnapshot)throw new AssertionError("old Copy above new prompt falsely completed response");
 }
 static void copy(boolean staleJump,boolean ackJump,boolean newerBelow)throws Exception {
 Runner r=new Runner();r.scrollFails=true;r.staleJump=staleJump;r.ackJump=ackJump;r.newerBelowCopy=newerBelow;Result out=new Result();
 ProviderAnswer.copy(r,P,"test",null,out);android.os.Handler.drive(()->out.done);
 if(r.copyTooEarly)throw new AssertionError("false ACTION_SCROLL_FORWARD copied an older answer before reaching bottom");
 if(newerBelow){if(r.copies!=0)throw new AssertionError("old Copy chosen despite newer content below");return;}
 if(r.copies!=1)throw new AssertionError("full final answer was not copied exactly once: "+out.value);
 }
 static void ambiguousScroll()throws Exception {
 Runner r=new Runner();r.scrollFails=true;r.ambiguousScroll=true;Result out=new Result();
 ProviderAnswer.copy(r,P,"test",null,out);android.os.Handler.drive(()->out.done);
 if(r.copies!=1||r.copyTooEarly)throw new AssertionError("ambiguous forward action used instead of vertical gesture: "+out.value);
 }
 static void verifiedFooter()throws Exception {
 Runner r=new Runner();r.scrollFails=true;r.page=1;r.failExtraSwipe=true;Result out=new Result();
 UiSnapshot ready=((LiveSnapshot)Runner.access$capture(r,null)).getSnap();
 ProviderAnswer.copy(r,P,"test",ready,out);android.os.Handler.drive(()->out.done);
 if(r.copies!=1)throw new AssertionError("verified final Copy must not overscroll into new chat: "+out.value);
 }
 static void footerAfterScroll()throws Exception {
 Runner r=new Runner();r.scrollFails=true;r.footerAppears=true;Result out=new Result();
 ProviderAnswer.copy(r,P,"test",null,out);android.os.Handler.drive(()->out.done);
 if(r.copies!=1)throw new AssertionError("new footer after downward navigation must not be overscrolled: "+out.value);
 }
 static void suspended(String mode)throws Exception {
  Runner r=new Runner();Result out=new Result();long limit;
  r.snapshot=screen("Answer: 42 complete response",false,false,1);
  if(mode.equals("suspended-send")){
   baseline(r,screen("Previous answer",true,true,1));r.snapshot=new UiSnapshot(node("Stop",2300,true));
   limit=15000;r.captureDelay=limit+1000;
   ProviderMonitor.confirmSent(r,P,"test",null,0,0,out);
  }else if(mode.equals("suspended-answer")){
   limit=30*60*1000;r.captureDelay=limit+1000;ProviderMonitor.waitForAnswer(r,P,null,null,out);
  }else{
   limit=25000;if(mode.equals("suspended-copy-action"))r.copyDelay=limit+1000;else r.captureDelay=limit+1000;
   ProviderAnswer.copy(r,P,"test",r.snapshot,out);
  }
  android.os.Handler.drive(()->out.done);
  if(!out.done)throw new AssertionError("suspended operation never finished");
  boolean failed=false;try{kotlin.ResultKt.throwOnFailure(out.value);}catch(Exception e){failed=true;}
  if(!failed||out.completedAt>limit)throw new AssertionError("deadline ignored during suspension: "+mode+" at "+out.completedAt+" result="+out.value);
  if(r.pendingJob==null||r.pendingJob.isActive())throw new AssertionError("pending native operation not cancelled");
  android.os.Handler.drive(()->false); // late callbacks must not finish twice or start Copy
  if(!mode.equals("suspended-copy-action")&&r.copies!=0)throw new AssertionError("late capture caused Copy after timeout");
 }
 static void copyWaitsForGeneration()throws Exception {
  Runner r=new Runner();Result out=new Result();r.snapshot=new UiSnapshot(node("Stop",2300,true));
  new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(()->r.snapshot=screen("Fresh final answer",false,false,1),28000);
  ProviderAnswer.copy(r,P,"test",null,out);android.os.Handler.drive(()->out.done);
  if(!out.done||r.copies!=1||!(out.value instanceof String))throw new AssertionError("copy navigation deadline cut off renewed generation: "+out.value);
  if(out.completedAt<28000)throw new AssertionError("copied reasoning before completion");
  android.os.Handler.drive(()->false);
 }
 static void covered(String mode)throws Exception {
  Runner r=new Runner();r.covered=true;r.snapshot=screen("Fresh final response",false,false,1);
  r.scrollFails=mode.equals("covered-navigation");Result out=new Result();
  if(mode.equals("covered-send")){
   baseline(r,screen("Old response",true,true,1));r.snapshot=screen("Stop",false,false,0);r.snapshot.promptCount=1;
   ProviderMonitor.confirmSent(r,P,"test",null,0,0,out);
  }else ProviderAnswer.copy(r,P,"test",r.snapshot,out);
  new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(()->{
   if(r.copies!=0||r.page!=0||out.done)throw new AssertionError("background provider authorized action/completion: copies="+r.copies+" gestures="+r.page+" done="+out.done);
   out.job.cancel(null);
  },5000);
  android.os.Handler.drive(()->out.done);
  if(!out.done)throw new AssertionError("hidden wait must remain cancellable");
  boolean failed=false;try{kotlin.ResultKt.throwOnFailure(out.value);}catch(Exception e){failed=true;}
  if(!failed)throw new AssertionError("hidden provider produced successful completion");
 }
 static void readyWithSurvey(String mode)throws Exception {
  String pkg="com.openai.chatgpt";Runner r=new Runner();Result out=new Result();
  UiNode answer=node("Ответ: 42",800,false),copy=node("Скопировать",1000,true);
  UiNode card=new UiNode("",1938,180),question=node("Нравится стиль общения ассистента?",1974,false);
  if(mode.equals("ready-with-survey-conversation"))question.text="Как вам разговор? Пригодился?";
  UiNode yes=node("Да",1992,true),no=node("Нет",1992,true);question.parent=card;yes.parent=card;no.parent=card;
  r.snapshot=new UiSnapshot(answer,copy,card,question,yes,no);
  for(UiNode n:r.snapshot.getNodes())n.pkg=pkg;r.snapshot.topPkg=pkg;
  ProviderMonitor.waitForAnswer(r,pkg,null,null,out);android.os.Handler.drive(()->out.done);
  if(!out.done||!(out.value instanceof UiSnapshot)||out.completedAt>2000)
   throw new AssertionError("finished response blocked by unrelated feedback card: "+out.value);
 }
 public static void main(String[] a)throws Exception {
 if(a[0].startsWith("ready-with-survey"))readyWithSurvey(a[0]);
 else if(a[0].startsWith("covered-"))covered(a[0]);
 else if(a[0].startsWith("suspended-"))suspended(a[0]);
 else if(a[0].equals("copy-waits-generation"))copyWaitsForGeneration();
 else if(a[0].equals("failed-scroll"))copy(false,false,false);
 else if(a[0].equals("stale-jump"))copy(true,false,false);
 else if(a[0].equals("acknowledged-stale-jump"))copy(true,true,false);
 else if(a[0].equals("copy-above-new-content"))copy(false,false,true);
 else if(a[0].equals("old-copy-after-send"))oldCopyBelowSubmission();
 else if(a[0].equals("ambiguous-scroll"))ambiguousScroll();
 else if(a[0].equals("verified-footer"))verifiedFooter();
 else if(a[0].equals("footer-after-scroll"))footerAfterScroll();
 else confirm(a[0]);}
}'''


class MonitorRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-monitor-runtime-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin = Path(cls.temp.name)
        jbr = Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.java = str(jbr / 'java.exe')
        cache = Path(os.environ['USERPROFILE']) / '.gradle/caches/modules-2/files-2.1'
        cls.cp = os.pathsep.join(map(str, [cls.bin,
          max((p for p in (cache/'org.jetbrains.kotlin/kotlin-stdlib').glob('*/*/kotlin-stdlib-*.jar') if p.name == 'kotlin-stdlib-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()]),
          max((p for p in (cache/'org.jetbrains.kotlinx/kotlinx-coroutines-core-jvm').glob('*/*/kotlinx-coroutines-core-jvm-*.jar') if p.name == 'kotlinx-coroutines-core-jvm-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()])]))
        files=[]
        for name,value in {**{PKG+k:v for k,v in FAKES.items()},**PLATFORM}.items():
            path=cls.bin/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(value,encoding='utf-8');files.append(str(path))
        for name in ('ProviderMonitor','ProviderSignals','ProviderAnswer','ProviderPolicy','AnswerStatePolicy','ClaudePopups','ClaudeScreen'):
            files.append(str(ROOT/'src'/PKG/'automation'/f'{name}.java'))
        result=subprocess.run([str(jbr/'javac.exe'),'--release','11','-encoding','UTF-8','-cp',cls.cp,'-d',str(cls.bin),*files],capture_output=True,text=True,encoding='utf-8',errors='replace')
        if result.returncode: raise AssertionError(result.stdout+result.stderr)

    def probe(self,scenario):
        r=subprocess.run([self.java,'-Dfile.encoding=UTF-8','-cp',self.cp,'io.github.ewfefrs.g2snap.automation.MonitorProbe',scenario],capture_output=True,text=True,encoding='utf-8',errors='replace')
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def test_instant_answer_without_visible_prompt_is_confirmed_once(self): self.probe('instant')
    def test_short_instant_answer_is_not_rejected_by_length(self): self.probe('short')
    def test_completed_response_with_toolbar_label_below_copy_finishes_wait(self): self.probe('nested-toolbar')
    def test_existing_answer_never_confirms_a_failed_send(self): self.probe('old-answer')
    def test_failed_accessibility_scroll_does_not_copy_an_old_answer(self): self.probe('failed-scroll')
    def test_stale_jump_button_does_not_prevent_bounded_scroll_fallback(self): self.probe('stale-jump')
    def test_acknowledged_but_ineffective_jump_still_verifies_scroll(self): self.probe('acknowledged-stale-jump')
    def test_old_copy_above_new_submission_does_not_complete_response(self): self.probe('old-copy-after-send')
    def test_copy_above_new_content_is_not_used_even_without_scroll_node(self): self.probe('copy-above-new-content')
    def test_axis_ambiguous_forward_action_uses_vertical_gesture(self): self.probe('ambiguous-scroll')
    def test_verified_completed_footer_is_copied_without_overscroll(self): self.probe('verified-footer')
    def test_new_footer_after_scroll_is_copied_without_another_swipe(self): self.probe('footer-after-scroll')
    def test_send_deadline_expires_while_capture_is_suspended(self): self.probe('suspended-send')
    def test_answer_overall_deadline_expires_while_capture_is_suspended(self): self.probe('suspended-answer')
    def test_copy_deadline_expires_while_capture_is_suspended(self): self.probe('suspended-copy')
    def test_native_copy_result_cannot_arrive_after_copy_deadline(self): self.probe('suspended-copy-action')
    def test_renewed_generation_pauses_copy_navigation_deadline(self): self.probe('copy-waits-generation')
    def test_covered_provider_cannot_copy_background_answer(self): self.probe('covered-copy')
    def test_covered_provider_cannot_gesture_on_another_app(self): self.probe('covered-navigation')
    def test_covered_provider_cannot_confirm_submission(self): self.probe('covered-send')
    def test_finished_response_with_feedback_card_reaches_ready_without_idle_timeout(self): self.probe('ready-with-survey')
    def test_finished_response_with_conversation_feedback_reaches_ready_without_idle_timeout(self): self.probe('ready-with-survey-conversation')


if __name__ == '__main__': unittest.main()
