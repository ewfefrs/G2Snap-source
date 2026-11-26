"""Interactive power is not enough when a call's proximity sensor blanks the display."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/io/github/ewfefrs/g2snap/automation/ScreenReadiness.java'


class ScreenReadinessTest(unittest.TestCase):
    def test_proximity_off_waits_while_on_and_unknown_remain_supported(self):
        with tempfile.TemporaryDirectory(prefix='g2snap-display-') as directory:
            root=Path(directory)
            fake={
              'android/content/Context.java': 'package android.content; public class Context {public static String DISPLAY_SERVICE="display"; public Object getSystemService(String s){return new android.hardware.display.DisplayManager();}}',
              'android/hardware/display/DisplayManager.java': 'package android.hardware.display; public class DisplayManager {public android.view.Display getDisplay(int id){return new android.view.Display();}}',
              'android/view/Display.java': 'package android.view; public class Display {public static int state;public static final int DEFAULT_DISPLAY=0,STATE_UNKNOWN=0,STATE_ON=2;public int getState(){return state;}}',
              'Probe.java': '''public class Probe {public static void main(String[] args)throws Exception {
                int[] states={0,1,2,3,4};for(int state:states){android.view.Display.state=state;boolean usable=true;
                try{usable=(Boolean)Class.forName("io.github.ewfefrs.g2snap.automation.ScreenReadiness")
                  .getMethod("displayOn",android.content.Context.class).invoke(null,new android.content.Context());}
                catch(ClassNotFoundException absent){}
                if(usable!=(state==0||state==2))throw new AssertionError("wrong readiness for display state "+state);
                }}}''',
            }
            paths=[]
            for name,text in fake.items():
                path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8');paths.append(str(path))
            if SOURCE.exists():paths.append(str(SOURCE))
            jdk=Path('C:/Program Files/Android/Android Studio/jbr/bin')
            result=subprocess.run([str(jdk/'javac.exe'),'-d',str(root),*paths],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run([str(jdk/'java.exe'),'-cp',str(root),'Probe'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_original_power_and_keyguard_checks_precede_display_guard(self):
        text=(ROOT/'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/Runner.smali').read_text(encoding='utf-8')
        start=text.index('.method private final screenUsable()Z')
        body=text[start:text.index('.end method',start)]
        self.assertIn('ScreenReadiness;->displayOn(Landroid/content/Context;)Z',body)
        self.assertLess(body.index('->isInteractive()Z'),body.index('ScreenReadiness;->displayOn'))
        self.assertLess(body.index('->isKeyguardLocked()Z'),body.index('ScreenReadiness;->displayOn'))


if __name__=='__main__': unittest.main()
