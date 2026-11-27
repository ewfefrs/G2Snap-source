"""Live test 3 (link drops): foreground service, wake lock, auto-reconnect, diagnostics, Even hand-off check."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from test_glasses_proto import jdk

ROOT = Path(__file__).resolve().parents[1]
GL = ROOT / 'src/io/github/ewfefrs/g2snap/glasses'
PKG = 'io.github.ewfefrs.g2snap.glasses'
sys.path.insert(0, str(ROOT / 'scripts'))
import patch_glasses  # noqa: E402

DRIVER = r'''package io.github.ewfefrs.g2snap.glasses;
import java.io.*;
import java.nio.file.*;
public class DiagDriver {
    static void check(String name, boolean ok) { System.out.println(name + " " + (ok ? "ok" : "FAIL")); }
    public static void main(String[] a) throws Exception {
        File files = new File(a[0]);
        DiagLog.line("before init");                       // no file yet: ignored
        DiagLog.init(files);
        File f = DiagLog.file();
        check("path files/diag/glasses.log", f.equals(new File(new File(files, "diag"), "glasses.log")));
        DiagLog.line("lost: temple R status=8 newState=0\nsecond");
        String one = new String(Files.readAllBytes(f.toPath()), "UTF-8");
        check("one stamped line", one.matches("\\d{4}-\\d\\d-\\d\\d \\d\\d:\\d\\d:\\d\\d\\.\\d{3} lost: temple R status=8 newState=0 second\n"));
        StringBuilder big = new StringBuilder();
        for (int i = 0; i < 1000; i++) big.append('x');
        DiagLog.line(big.toString());
        String two = new String(Files.readAllBytes(f.toPath()), "UTF-8");
        check("long line cut", two.split("\n")[1].length() < 450);
        long max = 0;
        for (int i = 0; i < 3000; i++) { DiagLog.line("line " + i + " heartbeat ack 1200 ms"); max = Math.max(max, f.length()); }
        check("never over 64 KB", max <= DiagLog.MAX_BYTES);
        String all = new String(Files.readAllBytes(f.toPath()), "UTF-8");
        check("newest kept", all.endsWith("line 2999 heartbeat ack 1200 ms\n"));
        check("starts at a line start", all.matches("(?s)\\d{4}-.*"));
        check("oldest dropped", !all.contains("status=8"));
        DiagLog.init(new File(new File(files, "blocker"), "x"));
        Files.write(new File(files, "blocker").toPath(), new byte[]{1});   // a file where the dir should be
        DiagLog.line("cannot write");                       // must not throw
        check("write errors swallowed", true);
    }
}
'''


def read(name):
    return (GL / name).read_text(encoding='utf-8')


def code(name):
    return re.sub(r'(?s)/\*.*?\*/|//[^\n]*', '', read(name))


class DiagLogTest(unittest.TestCase):
    def test_diag_log_rotates(self):
        javac, java = jdk()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'src').mkdir()
            (tmp / 'src' / 'DiagDriver.java').write_text(DRIVER, encoding='utf-8')
            r = subprocess.run([javac, '--release', '11', '-encoding', 'UTF-8', '-d', str(tmp / 'bin'),
                                str(GL / 'DiagLog.java'), str(tmp / 'src' / 'DiagDriver.java')],
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            (tmp / 'files').mkdir()
            r = subprocess.run([java, '-Dfile.encoding=UTF-8', '-cp', str(tmp / 'bin'), PKG + '.DiagDriver', str(tmp / 'files')],
                               capture_output=True, text=True, encoding='utf-8', errors='replace')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            lines = r.stdout.splitlines()
            self.assertGreaterEqual(len(lines), 8)
            for line in lines:
                name, status = line.rsplit(' ', 1)
                with self.subTest(name):
                    self.assertEqual(status, 'ok')


class LinkUpkeepWiringTest(unittest.TestCase):
    def test_manifest_foreground_service(self):
        text = (ROOT / 'app-smali/AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertEqual(patch_glasses.transform_manifest(text), text, 'run scripts/patch_glasses.py')
        for perm in ('FOREGROUND_SERVICE', 'FOREGROUND_SERVICE_CONNECTED_DEVICE', 'POST_NOTIFICATIONS',
                     'REQUEST_IGNORE_BATTERY_OPTIMIZATIONS', 'WAKE_LOCK'):
            self.assertEqual(text.count(f'<uses-permission android:name="android.permission.{perm}"/>'), 1, perm)
        self.assertEqual(text.count(patch_glasses.SERVICE), 1)
        self.assertIn('android:foregroundServiceType="connectedDevice"', patch_glasses.SERVICE)
        self.assertLess(text.index(patch_glasses.SERVICE), text.index('</application>'))
        base = text.replace('        ' + patch_glasses.SERVICE + '\n', '')
        for p in patch_glasses.PERMISSIONS:
            base = base.replace('\n    ' + p, '')
        again = patch_glasses.transform_manifest(base)
        self.assertEqual(patch_glasses.transform_manifest(again), again)
        self.assertEqual(again.count(patch_glasses.SERVICE), 1)
        for p in patch_glasses.PERMISSIONS:
            self.assertEqual(again.count(p), 1, p)
        self.assertEqual(len(again), len(text), 'patch does not apply from the unpatched manifest')

    def test_foreground_service(self):
        src = code('GlassesForeground.java')
        self.assertIn('public final class GlassesForeground extends Service', src)
        self.assertIn('ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE', src)
        self.assertIn('TEXT = "G2Snap: очки подключены", ACTION_LABEL = "Отключить"', src)
        self.assertIn('LOST_TITLE = "Связь с очками потеряна"', src)
        self.assertIn('LOST_HINT = "Возможно, очки забрало приложение Even — остановите его"', src)
        self.assertIn('setOngoing(true)', src)
        self.assertIn('GlassesService.disconnect(this)', src)
        self.assertNotIn('stopService(', src)                 # see the class note: a crash before startForeground
        start = src[src.index('public int onStartCommand('):src.index('private void finish()')]
        self.assertLess(start.index('startForeground('), start.index('if (!wanted) finish();'))

    def test_wake_lock_and_service_follow_the_link(self):
        s = code('GlassesService.java')
        self.assertIn('static final long[] RETRY_MS = {2000, 5000, 10000};', s)
        hold = s[s.index('private void holdLink()'):s.index('private void endLink()')]
        self.assertIn('PowerManager.PARTIAL_WAKE_LOCK', hold)
        self.assertIn('GlassesForeground.start(app)', hold)
        end = s[s.index('private void endLink()'):s.index('private void cancelRetry()')]
        self.assertIn('wake.release()', end)
        self.assertIn('GlassesForeground.stop()', end)
        ready = s[s.index('public void ready()'):s.index('public void lost()')]
        self.assertIn('holdLink();', ready)
        self.assertIn('if (again) ui.onReconnected();', ready)
        for m in ('public void disconnectNow()', 'boolean releaseForEven(long ms)'):
            body = s[s.index(m):]
            body = body[:body.index('\n    }\n')]
            self.assertIn('cancelRetry();', body, m)
            self.assertIn('endLink();', body, m)

    def test_lost_retries_three_times_then_notifies(self):
        s = code('GlassesService.java')
        lost = s[s.index('public void lost()'):]
        lost = lost[:lost.index('\n        }\n    }')]
        self.assertLess(lost.index('EvenVoice.running()'), lost.index('scheduleRetry(0)'))
        self.assertIn('ui.onLinkLost();', lost)
        self.assertIn('ui::onDisconnected', lost)              # a drop during a voice run is not retried
        sched = s[s.index('private void scheduleRetry(int i)'):s.index('private void giveUp()')]
        self.assertIn('if (i >= RETRY_MS.length) { giveUp(); return; }', sched)
        self.assertIn('h.postDelayed(retryNow, RETRY_MS[i]);', sched)
        failed = s[s.index('public void failed(int kind)'):s.index('private boolean fresh(')]
        self.assertIn('scheduleRetry(retry + 1)', failed)
        self.assertLess(failed.index('if (retry >= 0)'), failed.index('notifyWatchers(kind != GlassesLink.FAIL_BLUETOOTH)'))
        give = s[s.index('private void giveUp()'):s.index('static Boolean evenStopped(')]
        for call in ('ui.onDisconnected();', 'endLink();', 'GlassesForeground.lostNotice(app);', 'notifyWatchers(true);'):
            self.assertIn(call, give)
        self.assertIn('ApplicationInfo.FLAG_STOPPED', s)

    def test_link_diagnostics(self):
        src = code('GlassesLink.java')
        cb = src[src.index('public void onConnectionStateChange('):src.index('public void onMtuChanged(')]
        self.assertIn('diag("gatt " + a.label + " status=" + status + " newState=" + state', cb)
        dropped = src[src.index('private void dropped(Arm a)'):src.index('String lostReason(')]
        self.assertLess(dropped.index('live.fire()'), dropped.index('diag("lost: " + lostReason('))
        reason = src[src.index('String lostReason('):src.index('static void diag(')]
        for word in ('a.label', 'a.lastStatus', 'a.lastState', 'lastAck', 'R.lastRx', 'L.lastRx'):
            self.assertIn(word, reason)
        diag = src[src.index('static void diag(String m)'):]
        diag = diag[:diag.index('\n    }')]
        self.assertIn('Log.i(TAG, m);', diag)
        self.assertIn('DiagLog.line(m);', diag)
        self.assertIn('lastAck = SystemClock.uptimeMillis();', src[src.index('private void received('):])
        self.assertIn('DiagLog.init(app.getFilesDir());', code('GlassesService.java'))

    def test_even_hand_off_verified(self):
        v = code('EvenVoice.java')
        self.assertIn('EVEN_RUNNING = "Even не остановлен — очки могут отключаться"', v)
        run = v[v.index('private void run()'):v.index('private void launchEven()')]
        self.assertLess(run.index('stopEven()'), run.index('GlassesService.evenStopped(app)'))
        self.assertLess(run.index('reconnect()'), run.index('Boolean later = GlassesService.evenStopped(app);'))
        self.assertIn('boolean verified = stopped && !Boolean.FALSE.equals(flag) && !Boolean.FALSE.equals(later);', run)
        self.assertIn('!verified ? EVEN_RUNNING', run)

    def test_main_screen_asks_battery_and_notifications_once(self):
        h = code('GlassesUiHooks.java')
        ask = h[h.index('private void askBackgroundOnce()'):h.index('private void requestBatteryExemption()')]
        self.assertIn('isIgnoringBatteryOptimizations', ask)
        self.assertLess(ask.index('putBoolean(BATTERY_ASKED, true)'), ask.index('.show()'))
        self.assertLess(ask.index('.setMessage(BATTERY_TEXT)'), ask.index('requestBatteryExemption()'))   # explained first
        self.assertIn('ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS', h)
        self.assertIn('Manifest.permission.POST_NOTIFICATIONS', h)
        self.assertIn('else if (resumed && GlassesService.isConnected()) askBackgroundOnce();', h)


if __name__ == '__main__':
    unittest.main()
