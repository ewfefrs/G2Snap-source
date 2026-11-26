"""Run the existing guarded phone fixture with four uniquely owned test images.

Reuses device-repair-check's empty-queue, unlocked-screen, fresh-run and collection
checks. Only expands its explicit fixture copy; never deletes an existing queue.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
APP = 'io.github.ewfefrs.g2snap'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--serial', required=True, choices=['PHONE_SERIAL'])
    parser.add_argument('--label', required=True)
    parser.add_argument('--expected-sha256', required=True)
    args = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', args.label)
    assert re.fullmatch(r'[0-9a-f]{64}', args.expected_sha256)
    out = ROOT/'build/repair-oct14'/args.label
    assert not out.exists(), 'Use a new evidence label; do not overwrite an earlier run'
    spec = importlib.util.spec_from_file_location('phone_batch_io', ROOT/'scripts/device-repair-check.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    original = mod.subprocess.run
    owned = []
    expanded = False
    token = str(time.time_ns())
    fixtures = [ROOT/'test-tasks'/f'IMG_20000000000{n}.jpg' for n in (1, 2, 3)]
    assert all(f.is_file() for f in fixtures)
    result = {'status': 'failed', 'serial': args.serial, 'expected_photos': 4}

    def run(*words, **kwargs):
        return original([str(mod.ADB), '-s', args.serial, *map(str, words)], capture_output=True, check=True, **kwargs)

    def intercept(command, **kwargs):
        nonlocal expanded
        answer = original(command, **kwargs)
        # Match only the existing driver's unique test-photo copy, not prefs/other I/O.
        if (not expanded and len(command) == 9 and command[1:6] == ['-s', args.serial, 'shell', 'run-as', APP]
                and command[6] == 'cp' and re.fullmatch(r'files/photos/G2_REPAIR_OCT14_\d+\.jpg', str(command[8]))):
            expanded = True
            for i, fixture in enumerate(fixtures):
                name = f'G2_BATCH_{token}_{i}.jpg'
                remote, queue = '/data/local/tmp/'+name, 'files/photos/'+name
                owned.append((remote, queue))
                run('push', fixture, remote)
                run('shell', 'run-as', APP, 'cp', remote, queue)
        return answer

    mod.subprocess.run = intercept
    saved_argv = sys.argv
    sys.argv = ['device-repair-check.py', '--serial', args.serial,
                '--fixture', str(fixtures[0]), '--trace', '--label', args.label]
    try:
        mod.main()
        assert expanded and len(owned) == 3, 'Batch fixture was not expanded'
        evidence = json.loads((out/'run-evidence.json').read_text(encoding='utf-8'))
        assert evidence['status'] == 'completed' and evidence['current_run'], 'No new completed phone run'
        assert evidence['installed_apk_sha256'] == args.expected_sha256, 'Wrong installed candidate'
        log = (out/'last-run.log').read_text(encoding='utf-8')
        assert re.search(r'^\d{2}:\d{2}:\d{2}\.\d{3}\s+Старт:.*фото=4\b', log, re.M), 'Native run did not own four photos'
        assert log.count('▶ Отправляю') == 1 and 'Готово:' in log and 'Итого' in log, 'Expected one successful submission'
        assert 'Показ на очках запущен' in log, 'Even did not confirm Start'
        result.update(status='passed', apk_sha256=args.expected_sha256, current_run=True, send_steps=1)
    except BaseException as error:
        result['error'] = type(error).__name__+': '+str(error)
        raise
    finally:
        active_failure = sys.exc_info()[0] is not None
        mod.subprocess.run = original
        sys.argv = saved_argv
        errors = []
        for remote, queue in owned:
            for words in [('shell', 'run-as', APP, 'rm', '-f', queue), ('shell', 'rm', '-f', remote)]:
                try: run(*words)
                except Exception as error: errors.append(str(error))
        result['cleanup_errors'] = errors
        if errors: result['status'] = 'failed'
        if out.exists(): (out/'batch-evidence.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        if errors and not active_failure: raise AssertionError('Owned fixture cleanup failed: '+str(errors))
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__': main()
