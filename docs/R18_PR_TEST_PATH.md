# R18 PR test path — exact #28-parent future-window candidate

This is a complete local **REVIEW ONLY** candidate patch for a possible
future window. Its exact published #28 parent is commit
`fa0a01c39fd2aacca8d82adc60efae7a3ec30af1` with tree
`ac1ab6879675e80f1cc82494c03dc05ef4a0c796`. It adds no permanent cron and has
not pushed, scheduled, or triggered CI. The actual parent object is unavailable
locally; positive admission uses a temporary parent-header fixture and is
labelled as such. Published #28 source/results are untouched.

## Files in this candidate

```text
.github/workflows/r5-ci.yml       # synchronize-only R18 API26/API34 jobs
tools/r5_ci.py                    # r18-device / r18-report dispatch
 tools/r18_device_adapter.py      # real collect_lane + collect CLI
 tools/r18_cross_day_host.py      # independent report + report CLI
tests/test_r18_cross_day_host.py
tests/test_r18_device_adapter.py
tests/test_r18_pair_and_replay.py
tests/test_r18_end_to_end_host.py
docs/R18_CROSS_BUSINESS_DAY_CONTRACT.md
docs/R18_LOCAL_REVIEW.md
docs/R18_PR_TEST_PATH.md
```

The leading spaces above are typographical only; repository paths have no
sandbox or absolute-path dependency. Portable pair fixtures are the default;
an actual eligible pair archive may be selected explicitly with
`R18_PAIR_FIXTURE=/path/to/pair.zip` and is never required by production CLI code.

## Exact single-build route

The existing `r5-ci` build still creates one immutable pair once. R18 reuses
its original `device` API26/API34 matrix and `report` job rather than adding a
second device matrix. The host election selects R18 only on:

```text
github.event_name == pull_request
github.event.action == synchronize
github.event.pull_request.head.repo.full_name == github.repository
github.run_attempt == 1
```

The repository check excludes fork PRs; the synchronize event is the direct
child update selected for the window. No new workflow schedule is added. An
external operator chooses the one natural window by sending one PR synchronize
update at the appropriate time. When R18 is elected, the original host
business step, import-control jobs, legacy device replay, and diagnostics are
skipped; the reused device entry
switches to `r18-device`, and the reused report job invokes the standalone
`r18_cross_day_host.py report` CLI. The R18 device command does not call old
picker, ledger, import, photo, R15, R16, or R17 business phases. In every other
mode the original route and its strict acceptance/package gate remain intact.

The API matrix is exactly `[26, 34]`, with exactly one build, two reused
device jobs, and one trusted report job in R18 mode. Each lane receives the same downloaded
pair and uses a distinct runner-scope ID. Each lane performs one install and
one installed-byte readback per pair member through `collect_lane`; no retry or
second installation is permitted. The pair build SHA/tree/**run** must equal
the execution identity, so the old #27 pair cannot be relabeled as another run.

## Admission and historical boundary

The gate admits only `pull_request/synchronize` PR #8 from the in-repository
`feat/v13-r5-gate` head, with `before` exactly the published parent commit and
with the checked-out parent tree exactly the published tree. An unknown
qualifying parent follows the established REQUIRED admission path and is
refused by `plan` before it can write a mode or allocate build/device jobs;
unrelated repositories/events remain OUTSIDE, including the legitimate R14
transition. Manual dispatch and run attempts greater than 1 are rejected by the
gate.
Host admission is repeated by the required report job before job-result checks,
so the R18 HOST/BUILD/DEVICE success and CONTROL/COMPARISON skipped contract is
bound to the same parent. The candidate keeps one build and the existing
fail-fast-false API26/API34 matrix.

The prior #28 failed result is historical and is not relabelled. The #27 pair
records in this document are retained only as historical fixture/provenance;
no local fixture is claimed as #28 device acceptance. A future #69/#70/#71
six-lane retry would need a separately reviewed rebase if PR #28 advances; this
candidate deliberately leaves that batch unchanged.

## CLI surface

One real lane, from any caller-selected paths:

```text
PYTHONPATH=tools python3 tools/r18_device_adapter.py collect \
  --root r18-evidence \
  --pair-dir r5-pair \
  --execution-identity r18-identity.json \
  --api "$TEST_API" \
  --serial "$ADB_SERIAL" \
  --runner-scope-id "$RUNNER_SCOPE_ID" \
  --wait
```

Independent report over the two retained lane directories:

```text
PYTHONPATH=tools python3 tools/r18_cross_day_host.py report \
  --campaign r18-campaign.json \
  --lane-26 r18-lanes/api26 \
  --lane-34 r18-lanes/api34 \
  --output r18-report.json
```

The existing `r5-ci.py` dispatcher exposes the equivalent `r18-device`
entry for the emulator job. The report job uses the standalone report CLI
against the downloaded roots `r18-lanes/api26/lane.json` and
`r18-lanes/api34/lane.json`; all paths are arguments or environment variables,
with no hardcoded sandbox paths.

## Actual lane order and risk controls

The live adapter uses the #27 source UI/Wire helpers rather than SQL seeding:

```text
fresh lane/install/readback
  -> _create_case_activity("R18Activity")
  -> _add_text target (ordinal 1)
  -> _add_text neighbor (ordinal 2)
  -> _open_activity("R18Activity") + _choose_note(2, "R18Neighbor", neighbor_id)
  -> edit/save a non-empty R18NeighborDraft
  -> baseline stopped read-only copy
  -> _open_activity("R18Activity") + _choose_note(1, "R18Note", target_id)
  -> explicit target draft save
  -> before_save/saved clocks
  -> one pre-midnight force-stop + pidof absence
  -> pre-midnight stopped snapshot
  -> natural bounded wait recomputed after the stopped snapshot, with no launch
  -> raw stopped D+1 prelaunch probe (device + both host bracket endpoints)
  -> one post-midnight launch receipt whose host_utc_before is D+1
  -> after-launch clock sample
  -> visible navigation from the existing live surface + one note selection
  -> explicit recovery UI
  -> distinct final force-stop + pidof absence
  -> final stopped read-only copy
```

The prior `explicit_recover` activity bug is fixed: recovery no longer calls
`_open_activity`/`_activity_list` (either would issue another `am start`). The
adapter navigates from the cold-launched visible surface, selects the target
note once, records the after-launch clock before UI recovery, and uses the
inherited real `tap`/XML path for recovery.
The baseline/saved/final returns retain parsed `state`; note ownership is
looked up from `baseline["state"]`. The neighbor raw draft must be >32 bytes,
parse as present, and contain `R18NeighborDraft`.

The cross-day stop and final quiesce are separate receipts:

- `cold-reopen-force-stop` occurs before midnight and is the only stop used for
  the cross-day proof;
- `cold-reopen-launch` occurs only after the natural boundary;
- recovery UI is observed while live;
- `final-quiesce-stop` then confirms PID absence before the final DB/draft copy,
  so no hot SQLite copy is called a stopped snapshot.

`wait=True` only sleeps when the measured saved sample is already inside the
natural 900-second Asia/Shanghai window. It never changes time, restores a
checkpoint, schedules a timer, or launches during the wait. A missed window is
`NOT_EXECUTED/WINDOW_MISSED_NO_AUTO_RERUN`.

## Independent report boundary

`r18_cross_day_host` rechecks raw stdout/stderr bytes, receipt hashes,
return-code/attempt, serial, runner scope, run identity, clock order and
snapshot SQLite integrity. It reparses date/uptime/boot from retained raw
clock bytes and compares those values to event metadata. Updating a metadata
hash after changing the raw clock value cannot preserve stale event fields.
It requires explicit save evidence, non-empty neighbor evidence, the split
stop/launch order, final quiesce, and unchanged canonical SQLite/neighbor/target
bytes.

## Full-file blockers and unresolved device claims

The complete candidate was audited for these blockers:

1. **No actual device result here.** This environment has no usable `adb`,
   emulator, or Android SDK execution. The host integration uses controlled
   executor/clock/sleep only and must not be called device cross-day acceptance.
2. **Natural timing remains external.** The workflow does not add a cron. A
   synchronize update must be externally selected inside the final window;
   otherwise the lane intentionally returns NOT_EXECUTED.
3. **The original graph is mode-switched, not duplicated.** R18 uses the
   original two-device matrix and report job. Legacy business phases are
   skipped only in R18; all other modes retain the original graph and strict
   checked-preview package gate.
4. **Runner identity is supplied by workflow scope.** Real collection requires
   the matrix-specific `RUNNER_SCOPE_ID`; same adb serial across API lanes is
   allowed only with different scope IDs and different boot IDs.
5. **#27 APK bytes are format-only in this host run.** The archive is checked
   for exact pair manifest, package, size and SHA-256. It is not installed and
   cannot satisfy a new execution identity.

These are explicit limitations, not hidden PASS claims.

## #27 source and pair records

```text
source tree: e60c8f642ce1031ec2444b315a4c1f676d4c1e26
build SHA:   0b64adf8c7f2b2c1eacbc423cbc0fda4cadb2219
build run:   48692152539 / attempt 1
SQL SHA:     c2070cbfc97c1a93e9f9677964ae0ad5b9487a6e5c1d9fd888d7989c8ec147a3
```

## Verification receipt

Passed locally without device/CI writes:

```text
R18_HOST ... PASS
R18_ADAPTER ... PASS
R18_PAIR ... PASS
R18_E2E ... raw_replay=1 independent_report=1 neighbor_nonempty=1 stop_before_midnight=1 launch_after_midnight=1 stale_clock_rejected=1 PASS
R17_SPLIT_DISPATCH_TESTS passed=5 failed=0
R17_PRODUCTION_REPORT_TESTS passed=10 failed=0
```

No scheduled run, push, or CI trigger was performed.
