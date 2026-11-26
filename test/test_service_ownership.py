"""Replay the executable service admission gate, including cancelling-but-unfinished jobs.

This narrow register interpreter is not ART. Unknown instructions fail closed;
the APK integration matrix remains the gate for actual Android execution.
"""
from pathlib import Path
import re
import unittest

ROOT=Path(__file__).resolve().parents[1]
SERVICE=ROOT/'app-smali/smali_classes4/io/github/ewfefrs/g2snap/automation/SnapService.smali'


def busy(job,calibrating=False):
    source=SERVICE.read_text(encoding='utf-8')
    method=re.search(r'^\.method public final getBusy\(\)Z.*?^\.end method',source,re.M|re.S)[0]
    lines=[line.strip() for line in method.splitlines() if line.strip() and not line.strip().startswith(('.','#'))]
    labels={line:i for i,line in enumerate(lines) if line.startswith(':')}
    regs={'p0':{'job':job,'calibrator':object() if calibrating else None}}
    pc=0;result=None
    for _ in range(100):
        line=lines[pc];pc+=1
        if line.startswith(':') or line=='nop':continue
        m=re.fullmatch(r'iget-object (\w+), (\w+), .*->([^:]+):.*',line)
        if m:regs[m[1]]=regs[m[2]][m[3]];continue
        m=re.fullmatch(r'const/(?:4|16) (\w+), (0x[0-9a-f]+)',line)
        if m:regs[m[1]]=int(m[2],16);continue
        m=re.fullmatch(r'move(?:-result)? (\w+)(?:, (\w+))?',line)
        if m:regs[m[1]]=regs[m[2]] if m[2] else result;continue
        m=re.fullmatch(r'invoke-interface \{(\w+)\}, Lkotlinx/coroutines/Job;->(isActive|isCompleted)\(\)Z',line)
        if m:result=regs[m[1]][m[2]];continue
        m=re.fullmatch(r'if-(eqz|nez) (\w+), (:\w+)',line)
        if m:
            if (not regs[m[2]])==(m[1]=='eqz'):pc=labels[m[3]]
            continue
        m=re.fullmatch(r'if-(eq|ne) (\w+), (\w+), (:\w+)',line)
        if m:
            if (regs[m[2]]==regs[m[3]])==(m[1]=='eq'):pc=labels[m[4]]
            continue
        m=re.fullmatch(r'goto (:\w+)',line)
        if m:pc=labels[m[1]];continue
        m=re.fullmatch(r'return (\w+)',line)
        if m:return bool(regs[m[1]])
        raise AssertionError('Unhandled service gate instruction: '+line)
    raise AssertionError('Admission gate did not terminate')


class ServiceOwnershipTest(unittest.TestCase):
    def test_cancelling_run_stays_busy_until_cleanup_completes(self):
        self.assertTrue(busy({'isActive':False,'isCompleted':False}))

    def test_active_run_blocks_a_replacement(self):
        self.assertTrue(busy({'isActive':True,'isCompleted':False}))

    def test_completed_run_releases_ownership(self):
        self.assertFalse(busy({'isActive':False,'isCompleted':True}))

    def test_no_run_is_idle_unless_calibration_owns_service(self):
        self.assertFalse(busy(None))
        self.assertTrue(busy(None,True))

    def test_calibration_stays_exclusive_after_run_completion(self):
        self.assertTrue(busy({'isActive':False,'isCompleted':True},True))


if __name__=='__main__':unittest.main()
