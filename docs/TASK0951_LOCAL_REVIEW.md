# #09/#51 fixed-a84 candidate review integration

## Bound source and branch publication shape

The candidate is based on the actual fixed a84 source checkout:

- authorized parent: `aee5611e896848e754a9ecbdf62700aa3fcf9202`
- authorized parent tree: `9fc953a96ba71f41d2505cc0ac85c139181f948e`
- required publication branch: `candidate/task0951-device`
- authorized repository: `supercubegame/todo-pocket-android`

The workflow deliberately has no manual-dispatch trigger. A manual-dispatch
workflow must be present on the default branch; main is not changed for this
review-only lane. The opt-in route is instead a push to the exact dedicated
branch. Its first candidate commit must have the authorized fixed a84 commit as
its single parent. The resulting candidate head is **not hard-coded**: runtime
`GITHUB_SHA` is checked against the actual checkout HEAD and its computed tree,
so the workflow does not contain a self-referential hash.

The source history inspected here is real Git history, not a synthetic root.
The business candidate is reconstructed as direct child
`aee5611e896848e754a9ecbdf62700aa3fcf9202` of published #28
`fa0a01c39fd2aacca8d82adc60efae7a3ec30af1`. The workflow candidate is a
second direct child of that business commit. No remote push was performed.

## Existing-workflow audit

The fixed source's automatic branch triggers cover `main`,
`feature/v1.2-activity-notes-ledger`, `feature/v1.1-edit-backup`, and `release/**`; the cold-gradle workflow is
manual-dispatch-only; none of the automatic routes cover
`candidate/task0951-device`. Existing `workflow_dispatch` definitions may be
manually selected by an operator but are not automatic coverage and are not
part of this route. The new workflow is the only automatic workflow intended
for the dedicated branch. It contains no pull-request, main, release, or
schedule trigger.

## Ownership boundaries

- `tools/task0951_postbuild_lane.py` at the fixed a84 source is the executor.
  It owns install, APK pullback/hash verification, instrumentation invocation,
  receipt parsing, and four-case validation. This integration does not edit or
  replace it.
- `tools/task0951_review_orchestrator.py` owns only runtime checkout preflight,
  relative portable-pair sealing/rebasing, manifest preflight, SDK/boot
  identity receipts, runner-scope identity, and retained raw-evidence replay.
- The workflow builds the actual branch checkout once with external Gradle
  8.9, `assembleDebug assembleDebugAndroidTest`, and
  `-PpocketStepArchiveRunner=true`, after JDK17 and SDK platform
  35/build-tools 35.0.0 setup.
- API26 and API34 workers use `fail-fast: false`, the same serial value on
  their separate machines, and distinct `runner_scope_id` values. This avoids
  conflating identical emulator serials from different runners.
- The pair stores only relative `app.apk` and `test.apk` paths. After artifact
  download, the worker reads those paths relative to the downloaded pair
  directory. The report rereads the relocated pair and each retained raw
  instrumentation stream, including failed-worker evidence.

## Host evidence performed without costs

The controlled rehearsal invokes the actual fixed-a84 `AdbExecutor` through a
binary-shaped controlled transport; it does not use an alternate fake executor.
It exercises identity reads, install calls, package-path lookup, APK pullback,
installed hashes, instrumentation output, nonce/attempt receipt fields, and
four-case parsing. Two workers intentionally share `emulator-5554` while using
different runner scopes. It then relocates the pair and worker evidence before
final replay, and confirms malformed raw evidence and a wrong pair are
rejected.

Reproducible command from the candidate checkout, with the fixed source
executor supplied explicitly:

```sh
TASK0951_EXECUTOR=/home/user/work/1017403962440981170/joined-source/tools/task0951_postbuild_lane.py \
python3 tools/task0951_review_orchestrator.py selftest --out /tmp/task0951-review
```

Expected marker:

```text
TASK0951_REVIEW_SELFTEST PASS FIXED_SOURCE_CONTROLLED_ADB_EXECUTOR REAL_CASES_NONCE_ATTEMPT INSTALLED_HASHES RELOCATED_REPLAY MALFORMED_RAW WRONG_PAIR
```

No Gradle build, Android SDK install, emulator, CI dispatch, push, deployment,
or cloud resource was used for this review.

## Explicit limitations

The actual Android worker was not run in this environment, so real APK
manifest output, emulator boot, package pullback, and device receipts remain
unverified until an authorized branch push is executed. The local source copy
has no configured `origin`; the runtime workflow requires the GitHub checkout's
repository identity to match `supercubegame/todo-pocket-android`. Main and the
R18 lane were not modified.
