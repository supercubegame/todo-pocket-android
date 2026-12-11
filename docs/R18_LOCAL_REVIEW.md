# R18 local review receipt — future-window candidate

> **REVIEW ONLY.** This candidate is not an authorized current-window run. It
> does not overwrite published #28 source or relabel #28's failed results.
> No timing has been selected, no CI was launched, and no external write was
> performed.

## Scope

The CI route is a strict #8 `pull_request/synchronize` election whose only
approved direct parent is the exact published #28 commit
`fa0a01c39fd2aacca8d82adc60efae7a3ec30af1`; its required parent tree is
`ac1ab6879675e80f1cc82494c03dc05ef4a0c796`. Scope and admission fail closed for unknown qualifying parents, wrong trees,
attempts after 1, manual dispatch, and other parent transitions; the explicit
R14 transition remains OUTSIDE. The source checkout uses the PR head (`CANDIDATE`/`HEAD`),
never the Actions merge SHA. The emulator action uses one simple command,
`python3 tools/r5_ci.py "$R5_DEVICE_ROUTE"`; R18 alone selects
`r18-device`, while every existing non-R18 route selects `device`.
R18 reuses the original `device` matrix and `report` job: one build, API26 +
API34, and one standalone trusted file-backed summary; legacy business steps
are skipped only in R18 mode.

This independent candidate extends the R18 adapter instead of claiming a host
recorder test is Android acceptance. Portable pair fixtures are parsed by default; an actual eligible pair archive
is parsed only when explicitly supplied through `R18_PAIR_FIXTURE`, and no APK
is installed by these host tests.

## Revised lane lifecycle

`collect_lane` now runs one linear sequence through `RecordedWire`:

```text
explicit target draft save
  -> one force-stop
  -> repeated pidof until process absent
  -> pre-midnight stopped snapshot (DB + all draft bytes)
  -> natural bounded wait with no launch
  -> one post-midnight launch
  -> explicit target recovery
  -> post-midnight read-only snapshot
```

The stopped snapshot return includes `state`; ownership and draft-slot
identities are derived from `baseline["state"]`. A real non-empty neighbor
note draft is created and saved via the product editor before baseline. Its raw
bytes, parsed slot identity and `R18NeighborDraft` text are required, then its
bytes must match after reopen. There is no second post-recovery force-stop.

`RecordedWire` exposes `adb`, `shell`, and `clock_event`, so lifecycle commands
remain on the same serial, recorder, raw receipt directory and clock seam.
Injected executor/wall-clock/monotonic-clock/sleep parameters are test-only
seams; production defaults use subprocess, real clocks and `time.sleep`.

## Exact #28 baseline and fixture boundary

The exact published parent commit/tree above is the only proposed future
window base. The actual commit object is unavailable in this local checkout;
the positive admission test therefore creates a temporary local child commit
whose parent header names `fa0a01c39fd2aacca8d82adc60efae7a3ec30af1` and uses a
fixture shim to assert the required tree. That test is explicitly labelled a
fixture, not a fetched-object or published-result claim. Wrong-tree, unknown-
head, attempt-2, and manual-dispatch controls are negative tests.

The retained #27 pair and historical outcomes below remain historical only.
They are not rewritten or promoted to #28 execution evidence. Any proposed
future #69/#70/#71 six-lane batch would require a separate rebase if the
retry advances PR #28; this candidate does not change that batch.

## Provenance and independent report

The pair build source, tree **and run** must equal the collection execution
identity. Same SHA/tree with a different build/execution run is rejected as
`PAIR_BUILD_RUN_NOT_SAME_EXECUTION`; an old explicitly supplied pair run cannot
be relabeled. The report accepts the real R5 nested `files.*.sha256` pair shape
and compact host fixtures.

The independent replay re-reads every retained stdout/stderr byte, checks
receipt hashes and order, validates the split stop/launch order, verifies
read-only SQLite integrity, and recomputes each clock event's date/uptime/boot
fields from the retained raw probe bytes. Updating a metadata hash while
leaving stale numeric clock fields is rejected.

## Local verification

```text
R18_WIRING ... runner_single_command=1 original_parse_error=1 route_matrix=7 rc_stderr=1 exact_parent_fixture=1 wrong_tree=1 unknown_head=1 PASS
R18_HOST ... PASS
R18_ADAPTER ... PASS
R18_PAIR ... historical_execution_rejected=1 PASS
R18_E2E ... raw_replay=1 independent_report=1 stale_clock_rejected=1 PASS
R17_SPLIT_DISPATCH_TESTS passed=5 failed=0
R17_PRODUCTION_REPORT_TESTS passed=10 failed=0
R5 control-gate host fixture: PASS (unknown parent fails closed; historical routes retained)
```

The wiring test invokes the old runner first line exactly as the pinned action
uses `/usr/bin/sh -c`, observes the original `end of file unexpected
(expecting "fi")`, checks the stray `fi`, then runs a controlled repository
script once for all seven existing modes while preserving rc and stderr. The
positive exact-parent admission is a temporary local fixture because the
published parent object is unavailable; it is not device or published-result
evidence. The end-to-end host test executes two
`collect_lane` calls with controlled executor/clock/sleep, writes raw command
and snapshot files, runs the independent two-lane report, and rejects a
changed raw clock value even after its metadata hash is updated.

## Real-device limitation

No `adb`, emulator, APK install, system clock mutation, timer, checkpoint
restore, CI launch, schedule, or external write was performed. The host test
must not be described as device cross-day acceptance. Actual Android R18
acceptance remains pending a same-build-run, fresh API 26/API 34 device window
with two distinct runner scopes and natural Asia/Shanghai midnight crossing.
