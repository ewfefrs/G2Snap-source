"""Real cache boundary helper; platform fake only supplies Android's cache."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/io/github/ewfefrs/g2snap/automation/UiFreshness.java'


class UiFreshnessTest(unittest.TestCase):
    def test_fresh_capture_drops_stale_visibility_without_touching_ui(self):
        with tempfile.TemporaryDirectory(prefix='g2snap-cache-') as folder:
            root=Path(folder)
            files={
                'android/os/Build.java': 'package android.os; public class Build {public static class VERSION {public static int SDK_INT=33;}}',
                'android/accessibilityservice/AccessibilityService.java': '''package android.accessibilityservice;
                public class AccessibilityService {public int clears; public boolean hidden=true;
                public boolean clearCache(){clears++;hidden=false;return true;}}''',
                'Probe.java': '''import android.accessibilityservice.AccessibilityService;
                public class Probe {public static void main(String[] a)throws Exception {
                AccessibilityService s=new AccessibilityService();
                android.os.Build.VERSION.SDK_INT=Integer.parseInt(a[0]);
                try{Class.forName("io.github.ewfefrs.g2snap.automation.UiFreshness")
                    .getMethod("beforeCapture",AccessibilityService.class).invoke(null,s);}
                catch(ClassNotFoundException absent){}
                if(android.os.Build.VERSION.SDK_INT>=33 && (s.hidden || s.clears!=1))throw new AssertionError("stale visibility retained");
                if(android.os.Build.VERSION.SDK_INT<33 && s.clears!=0)throw new AssertionError("API 33 method called on old Android");
                boolean descend=false;
                try{descend=(Boolean)Class.forName("io.github.ewfefrs.g2snap.automation.UiFreshness")
                    .getMethod("descend",int.class).invoke(null,43);}
                catch(NoSuchMethodException oldVersion){}
                if(!descend)throw new AssertionError("visible virtual Copy lost behind invisible rendering parent");
                }}''',
            }
            paths=[]
            for name,data in files.items():
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(data,encoding='utf-8');paths.append(str(path))
            if SOURCE.exists(): paths.append(str(SOURCE))
            jdk=Path('C:/Program Files/Android/Android Studio/jbr/bin')
            r=subprocess.run([str(jdk/'javac.exe'),'-d',str(root),*paths],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            for sdk in (32,33,35):
                r=subprocess.run([str(jdk/'java.exe'),'-cp',str(root),'Probe',str(sdk)],capture_output=True,text=True)
                self.assertEqual(r.returncode,0,r.stderr)

    def test_real_capture_hook_runs_before_window_nodes_are_observed(self):
        path=ROOT/'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/LiveKt.smali'
        text=path.read_text(encoding='utf-8')
        start=text.index('.method public static final captureNow(')
        body=text[start:text.index('.end method',start)]
        call='UiFreshness;->beforeCapture(Landroid/accessibilityservice/AccessibilityService;)V'
        self.assertEqual(body.count(call),1)
        self.assertLess(body.index(call),body.index('->getWindows()'))

    def test_invisible_parent_does_not_hide_visible_virtual_children(self):
        text=(ROOT/'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/LiveKt.smali').read_text(encoding='utf-8')
        start=text.index('.method private static final convert(')
        body=text[start:text.index('.end method',start)]
        self.assertIn('UiFreshness;->descend(I)Z',body)
        # Each node's own visibility is still stored; only the premature subtree cut is removed.
        self.assertEqual(body.count('->isVisibleToUser()Z'),1)


if __name__=='__main__': unittest.main()
