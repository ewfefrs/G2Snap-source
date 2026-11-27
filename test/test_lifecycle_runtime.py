"""Execute real FixRecovery/EngineLifecycle on the JVM; fake Android I/O only.

This compiles a test harness in a temporary directory, not an APK. Real Kotlin
Jobs/StateFlow exercise cancellation/state; a deterministic Handler drives waits.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PKG = 'io/github/ewfefrs/g2snap/'
FAKES = {
    'android/os/Looper.java': '''package android.os;
public final class Looper {public static Looper getMainLooper(){return new Looper();}}''',
    'android/os/SystemClock.java': '''package android.os;
public final class SystemClock {public static long now; public static long elapsedRealtime(){return now;}}''',
    'android/os/Handler.java': '''package android.os;
import java.util.*;
public final class Handler {
 static class Event implements Comparable<Event>{long at; Runnable task;
  Event(long a,Runnable t){at=a;task=t;} public int compareTo(Event e){return Long.compare(at,e.at);}}
 static PriorityQueue<Event> queue=new PriorityQueue<>();
 public static Runnable beforePost;
 public Handler(Looper l){} public boolean postDelayed(Runnable r,long ms){
  if(beforePost!=null){Runnable hook=beforePost;beforePost=null;hook.run();}
  queue.add(new Event(SystemClock.now+ms,r));return true;}
 public void removeCallbacks(Runnable r){queue.removeIf(e->e.task==r);}
 public static int pending(){return queue.size();}
 public static Runnable peek(){return queue.element().task;}
 public static void drain(){int n=0;while(!queue.isEmpty()){if(n++>100)throw new AssertionError("wait never ends");
  Event e=queue.remove();SystemClock.now=e.at;e.task.run();}}
}''',
    'android/util/Log.java': '''package android.util;
public final class Log {public static int w(String tag,String message,Throwable t){return 0;}}''',
    'android/content/Intent.java': '''package android.content;
public final class Intent {
 public static final int FLAG_ACTIVITY_NEW_TASK=0x10000000, FLAG_ACTIVITY_CLEAR_TASK=0x8000,
  FLAG_ACTIVITY_CLEAR_TOP=0x4000000, FLAG_ACTIVITY_RESET_TASK_IF_NEEDED=0x200000;
 private int flags=FLAG_ACTIVITY_NEW_TASK|FLAG_ACTIVITY_RESET_TASK_IF_NEEDED;
 public int getFlags(){return flags;} public Intent setFlags(int f){flags=f;return this;}
 public Intent addFlags(int f){flags|=f;return this;}
}''',
    'android/content/pm/PackageManager.java': '''package android.content.pm;
public final class PackageManager {public android.content.Intent getLaunchIntentForPackage(String p){return new android.content.Intent();}}''',
    'android/accessibilityservice/AccessibilityService.java': '''package android.accessibilityservice;
public class AccessibilityService {
 public static final int GLOBAL_ACTION_BACK=1;
 public boolean performGlobalAction(int a){throw new AssertionError("unexpected Back");}
 public android.content.pm.PackageManager getPackageManager(){return new android.content.pm.PackageManager();}
 public void startActivity(android.content.Intent i){}
}''',
    PKG+'Settings.java': '''package io.github.ewfefrs.g2snap;
public final class Settings {public String getDeepSeekPackage(){return "com.openai.chatgpt";}
 public String getEvenPackage(){return "com.even.sg";}}''',
    PKG+'core/UiSnapshot.java': '''package io.github.ewfefrs.g2snap.core; public final class UiSnapshot {}''',
    PKG+'automation/ProviderSignals.java': '''package io.github.ewfefrs.g2snap.automation;
public final class ProviderSignals {public boolean visible,generating,thinking;
 public static ProviderSignals read(io.github.ewfefrs.g2snap.core.UiSnapshot s,String p,String t){return new ProviderSignals();}}''',
    PKG+'automation/ProviderPolicy.java': '''package io.github.ewfefrs.g2snap.automation;
public final class ProviderPolicy {public static String displayName(String p){return p;}}''',
    PKG+'automation/JobState.java': '''package io.github.ewfefrs.g2snap.automation;
public interface JobState {
 final class Running implements JobState {public final String step;private final int index,total;
  public Running(String s,int i,int t){step=s;index=i;total=t;}
  public int getIndex(){return index;} public int getTotal(){return total;}}
}''',
    PKG+'automation/JobBus.java': '''package io.github.ewfefrs.g2snap.automation;
public final class JobBus {
 public static final JobBus INSTANCE=new JobBus();
 private final kotlinx.coroutines.flow.MutableStateFlow<JobState> state=kotlinx.coroutines.flow.StateFlowKt.MutableStateFlow(null);
 public kotlinx.coroutines.flow.MutableStateFlow<JobState> getState(){return state;}
}''',
    PKG+'automation/SnapService.java': '''package io.github.ewfefrs.g2snap.automation;
public final class SnapService extends android.accessibilityservice.AccessibilityService {
 public int launches,flags;
 public void startActivity(android.content.Intent i){launches++;flags=i.getFlags();}
}''',
    PKG+'automation/FixVision.java': '''package io.github.ewfefrs.g2snap.automation;
public final class FixVision {
 public static <T>T field(Object o,String n){try{java.lang.reflect.Field f=o.getClass().getDeclaredField(n);
  f.setAccessible(true);return (T)f.get(o);}catch(Exception e){return null;}}
 public static void log(Runner r,String m){}
}''',
    PKG+'automation/FixGuards.java': '''package io.github.ewfefrs.g2snap.automation;
public final class FixGuards {public static boolean connected=true;static final long OFFLINE_GIVE_UP_MS=20000;
 static boolean online(SnapService s){return connected;} static void setCurrent(Runner r){} }''',
    PKG+'automation/ProviderClaude.java': '''package io.github.ewfefrs.g2snap.automation;
public final class ProviderClaude {public static kotlin.jvm.functions.Function1 promptStep(Runner r,kotlin.jvm.functions.Function1 f){return f;}
public static kotlin.jvm.functions.Function1 newChatStep(Runner r,kotlin.jvm.functions.Function1 f){return f;}
public static boolean isCodeMode(String m){return m!=null&&m.startsWith("Claude открыт в режиме Code");}}''',
    PKG+'automation/Runner.java': '''package io.github.ewfefrs.g2snap.automation;
public final class Runner {
 public final SnapService svc=new SnapService();
 public final io.github.ewfefrs.g2snap.Settings settings=new io.github.ewfefrs.g2snap.Settings();
 private int stepIndex; private final int totalSteps=9; private String currentStep="Старт";
 public int calls;
 public Object stepOrig(String title,kotlin.jvm.functions.Function1 fn,kotlin.coroutines.Continuation c){
  calls++;stepIndex++;currentStep=title;
  JobBus.INSTANCE.getState().setValue(new JobState.Running(title,stepIndex,totalSteps));return fn.invoke(c);
 }
 public static final class StepFailed extends Exception {public StepFailed(String m){super(m);}}
}''',
    PKG+'automation/LifecycleProbe.java': '''package io.github.ewfefrs.g2snap.automation;
import kotlin.coroutines.*;
import kotlinx.coroutines.*;
public final class LifecycleProbe {
 static class Result implements Continuation<Object> {
  final CompletableJob job=JobKt.Job((Job)null);int resumes;Object value;
  public CoroutineContext getContext(){return job;}
  public void resumeWith(Object v){if(++resumes>1)throw new AssertionError("resumed twice");value=v;}
 }
 static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
 static void cancel(Result r){r.job.cancel(new java.util.concurrent.CancellationException("user stop"));}
 static void prepare(Runner r,Result out)throws Exception {
  try{FixRecovery.class.getMethod("prepare",Runner.class,Continuation.class).invoke(null,r,out);}
  catch(NoSuchMethodException e){throw new AssertionError("screen preparation does not publish Running",e);}
  catch(java.lang.reflect.InvocationTargetException e){if(e.getCause() instanceof java.util.concurrent.CancellationException)
   throw (java.util.concurrent.CancellationException)e.getCause();throw e;}
 }
 static void preparation(String scenario)throws Exception {
  Runner r=new Runner();Result out=new Result();
  if(scenario.equals("active-step"))r.stepOrig("Ожидание ответа",c->kotlin.Unit.INSTANCE,out);
  JobState before=JobBus.INSTANCE.getState().getValue();
  if(scenario.equals("cancelled-preparation"))cancel(out);
  try{prepare(r,out);check(!scenario.equals("cancelled-preparation"),"cancelled run publishes preparation");}
  catch(java.util.concurrent.CancellationException e){check(scenario.equals("cancelled-preparation"),"unexpected cancellation");
   check(JobBus.INSTANCE.getState().getValue()==before,"cancelled run changed visible state");return;}
  JobState state=JobBus.INSTANCE.getState().getValue();
  if(scenario.equals("active-step")){check(state==before,"capture overwrote the active step");return;}
  check(state instanceof JobState.Running,"unlock wait still looks idle");
  JobState.Running running=(JobState.Running)state;
  check(running.getIndex()==0&&running.getTotal()==9,"preparation consumed a real step");
  check(FixVision.<String>field(r,"currentStep").equals(running.step),"preparation error has a stale step");
  r.stepOrig("Открываю ИИ-приложение",c->kotlin.Unit.INSTANCE,out);
  check(((JobState.Running)JobBus.INSTANCE.getState().getValue()).getIndex()==1,"real first step is misnumbered");
 }
 static void network(String scenario)throws Exception {
  Runner r=new Runner();Result out=new Result();FixGuards.connected=false;
  FixRecovery.step(r,"Открываю ИИ-приложение",c->kotlin.Unit.INSTANCE,out);
  check(JobBus.INSTANCE.getState().getValue() instanceof JobState.Running,"network wait still looks idle");
  check(r.calls==0,"offline run executed opening before waiting");
  if(scenario.equals("network-cancel")||scenario.equals("network-cancel-immediate")){
   Runnable late=android.os.Handler.peek();cancel(out);FixGuards.connected=true;
   if(scenario.equals("network-cancel-immediate")){
    check(out.resumes==1,"network Stop must resume without waiting for poll deadline");
    check(android.os.SystemClock.now==0&&android.os.Handler.pending()==0,"network Stop must remove the pending poll");
    late.run();check(out.resumes==1&&r.calls==0,"late cancelled network callback must be inert");return;
   }
  }
  if(scenario.equals("network-online"))FixGuards.connected=true;
  android.os.Handler.drain();
  check(out.resumes==1,"network continuation not completed exactly once");
  if(scenario.equals("network-online")){check(r.calls==1,"network restoration did not open exactly once");return;}
  check(r.calls==0&&r.svc.launches==0,"cancel/timeout executed opening or recovery");
  try{kotlin.ResultKt.throwOnFailure(out.value);throw new AssertionError("wait did not fail");}
  catch(java.util.concurrent.CancellationException e){check(scenario.equals("network-cancel"),"unexpected cancel");}
  catch(Throwable e){check(e instanceof Runner.StepFailed&&scenario.equals("network-timeout"),"unexpected timeout: "+e);}
 }
 static void recovery(String scenario)throws Exception {
  Runner r=new Runner();Result out=new Result();final int[] attempts={0};
  kotlin.jvm.functions.Function1 fn=c->{if(attempts[0]++==0)return fail();return kotlin.Unit.INSTANCE;};
  if(scenario.equals("cancelled-opening"))cancel(out);
  if(scenario.equals("protected-chat"))EngineLifecycle.failed(r);
  try{FixRecovery.step(r,scenario.equals("even-retry")?"Открываю Even Realities":"Открываю ИИ-приложение",fn,out);}
  catch(java.util.concurrent.CancellationException e){check(scenario.equals("cancelled-opening"),"unexpected cancel");}
  catch(Throwable e){check(scenario.equals("protected-chat")&&e instanceof Runner.StepFailed,"unexpected error: "+e);}
  if(scenario.equals("cancelled-opening")){check(r.calls==0&&r.svc.launches==0,"cancelled opening still executed");return;}
  if(scenario.equals("protected-chat")){check(r.svc.launches==0,"protected chat relaunched");return;}
  if(scenario.equals("cancel-during-retry")||scenario.equals("cancel-retry-immediate")){
   Runnable late=android.os.Handler.peek();cancel(out);
   if(scenario.equals("cancel-retry-immediate")){
    check(out.resumes==1,"recovery Stop must resume without waiting for app startup");
    check(android.os.SystemClock.now==0&&android.os.Handler.pending()==0,"recovery Stop must remove the delayed retry");
    late.run();check(out.resumes==1&&r.calls==1,"late cancelled retry callback must be inert");return;
   }
  }
  android.os.Handler.drain();
  if(scenario.equals("cancel-during-retry")){check(r.calls==1&&out.resumes==1,"cancelled delayed retry executed or resumed twice");return;}
  check(r.calls==2&&r.svc.launches==1&&out.resumes==1,"opening retry did not run exactly once");
  int destructive=android.content.Intent.FLAG_ACTIVITY_CLEAR_TASK|android.content.Intent.FLAG_ACTIVITY_CLEAR_TOP
    |android.content.Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED;
  if(scenario.equals("even-retry")){check((r.svc.flags&android.content.Intent.FLAG_ACTIVITY_CLEAR_TASK)!=0,"Even recovery changed");return;}
  check((r.svc.flags&destructive)==0,"provider retry clears or resets the current task");
  check((r.svc.flags&android.content.Intent.FLAG_ACTIVITY_NEW_TASK)!=0,"service launch lacks NEW_TASK");
 }
 static Object fail(){return LifecycleProbe.<RuntimeException,Object>raise(new Runner.StepFailed("not found"));}
 static void cancellationRace(String scenario){
  Runner r=new Runner();Result out=new Result();
  boolean network=scenario.equals("network-post-race");FixGuards.connected=!network;
  android.os.Handler.beforePost=()->cancel(out);
  try{
   FixRecovery.step(r,"Открываю ИИ-приложение",c->fail(),out);
   throw new AssertionError("cancelled initial suspension must throw synchronously");
  }catch(java.util.concurrent.CancellationException expected){}
  check(out.resumes==0,"cancel-before-suspension must not also resume the caller");
  check(android.os.Handler.pending()==0,"cancel racing with post leaked a delayed callback");
  check(r.calls==(network?0:1),"cancelled initial suspension executed another step");
 }
 static void asyncRecovery(String scenario){
  Runner r=new Runner();Result out=new Result();final Continuation[] captured={null};
  Object pending=FixRecovery.step(r,"Открываю ИИ-приложение",c->{
   if(captured[0]==null){captured[0]=(Continuation)c;return kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED();}
   return kotlin.Unit.INSTANCE;
  },out);
  check(pending==kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED(),"first native step must suspend");
  captured[0].resumeWith(kotlin.ResultKt.createFailure(new Runner.StepFailed("not found")));
  check(r.svc.launches==1&&out.resumes==0,"asynchronous failure must wait for recovery");
  if(scenario.equals("async-retry-cancel")){
   Runnable late=android.os.Handler.peek();cancel(out);
   check(out.resumes==1&&r.calls==1&&android.os.Handler.pending()==0,"asynchronous retry Stop was not immediate");
   late.run();check(out.resumes==1&&r.calls==1,"asynchronous cancelled retry resumed twice");return;
  }
  android.os.Handler.drain();check(out.resumes==1&&r.calls==2,"asynchronous retry must complete exactly once");
 }
 static <T extends Throwable,V>V raise(Throwable t)throws T{throw (T)t;}
 public static void main(String[] a)throws Exception {
  String s=a[0];if(s.endsWith("post-race"))cancellationRace(s);
  else if(s.startsWith("async-retry"))asyncRecovery(s);
  else if(s.startsWith("network-"))network(s);
  else if(s.equals("preparation")||s.equals("active-step")||s.equals("cancelled-preparation"))preparation(s);
  else recovery(s);
 }
}''',
}


class LifecycleRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-lifecycle-runtime-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin = Path(cls.temp.name)
        jbr = Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.java = str(jbr / 'java.exe')
        cache = Path(os.environ['USERPROFILE']) / '.gradle/caches/modules-2/files-2.1'
        cls.cp = os.pathsep.join(map(str, [cls.bin,
            max((p for p in (cache/'org.jetbrains.kotlin/kotlin-stdlib').glob('*/*/kotlin-stdlib-*.jar') if p.name == 'kotlin-stdlib-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()]),
            max((p for p in (cache/'org.jetbrains.kotlinx/kotlinx-coroutines-core-jvm').glob('*/*/kotlinx-coroutines-core-jvm-*.jar') if p.name == 'kotlinx-coroutines-core-jvm-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()])]))
        files = []
        for name, content in FAKES.items():
            path = cls.bin/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
            files.append(str(path))
        for name in ('EngineLifecycle', 'FixRecovery', 'ClaudePopups'):
            files.append(str(ROOT/'src'/PKG/'automation'/f'{name}.java'))
        result = subprocess.run([str(jbr/'javac.exe'), '--release', '11', '-encoding', 'UTF-8',
                                 '-cp', cls.cp, '-d', str(cls.bin), *files],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        if result.returncode:
            raise AssertionError(result.stdout+result.stderr)

    def probe(self, scenario):
        result = subprocess.run([self.java, '-Dfile.encoding=UTF-8', '-cp', self.cp,
                                 'io.github.ewfefrs.g2snap.automation.LifecycleProbe', scenario],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

    def test_unlock_preparation_is_running_without_consuming_a_step(self): self.probe('preparation')
    def test_capture_does_not_replace_an_active_step(self): self.probe('active-step')
    def test_cancelled_preparation_does_not_change_state(self): self.probe('cancelled-preparation')
    def test_network_wait_is_running_then_opens_once(self): self.probe('network-online')
    def test_cancelled_network_wait_never_opens(self): self.probe('network-cancel')
    def test_network_timeout_never_opens(self): self.probe('network-timeout')
    def test_provider_opening_retry_preserves_the_task(self): self.probe('provider-retry')
    def test_even_recovery_keeps_existing_behavior(self): self.probe('even-retry')
    def test_cancelled_opening_does_not_execute(self): self.probe('cancelled-opening')
    def test_cancellation_during_delayed_retry_prevents_execution(self): self.probe('cancel-during-retry')
    def test_network_stop_completes_before_delayed_poll_and_ignores_late_callback(self): self.probe('network-cancel-immediate')
    def test_recovery_stop_completes_before_startup_delay_and_ignores_late_callback(self): self.probe('cancel-retry-immediate')
    def test_network_cancellation_racing_with_post_does_not_resume_twice(self): self.probe('network-post-race')
    def test_recovery_cancellation_racing_with_post_does_not_resume_twice(self): self.probe('retry-post-race')
    def test_asynchronously_failed_native_step_recovers_once(self): self.probe('async-retry-success')
    def test_asynchronously_failed_native_step_cancels_immediately(self): self.probe('async-retry-cancel')
    def test_protected_chat_does_not_relaunch(self): self.probe('protected-chat')


if __name__ == '__main__':
    unittest.main()
