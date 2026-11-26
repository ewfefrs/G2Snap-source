"""One bounded background/resume exercise within an explicitly running owned phone fixture.

Never sends/copies/deletes data. Requires a new generating run and exactly the
driver-owned fixture queue before Home; restores the observed provider launcher.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ADB = Path(os.environ['LOCALAPPDATA'])/'Android/Sdk/platform-tools/adb.exe'
APP = 'io.github.ewfefrs.g2snap'
START = re.compile(r'^\d{2}:\d{2}:\d{2}\.\d{3}\s+Старт:.*$', re.M)
sys.stdout.reconfigure(encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', required=True)
    parser.add_argument('--prior-log', type=Path, required=True)
    parser.add_argument('--component', required=True)
    parser.add_argument('--after-epoch', required=True, type=float)
    args = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', args.label)
    assert re.fullmatch(r'com\.openai\.chatgpt/[A-Za-z0-9_.$]+', args.component)
    out = ROOT/'build/repair-oct14'/args.label
    assert out.is_dir(), 'Owned fixture driver must already have created its evidence directory'
    prior = START.search(args.prior_log.read_text(encoding='utf-8'))
    assert prior is not None, 'Prior run identity missing'
    result = {'status': 'failed', 'prior_start': prior[0], 'after_epoch': args.after_epoch,
              'home_sent': False, 'resumed': False}

    def adb(*words):
        run = subprocess.run([str(ADB), '-s', 'PHONE_SERIAL', *words], check=True,
                             capture_output=True, timeout=10)
        return run.stdout.decode('utf-8', errors='replace')

    def log():
        return adb('exec-out', 'run-as', APP, 'cat', 'files/diag/last-run.log')

    def live():
        stream = adb('logcat', '-d', '-v', 'epoch', '-s', 'G2Snap')
        rows = []
        for line in stream.splitlines():
            found = re.match(r'^\s*(\d+\.\d+)\s+.*?\bG2Snap\s*:\s*(.*)$', line)
            if found and float(found[1]) >= args.after_epoch:
                rows.append((float(found[1]), found[2]))
        starts = [index for index, row in enumerate(rows) if row[1].startswith('Старт:')]
        if not starts: return None, ''
        index = starts[-1]
        return rows[index][0], '\n'.join(row[1] for row in rows[index:])

    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            current, progress = live()
            if current is not None:
                if 'Итого' in progress or 'Копирую ответ' in progress:
                    raise AssertionError('Own generation phase already ended; background case not exercised')
                states = re.findall(r'Состояние ответа: ([A-Z_]+)', progress)
                if states and states[-1] == 'GENERATING':
                    result['current_start_epoch'] = current
                    result['current_start'] = progress.splitlines()[0]
                    break
            time.sleep(.2)
        else:
            raise AssertionError('No fresh generating run; no phone navigation performed')
        queue = adb('shell', 'run-as', APP, 'ls', 'files/photos').split()
        assert len(queue) == 1 and re.fullmatch(r'G2_REPAIR_OCT14_\d+\.jpg', queue[0]), 'Queue is not exclusively the owned driver fixture'
        result['owned_fixture'] = queue[0]
        (out/'before-background.log').write_text(progress, encoding='utf-8')
        adb('shell', 'input', 'keyevent', 'KEYCODE_HOME')
        result['home_sent'] = True
        time.sleep(3)
        hidden_start, hidden = live()
        (out/'while-background.log').write_text(hidden, encoding='utf-8')
        focus = adb('shell', 'dumpsys', 'window')
        current_focus = next((line for line in focus.splitlines() if 'mCurrentFocus=' in line), '')
        result['hidden_focus'] = current_focus
        assert hidden_start == result['current_start_epoch'], 'Run changed during controlled exercise'
        assert 'APP_HIDDEN' in hidden, 'Hidden-provider state not observed'
        assert 'Копирую ответ' not in hidden and 'Итого' not in hidden, 'Run advanced during hidden-provider exercise'
        assert current_focus and 'com.openai.chatgpt/' not in current_focus, 'Provider was relaunched while hidden'
        adb('shell', 'am', 'start', '-W', '-n', args.component)
        result['resumed'] = True
        result['status'] = 'passed'
    except Exception as failure:
        result['error'] = str(failure)
        raise
    finally:
        if result['home_sent'] and not result['resumed']:
            try:
                adb('shell', 'am', 'start', '-W', '-n', args.component)
                result['resumed'] = True
            except Exception as failure:
                result['restore_error'] = str(failure)
        (out/'background-evidence.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__': main()
