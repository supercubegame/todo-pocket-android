# #09/#51 fixed-a84 candidate review package

This package is a single opt-in candidate commit intended for
`candidate/task0951-device`. It must be published as a direct child of
`44acad5fa9801dbb5d8eba433f450c67423fa566` in
`supercubegame/todo-pocket-android`; main, PR8, R18, release branches, and
schedules are outside the route.

The workflow is push-only because manual dispatch requires a workflow file on
the default branch, which is intentionally not changed. Runtime preflight
checks repository, exact branch, actual `GITHUB_SHA` HEAD, actual computed tree,
exact authorized parent, and authorized parent tree. The candidate head is not
embedded in its own workflow.

## Local no-cost check

```sh
python3 tools/test_task0951_review_orchestrator.py
python3 tools/task0951_review_orchestrator.py selftest --out /tmp/task0951-review
```

The test uses the actual fixed `task0951_postbuild_lane.py` executor and a
controlled binary-shaped adb transport. It verifies four real receipt cases,
nonce and attempt binding, installed APK hashes, identical serials with
separate runner scopes, artifact relocation, final raw replay, malformed raw
rejection, and wrong-pair rejection. It does not build, install an SDK, launch
an emulator, push, dispatch CI, or change main.

## Files

- `.github/workflows/task0951-review.yml`: exact branch push-only route.
- `tools/task0951_review_orchestrator.py`: preflight, portable pair, worker
  boundary, identity and final replay.
- `tools/test_task0951_review_orchestrator.py`: host wiring gate.
- `docs/TASK0951_LOCAL_REVIEW.md`: scope, audit, evidence and limitations.
