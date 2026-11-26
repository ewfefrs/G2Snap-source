"""Run a guarded own-image phone fixture, preserving every pre-existing queued JPEG.

Moves only enumerated, validated filenames within this app's files directory to a
unique holding directory. Restores each in finally; never replaces a collision.
The normal driver supplies fresh-run/hash evidence and cleans only its own fixture.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
APP = 'io.github.ewfefrs.g2snap'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--label', required=True)
    p.add_argument('--serial', required=True, choices=['PHONE_SERIAL'])
    p.add_argument('--fixture', default='test-tasks/IMG_200000000001.jpg')
    a = p.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', a.label)
    out = ROOT/'build/repair-oct14'/a.label
    assert not out.exists(), 'New evidence label required'
    spec = importlib.util.spec_from_file_location('preserved_phone_io', ROOT/'scripts/device-repair-check.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def adb(*words, check=True):
        r = subprocess.run([str(mod.ADB), '-s', a.serial, *map(str, words)], capture_output=True, check=check)
        return r.stdout.decode('utf-8', errors='replace')

    names = adb('shell', 'run-as', APP, 'ls', 'files/photos').split()
    assert all(re.fullmatch(r'(?:IMG_\d+|G2_[A-Za-z0-9_]+)\.jpe?g', n) for n in names), 'Unknown queue entry: no move performed'
    baseline = adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log', check=False)
    assert not baseline or 'Итого' in baseline, 'Existing job may still be running; test refused'
    holding = 'files/diag/held-copy-test-'+str(time.time_ns())
    held, errors, original_hashes = [], [], {}
    result = {'status': 'failed', 'holding_directory': holding, 'original_files': names}
    saved_args = sys.argv
    out.mkdir(parents=True, exist_ok=False)
    manifest = out/'queue-preservation.json'
    manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        if names:
            adb('shell', 'run-as', APP, 'mkdir', holding)
            for name in names:
                fingerprint = adb('shell', 'run-as', APP, 'sha256sum', 'files/photos/'+name).split()[0]
                if not re.fullmatch(r'[0-9a-f]{64}', fingerprint): raise RuntimeError('Original photo hash unavailable')
                original_hashes[name] = fingerprint
                result['original_sha256'] = dict(original_hashes)
                adb('shell', 'run-as', APP, 'mv', 'files/photos/'+name, holding+'/'+name)
                held.append(name)
                result['held_files'] = list(held)
                manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        assert not adb('shell', 'run-as', APP, 'ls', 'files/photos').strip(), 'Queue was not isolated'
        sys.argv = ['device-repair-check.py', '--serial', a.serial, '--label', a.label,
                    '--fixture', str(ROOT/a.fixture), '--trace']
        mod.main()
        result['status'] = 'passed'
    except BaseException as error:
        result['error'] = type(error).__name__+': '+str(error)
        raise
    finally:
        sys.argv = saved_args
        active_failure = sys.exc_info()[0] is not None
        can_restore = True
        if active_failure:
            try:
                adb('shell', 'am', 'force-stop', APP)
                result['stopped_failed_test_process'] = True
            except Exception as error:
                can_restore = False
                errors.append('Could not stop failed test; original files remain held: '+str(error))
        for name in held:
            if not can_restore: break
            try:
                exists = subprocess.run([str(mod.ADB), '-s', a.serial, 'shell', 'run-as', APP,
                                         'test', '-e', 'files/photos/'+name], capture_output=True)
                if exists.returncode == 0: raise RuntimeError('Refusing to replace queue collision: '+name)
                if exists.returncode != 1: raise RuntimeError('Queue absence unknown; original remains held: '+name)
                adb('shell', 'run-as', APP, 'mv', '-n', '-T', holding+'/'+name, 'files/photos/'+name)
                source = subprocess.run([str(mod.ADB), '-s', a.serial, 'shell', 'run-as', APP,
                                         'test', '-e', holding+'/'+name], capture_output=True)
                if source.returncode == 0: raise RuntimeError('No-clobber move did not restore; original remains held: '+name)
                if source.returncode != 1: raise RuntimeError('Cannot confirm photo restoration: '+name)
                restored_hash = adb('shell', 'run-as', APP, 'sha256sum', 'files/photos/'+name).split()[0]
                if restored_hash != original_hashes[name]: raise RuntimeError('Restored photo hash mismatch: '+name)
            except Exception as error: errors.append(str(error))
        remaining = adb('shell', 'run-as', APP, 'ls', 'files/photos', check=False).split()
        result.update(restored_files=sorted(set(names)&set(remaining)), restoration_errors=errors)
        if errors or not set(names).issubset(remaining): result['status'] = 'failed'
        if out.exists(): (out/'queue-preservation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        if result['status'] == 'failed' and not active_failure: raise AssertionError('Original queue not fully restored: '+str(errors))
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__': main()
