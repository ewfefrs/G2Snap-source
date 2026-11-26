"""Run real zoom policy/controller against camera I/O doubles; never invoke ADB/build."""
import importlib.util
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PKG = 'io/github/ewfefrs/g2snap'


def camera_callback_boundary():
    """Replay only camera I/O from the emitted callback, not the Android lambda.

    Keeping the original unbind here makes a misplaced Java-only guard fail:
    the replacement Activity's camera would already have been detached.
    """
    text = (ROOT / 'app-smali/smali_classes5' / PKG / 'MainActivity.smali').read_text(encoding='utf-8')
    body = re.search(r'(?ms)^\.method static final startCamera\$lambda\$0\(.*?^\.end method', text)[0]
    operations = []
    for line in body.splitlines():
        if 'invoke-' not in line:
            continue
        if 'ProcessCameraProvider;->unbindAll()V' in line:
            operations.append('p.unbindAll();')
        elif 'ZoomCamera;->bind(' in line:
            operations.append('camera=ZoomCamera.bind(p,a,CameraSelector.DEFAULT_BACK_CAMERA,cases);')
        elif 'ProcessCameraProvider;->' in line or 'ZoomCamera;->' in line:
            raise AssertionError('Unmodelled camera boundary: ' + line)
    if sum('camera=' in op for op in operations) != 1:
        raise AssertionError('Expected exactly one camera binding')
    capture = re.search(r'(?ms)^\.method private final capture\(\)V.*?^\.end method', text)[0]
    guard = ''
    if 'ZoomCamera;->beforeCapture(' in capture:
        guard = 'if(!ZoomCamera.beforeCapture(a))return;'
    return '''package io.github.ewfefrs.g2snap;
import androidx.camera.core.*;import androidx.camera.lifecycle.*;
public class CallbackBoundary {
 public static Camera open(ProcessCameraProvider p,MainActivity a,UseCase[] cases){
  Camera camera=null;''' + ''.join(operations) + '''a.completeStartup(cases);return camera;
 }
 public static void capture(MainActivity a){''' + guard + '''if(!a.captureReady())return;a.captures++;
 }}'''


class ZoomPatchTest(unittest.TestCase):
    def patcher(self):
        path = ROOT / 'scripts/patch_zoom.py'
        self.assertTrue(path.exists(), 'missing bounded zoom patch')
        spec = importlib.util.spec_from_file_location('patch_zoom', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_actual_activity_transform_is_idempotent_and_preserves_use_cases(self):
        mod = self.patcher()
        path = ROOT / 'app-smali/smali_classes5' / PKG / 'MainActivity.smali'
        original = path.read_text(encoding='utf-8')
        patched = mod.transform_main(original)
        self.assertEqual(mod.transform_main(patched), patched)
        # The exact hook ABI takes the original provider, owner, selector and BOTH use cases.
        self.assertIn('invoke-static {v2, v5, v8, v9}, L' + PKG + '/ZoomCamera;->bind(', patched)
        self.assertIn('aput-object v3, v9, v10', patched)
        self.assertIn('aput-object v6, v9, v7', patched)
        self.assertIn('iput-object v5, p1, L' + PKG + '/MainActivity;->camera:', patched)
        self.assertIn('ZoomCamera;->canCycleFlash(', patched)
        for method in ('setupTapToFocus$lambda$0', 'capture', 'onResume'):
            import re
            pattern = r'(?m)^\.method [^\n]*\b' + re.escape(method) + r'\(.*?^\.end method'
            before = re.findall(pattern, original, re.S)
            self.assertEqual(before, re.findall(pattern, patched, re.S), method)

    def test_apply_writes_only_activity_in_supplied_checkout(self):
        mod = self.patcher()
        original = (ROOT / 'app-smali/smali_classes5' / PKG / 'MainActivity.smali').read_bytes()
        with tempfile.TemporaryDirectory(prefix='g2snap-zoom-patch-') as directory:
            root = Path(directory)
            path = root / 'app-smali/smali_classes5' / PKG / 'MainActivity.smali'
            path.parent.mkdir(parents=True)
            path.write_bytes(original)
            mod.apply(root)
            first = path.read_bytes()
            mod.apply(root)
            self.assertEqual(path.read_bytes(), first)
            self.assertEqual([p for p in root.rglob('*') if p.is_file()], [path])

    def test_unknown_binding_layout_rejected_before_any_write(self):
        mod = self.patcher()
        with self.assertRaises(ValueError):
            mod.transform_main('.class Lunknown;\n')


class ZoomRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bundled = Path('C:/Program Files/Android/Android Studio/jbr/bin')
        cls.javac = str(bundled / 'javac.exe') if bundled.exists() else shutil.which('javac')
        cls.java = str(bundled / 'java.exe') if bundled.exists() else shutil.which('java')

    def probe(self, scenario):
        for name in ('ZoomPolicy.java', 'ZoomCamera.java'):
            self.assertTrue((ROOT / 'src' / PKG / name).exists(), 'missing real zoom implementation: ' + name)
        with tempfile.TemporaryDirectory(prefix='g2snap-zoom-test-') as directory:
            root = Path(directory)
            paths = []
            sources = dict(FAKES)
            sources[PKG + '/CallbackBoundary.java'] = camera_callback_boundary()
            for name, text in sources.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding='utf-8')
                paths.append(str(path))
            paths += [str(ROOT / 'src' / PKG / name) for name in ('ZoomPolicy.java', 'ZoomCamera.java', 'FixZoom.java')]
            compiled = subprocess.run([self.javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(root), *paths], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            result = subprocess.run([self.java, '-cp', str(root), PKG.replace('/', '.') + '.ZoomProbe', scenario], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_policy_rejects_fake_half_zoom_and_bounds_real_ratios(self):
        self.probe('policy')

    def test_separate_wide_lens_preserves_capture_focus_and_resume(self):
        self.probe('separate')

    def test_logical_camera_uses_real_sub_one_range_without_rebind(self):
        self.probe('logical')

    def test_missing_geometry_front_and_macro_do_not_enable_half(self):
        self.probe('unsupported')

    def test_wide_bind_failure_rolls_back_and_disables_half(self):
        self.probe('rollback')

    def test_sm_g780f_optics_offer_nominal_half_at_real_native_zoom(self):
        self.probe('samsung')

    def test_point_six_lens_is_not_advertised_as_half(self):
        self.probe('point-six')

    def test_app_launch_defaults_to_point_six_on_real_wide_lens(self):
        self.probe('startup-samsung')

    def test_app_launch_without_wide_lens_stays_at_one(self):
        self.probe('startup-unsupported')

    def test_resume_keeps_user_zoom_but_new_launch_resets_to_point_six(self):
        self.probe('startup-relaunch')

    def test_flash_is_off_on_wide_and_restored_on_main(self):
        self.probe('flash')

    def test_half_button_pinch_focus_and_resume(self):
        self.probe('ui')

    def test_unsupported_half_button_is_hidden(self):
        self.probe('ui-unsupported')

    def test_destroy_unregisters_zoom_and_cancels_pending_reapply(self):
        self.probe('destroy')

    def test_destroyed_start_callback_cannot_detach_replacement_camera(self):
        self.probe('late-start')

    def test_finishing_start_callback_cannot_detach_replacement_camera(self):
        self.probe('finishing-start')

    def test_pill_double_bind_failure_is_reported_and_recovers(self):
        self.probe('ui-double-failure')

    def test_pinch_double_bind_failure_is_reported_and_recovers(self):
        self.probe('ui-pinch-failure')

    def test_persistent_camera_failure_does_not_retry_forever(self):
        self.probe('ui-persistent-failure')

    def test_early_shutter_is_delivered_once_when_camera_becomes_ready(self):
        self.probe('capture-early')

    def test_early_shutter_times_out_without_taking_a_late_photo(self):
        self.probe('capture-timeout')

    def test_leaving_camera_cancels_pending_early_shutter(self):
        self.probe('capture-background')

    def test_destroy_cancels_pending_early_shutter(self):
        self.probe('capture-destroy')

    def test_async_zoom_failure_restores_confirmed_value_and_refreshes_ui(self):
        self.probe('async-failure')

    def test_async_wide_failure_restores_main_camera_capture_and_flash(self):
        self.probe('async-wide')

    def test_superseded_zoom_failure_cannot_overwrite_latest_confirmed_zoom(self):
        self.probe('async-superseded')

    def test_released_owner_future_cannot_change_replacement_camera(self):
        self.probe('async-released')

    def test_async_recovery_failure_is_bounded_and_not_highlighted_as_success(self):
        self.probe('async-persistent')

    def test_background_zoom_failure_does_not_rebind_or_display_foreground_error(self):
        self.probe('async-background')

    def test_capture_waits_until_requested_zoom_is_confirmed(self):
        self.probe('async-capture')

    def test_rejected_zoom_cancels_shutter_instead_of_capturing_with_another_crop(self):
        self.probe('async-capture-rejected')

    def test_shutter_reconfirms_zoom_after_camera_activates_later_than_resume_retries(self):
        self.probe('late-activation')

    def test_failed_shutter_reconfirmation_does_not_retry_forever(self):
        self.probe('late-activation-rejected')

    def test_synchronous_lens_rollback_cancels_photo_with_unconfirmed_crop(self):
        self.probe('sync-rollback-shutter')

    def test_zoom_sources_typecheck_against_android_sdk_and_camera_stubs(self):
        sdk = Path('C:/Users/USER/AppData/Local/Android/Sdk/platforms/android-36.1/android.jar')
        if not sdk.exists():
            self.skipTest('Local Android SDK required for this typecheck')
        sources = list((ROOT / 'stubs/androidx').rglob('*.java'))
        sources += [ROOT / 'stubs/com/google/common/util/concurrent/ListenableFuture.java',
                    ROOT / 'stubs' / PKG / 'MainActivity.java']
        sources += [ROOT / 'src' / PKG / name for name in ('ZoomPolicy.java', 'ZoomCamera.java', 'FixZoom.java')]
        with tempfile.TemporaryDirectory(prefix='g2snap-zoom-sdk-test-') as directory:
            result = subprocess.run([self.javac, '--release', '11', '-encoding', 'UTF-8',
                                     '-cp', str(sdk), '-d', directory, *map(str, sources)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


FAKES = {
    'android/util/Log.java': '''package android.util; public class Log {
      public static int w(String t,String m,Throwable e){return 0;}
      public static int i(String t,String m){return 0;}}''',
    'android/util/Size.java': '''package android.util; public class Size {
      int w,h;public Size(int w,int h){this.w=w;this.h=h;}public int getWidth(){return w;}public int getHeight(){return h;}}''',
    'android/util/SizeF.java': '''package android.util; public class SizeF {
      float w,h;public SizeF(float w,float h){this.w=w;this.h=h;}public float getWidth(){return w;}public float getHeight(){return h;}}''',
    'android/graphics/Rect.java': '''package android.graphics; public class Rect {
      int w,h;public Rect(int l,int t,int r,int b){w=r-l;h=b-t;}public int width(){return w;}public int height(){return h;}}''',
    'android/widget/TextView.java': '''package android.widget; public class TextView extends android.view.View {
      public CharSequence text="";public int color;public TextView(){}public TextView(Object a){}
      public void setText(CharSequence t){text=t;}public void setGravity(int g){}
      public void setTextSize(int u,float s){}public void setMinWidth(int w){}public void setMinHeight(int h){}
      public void setTextColor(int c){color=c;}public void setTypeface(android.graphics.Typeface t,int s){}}''',
    'android/hardware/camera2/CameraCharacteristics.java': '''package android.hardware.camera2;
      public class CameraCharacteristics {
      public static class Key<T>{}
      public static final Key<float[]> LENS_INFO_AVAILABLE_FOCAL_LENGTHS=new Key<>();
      public static final Key<android.util.SizeF> SENSOR_INFO_PHYSICAL_SIZE=new Key<>();
      public static final Key<android.util.Size> SENSOR_INFO_PIXEL_ARRAY_SIZE=new Key<>();
      public static final Key<android.graphics.Rect> SENSOR_INFO_ACTIVE_ARRAY_SIZE=new Key<>();}''',
    'androidx/lifecycle/LifecycleOwner.java': 'package androidx.lifecycle; public interface LifecycleOwner {}',
    'androidx/lifecycle/LiveData.java': '''package androidx.lifecycle; public class LiveData {
      Object value; public LiveData(Object v){value=v;}public Object getValue(){return value;}}''',
    'androidx/camera/core/ZoomState.java': '''package androidx.camera.core; public interface ZoomState {
      float getZoomRatio();float getMinZoomRatio();float getMaxZoomRatio();}''',
    'androidx/camera/core/CameraInfo.java': '''package androidx.camera.core; public interface CameraInfo {
      androidx.lifecycle.LiveData getZoomState();float getIntrinsicZoomRatio();int getLensFacing();
      CameraSelector getCameraSelector();boolean hasFlashUnit();}''',
    'androidx/camera/core/CameraControl.java': '''package androidx.camera.core; public interface CameraControl {
      com.google.common.util.concurrent.ListenableFuture setZoomRatio(float z);}''',
    'com/google/common/util/concurrent/ListenableFuture.java': '''package com.google.common.util.concurrent;
      public interface ListenableFuture extends java.util.concurrent.Future<Object> {
       void addListener(Runnable listener,java.util.concurrent.Executor executor);
      }''',
    'androidx/camera/core/Camera.java': '''package androidx.camera.core; public interface Camera {
      CameraInfo getCameraInfo();CameraControl getCameraControl();}''',
    'androidx/camera/core/UseCase.java': 'package androidx.camera.core; public abstract class UseCase {}',
    'androidx/camera/core/Preview.java': 'package androidx.camera.core; public class Preview extends UseCase {}',
    'androidx/camera/core/ImageCapture.java': '''package androidx.camera.core; public class ImageCapture extends UseCase {
      public static final int FLASH_MODE_OFF=2;public int flash=2;
      public void setFlashMode(int mode){flash=mode;}public int getFlashMode(){return flash;}}''',
    'androidx/camera/core/CameraSelector.java': '''package androidx.camera.core; import java.util.*;
      public class CameraSelector {
      public static final int LENS_FACING_BACK=1;
      public static final CameraSelector DEFAULT_BACK_CAMERA=new CameraSelector(null);
      public final CameraInfo exact;public CameraSelector(CameraInfo i){exact=i;}
      public List<CameraInfo> filter(List<CameraInfo> infos){
        List<CameraInfo> out=new ArrayList<>();for(CameraInfo i:infos)
        if(exact==null?i.getLensFacing()==1:i==exact)out.add(i);return out;}}''',
    'androidx/camera/camera2/interop/Camera2CameraInfo.java': '''package androidx.camera.camera2.interop;
      import androidx.camera.core.*;import android.hardware.camera2.CameraCharacteristics;
      public class Camera2CameraInfo {
      io.github.ewfefrs.g2snap.ZoomProbe.Info info;
      public static Camera2CameraInfo from(CameraInfo i){Camera2CameraInfo c=new Camera2CameraInfo();c.info=(io.github.ewfefrs.g2snap.ZoomProbe.Info)i;return c;}
      public String getCameraId(){return info.id;}
      @SuppressWarnings("unchecked") public <T>T getCameraCharacteristic(CameraCharacteristics.Key<T> k){return (T)info.metadata.get(k);}}''',
    'androidx/camera/lifecycle/ProcessCameraProvider.java': '''package androidx.camera.lifecycle;
      import java.util.*;import androidx.camera.core.*;import androidx.lifecycle.*;
      public class ProcessCameraProvider {
      public List<CameraInfo> infos=new ArrayList<>();public int binds,unbinds,failNext;public boolean failWide;
      public CameraInfo current;public UseCase[] cases;
      public List<CameraInfo> getAvailableCameraInfos(){return infos;}
      public void unbindAll(){unbinds++;current=null;}
      public Camera bindToLifecycle(LifecycleOwner o,CameraSelector s,UseCase... u){
        CameraInfo i=s.filter(infos).get(0);binds++;
        if(failNext>0){failNext--;throw new IllegalStateException("camera temporarily unavailable");}
        if(failWide&&((io.github.ewfefrs.g2snap.ZoomProbe.Info)i).id.equals("2"))throw new IllegalArgumentException("unsupported streams");
        current=i;cases=u;return new io.github.ewfefrs.g2snap.ZoomProbe.Cam((io.github.ewfefrs.g2snap.ZoomProbe.Info)i);}}''',
    PKG + '/MainActivity.java': '''package io.github.ewfefrs.g2snap;
      public class MainActivity extends android.app.Activity implements androidx.lifecycle.LifecycleOwner {
      private androidx.camera.core.Camera camera;
      private androidx.camera.core.ImageCapture imageCapture;
      private android.widget.ImageButton shutter=new android.widget.ImageButton();
      private int flashMode=1;private android.widget.TextView flashBtn=new android.widget.TextView();
      public int focuses;static boolean setupTapToFocus$lambda$0(MainActivity a,android.view.View v,android.view.MotionEvent e){a.focuses++;return true;}
      public int captures;private void capture(){CallbackBoundary.capture(this);}public void pressShutter(){capture();}
      public boolean captureReady(){return imageCapture!=null;}public android.widget.ImageButton shutter(){return shutter;}
      public void completeStartup(androidx.camera.core.UseCase[] cases){for(androidx.camera.core.UseCase c:cases)
       if(c instanceof androidx.camera.core.ImageCapture)imageCapture=(androidx.camera.core.ImageCapture)c;}
      public androidx.camera.core.Camera focusedCamera(){return camera;}
      public int flashMode(){return flashMode;}public android.widget.TextView flashButton(){return flashBtn;}}''',
    PKG + '/ZoomProbe.java': '''package io.github.ewfefrs.g2snap;
import java.util.*;import androidx.camera.core.*;import androidx.camera.lifecycle.*;
import android.hardware.camera2.CameraCharacteristics;import android.util.*;import android.graphics.Rect;
public class ZoomProbe {
 public static class Info implements CameraInfo,ZoomState {
  public String id;int facing=1;float min=1,max=8,zoom=1,intrinsic=1;boolean flash=true;
  public Map<Object,Object> metadata=new HashMap<>();
  boolean reject;int requests;boolean deferred;List<Signal> pending=new ArrayList<>();
  Info(String id,float focal,float width){this.id=id;if(focal>0){
   metadata.put(CameraCharacteristics.LENS_INFO_AVAILABLE_FOCAL_LENGTHS,new float[]{focal});
   metadata.put(CameraCharacteristics.SENSOR_INFO_PHYSICAL_SIZE,new SizeF(width,width*0.75f));
   metadata.put(CameraCharacteristics.SENSOR_INFO_PIXEL_ARRAY_SIZE,new Size(4000,3000));
   metadata.put(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE,new Rect(0,0,4000,3000));}}
  public androidx.lifecycle.LiveData getZoomState(){return new androidx.lifecycle.LiveData(this);}
  public float getIntrinsicZoomRatio(){return intrinsic;}public int getLensFacing(){return facing;}
  public CameraSelector getCameraSelector(){return new CameraSelector(this);}public boolean hasFlashUnit(){return flash;}
  public float getZoomRatio(){return zoom;}public float getMinZoomRatio(){return min;}public float getMaxZoomRatio(){return max;}
 }
 public static class Cam implements Camera,CameraControl {
  Info i;public Cam(Info i){this.i=i;}public CameraInfo getCameraInfo(){return i;}
  public CameraControl getCameraControl(){return this;}
  public com.google.common.util.concurrent.ListenableFuture setZoomRatio(float z){
   if(!Float.isFinite(z)||z<i.min||z>i.max)throw new AssertionError("out-of-range digital zoom: "+z);
   i.requests++;
   if(i.reject){Signal f=new Signal();f.completeExceptionally(new IllegalStateException("inactive camera"));return f;}
   i.zoom=z;
   if(i.deferred){Signal f=new Signal();i.pending.add(f);return f;}
   Signal f=new Signal();f.complete(null);return f;}
 }
 public static class Signal extends java.util.concurrent.CompletableFuture<Object>
   implements com.google.common.util.concurrent.ListenableFuture {
  public void addListener(Runnable r,java.util.concurrent.Executor e){whenComplete((v,t)->e.execute(r));}
 }
 static void eq(float actual,float expected){if(Math.abs(actual-expected)>.001)throw new AssertionError(actual+" != "+expected);}
 static void ok(boolean b,String reason){if(!b)throw new AssertionError(reason);}
 public static void main(String[] args){
  if(args[0].equals("policy")){
   eq(ZoomPolicy.relativeMagnification(2,4,4,8),1);
   eq(ZoomPolicy.relativeMagnification(2,6,4,6),.5f);
   ok(Float.isNaN(ZoomPolicy.relativeMagnification(0,6,4,6)),"unknown optics");
   ok(ZoomPolicy.supportsHalf(1,8,Float.NaN,1,8)==false,"fake half");
   ok(ZoomPolicy.supportsHalf(.5f,8,Float.NaN,1,8),"logical half");
   ok(!ZoomPolicy.supportsHalf(.7f,8,Float.NaN,1,8),"logical cannot reach half");
   ok(!ZoomPolicy.supportsHalf(1,8,.8f,1,8),"only slightly wider");
   ok(ZoomPolicy.supportsHalf(1,8,.5f,1,8),"separate half");
   ok(ZoomPolicy.supportsHalf(1,8,.521984f,1,8),"nominal Samsung half");
   ok(!ZoomPolicy.supportsHalf(1,8,.6f,1,8),"0.6 is not nominal half");
   ok(ZoomPolicy.supportsPointSix(1,8,.6f,1,8),"native 0.6 lens");
   ok(ZoomPolicy.supportsPointSix(1,8,.521984f,1,8),"Samsung wide reaches 0.6 digitally");
   ok(ZoomPolicy.supportsPointSix(.5f,8,Float.NaN,1,8),"logical 0.6");
   ok(!ZoomPolicy.supportsPointSix(1,8,Float.NaN,1,8),"no fake 0.6 crop of main lens");
   ok(!ZoomPolicy.supportsPointSix(1,8,.7f,1,8),"0.7 lens cannot reach 0.6");
   ok(!ZoomPolicy.supportsPointSix(1,8,.5f,1,1.1f),"wide range must cover 0.6");
   eq(ZoomPolicy.digitalZoom(.6f,.521984f,1,8),1.149464f);
   eq(ZoomPolicy.digitalZoom(.5f,.5f,1,8),1);
   eq(ZoomPolicy.digitalZoom(.75f,.5f,1,8),1.5f);
   eq(ZoomPolicy.digitalZoom(100,1,1,20),10);
   eq(ZoomPolicy.digitalZoom(.5f,1,1,8),1);
   eq(ZoomPolicy.digitalZoom(Float.NaN,1,1,8),1);
   eq(ZoomPolicy.digitalZoom(Float.POSITIVE_INFINITY,1,1,8),1);
   return;
  }
  // Lens mechanics scenarios start from 1x; startup-* scenarios cover the 0.6x launch default.
  if(!args[0].startsWith("startup"))ZoomCamera.startupZoom=1f;
  MainActivity a=new MainActivity();ProcessCameraProvider p=new ProcessCameraProvider();
  Info main=new Info("0",4,6);Info wide=new Info("2",2,6);wide.flash=false;wide.intrinsic=.667f;
  p.infos.add(main);p.infos.add(wide);UseCase[] cases={new Preview(),new ImageCapture()};
  if(args[0].startsWith("capture-")){
   android.widget.FrameLayout root=new android.widget.FrameLayout(a);android.view.View preview=new android.view.View();
   root.addView(preview,new android.widget.FrameLayout.LayoutParams(1,1,0));FixZoom.attach(a,preview);
   a.pressShutter();a.pressShutter();ok(a.captures==0,"camera is not ready yet");
   if(args[0].equals("capture-timeout")){
    a.shutter().drain();
    ok(a.notifications.size()>0,"pending shutter timeout must be visible");
   }
   if(args[0].equals("capture-background")){
    a.focus=false;a.callbacks.get(0).onActivityPaused(a);
   }
   if(args[0].equals("capture-destroy")){
    a.destroyed=true;a.callbacks.get(0).onActivityDestroyed(a);
    ok(a.shutter().pending.isEmpty(),"destroy must remove queued shutter callbacks");return;
   }
   CallbackBoundary.open(p,a,cases);a.shutter().drain();
   if(args[0].equals("capture-early")){
    ok(a.captures==1,"early shutter must take exactly one photo once ready");
    a.shutter().drain();ok(a.captures==1,"late delivery must not duplicate the photo");
   }else ok(a.captures==0,"expired/background shutter must never take a late photo");
   ok(a.shutter().enabled,"shutter must become usable after startup");return;
  }
  if(args[0].equals("late-start")||args[0].equals("finishing-start")){
   CallbackBoundary.open(p,a,cases);
   ZoomCamera.release(a);
   a.destroyed=args[0].equals("late-start");a.finishing=!a.destroyed;
   MainActivity replacement=new MainActivity();
   Camera live=CallbackBoundary.open(p,replacement,new UseCase[]{new Preview(),new ImageCapture()});
   int binds=p.binds,unbinds=p.unbinds;
   try {CallbackBoundary.open(p,a,cases);} catch(IllegalStateException expected) {}
   ok(p.unbinds==unbinds,"late callback must not unbind the replacement");
   ok(p.binds==binds&&replacement.focusedCamera()==live,"late callback must not bind obsolete owner");
   ok(p.current==live.getCameraInfo(),"replacement preview/capture must remain attached");
   ok(!ZoomCamera.supportsHalf(a),"released owner must not regain a session");return;
  }
  if(args[0].equals("samsung")||args[0].startsWith("startup")){
   main=new Info("0",5.4000001f,7.25759983f);wide=new Info("2",1.74000001f,4.48000002f);
   wide.flash=false;wide.intrinsic=.667f;p.infos.clear();p.infos.add(main);p.infos.add(wide);
   main.metadata.put(CameraCharacteristics.SENSOR_INFO_PIXEL_ARRAY_SIZE,new Size(4032,3024));
   main.metadata.put(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE,new Rect(0,0,4032,3024));
  }
  if(args[0].equals("point-six")){wide=new Info("2",2.4f,6);p.infos.set(1,wide);}
  if(args[0].equals("logical")){main.min=.5f;p.infos.remove(wide);}
  if(args[0].equals("unsupported")||args[0].equals("ui-unsupported")||args[0].equals("startup-unsupported")){
   wide.metadata.clear();wide.intrinsic=1;
   Info front=new Info("1",1,6);front.facing=0;p.infos.add(front);
   Info macro=new Info("3",4,2);p.infos.add(macro);
  }
  if(args[0].startsWith("startup")){
   android.widget.FrameLayout root=new android.widget.FrameLayout(a);android.view.View preview=new android.view.View();
   root.addView(preview,new android.widget.FrameLayout.LayoutParams(1,1,0));FixZoom.attach(a,preview);
   eq(ZoomCamera.wanted(),.6f);
   ZoomCamera.bind(p,a,CameraSelector.DEFAULT_BACK_CAMERA,cases);preview.drain();
   android.widget.LinearLayout row=(android.widget.LinearLayout)root.children.get(1);
   android.widget.TextView six=(android.widget.TextView)row.children.get(1);
   if(args[0].equals("startup-unsupported")){
    ok(p.current==main,"no wide lens: launch stays on main");eq(ZoomCamera.wanted(),1);eq(main.zoom,1);
    ok(six.visibility==android.view.View.GONE,"hide 0.6 without a real lens");
    ok(a.notifications.isEmpty(),"unsupported default is not an error");return;
   }
   ok(p.current==wide,"launch opens wide lens");eq(wide.zoom,1.149464f);eq(ZoomCamera.wanted(),.6f);
   ok(six.visibility==android.view.View.VISIBLE&&six.text.toString().equals("0.6×")&&six.color==0xff37d67a,"0.6 pill active at launch");
   if(args[0].equals("startup-relaunch")){
    ((android.widget.TextView)row.children.get(3)).click();ok(p.current==main,"2x pill returns main");eq(main.zoom,2);
    wide.zoom=1;main.zoom=1;a.callbacks.get(0).onActivityResumed(a);preview.drain();
    eq(ZoomCamera.wanted(),2);eq(main.zoom,2);ok(p.current==main,"returning from another app keeps user zoom");
    a.destroyed=true;a.callbacks.get(0).onActivityDestroyed(a);
    MainActivity next=new MainActivity();p.unbindAll();
    ZoomCamera.bind(p,next,CameraSelector.DEFAULT_BACK_CAMERA,new UseCase[]{new Preview(),new ImageCapture()});
    ok(p.current==wide,"new launch returns to wide");eq(ZoomCamera.wanted(),.6f);eq(wide.zoom,1.149464f);
   }
   return;
  }
  ZoomCamera.bind(p,a,CameraSelector.DEFAULT_BACK_CAMERA,cases);
  if(args[0].equals("sync-rollback-shutter")){
   main.deferred=true;ZoomCamera.setZoom(a,2);a.pressShutter();
   p.failWide=true;main.deferred=false;ZoomCamera.setZoom(a,.5f);a.shutter().drain();
   ok(a.captures==0,"rejected lens change cannot release a photo at restored crop");
   ok(a.shutter().enabled&&a.notifications.size()>=2,"cancelled crop must release shutter and notify");
   main.pending.get(0).complete(null);a.shutter().drain();
   ok(a.captures==0,"obsolete zoom success cannot resurrect cancelled photo");
   a.pressShutter();ok(a.captures==1,"fresh explicit shutter after restoration remains usable");return;
  }
  if(args[0].startsWith("late-activation")){
   android.widget.FrameLayout root=new android.widget.FrameLayout(a);android.view.View preview=new android.view.View();
   root.addView(preview,new android.widget.FrameLayout.LayoutParams(1,1,0));FixZoom.attach(a,preview);preview.drain();
   main.deferred=true;ZoomCamera.setZoom(a,2);
   a.focus=false;a.callbacks.get(0).onActivityPaused(a);
   main.pending.get(0).completeExceptionally(new IllegalStateException("inactive background camera"));
   main.deferred=false;main.reject=true;a.focus=true;a.callbacks.get(0).onActivityResumed(a);preview.drain();
   ok(ZoomCamera.hasZoomError(a),"resume failure must be visible, not a false successful zoom");
   main.reject=args[0].equals("late-activation-rejected");int requests=main.requests;
   a.pressShutter();a.shutter().drain();
   if(main.reject){
    ok(a.captures==0&&a.shutter().enabled,"persistent inactive camera cannot capture or wedge shutter");
    ok(main.requests==requests+1,"one shutter admission must make exactly one bounded confirmation");
   }else{
    ok(a.captures==1,"late active camera must confirm zoom and release one photo");
    ok(!ZoomCamera.hasZoomError(a)&&main.requests==requests+1,"recovered shutter needs one confirmed zoom request");
   }
   return;
  }
  if(args[0].startsWith("async-")){
   android.widget.FrameLayout root=new android.widget.FrameLayout(a);android.view.View preview=new android.view.View();
   root.addView(preview,new android.widget.FrameLayout.LayoutParams(1,1,0));FixZoom.attach(a,preview);preview.drain();
   android.widget.LinearLayout row=(android.widget.LinearLayout)root.children.get(1);
   android.widget.TextView one=(android.widget.TextView)row.children.get(2),two=(android.widget.TextView)row.children.get(3);
   if(args[0].equals("async-wide")){
    wide.deferred=true;((android.widget.TextView)row.children.get(0)).click();
    wide.pending.get(0).completeExceptionally(new IllegalStateException("wide request rejected"));
    eq(ZoomCamera.wanted(),1);ok(p.current==main,"asynchronous wide failure must restore main lens");
    ok(a.focusedCamera().getCameraInfo()==main&&a.captureReady(),"focus and capture must recover together");
    ok(a.flashButton().enabled&&a.flashMode()==1,"main flash preference must recover");
    ok(a.notifications.size()==1,"asynchronous wide rejection must be visible");return;
   }
   main.deferred=true;two.click();
   if(args[0].equals("async-capture")){
    a.pressShutter();a.pressShutter();ok(a.captures==0,"photo must not use an unconfirmed zoom request");
    main.pending.get(0).complete(null);a.shutter().drain();
    ok(a.captures==1,"confirmed zoom must release exactly one pending shutter");return;
   }
   if(args[0].equals("async-capture-rejected")){
    a.pressShutter();main.zoom=1;main.pending.get(0).completeExceptionally(new IllegalStateException("requested crop unavailable"));
    main.pending.get(1).complete(null);a.shutter().drain();
    ok(a.captures==0,"failed requested zoom must not silently capture using a different crop");
    ok(a.shutter().enabled&&a.notifications.size()>=2,"shutter must be released with a visible rejection");return;
   }
   if(args[0].equals("async-superseded")){
    ZoomCamera.setZoom(a,3);
    main.pending.get(0).completeExceptionally(new java.util.concurrent.CancellationException("superseded"));
    eq(ZoomCamera.wanted(),3);ok(a.notifications.isEmpty(),"superseded failure must be silent");
    main.pending.get(1).complete(null);ZoomCamera.setZoom(a,4);main.zoom=3;
    main.pending.get(2).completeExceptionally(new IllegalStateException("latest request rejected"));
    eq(ZoomCamera.wanted(),3);ok(a.notifications.size()==1,"latest failure must restore confirmed, not older requested value");return;
   }
   if(args[0].equals("async-released")){
    Signal stale=main.pending.get(0);a.destroyed=true;a.callbacks.get(0).onActivityDestroyed(a);
    main.deferred=false;MainActivity replacement=new MainActivity();CallbackBoundary.open(p,replacement,cases);
    ZoomCamera.setZoom(replacement,3);int bindings=p.binds;
    stale.completeExceptionally(new IllegalStateException("obsolete camera"));
    eq(ZoomCamera.wanted(),3);ok(p.binds==bindings&&a.notifications.isEmpty(),"obsolete future must not mutate replacement");return;
   }
   if(args[0].equals("async-background")){
    a.focus=false;a.callbacks.get(0).onActivityPaused(a);int bindings=p.binds;
    main.pending.get(0).completeExceptionally(new IllegalStateException("camera is not active"));
    eq(ZoomCamera.wanted(),2);ok(p.binds==bindings&&a.notifications.isEmpty(),"background rejection must preserve intent without relaunch");return;
   }
   main.zoom=1;main.pending.get(0).completeExceptionally(new IllegalStateException("request rejected"));
   eq(ZoomCamera.wanted(),1);ok(a.notifications.size()==1,"asynchronous failure must be visible");
   ok(two.color!=0xff37d67a,"failed zoom must not remain highlighted");
   ok(main.pending.size()==2,"at most one restoration request after asynchronous failure");
   if(args[0].equals("async-persistent")){
    main.pending.get(1).completeExceptionally(new IllegalStateException("recovery rejected"));
    ok(main.pending.size()==2&&a.notifications.size()==1,"recovery failure must not loop or spam");
    ok(one.color!=0xff37d67a&&two.color!=0xff37d67a,"failed recovery must not be marked successful");return;
   }
   main.pending.get(1).complete(null);ok(one.color==0xff37d67a,"successful restoration must refresh UI");return;
  }
  if(args[0].equals("point-six")){
   ok(!ZoomCamera.supportsHalf(a),"0.6 lens is not half");ok(ZoomCamera.supportsPointSix(a),"0.6 lens offers 0.6");
   eq(ZoomCamera.setZoom(a,.5f),.6f);ok(p.current==wide,"0.6 lens selected");eq(wide.zoom,1);
   android.widget.FrameLayout root=new android.widget.FrameLayout(a);android.view.View preview=new android.view.View();
   root.addView(preview,new android.widget.FrameLayout.LayoutParams(1,1,0));FixZoom.attach(a,preview);preview.drain();
   android.widget.LinearLayout row=(android.widget.LinearLayout)root.children.get(1);
   ok(((android.widget.TextView)row.children.get(0)).visibility==android.view.View.GONE,"no 0.5 pill on a 0.6 lens");
   android.widget.TextView six=(android.widget.TextView)row.children.get(1);
   ok(six.visibility==android.view.View.VISIBLE&&six.color==0xff37d67a,"0.6 pill active");return;
  }
  if(args[0].equals("samsung")){
   ok(ZoomCamera.supportsHalf(a),"Samsung nominal half selectable");
   eq(ZoomCamera.setZoom(a,.5f),.521984f);eq(wide.zoom,1);ok(p.current==wide,"Samsung real id2 selected");
   android.widget.FrameLayout root=new android.widget.FrameLayout(a);android.view.View preview=new android.view.View();
   root.addView(preview,new android.widget.FrameLayout.LayoutParams(1,1,0));FixZoom.attach(a,preview);preview.drain();
   android.widget.LinearLayout row=(android.widget.LinearLayout)root.children.get(1);
   android.widget.TextView half=(android.widget.TextView)row.children.get(0);
   ok(half.visibility==android.view.View.VISIBLE&&half.text.toString().equals("0.5×"),"rounded half UI");
   android.widget.TextView six=(android.widget.TextView)row.children.get(1);
   ok(six.visibility==android.view.View.VISIBLE&&six.text.toString().equals("0.6×"),"0.6 pill on Samsung");
   six.click();ok(p.current==wide,"0.6 uses the real wide lens");eq(wide.zoom,1.149464f);eq(ZoomCamera.wanted(),.6f);
   ok(six.color==0xff37d67a&&half.color!=0xff37d67a,"0.6 pill highlighted");
   half.click();eq(wide.zoom,1);eq(ZoomCamera.wanted(),.521984f);ok(half.color==0xff37d67a,"0.5 pill highlighted");
   p.unbindAll();ZoomCamera.bind(p,a,CameraSelector.DEFAULT_BACK_CAMERA,new UseCase[]{new Preview(),new ImageCapture()});
   ok(p.current==wide,"Samsung resume keeps wide");eq(wide.zoom,1);eq(ZoomCamera.wanted(),.521984f);return;
  }
  if(args[0].startsWith("ui")||args[0].equals("destroy")){
   android.widget.FrameLayout root=new android.widget.FrameLayout(a);
   android.view.View preview=new android.view.View();root.addView(preview,new android.widget.FrameLayout.LayoutParams(1,1,0));
   FixZoom.attach(a,preview);preview.drain();
   android.widget.LinearLayout row=(android.widget.LinearLayout)root.children.get(1);
   android.widget.TextView half=(android.widget.TextView)row.children.get(0);
   ok(row.children.size()==5,"0.5/0.6/1/2/3 presets");
   if(args[0].equals("ui-unsupported")){
    ok(half.visibility==android.view.View.GONE,"hide half UI");
    ok(((android.widget.TextView)row.children.get(1)).visibility==android.view.View.GONE,"hide 0.6 UI");return;
   }
   ok(half.visibility==android.view.View.VISIBLE,"show real half UI");
   if(args[0].equals("ui-double-failure")||args[0].equals("ui-pinch-failure")||args[0].equals("ui-persistent-failure")){
    boolean permanent=args[0].equals("ui-persistent-failure");p.failNext=permanent?99:2;
    if(args[0].equals("ui-pinch-failure"))preview.touch(new android.view.MotionEvent(2,2,.5f));else half.click();
    ok(a.focusedCamera()==null,"failed rollback must not leave a stale focus camera");
    ok(a.notifications.size()==1&&!a.notifications.get(0).isEmpty(),"camera failure must be visible to user");
    eq(ZoomCamera.wanted(),1);ok(!ZoomCamera.supportsHalf(a),"failed wide must not advertise success");
    ok(!preview.pending.isEmpty(),"bounded camera recovery must be scheduled");
    preview.drain();
    if(permanent){
     ok(a.focusedCamera()==null,"persistent failure must not claim an active camera");
     ok(p.binds==11,"at most four recovery attempts, each with one rollback");
     ok(preview.pending.isEmpty(),"recovery must not schedule itself forever");
    }else{
     ok(p.current==main&&a.focusedCamera()!=null,"temporary double failure must recover the rear camera");
     ok(p.binds==4,"successful recovery must not rebind on every scheduled callback");eq(main.zoom,1);
    }
    return;
   }
   half.click();ok(p.current==wide,"button selects lens");eq(wide.zoom,1);
   preview.touch(new android.view.MotionEvent(android.view.MotionEvent.ACTION_DOWN,1,1));
   preview.touch(new android.view.MotionEvent(android.view.MotionEvent.ACTION_UP,1,1));
   ok(a.focuses==1,"single tap still focuses");
   preview.touch(new android.view.MotionEvent(android.view.MotionEvent.ACTION_DOWN,1,1));
   preview.touch(new android.view.MotionEvent(2,2,1.5f));eq(wide.zoom,1.5f);
   preview.touch(new android.view.MotionEvent(android.view.MotionEvent.ACTION_UP,1,1));
   ok(a.focuses==1,"pinch must not focus");
   if(args[0].equals("destroy")){
    a.callbacks.get(0).onActivityResumed(a);ok(!preview.pending.isEmpty(),"reapply scheduled");
    a.callbacks.get(0).onActivityDestroyed(a);
    ok(a.callbacks.isEmpty(),"unregister lifecycle");ok(preview.pending.isEmpty(),"remove reapply callbacks");
    ok(!ZoomCamera.supportsHalf(a),"release binding session");return;
   }
   wide.zoom=1;a.callbacks.get(0).onActivityResumed(a);preview.drain();eq(wide.zoom,1.5f);
   ((android.widget.TextView)row.children.get(2)).click();ok(p.current==main,"1x pill returns main");
   eq(main.zoom,1);return;
  }
  if(args[0].equals("unsupported")){
   ok(!ZoomCamera.supportsHalf(a),"must hide unsupported half");
   eq(ZoomCamera.setZoom(a,.5f),1);ok(p.current==main,"keep main");return;
  }
  ok(ZoomCamera.supportsHalf(a),"real half available");
  if(args[0].equals("rollback"))p.failWide=true;
  float z=ZoomCamera.setZoom(a,.5f);
  if(args[0].equals("rollback")){
   eq(z,1);ok(p.current==main,"rollback camera");ok(!ZoomCamera.supportsHalf(a),"hide failed wide");
   int n=p.binds;ZoomCamera.setZoom(a,.5f);ok(n==p.binds,"bounded failure retries");return;
  }
  eq(z,.5f);
  if(args[0].equals("logical")){
   ok(p.binds==1,"logical zoom must not rebind");eq(main.zoom,.5f);return;
  }
  ok(p.current==wide,"real wide selected");eq(wide.zoom,1);
  ok(p.cases[0]==cases[0]&&p.cases[1]==cases[1],"reuse preview AND capture");
  ok(a.focusedCamera().getCameraInfo()==wide,"focus uses current camera");
  if(args[0].equals("flash")){
   ok(a.flashMode()==2&&((ImageCapture)cases[1]).flash==2,"wide flash off");
   ok(!a.flashButton().enabled&&!ZoomCamera.canCycleFlash(a),"disable flash cycle");
   ZoomCamera.setZoom(a,1);ok(a.flashMode()==1&&((ImageCapture)cases[1]).flash==1,"restore flash preference");
   ok(a.flashButton().enabled&&ZoomCamera.canCycleFlash(a),"reenable flash");return;
  }
  ZoomCamera.setZoom(a,.75f);eq(wide.zoom,1.5f);
  p.unbindAll();UseCase[] resumed={new Preview(),new ImageCapture()};
  ZoomCamera.bind(p,a,CameraSelector.DEFAULT_BACK_CAMERA,resumed);
  ok(p.current==wide&&p.cases[1]==resumed[1],"resume lens and new capture");eq(wide.zoom,1.5f);
  ZoomCamera.setZoom(a,2);ok(p.current==main,"2x returns main");eq(main.zoom,2);
  ZoomCamera.setZoom(a,100);eq(main.zoom,8);
 }
}''',
}

FAKES.update({
 'android/os/Bundle.java':'package android.os;public class Bundle {}',
 'android/app/Application.java':'''package android.app;public class Application {
  public interface ActivityLifecycleCallbacks {
   void onActivityResumed(Activity a);void onActivityDestroyed(Activity a);
   void onActivityCreated(Activity a,android.os.Bundle b);void onActivityStarted(Activity a);
   void onActivityPaused(Activity a);void onActivityStopped(Activity a);void onActivitySaveInstanceState(Activity a,android.os.Bundle b);
  }}''',
 'android/app/Activity.java':'''package android.app;import java.util.*;public class Activity {
  public boolean destroyed,finishing;public boolean isDestroyed(){return destroyed;}public boolean isFinishing(){return finishing;}
  public boolean focus=true;public boolean hasWindowFocus(){return focus;}
  public java.util.concurrent.Executor getMainExecutor(){return Runnable::run;}
  public List<String> notifications=new ArrayList<>();
  public List<Application.ActivityLifecycleCallbacks> callbacks=new ArrayList<>();
  public void registerActivityLifecycleCallbacks(Application.ActivityLifecycleCallbacks c){callbacks.add(c);}
  public void unregisterActivityLifecycleCallbacks(Application.ActivityLifecycleCallbacks c){callbacks.remove(c);}
  public android.content.res.Resources getResources(){return new android.content.res.Resources();}
  public String getPackageName(){return "io.github.ewfefrs.g2snap";}}''',
 'android/content/res/Resources.java':'''package android.content.res;public class Resources {
  public int getIdentifier(String n,String k,String p){return 0;}
  public android.util.DisplayMetrics getDisplayMetrics(){return new android.util.DisplayMetrics();}}''',
 'android/widget/Toast.java':'''package android.widget;public class Toast {
  public static final int LENGTH_SHORT=0;android.app.Activity owner;String message;
  public static Toast makeText(android.app.Activity a,CharSequence m,int duration){Toast t=new Toast();t.owner=a;t.message=m.toString();return t;}
  public void show(){owner.notifications.add(message);}}''',
 'android/widget/ImageButton.java':'package android.widget;public class ImageButton extends android.view.View {}',
 'android/util/DisplayMetrics.java':'package android.util;public class DisplayMetrics {public float density=1;}',
 'android/util/TypedValue.java':'package android.util;public class TypedValue {public static final int COMPLEX_UNIT_SP=2;}',
 'android/graphics/Color.java':'package android.graphics;public class Color {public static final int TRANSPARENT=0;}',
 'android/graphics/Typeface.java':'package android.graphics;public class Typeface {public static final Typeface DEFAULT=new Typeface();public static final int BOLD=1,NORMAL=0;}',
 'android/graphics/drawable/GradientDrawable.java':'''package android.graphics.drawable;public class GradientDrawable {
  public void setColor(int c){}public void setCornerRadius(float r){}public void setStroke(int s,int c){}}''',
 'android/view/Gravity.java':'package android.view;public class Gravity {public static final int CENTER=17,CENTER_VERTICAL=16,BOTTOM=80,CENTER_HORIZONTAL=1;}',
 'android/view/MotionEvent.java':'''package android.view;public class MotionEvent {
  public static final int ACTION_DOWN=0,ACTION_UP=1;int action,count;public float factor;
  public MotionEvent(int a,int c,float f){action=a;count=c;factor=f;}
  public int getActionMasked(){return action;}public int getPointerCount(){return count;}}''',
 'android/view/ScaleGestureDetector.java':'''package android.view;public class ScaleGestureDetector {
  public static class SimpleOnScaleGestureListener {public boolean onScale(ScaleGestureDetector d){return false;}}
  SimpleOnScaleGestureListener listener;float factor=1;boolean progress;
  public ScaleGestureDetector(Object a,SimpleOnScaleGestureListener l){listener=l;}
  public boolean onTouchEvent(MotionEvent e){progress=e.getPointerCount()>1;factor=e.factor;if(progress)listener.onScale(this);return true;}
  public boolean isInProgress(){return progress;}public float getScaleFactor(){return factor;}}''',
 'android/view/View.java':'''package android.view;import java.util.*;public class View {
  public static final int VISIBLE=0,GONE=8;public boolean enabled=true;public float alpha=1;
  public int visibility;public CharSequence description;public ViewGroup parent;
  public static class Event {Runnable task;long ms;Event(Runnable r,long m){task=r;ms=m;}}
  public List<Event> pending=new ArrayList<>();OnTouchListener touch;OnClickListener click;
  public interface OnTouchListener {boolean onTouch(View v,MotionEvent e);}
  public interface OnClickListener {void onClick(View v);}
  public interface OnLayoutChangeListener {void onLayoutChange(View v,int l,int t,int r,int b,int ol,int ot,int orr,int ob);}
  public void setOnTouchListener(OnTouchListener l){touch=l;}public void setOnClickListener(OnClickListener l){click=l;}
  public boolean touch(MotionEvent e){return touch.onTouch(this,e);}public void click(){if(enabled&&visibility==VISIBLE)click.onClick(this);}
  public void setEnabled(boolean b){enabled=b;}public void setAlpha(float a){alpha=a;}
  public void setContentDescription(CharSequence c){description=c;}public void setVisibility(int v){visibility=v;}
  public CharSequence getContentDescription(){return description;}
  public void setPadding(int l,int t,int r,int b){}public void setBackground(android.graphics.drawable.GradientDrawable g){}
  public ViewGroup getParent(){return parent;}public void setLayoutParams(ViewGroup.LayoutParams p){}
  public boolean post(Runnable r){return postDelayed(r,0);}
  public boolean postDelayed(Runnable r,long ms){pending.add(new Event(r,ms));return true;}
  public boolean removeCallbacks(Runnable r){return pending.removeIf(x -> x.task==r);}
  public void drain(){List<Event> q=new ArrayList<>(pending);pending.clear();q.sort(Comparator.comparingLong(e->e.ms));for(Event e:q)e.task.run();}
  public void addOnLayoutChangeListener(OnLayoutChangeListener l){}public int getHeight(){return 100;}public int getTop(){return 80;}
  public View findViewById(int id){return null;}}''',
 'android/view/ViewGroup.java':'''package android.view;import java.util.*;public class ViewGroup extends View {
  public List<View> children=new ArrayList<>();public static class LayoutParams {
   public static final int WRAP_CONTENT=-2;public LayoutParams(int w,int h){}}
  public void addView(View v,LayoutParams p){v.parent=this;children.add(v);}}''',
 'android/widget/FrameLayout.java':'''package android.widget;public class FrameLayout extends android.view.ViewGroup {
  public FrameLayout(Object a){}public static class LayoutParams extends android.view.ViewGroup.LayoutParams {
   public int bottomMargin;public LayoutParams(int w,int h,int g){super(w,h);}}}''',
 'android/widget/LinearLayout.java':'''package android.widget;public class LinearLayout extends android.view.ViewGroup {
  public static final int HORIZONTAL=0;public LinearLayout(Object a){}public void setOrientation(int o){}public void setGravity(int g){}
  public static class LayoutParams extends android.view.ViewGroup.LayoutParams {public LayoutParams(int w,int h){super(w,h);}}}''',
})

if __name__ == '__main__':
    unittest.main()
