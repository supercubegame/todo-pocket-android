# R18 local review receipt (revised candidate)

## Scope

The CI route is a strict #8 `pull_request/synchronize` election whose only
approved direct parent is `0b64adf8c7f2b2c1eacbc423cbc0fda4cadb2219`; the
approved parent tree is `e60c8f642ce1031ec2444b315a4c1f676d4c1e26`. The source
checkout uses the PR head (`CANDIDATE`/`HEAD`), never the Actions merge SHA.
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
PYTHONPATH=tools python3 tests/test_r18_cross_day_host.py
PYTHONPATH=tools python3 tests/test_r18_device_adapter.py
PYTHONPATH=tools python3 tests/test_r18_pair_and_replay.py
PYTHONPATH=tools python3 tests/test_r18_end_to_end_host.py
PYTHONPATH=tools python3 tests/test_r17_split_dispatch.py
PYTHONPATH=tools python3 tests/test_r17_production_report.py
```

Observed: all listed tests passed. The end-to-end host test executes two
`collect_lane` calls with controlled executor/clock/sleep, writes raw command
and snapshot files, runs the independent two-lane report, and rejects a
changed raw clock value even after its metadata hash is updated.

## Real-device limitation

No `adb`, emulator, APK install, system clock mutation, timer, checkpoint
restore, CI launch, schedule, or external write was performed. The host test
must not be described as device cross-day acceptance. Actual Android R18
acceptance remains pending a same-build-run, fresh API 26/API 34 device window
with two distinct runner scopes and natural Asia/Shanghai midnight crossing.
