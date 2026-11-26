# Engine Reliability Audit and Repair Plan

Current continuation status,28Oct: stage10 canonical/emulator SHA
df9042ce41b1d3e8baf0df8fed6ca43120b9be6e6a40a7a6d64a0fe06b4f2bac.
173 host tests,14 clipboard/report ART,3 PhotoStore ART, pure policy54+101+9 pass.
Natural-idle camera/timer on stage10 and countdown cancel/restart on stage9 pass.
Latest evidence and remaining gates: `2026-10-28-copy-reliability.md`. Broad goal
active, score3/4; current physical phone/glasses validation remains uncompleted.

> **For agentic workers:** Use superpowers:executing-plans for implementation. Each behavioral repair requires an observed failing production-code regression, minimal correction and complete verification.

**Goal:** Audit all available engine dumps, repair evidenced reliability failures throughout photo-to-glasses processing, and assess against explicit criteria.

**Architecture:** Preserve the executable smali/Java-helper integration. Independent read-only audits cover dump history and camera/standby; the main agent owns implementation and device access. Keep observation, policy and action separate; never add blind repeated Send.

**Tech Stack:** Android accessibility, CameraX, Kotlin coroutines, Java helpers, apktool/smali, Python/JVM tests, Android emulator and Samsung SM-G780F.

**Spec:** User's active reliability goal and requested flows in `ENGINE.md`: upload recovery, correct app/tab, complete answer copying, Even delivery, standby/cancellation, 0.5x camera.

## Global Constraints

- Preserve user photos, chats, prompts, calibration and saved delays. Phone updates use install -r and SHA-256 comparison, never uninstall/data-clear.
- Production sources: `src/`, `app-smali/`. `app-java/` is read-only reference.
- No concurrent scenarios on one device; no uiautomator during live engine jobs.
- Only bounded state-based recovery; no unconfirmed-photo submission, ambiguous Send replay or older-answer delivery.
- Preserve the dirty checkout; no automatic commits, resets, clean, worktree migration or deletion of evidence.
- Retain the full active goal if coverage is incomplete; successful mocks are not perfect real-world reliability.

## Criteria and Evidence Scale

Score each dimension 0–4: 0 contradicted, 1 risk/unverified, 2 production regression only, 3 regression plus relevant integration, 4 representative fault matrix and repeated integration with no known P1/P2. These are evidence levels, not probabilities. The minimum critical score governs the overall assessment.

Dimensions: attachments; single submission/fresh complete answer; navigation/Even; cancellation/deadlines/standby; camera/lens lifecycle; actionable diagnostics/reproducible release; latency without skipped safety checks.

Completion requires every requested path and distinct observed failure accounted for, no open P1/P2, current scorecard with explicit gaps, full suite and representative fault/integration runs on the release. Improve low dimensions where safe work remains; never replace missing evidence with a higher score.

## Review Focus

1. Clipped/overlapping composer previews must not disappear/count twice.
2. A stale successful log must not satisfy a newly failed test.
3. Visible background nodes must not authorize foreground actions.
4. Cancel/destruction must release callbacks, camera bindings and wake locks.
5. Even Start/Continue is not alone proof of physical glasses output.

### Task 1: Classify diagnostic evidence

**Files:** all diagnostic logs/text/result JSON under `build/`, `ENGINE.md`; create `RELIABILITY-AUDIT-2026-10-23.md`.

- [x] Enumerate diagnostic files, deduplicate identical last-run snapshots, separate deliberate negative tests.
- [x] Map every distinct failure to current executable implementation and regression/integration evidence; record missing or stale evidence.

### Task 2: Attachment regression and correction

**Files:** create `test/test_provider_ui_runtime.py`; modify `ProviderUi.java`/`ProviderPolicy.java` only after a real-code red test.

**Interface:** preserve `ProviderUi.attachments(Finder, UiSnapshot, String, UiNode, Collection<String>): Finder.Attachments`.

- [x] Replay four-preview geometry from `phone-oct23-baseline/screen-fail.txt`, including the clipped 84px image; expect four independent attachments.
- [x] Ensure old message images, bare Delete, tiny controls, overlapping wrappers and foreign packages do not inflate the count.
- [x] Observe red, apply the smallest correction, run new tests and the complete suite.
- [x] Build a distinct candidate and verify emulator multi-photo/missing/stalled-upload paths before promotion.

### Task 3: Camera and standby

**Files:** FixZoom/ZoomCamera/ZoomPolicy, FixRecovery/lifecycle/autosend/native hooks and their runtime tests.

- [x] Trace release/cancellation and late callbacks against executable hooks.
- [x] Reproduce each concrete P1/P2 in an isolated runtime regression before its minimal correction.
- [x] Verify candidate emulator screen-off/countdown-cancel/capture/restart lifecycle; phone settings preserved (no phone actions while user away).
- [ ] Verify final candidate on the physical phone and actual glasses display; user deferred this and requested emulator-only work while away.

### Task 4: Release and completion audit

**Files:** scorecard report, ENGINE/PATCHES, canonical APK, new dated evidence directories.

- [x] Run full suite, pure Java policy tests and fresh independent review.
- [x] Exercise single/multiple photos, provider failure, delayed send, background, long generation, cancellation and standby without stale acceptance/duplicate actions.
- [x] Verify candidate/installed/canonical hashes, preserve old release and install only a passing candidate (latest emulator release).
- [x] Score each dimension from actual evidence and keep explicit physical/causal gaps in the current scorecard.
- [ ] Complete the full goal only when the full audit, including deferred physical/causal validation, is supported; improve low dimensions where meaningful safe work remains.

## Execution Ledger

Previous goal turn: progress — cold Share loss reproduced and fixed, 95 tests and phone/emulator delivery verified; release SHA abb64672c5b69ab963e2f59f5415c0ed6be2ac71d42190c32279426f47606746.

Ruling: execute locally within the user's existing source folder, preserving uncommitted work; independently audit disjoint domains read-only. A separate clean checkout would omit the authoritative modified executable sources.

Pre-flight: Task 2 preserves native attachment ABI consumed by Task 3/4. Shared-device tests are serialized; audit agents do not access devices or edit files.

Task 1: complete — 611 text diagnostics classified by independent read-only audit; byte-deduplication and stale-run provenance recorded in RELIABILITY-AUDIT-2026-10-23.md. Representative current logs inspected by main.

Task 2: implementation verified — clipped four-card fixture RED (3 instead of4) → GREEN; eight production ProviderUi scenarios. Candidate stage1 built650e741b…bdd09. Multi-photo integration remains open.

Task 3: in progress — suspended monitor/send/copy cases RED→GREEN, renewed generation preserved. Stage1 emulator long-thinking/delayed/background/stop-gap/sleep/cancel all pass. Service admission race RED→GREEN with executable getBusy replay; native ownership update is not yet in stage1. Two camera P2s remain.

Task 4: in progress —117 complete tests pass; source/candidate/released hashes distinguished; explicit scorecard lowest1/4(camera), not complete. Canonical/phone kept atabb646…6746.

Ruling: a collected old log after APK installation is not a new run — require a new native Start header plus terminal result and record failed preflight — cost if wrong: a timestamp-format change could require updating the diagnostic parser, never blind approval of a stale run.

Ruling: do not promote stage1 while camera lifecycle P2s and new native ownership integration remain open — preserve the verified phone release — cost: user receives these additional improvements only after the remaining checks.

Continuation: progress — five new camera regressions RED→GREEN, native startup unbind
moved behind owner validation, double bind failure contained at interactive UI with
bounded recovery. Two immediate-cancellation regressions RED→GREEN using the real
Kotlin cancellable suspension API; removed pending callbacks and inert late delivery.
Complete suite: 124 tests pass. Distinct stage2 APK build started; no phone promotion.

Ruling: validate Activity ownership inside the helper before its global unbind, and
remove the earlier native unbind — Java-only guarding would leave the replacement
camera detached before validation — cost if wrong: camera startup failure instead of
silently detaching another owner; emitted camera-I/O replay and SDK typecheck cover ABI.

Ruling: the old multi-photo script has fixed artifact names. Run it with an isolated
evidence ROOT under build for each case, keeping its ADB serial and behavior intact —
preserves historical logs without changing production or relaxing assertions — cost:
the wrapper command and candidate SHA must be recorded explicitly with results.

Stage2 built/signed/installed on emulator only: SHA7055d7c1265817b38e47777b4f745584fab7bbe254947f15e34d6be4ae351e99.
Fresh three-photo full delivery, missing-photo rejection and stalled-upload rejection
all passed at this SHA. Canonical remains ABB646. Complete suite now128; pure Java
54+101+9 checks pass. Natural-idle initial preflight FAILED (no new JPEG in5sec),
not classified as success. Separate repeat passed (Send25.873sec, total31.89sec).
Initial cause unproven; retained failure and later-state diagnostics. No promotion
or completion claim. Camera async futures, clipped4 integration, ART recovery Stop,
deep-idle/reconnect and final independent review remain open.

Stage2 countdown cancellation also passed: 0 Send, retained photo, screen asleep at
2.50sec, total32.39sec. Camera failure evidence gap reproduced RED→GREEN in the
test tool: retain startup log before clear and write failed result/diagnostics even
before the normal report. This does not explain or fix the original missing JPEG.

Turn verification: full suite129 passes in37.708sec, plus54+101+9 pure Java checks.
Camera score retained at1/4 because the initial stage2 capture-preflight failure is
unexplained, despite fixed regressions and successful repeat. No score averaging.
No active tool session remains; canonical and installed phone SHA bothABB646.

Next continuation: progress — reproduced the missing-JPEG preflight on stage2 again,
now with preserved startup logs. CameraX retries initialization for an expected
front camera missing from this AVD (back=emulated, front=none); initialization completes
after the script's fixed5sec wait, while the early shutter used to return silently.
Failure screenshot/power confirm an asleep display by the end of the failed capture.

Startup repair RED→GREEN in executable camera-boundary tests: retain one early shutter
request until binding is ready, expire at15sec, cancel on pause/destroy, and never
deliver twice. Publish matching camera AND ImageCapture when recovering. Four added
camera scenarios pass (24 zoom checks total); full suite/stage3 build in progress.

Ruling: keep the one early shutter only while the same camera screen remains focused;
cancel it on pause rather than taking an unexpected photo on return — repairs the
silent dropped tap without background capture — cost: a user who left the screen
must tap again; timeout is visible and no photo is sent without a completed capture.

Stage3 built/signed, emulator-only SHA5da1470f494bbab441f7857a2f351fae2e063c52da31d151e64f76c6e3e43368.
Full suite133 passed before build. First stage3 rapid preflight still FAILED; logs
proved the screen was asleep before tap (no native shutter event), not an APK crash.
Test wake-before-tap bug RED→GREEN; separately early native shutter was a real
silent-drop defect. Natural repeat on stage3 passed with screen awake before tap.

Ruling: measure standby timeline from completed JPEG detection, not the early tap —
the latter includes asynchronous camera startup and falsely flags valid natural idle
as screen retention — cost if wrong: up to polling interval (~0.2s) observation error;
Send latency still uses independent device photo/send timestamps, and sleep/Send gates
are unchanged. Retain the old failed result; rerun with a new label.

Immediate-shutter ART proof on stage3 (startup grace5sec ->0 only in test-process
sleep I/O): waiting13:10:01.260 -> bound13:10:04.923 -> delivered once13:10:05.051.
Capture wait4.72sec, observed sleep8.83sec after JPEG detection, oneSend25.924sec
after photo, full Even mock delivery35.66sec. New run has no errors. Prior mislabeled
timeline failure preserved. Camera score now2/4, not full hardware certification.
Next: async zoom futures, clipped4 integration, ART recovery Stop/reconnect, final
independent review and physical candidate release verification.

Turn verification: complete suite135 passed in43.501sec, including a complete
fake-Android delayed-photo timeline regression. Source APK stage3 unchanged after
build; subsequent changes are diagnostic scripts/tests/docs only. Canonical ABB646
preserved, no phone installation. All tool sessions from this turn completed.

Next continuation: progress — native CameraX ZoomControl confirms an asynchronous
failure path (inactive camera / superseded value) returned as ListenableFuture, not
thrown from setZoomRatio. Real helper regressions reproduced false2x and false0.5x
after deferred rejection; additional shutter test reproduced capturing before zoom
confirmation. Implemented epoch/camera/owner-scoped future observation, last confirmed
zoom, one bounded restoration attempt, weak UI refresh and release cancellation.
Background failure preserves intent without reopening the camera. Persistent failure
is not highlighted as success. A further RED→GREEN ensures rejected requested crop
cancels the pending photo instead of silently shooting with the restored crop.
Full verification/build/integration pending; phone and canonical remain unchanged.

Ruling: wait for zoom confirmation before releasing a queued shutter; on rejection
cancel that shutter and notify the user — taking a photo with a different zoom than
requested is not a successful recovery — cost: the user must tap again after recovery.

Full suite143 passed; stage4 built/signed SHA37c8d0f7714a837b57466f1832a0b1bea16a433f03995ba513e7ffb4337ab6c6.
Stage4 early-shutter/natural-idle integration passed: capture wait4.69sec, sleep8.05sec,
oneSend26.319sec after photo, complete Even mock delivery36.00sec. No phone install.

Clipped4 ART RED→GREEN: separate -ClippedCarousel test build with native clipped first
image46x200px, shared card/remove controls and three full images. Actual installed
original mock backed up to build/clipped-carousel-mock/before-mock.apk. Baseline ABB646
fresh4-photo run stopped before Send with missing-attachment error; stage4 fresh run
recognized4 and delivered exactly one Send/full answer to Even mock in11.7sec
(engine5.849sec). Geometry and hashes verified from actual mock/engine logs. Old
baseline evidence preserved under build/reliability-clipped4-baseline/build, passing
candidate under build/reliability-clipped4-stage4/build. Original mock restored.

One final read-only whole-workset reviewer dispatched per requesting-code-review:
Fermat agent01a168f3-2bf6-71b0-addf-2ef3f6e06052. No devices/edits/build scripts allowed.
Review source helpers/native hooks against complete plan/Review Focus, not just zoom.
Integration continues independently; reviewer status must be observed via its live
handle before treating it as stopped or dispatching anyone else. Eight stage4 wait
scenarios running sequentially on emulator; never run another emulator scenario
until that command completes (current exec session recorded in tool output).

Final review returned two P1 and three P2. Reviewer supplied exact in-memory probes,
then was closed; this is the one final fix pass, not another review loop.
1. P1 one attachment/two shifted image wrappers: RED2 -> GREEN1, canonical Remove
   identity deduplication; distinct overlapping cards and shared-parent photos stay2.
2. P1 visible background provider authorized gesture/Copy and Send confirmation:
   five RED regressions -> GREEN. Separate foreground-window ownership from visible
   nodes; gate Send/Attach/New Chat, confirmation, monitor readiness and copy navigation.
   Complete suite after this finding:151 passed in54.875sec.
3. P2 activation after bounded resume retries left shutter permanently blocked:
   two RED -> GREEN. Each fresh focused shutter can request one zoom confirmation;
   no automatic retry loop, same15sec shutter deadline; failed request cancels visibly.
4. P2 synchronous lens rollback fired queued photo at restored wrong crop: RED ->
   GREEN. Cancel/notify before publishing rollback, stale success cannot revive it.
5. P2 explicit-error diagnostic could PASS after100sec without terminal failure:
   incomplete/missing-total RED -> GREEN; now require fresh native Start, terminal
   outcome and following cleanup total. Four complete fake-I/O harness cases pass.
   Known old stage4 explicit-error run actually terminated; no retroactive false
   failure claim for that artifact. Source tests/build/final integration follow.

Ruling: visibility is diagnostic data, not permission to act on the foreground —
cost: transient unknown window waits instead of guessing a coordinate. Retain a
cancellable hidden wait rather than reopening the provider or repeating Send.
Ruling: one explicit shutter can reconfirm late camera activation, but cannot release
a photo after a requested lens was rejected — cost: user taps again after restoration.

Review dispositions: immediate cancellation during cancellable capture was tested
and not reproduced; destroyed/finishing owners and released futures are guarded.
Competing still-live MainActivity owners not demonstrated (singleTask manifest), so
no speculative global-owner redesign. Uninterruptible main-thread Binder is not
modeled by coroutine deadlines; retain as platform limitation, not a fixed hang.
Automatic countdown replay after process death is not claimed or added: test photo
preservation/manual recovery, never ambiguous Send replay. S23 Ultra/hardware faults
not available cannot be certified from mocks. app-java remains non-executable reference.

ART offline Stop harness passed on stage4: starts2/stops2,0Send, photo preserved,
Stop110/125ms, original Wi-Fi/data/preferences/a11y restored; actual result and installed
hash saved under build/offline-stop/reliability-stage4-offline-stop/. This is native
network cancellation/new-run admission, not proof of an enlarged raw recovery gap.
All eight wait scenarios passed on current DeepSeek fixture/stage4; final candidate
must rerun representative changed paths. Stage4 is NOT promotable after review.

Final fix pass: all158 tests pass in57.326sec; pure54+101+9 checks pass against the
same compiled helpers. Initial pure-Java invocation failed due unquoted PowerShell
-D argument; corrected quoting, all three actual Java mains then exited0. Not a
production failure. Stage5 built/signature verified, installed emulator-only SHA
5fcc1271d55e00a3891d29fd20fe6a87abb9d40f84b2f7940191e7ac4e2b27c1.
Canonical ABB646 preserved. Eight wait scenarios running serially; seven already
passed. Phone disappeared from ADB before installation; human asked to reconnect.
No new reviewer or speculative production redesign is being started.

Human status/wait request: answer findings/tests, then wait for ADB. Eight stage5 wait
scenarios now pass; clipped4 also passed with four attachments/oneSend/fullEven mock
(12.9sec overall,6.9sec engine), missing2+historical-photo rejected without Send.
Already-running emulator-only batch session33874 continues stalled/single/Stop/
restart/natural/cancel serially; no phone changes or new production edits. USB
monitor heartbeat requested, no automatic phone install. Preserve active goal.

Next goal continuation: previous turn classified progress (five review findings
fixed,158 green tests,new signed APK and new integration evidence). Live handle
33874 re-polled, still running: stalled upload passed, timeout60032ms, noSend;
single-photo cleanup is next. ADB currently contains emulator only. Respect human
request to wait for phone connection; no phone install on automatic continuation.

Additional observed results from existing batch: single-photo stage5 full delivery
passed (9.6sec overall,7.584sec engine). Offline Stop109/125ms,2starts/2cleanups,
0Send,preserved photo,cleanup_errors[]. Restart force-stop during visible19sec
countdown: PID29135->29324, preserved JPEG, no automaticSend/newrun for25sec after
rebind, explicit manual resume exactly1Send/full Even mock, engine6.125sec,
cleanup_errors[]. Main inspected actual countdown screenshot and power snapshot:
Wake Locks:size=0 after restart. Force-stop is not all OS low-memory-kill variants.

Existing batch33874 completed exit0. Stage5 natural idle: actual JPEG, screen asleep
10.03sec,oneSend25.330sec after photo,total30.64sec. Countdown cancel:0Send,photo
retained,screen asleep1.11sec,total32.56sec. Both result errors empty and same5FCC hash.
All source/emulator gates in this batch completed; physical lens/resume/full-flow
verification and release promotion remain unproven. User explicitly asked to wait
for ADB; heartbeat samsung-adb active, notification on meaningful connection only.
No phone mutations or new production work while waiting. Canonical staysABB646.

Phone wait ended: authoritative adb devices now PHONE_SERIAL device; screen unlocked,
USB powered,battery23,proximityfalse,queueempty. Heartbeat samsung-adb PAUSED after
connection notification. Prior requested installation resumed after preflight;
no new permission scope inferred. Actual old phone APK pulled to
build/repair-oct14/phone-reliability-stage5-backup/before.apk, hashABB646. Install-r
stage5 succeeded; read-back hash5FCC. Canonical not yet promoted.
Physical normal0.5x: CameraID0->2, UI0.5selected, camera connected for G2Snap.
Fresh single FULL passed26.1sec, oneSend, freshCopy171->170, EvenSave/Start. Actual
current_run+SHA proof under phone-reliability-stage5-full. Four-image real provider
fixture running serially via guarded test-phone-batch.py, reusing empty-queue/fresh
run driver, copying/deleting only unique test-owned files. No uiautomator duringjob.

Four-photo physical run PASSED33.536sec, oneSend, freshCopy986->982 via actual
vertical gesture fallback4moves, Even correctly End/Back/New from old running
script and Save/Start new answer. batch-evidence passed/current_run/SHA5FCC/
cleanup_errors[], queueempty. Content covers Russian,biology,physics.
Physical camera2x confirmed CameraID0/zoom2.0, Home/resume kept2x/livepreview,
then0.5x CameraID2/zoom1.0. Actual screenshots inspected; zoom-only/collection
evidence not mislabelled as freshFULL. Human asked to verify visible glasses text
“Русский язык. Упражнение214”; pending, don't close this proof gap with appStart.
Final full suite re-run158/158 in56.079sec; no production changes afterstage5build.

Ruling: Git now resolves normally (main,primarycheckout), but this task requests
local APK/source delivery, not mixing the user's numerous existing modifications
into a merge/PR/commit — keep source/history in place, no Git mutation or cleanup —
cost if wrong: no standalone task commit; the full source and audit remain local.
Finishing-a-development-branch verification used; no separate feature branch to
integrate and no authorized remote publication. Physical display proof/release
promotion remain the only concrete pending gates; minimum evidence score now3/4.

Human answered “потом” to the final physical-glasses display question. Defer this
verification and pause the goal pending the human's confirmation; do not repeat
prompts, rerun Send or claim actual display proof. Phone already has stage5/SHA5FCC;
canonical universal staysABB646, its replacement/promotion is still pending.
All test/device sessions completed, no new production changes or review requested.
