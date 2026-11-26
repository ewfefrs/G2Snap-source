"""Collect phone evidence and run one explicit fixture without touching the user queue."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ADB = Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk/platform-tools/adb.exe'
APP = 'io.github.ewfefrs.g2snap'
sys.stdout.reconfigure(encoding='utf-8')


def fresh_run(before, after):
    """A late cleanup append to an older log is not a newly executed test."""
    pattern = r'^\d{2}:\d{2}:\d{2}\.\d{3}\s+Старт:.*$'
    old = re.search(pattern, before, re.M)
    new = re.search(pattern, after, re.M)
    return new is not None and (old is None or new[0] != old[0])


def main():
    evidence = {}
    try:
        _run(evidence)
    except BaseException as error:
        evidence['status'] = 'failed'
        evidence['error'] = type(error).__name__ + ': ' + str(error)
        raise
    finally:
        path = evidence.pop('_manifest_path', None)
        if path:
            Path(path).write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')


def _run(evidence):
    p = argparse.ArgumentParser()
    p.add_argument('--serial', default='PHONE_SERIAL')
    p.add_argument('--install')
    p.add_argument('--fixture', type=Path)
    p.add_argument('--zoom', type=str)
    p.add_argument('--trace', action='store_true', help='Save screen-only evidence while the fixture runs; no UI dumps')
    p.add_argument('--label', default='phone')
    a = p.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', a.label): raise ValueError('Invalid evidence label')
    out = ROOT/'build/repair-oct14'/a.label
    out.mkdir(parents=True, exist_ok=True)
    evidence.update(_manifest_path=str(out/'run-evidence.json'), serial=a.serial,
                    mode='fixture' if a.fixture else 'zoom' if a.zoom else 'collect',
                    status='collecting', phase='initial-collection',
                    run_attempted=False, current_run=False)

    def adb(*args, check=True, binary=False):
        r = subprocess.run([str(ADB), '-s', a.serial, *map(str,args)], capture_output=True, check=check)
        return r.stdout if binary else r.stdout.decode('utf-8', errors='replace')

    def collect():
        for name in adb('shell','run-as',APP,'ls','files/diag',check=False).split():
            if re.fullmatch(r'[\w.-]+\.(log|txt|png)', name):
                (out/name).write_bytes(adb('exec-out','run-as',APP,'cat','files/diag/'+name,binary=True))
        (out/'screen.png').write_bytes(adb('exec-out','screencap','-p',binary=True))
        for name,args in [('package',('shell','dumpsys','package',APP)),
                          ('accessibility',('shell','dumpsys','accessibility')),
                          ('camera',('shell','dumpsys','media.camera')),
                          ('events',('logcat','-d','-t','1000','-s','G2Snap','G2SnapFix','AndroidRuntime'))]:
            (out/(name+'.txt')).write_text(adb(*args),encoding='utf-8')

    collect()
    if a.install:
        evidence['phase'] = 'install'
        apk=ROOT/a.install
        print(adb('install','-r',apk),flush=True)
        time.sleep(3)
        installed=adb('shell','pm','path',APP).splitlines()[0].removeprefix('package:').strip()
        remote_hash=adb('shell','sha256sum',installed).split()[0]
        local_hash=hashlib.sha256(apk.read_bytes()).hexdigest()
        if remote_hash != local_hash: raise AssertionError('Installed APK hash mismatch')
        (out/'installed-sha256.txt').write_text(local_hash,encoding='utf-8')
        print('Installed APK verified by SHA-256',flush=True)

    installed = adb('shell','pm','path',APP).splitlines()[0].removeprefix('package:').strip()
    evidence['installed_apk_sha256'] = adb('shell','sha256sum',installed).split()[0]

    if a.fixture or a.zoom:
        evidence['phase'] = 'screen-preflight'
        if 'mScreenOffBecauseOfProximity=true' in adb('shell','dumpsys','display'):
            raise RuntimeError('Phone proximity sensor has switched the screen off; uncover it before testing')
        adb('shell','input','keyevent','KEYCODE_WAKEUP')
        locked=adb('shell','dumpsys','window')
        if 'isKeyguardShowing=true' in locked: raise RuntimeError('Unlock the phone first')
        adb('shell','am','start','-W','-n',APP+'/.MainActivity')
        time.sleep(3)
        # uiautomator temporarily suppresses accessibility services; only use it while idle.
        def nodes():
            adb('shell','uiautomator','dump','/sdcard/g2snap-repair-ui.xml')
            data=adb('exec-out','cat','/sdcard/g2snap-repair-ui.xml')
            (out/'ui.xml').write_text(data,encoding='utf-8')
            return list(ET.fromstring(data).iter('node'))
        def tap(n):
            b=list(map(int,re.findall(r'\d+',n.get('bounds',''))))
            adb('shell','input','tap',(b[0]+b[2])//2,(b[1]+b[3])//2)
        ui=nodes()
        if any(n.get('text','').startswith('←  Настройки') for n in ui):
            adb('shell','input','keyevent','KEYCODE_BACK');time.sleep(1);ui=nodes()
        for _ in range(20):
            if 'Bound services:{Service[label=G2' in adb('shell','dumpsys','accessibility'): break
            time.sleep(.2)
        else: raise RuntimeError('Accessibility service did not reconnect')
        if a.zoom:
            button=next((n for n in ui if n.get('content-desc','')=='Зум '+a.zoom+'×'),None)
            if button is None: raise RuntimeError('Requested lens is not offered on this device')
            tap(button);time.sleep(3)
            collect()
            print('Zoom selection captured; inspect camera.txt and screen.png',flush=True)
            evidence['status'] = 'zoom-only'
        if a.fixture:
            evidence['phase'] = 'queue-preflight'
            pending=adb('shell','run-as',APP,'ls','files/photos').strip()
            if pending: raise RuntimeError('User photo queue is not empty; fixture test skipped')
            button=next((n for n in ui if n.get('text')=='Отправить'),None)
            if button is None: raise RuntimeError('Send control not found on the main screen')
            name='G2_REPAIR_OCT14_'+str(time.time_ns())+'.jpg'
            temp='/data/local/tmp/'+name
            (out/'fixture.json').write_text(json.dumps({'queue': 'files/photos/'+name, 'temporary': temp},ensure_ascii=False),encoding='utf-8')
            before=adb('exec-out','run-as',APP,'cat','files/diag/last-run.log',check=False)
            evidence['baseline_log_sha256'] = hashlib.sha256(before.encode('utf-8')).hexdigest()
            try:
                adb('push',a.fixture.resolve(),temp)
                adb('shell','run-as',APP,'cp',temp,'files/photos/'+name)
                # Refresh the photo list without stopping the service/process.
                adb('shell','input','keyevent','KEYCODE_HOME')
                adb('shell','am','start','-n',APP+'/.MainActivity');time.sleep(1)
                evidence.update(phase='fixture-running', run_attempted=True)
                tap(button)
                start=time.monotonic()
                next_frame=0
                frame=0
                while time.monotonic()-start<240:
                    time.sleep(1)
                    if a.trace and time.monotonic()-start>=next_frame:
                        frame+=1
                        (out/('trace-%03d.png'%frame)).write_bytes(adb('exec-out','screencap','-p',binary=True))
                        next_frame=time.monotonic()-start+3
                    log=adb('exec-out','run-as',APP,'cat','files/diag/last-run.log',check=False)
                    if fresh_run(before,log) and 'Итого' in log and ('Готово:' in log or 'ОШИБКА' in log): break
                else: raise RuntimeError('Fixture did not finish within four minutes')
                evidence.update(current_run=True, result_log_sha256=hashlib.sha256(log.encode('utf-8')).hexdigest())
                collect()
                print(log,flush=True)
                if 'Готово:' not in log: raise AssertionError('Phone fixture failed; evidence saved')
                evidence.update(status='completed', phase='fixture-completed')
            finally:
                adb('shell','run-as',APP,'rm','-f','files/photos/'+name,check=False)
                adb('shell','rm','-f',temp,check=False)
    else:
        collect()
        evidence.update(status='collected-only', phase='collection-completed')


if __name__=='__main__': main()
