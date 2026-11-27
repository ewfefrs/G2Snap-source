"""Replay the cold-share loss against production orchestration; fake Android I/O only."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from test_provider_signals import FAKES as OBSERVATION, ROOT, PKG
from test_monitor_runtime import PLATFORM


FAKES = {k: v for k, v in OBSERVATION.items() if k.startswith('core/')}
FAKES['core/UiSnapshot.java'] = FAKES['core/UiSnapshot.java'].replace(
    'private final List<UiNode> nodes;', 'public int thumbs; private final List<UiNode> nodes;')
FAKES['core/UiWindow.java'] = '''package io.github.ewfefrs.g2snap.core;
public class UiWindow {String pkg;public UiWindow(String p){pkg=p;}public String getPackageName(){return pkg;}}'''
FAKES['core/Finder.java'] = '''package io.github.ewfefrs.g2snap.core;
public final class Finder {
 public static final Finder INSTANCE=new Finder();
 public UiNode chatInput(UiSnapshot s,String p){for(UiNode n:s.getNodes())if(n.editable&&p.equals(n.pkg))return n;return null;}
 public Attachments attachments(UiSnapshot s,String p,UiNode n,java.util.Collection names){return new Attachments(s.thumbs);}
 public static class Attachments {int n;Attachments(int v){n=v;}public int getThumbs(){return n;}public int getNamed(){return 0;}}
}'''
FAKES['PhotoStore.java'] = '''package io.github.ewfefrs.g2snap;
public final class PhotoStore {public PhotoStore(android.content.Context c){}public android.net.Uri uri(java.io.File f){return new android.net.Uri();}}'''
FAKES['automation/SnapService.java'] = '''package io.github.ewfefrs.g2snap.automation;
public final class SnapService extends android.content.Context {}'''
FAKES['automation/LiveSnapshot.java'] = '''package io.github.ewfefrs.g2snap.automation;
public class LiveSnapshot {io.github.ewfefrs.g2snap.core.UiSnapshot s;
 public LiveSnapshot(io.github.ewfefrs.g2snap.core.UiSnapshot v){s=v;}public io.github.ewfefrs.g2snap.core.UiSnapshot getSnap(){return s;}}'''
FAKES['automation/Runner.java'] = '''package io.github.ewfefrs.g2snap.automation;
import io.github.ewfefrs.g2snap.core.*;import kotlin.coroutines.*;
public final class Runner {
 public boolean hidden,busy,retryFails,asynchronous,covered,slowCapture;public int thumbs,captures,finds;public long photoAt=Long.MAX_VALUE;public kotlinx.coroutines.Job pendingCaptureJob;
 public SnapService svc=new SnapService();public static Runner current;
 public static Object access$find(Runner r,long t,long p,boolean s,kotlin.jvm.functions.Function1 f,Continuation c){
  r.finds++;Object result=new Found((LiveSnapshot)access$capture(r,null),new UiNode("",2200));
  if(!r.asynchronous)return result;new android.os.Handler(android.os.Looper.getMainLooper()).post(()->c.resumeWith(result));return kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED();}
 public static Object access$capture(Runner r,Continuation c){r.captures++;
  UiNode input=new UiNode("",2200);input.editable=true;if(r.hidden)input.pkg="com.other";
  UiNode stop=new UiNode(r.busy?"Stop":"",2100);stop.clickable=true;if(r.hidden)stop.pkg="com.other";
  UiSnapshot snap=new UiSnapshot(input,stop);snap.thumbs=android.os.SystemClock.now>=r.photoAt?1:r.thumbs;
  if(r.covered&&r.captures>1)snap.topPkg="com.other";
  if(r.slowCapture&&c!=null&&Share.sends>0){
   r.pendingCaptureJob=(kotlinx.coroutines.Job)c.getContext().get(kotlinx.coroutines.Job.Key);
   new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(()->c.resumeWith(new LiveSnapshot(snap)),9000);
   return kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED();}
  return new LiveSnapshot(snap);}
 public static class Found {LiveSnapshot l;UiNode n;public Found(LiveSnapshot a,UiNode b){l=a;n=b;}public LiveSnapshot getLive(){return l;}public UiNode getNode(){return n;}}
 public static class StepFailed extends Exception {public StepFailed(String m){super(m);}}
}'''
FAKES['automation/Share.java'] = '''package io.github.ewfefrs.g2snap.automation;
public class Share {public static final Share INSTANCE=new Share();public static int sends;
 public boolean send(android.content.Context c,String p,java.util.List uris,String text){
  sends++;if(text!=null||uris.size()!=1)throw new AssertionError("retry must carry only this run's single photo");
  if(!Runner.current.retryFails)Runner.current.thumbs=1;return true;}}
'''
FAKES['automation/FixVision.java'] = '''package io.github.ewfefrs.g2snap.automation;
public class FixVision {public static <T>T field(Object o,String n){try{return (T)o.getClass().getField(n).get(o);}catch(Exception e){throw new RuntimeException(e);}}public static void log(Runner r,String m){}}
'''
FAKES['automation/ShareProbe.java'] = '''package io.github.ewfefrs.g2snap.automation;
import java.util.*;import kotlin.coroutines.*;import kotlinx.coroutines.*;
public class ShareProbe {
 static class Result implements Continuation<Object>{Object value;boolean done;long completedAt;Job job=JobKt.Job((Job)null);
  public CoroutineContext getContext(){return job;}public void resumeWith(Object v){if(done)throw new AssertionError("double completion");done=true;completedAt=android.os.SystemClock.now;value=v;}}
 public static void main(String[] args)throws Exception {
  String mode=args[0];Runner r=new Runner();Runner.current=r;Result out=new Result();
  if(mode.equals("already"))r.thumbs=1;
  if(mode.equals("delayed"))r.photoAt=750;
  if(mode.equals("partial"))r.thumbs=1;
  r.hidden=mode.equals("hidden");r.busy=mode.equals("busy");r.retryFails=mode.equals("lost-twice");r.asynchronous=mode.equals("async");
  r.covered=mode.equals("covered");r.slowCapture=mode.equals("slow-capture");
  java.util.List<java.io.File> files=new ArrayList<>();files.add(new java.io.File("owned-test.jpg"));if(mode.equals("partial"))files.add(new java.io.File("second.jpg"));
  String pkg=mode.equals("other")?"com.deepseek.chat":"com.openai.chatgpt";
  Object value=ProviderShare.find(r,25000,0,false,null,out,6,null,pkg,files,true);
  if(value!=kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED())out.resumeWith(value);
  if(mode.equals("cancel"))out.job.cancel(null);
  android.os.Handler.drive(()->out.done);
  if(!out.done)throw new AssertionError("share verification did not terminate");
  boolean failure=false;try{kotlin.ResultKt.throwOnFailure(out.value);}catch(Exception e){failure=true;}
  boolean wantFailure=Arrays.asList("hidden","busy","partial","lost-twice","cancel","covered","slow-capture").contains(mode);
  if(failure!=wantFailure)throw new AssertionError("incorrect share outcome: "+mode+" "+out.value);
  int wantSends=Arrays.asList("cold","async","lost-twice","slow-capture").contains(mode)?1:0;
  if(Share.sends!=wantSends)throw new AssertionError("expected "+wantSends+" file-only recovery, got "+Share.sends);
  if(android.os.SystemClock.now>15000)throw new AssertionError("unbounded attachment verification");
  if(mode.equals("already")&&android.os.SystemClock.now>500)throw new AssertionError("successful share gained a fixed delay");
  if(r.finds!=(mode.equals("cancel")?0:1))throw new AssertionError("native opening count must respect cancellation");
  if(mode.equals("slow-capture")){
   if(out.completedAt>11000)throw new AssertionError("deadline must run independently of capture");
   if(r.pendingCaptureJob==null||r.pendingCaptureJob.isActive())throw new AssertionError("timed-out capture must be cancelled");
   android.os.Handler.drive(()->false); // A late Android callback must not complete the outer job twice.
  }
 }
}'''


class ShareRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='g2snap-share-runtime-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bin = Path(cls.temp.name)
        jbr = Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.java = str(jbr / 'java.exe')
        cache = Path(os.environ['USERPROFILE']) / '.gradle/caches/modules-2/files-2.1'
        cls.cp = os.pathsep.join(map(str, [cls.bin,
            max((p for p in (cache/'org.jetbrains.kotlin/kotlin-stdlib').glob('*/*/kotlin-stdlib-*.jar') if p.name == 'kotlin-stdlib-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()]),
            max((p for p in (cache/'org.jetbrains.kotlinx/kotlinx-coroutines-core-jvm').glob('*/*/kotlinx-coroutines-core-jvm-*.jar') if p.name == 'kotlinx-coroutines-core-jvm-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()])]))
        platform = {k:v for k,v in PLATFORM.items() if k.startswith('android/os/')}
        platform.update({'android/content/Context.java':'package android.content;public class Context {}',
                         'android/net/Uri.java':'package android.net;public class Uri {}'})
        files=[]
        for name,value in {**{PKG+k:v for k,v in FAKES.items()},**platform}.items():
            path=cls.bin/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(value,encoding='utf-8');files.append(str(path))
        for name in ('ProviderShare','ProviderSignals','ProviderPolicy','ClaudePopups'):
            files.append(str(ROOT/'src'/PKG/'automation'/f'{name}.java'))
        result=subprocess.run([str(jbr/'javac.exe'),'--release','11','-encoding','UTF-8','-cp',cls.cp,'-d',str(cls.bin),*files],capture_output=True,text=True,encoding='utf-8',errors='replace')
        if result.returncode: raise AssertionError(result.stdout+result.stderr)

    def probe(self,scenario):
        r=subprocess.run([self.java,'-Dfile.encoding=UTF-8','-cp',self.cp,'io.github.ewfefrs.g2snap.automation.ShareProbe',scenario],capture_output=True,text=True,encoding='utf-8',errors='replace')
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def test_cold_share_loss_retries_file_once_before_prompt(self): self.probe('cold')
    def test_async_native_open_preserves_continuation(self): self.probe('async')
    def test_existing_attachment_has_no_retry_or_fixed_delay(self): self.probe('already')
    def test_delayed_attachment_is_not_duplicated(self): self.probe('delayed')
    def test_partially_attached_batch_is_preserved_without_retry(self): self.probe('partial')
    def test_hidden_provider_is_not_forced_open_again(self): self.probe('hidden')
    def test_generation_blocks_recovery(self): self.probe('busy')
    def test_failed_retry_stops_without_another_share(self): self.probe('lost-twice')
    def test_cancel_prevents_recovery(self): self.probe('cancel')
    def test_other_provider_uses_native_find(self): self.probe('other')
    def test_visible_provider_behind_foreground_window_cannot_replay_share(self): self.probe('covered')
    def test_suspended_capture_cannot_extend_retry_deadline(self): self.probe('slow-capture')


if __name__ == '__main__': unittest.main()
