# Task66 phase: native review-only saved views

## Base

This workspace is a fresh copy of `/home/user/work/task71-pinned-current`,
whose pointer resolves to `/home/user/work/71pin.LRLE`:

- source HEAD: `8e4ac79ad3f5dc7fdfe35b6bb39fbb466465e2b9`
- source tree: `991bffeb9aba0024606ea218605a90926e0d5749`

The original source was not edited.

## Exact delta

The published implementation delta adds three files; this acceptance integration adds one test-only instrumentation source and one opt-in runner selector:

- `src/main/java/com/supercubegame/pockettodo/Task66SavedViewRepository.java`
  - explicit `task66-*.db` metadata helper, version 1;
  - metadata columns are only `view_id`, `category_id`, `outstanding_only`,
    and reversible `removed`;
  - APIs: `save`, `list`, `open`, `remove`, `undo`, `query`;
  - `query` takes a caller-owned business `SQLiteDatabase`, reads the actual
    Task71 `rebate_balances` view, uses category ID and `EXISTS` for
    `pending_cents > 0`, returns each activity once, and excludes archived
    activities;
  - no AppDatabase/default file activation, migration, notification,
    scheduler, activity copy, category name key, ledger write, or UI wiring.
- `tools/task66_saved_view_host.py`
  - extracts `METADATA_DDL` and `MATCH_QUERY` from the new Java source and
    allocation/balance SQL from the actual `Task71Store.java`;
  - runs a separate metadata SQLite file and business SQLite file through
    duplicate-name/rename-reuse, multiple-plan, archive, empty-to-new-match,
    close/reopen, remove/undo, and non-outstanding checks.

The `Task66SavedViewRepository` metadata transactions cannot mutate business
rows. Business ledger/allocation changes remain the caller's Task71
transactional responsibility; callers re-run `query` after commit for live
results.

## Checks run

```text
python3 tools/task66_saved_view_host.py
# TASK66_HOST_SQL PASS

# No Gradle/JDK/Android compilation or device execution was performed for this instrumentation addition.
# Host SQL review only; see task66-review.log.
```

No Gradle execution, ADB, CI, remote, schedule, R18, six-lane, or default product path
was touched; the only Gradle change is the opt-in test-runner selector described below.

## Real Android instrumentation (source only in this review)

`src/androidTest/java/com/supercubegame/pockettodo/Task66SavedViewRepositoryInstrumentation.java`
uses the actual `Task66SavedViewRepository` API against a disposable
`task66-*.db` metadata file and the actual `Task71Store` API against a separate
`task71-*.db` business file. It calls `save`, `list`, `open`, `query`,
`remove`, and `undo`; it contains no metadata-table DDL or substitute saved-view
query/delete/reinsert path.

The cases cover two-plan activity totals, partial/full settlement through
`Task71Store.recordReceipt`, metadata/business close-reopen, stable category-ID
rename and old-name reuse, archived activities, empty-to-new match,
non-outstanding mode, remove/undo exact target-only business snapshots, and
removed-state persistence after metadata reopen. Each case has an independent
fixture and first-error record. Output binds source head/tree, run, attempt,
API, and fixture. Process kill and actual UI are explicitly `NOT_RUN`.

The runner is selected only with `-PpocketTask66SavedViewRunner=true`; the
normal default runner and product startup are unchanged. No Gradle, ADB, CI,
remote, or device execution was performed in this phase.

Example one-invocation-per-API command (proposal only; not run here):

```text
./gradlew -PpocketTask66SavedViewRunner=true assembleDebug assembleDebugAndroidTest
adb shell am instrument -w \
  -e task66SourceHead 8e4ac79ad3f5dc7fdfe35b6bb39fbb466465e2b9 \
  -e task66SourceTree 991bffeb9aba0024606ea218605a90926e0d5749 \
  -e task66Run <run> -e task66Attempt <attempt> \
  -e task66Api 26 -e task66Fixture task66-api26 \
  com.supercubegame.pockettodo.v12.preview.test/\
  com.supercubegame.pockettodo.Task66SavedViewRepositoryInstrumentation
```

API 34 uses the same app/test pair and class with independent `task66Api` and
`task66Fixture` values. Process-kill and UI acceptance remain explicitly
unexercised by this source-only phase.
