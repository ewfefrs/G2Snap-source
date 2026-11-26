"""Run real APK ClipboardBridge coroutine checks on Android without launching app UI.

Only writes uniquely named owned files in /data/local/tmp. Does not access the
clipboard, settings, photo queue, chats, or foreground app. Keeps host evidence.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
SDK = Path(os.environ['LOCALAPPDATA']) / 'Android/Sdk'
JDK = Path('C:/Program Files/Android/Android Studio/jbr/bin')
CACHE = Path.home() / '.gradle/caches/modules-2/files-2.1'


def main(harness='ClipboardBridgeArt', marker='CLIPBOARD_ART_PASS 14', group='clipboard-art'):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--apk', type=Path, required=True)
    parser.add_argument('--label', required=True)
    opts = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', opts.label), 'Invalid evidence label'
    assert re.fullmatch(r'[A-Za-z0-9_.:-]+', opts.serial), 'Invalid device serial'
    apk = opts.apk.resolve(strict=True)
    out = ROOT / 'build' / group / opts.label
    out.mkdir(parents=True, exist_ok=False)

    def run(*args, **kwargs):
        return subprocess.run([str(a) for a in args], check=True, capture_output=True,
                              text=True, encoding='utf-8', errors='replace', timeout=90, **kwargs)

    def adb(*args):
        return run(SDK/'platform-tools/adb.exe', '-s', opts.serial, *args)

    kotlin = max((p for p in (CACHE/'org.jetbrains.kotlin/kotlin-stdlib').glob('*/*/kotlin-stdlib-*.jar') if p.name == 'kotlin-stdlib-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()])
    coroutines = max((p for p in (CACHE/'org.jetbrains.kotlinx/kotlinx-coroutines-core-jvm').glob('*/*/kotlinx-coroutines-core-jvm-*.jar') if p.name == 'kotlinx-coroutines-core-jvm-' + p.parent.parent.name + '.jar'), key=lambda p: [int(x) for x in p.parent.parent.name.split('.') if x.isdigit()])
    platform = SDK/'platforms/android-36.1/android.jar'
    classes = out/'classes'
    dex = out/'dex'
    classes.mkdir()
    dex.mkdir()
    run(JDK/'javac.exe', '-encoding', 'UTF-8', '--release', '11', '-cp',
        os.pathsep.join(map(str, (platform, kotlin, coroutines))), '-d', classes,
        ROOT/'test/art'/ (harness+'.java'))
    jar = out/'harness.jar'
    run(JDK/'jar.exe', 'cf', jar, '-C', classes, '.')
    env = dict(os.environ, JAVA_HOME=str(JDK.parent))
    run(SDK/'build-tools/36.0.0/d8.bat', '--min-api', '29', '--lib', platform,
        '--classpath', kotlin, '--classpath', coroutines, '--output', dex, jar, env=env)
    prefix = '/data/local/tmp/g2-clipboard-art-' + str(time.time_ns())
    remote_dex, remote_apk = prefix+'.dex', prefix+'.apk'
    result = {'status': 'failed', 'serial': opts.serial, 'apk': str(apk),
              'apk_sha256': hashlib.sha256(apk.read_bytes()).hexdigest()}
    cleanup_errors = []
    try:
        adb('push', dex/'classes.dex', remote_dex)
        adb('push', apk, remote_apk)
        adb('shell', 'chmod', '444', remote_dex, remote_apk)
        result['remote_apk_sha256'] = adb('shell', 'sha256sum', remote_apk).stdout.split()[0]
        assert result['remote_apk_sha256'] == result['apk_sha256'], 'APK transfer hash mismatch'
        process = subprocess.run([str(SDK/'platform-tools/adb.exe'), '-s', opts.serial, 'shell',
            'env', 'CLASSPATH='+remote_dex+':'+remote_apk, 'app_process', '/system/bin', harness],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
        (out/'art.log').write_text(process.stdout+process.stderr, encoding='utf-8')
        result['exit_code'] = process.returncode
        result['status'] = 'passed' if process.returncode == 0 and marker in process.stdout else 'failed'
        print(process.stdout+process.stderr)
    finally:
        for path in (remote_dex, remote_apk):
            try: adb('shell', 'rm', '-f', path)
            except Exception as e: cleanup_errors.append(str(e))
        result['cleanup_errors'] = cleanup_errors
        if cleanup_errors: result['status'] = 'failed'
        (out/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result['status'] == 'passed' else 1)


if __name__ == '__main__':
    main()
