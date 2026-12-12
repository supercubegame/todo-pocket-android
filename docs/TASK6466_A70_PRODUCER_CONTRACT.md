# Task6466 producer contract for a70

This contract is the producer/consumer boundary only. The Task6466 producer
owns pair sealing, device identity checks, runner command construction, and
per-lane evidence. **a70 owns combined reporting and measurement validation**;
this producer does not edit or infer those outputs.

## Producer invocation

The producer performs one build before any device installation:

```text
gradle --no-daemon --console=plain -PpocketTask6466Runner=true \
  assembleDebug assembleDebugAndroidTest
```

It removes stale `*.apk` files from the two root APK role directories, then
requires exactly one newly discovered file in each directory. APK names are
not assumed. The resulting app/test pair is hashed once and shared by all
four jobs.

Four distinct serials are supplied explicitly, one per lane:

```text
--serial task64-api26=<serial> \
--serial task64-api34=<serial> \
--serial task66-api26=<serial> \
--serial task66-api34=<serial>
```

The producer rejects missing, duplicate, or reused serials. It verifies each
serial with `get-state`, `ro.build.version.sdk`, `ro.hardware`, and
`ro.kernel.qemu=1`; reported API must match the lane. No `emulator-api26` or
`emulator-api34` convention is used.

## Output boundary

The campaign output contains:

- `pair.json`: schema 2, one common pair with source commit/tree, nonce,
  exact discovered relative paths, SHA-256 values, and the four lane/serial
  assignments;
- `lanes/<lane>/lane.json`: one report per lane;
- `lanes/<lane>/runner.raw.txt`: raw runner output per lane;
- `lanes.json`: array of exactly four lane reports.

Each lane report includes:

```json
{
  "schema": 2,
  "lane": "task64-api26",
  "suite": "task64",
  "api": 26,
  "serial": "caller-supplied-serial",
  "pair_nonce": "32 lowercase hex",
  "source_commit": "40 lowercase hex",
  "source_tree": "40 lowercase hex",
  "run_id": "numeric run",
  "run_attempt": "positive attempt",
  "fixture": "task66 fixture or empty for task64",
  "serial_scope": "local-runner-instance",
  "app_sha256": "64 lowercase hex",
  "android_test_sha256": "64 lowercase hex",
  "device": {
    "serial": "caller-supplied-serial",
    "api": "26",
    "hardware": "ranchu",
    "qemu": "1"
  },
  "status": "PASS|FAIL",
  "command": ["adb", "-s", "...", "shell", "am", "instrument", "..."],
  "raw_evidence": "lanes/task64-api26/runner.raw.txt",
  "raw_sha256": "64 lowercase hex",
  "installed_readback": {
    "app": {"package": "com.supercubegame.pockettodo.v12.preview", "remote_path": "pm path result", "path": "lanes/task64-api26/installed/app.apk", "sha256": "64 lowercase hex"},
    "android_test": {"package": "com.supercubegame.pockettodo.v12.preview.test", "remote_path": "pm path result", "path": "lanes/task64-api26/installed/android-test.apk", "sha256": "64 lowercase hex"}
  },
  "installed_sha256": {"app": "64 lowercase hex", "android_test": "64 lowercase hex"},
  "process_exit": 0
}
```

Lane installs are gated on `pair.json`-equivalent seal data containing
`discovery.fresh_pair=true` and both APK hashes; a direct lane caller cannot
install from merely named paths. `status=PASS` requires exit code 0 and the genuine
`TASK6466_RESULT suite=<suite> PASS` marker. A device/preflight/install/runner
failure is isolated to that lane report; sibling jobs still run and emit
reports. Four jobs are submitted concurrently.

## a70 consumption rules

1. Read `pair.json` and require one common app hash and one common androidTest
   hash across all four lane reports.
2. Require exactly the four expected lane IDs and distinct serials; do not
   infer API or serial from a filename.
3. Re-check source identity, pair nonce, API, and serial fields when combining.
4. Treat missing lane reports, malformed device fields, failed markers, or
   mismatched pair hashes as producer failure.
5. Do not convert host/construction checks into Android/device measurement
   evidence. Measurement validation and any combined report remain a70-owned
   workstream.

## Testability

`tools/task6466_execution.py` accepts an injectable command adapter. The
controlled test `tests/test_task6466_execution.py` verifies the actual runner
argv uses supplied serials, all four jobs overlap, one forced runner failure
does not cancel siblings, and no install occurs before the fresh pair is
built, discovered, hashed, and sealed.

## Postbuild consumer boundary

`tools/task6466_postbuild.py report --root <relocated-source-root> --output <producer-output>` consumes this producer layout directly. It requires the four lane reports and rejects missing or duplicate lane output, missing or changed installed readback bytes, mismatched package/source/run/attempt/fixture identity, changed printed Task66 pending rows, and a pair source identity that does not match the relocated Git root. The report is always classified `HOST_ONLY`; no simulated or host result is Android/device PASS evidence.

The producer performs `pm path` for each installed package and reads the exact installed bytes through `adb exec-out cat`, once per role per lane. The four serials are required to be distinct only within the supplied local runner instance (`serial_scope=local-runner-instance`); no global uniqueness across hosted runners is implied.
