# Merged #09/#51 step backup chain review

## Exact merged base

The source was exported with `git checkout-index --all` from the index at:

`/home/user/work/step09-51-merged-path` → `/home/user/work/stepjoin.285Z`

The scratch contains both the stale-protection/store bridge and the DB-only step codec. The original checkout was not edited.

## Production backup decision

The actual `AppDatabase` backup wire remains paths-only:

- `SNAPSHOT_TABLES` contains `paths`, not `activity_steps`.
- `encodeState` / `decodeRows` / `copyRows` / `deleteRows` use that fixed table list.
- `exportState`, `exportBackup`, `restoreBackup`, and `prepareRestore` are the existing default entry paths.
- `BackupArchive` carries opaque state plus media references; it does not preserve step rows itself.

Because there is no complete AppDatabase integration for `activity_steps` plus media, this increment chooses the required safe behavior: **fail closed before any default export/restore path can publish or replace state when `activity_steps` is installed**.

Added `AppDatabase.rejectPathsOnlyStepBackup()` and calls at the start of:

- `exportState`;
- `exportBackup`;
- `restoreBackup`;
- `prepareRestore`;
- the internal confirmation path used by both direct confirm and undo-capable confirmation.

The guard is conditional on `ActivityStepStore.installed(getReadableDatabase())`, so ordinary non-opt-in databases retain existing paths-only behavior. It rejects before archive state encoding, media publication, target deletion, or restore replacement. A future step-aware AppDatabase adapter can replace this seam only after preserving IDs/order/completion and validating media in the same restore operation.

## End-to-end host chain

`tools/verify_activity_step_backup_chain.py` is a 21-assertion SQLite chain bound to actual merged source signatures/guard strings. It performs:

1. same-label source steps in two same-title activities;
2. stable-ID rename, explicit completion, and ID reorder;
3. template copy with fresh IDs and preserved completion/labels;
4. legacy `paths` projection after each edit/copy;
5. DB-only archive save with revision and tri-state completion;
6. restore into a different nonempty target;
7. close/reopen and cross-check of stable IDs, completion, revision, and paths;
8. corrupt/partial archive rejection without target mutation;
9. registered-media diagnostic proving default paths-only export is blocked when candidate rows exist;
10. no-candidate guard case proving ordinary non-opt-in behavior remains allowed.

Receipt:

```text
ACTIVITY_STEP_BACKUP_CHAIN_FAST 21 PASS EDIT_COPY_ARCHIVE_RESTORE_REOPEN_IDS_COMPLETION_REVISION_PATHS_FAIL_CLOSED_DB_ONLY
FULL_MEDIA_ARCHIVE UNVERIFIED_DIAGNOSTIC_ONLY_REGISTERED_MEDIA_PATHS_ONLY_BLOCKED
```

## Cumulative receipts

```text
ACTIVITY_STEP_BRIDGE_FAST 12 PASS OPTIN_CANONICAL_LEGACY_ATOMIC_TEMPLATE_FRESH_IDS_FAIL_CLOSED
ACTIVITY_STEP_BACKUP_FAST 13 PASS DB_ONLY_CODEC_TRI_STATE_ATOMIC_GUARD_NO_MEDIA
ACTIVITY_STEP_SQLITE_FAST 27 PASS NONEMPTY_LEGACY_OPTIN_ROLLBACK_REOPEN_STALE_REFRESH_NO_READ_WRITE
ACTIVITY_STEP_SELECTOR_FAST 4 PASS ACTUAL_SELECTOR_UNKNOWN_COMPLETION
ACTIVITY_RESUME_FAST 19 PASS LOCAL_CANDIDATE_ONLY_NO_UI_OR_DB_WRITE
```

## Explicit gap

This is not a full archive/media lifecycle acceptance. The step codec has no media bytes, and AppDatabase's full `BackupArchive` path is intentionally blocked for installed candidate rows rather than pretending to preserve them. Full registered-media export/restore, APK integration, Android SQLite behavior, process death, power loss, and device behavior remain unverified.
