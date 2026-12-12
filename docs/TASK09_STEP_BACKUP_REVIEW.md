# Task 09/#51 backup-side local increment

## Applied base

This scratch began from ac1 and applied exactly:

`/home/user/work/1017434784828173334/task09-51-stale-protection-from-r18-base.patch`

The stale-protection base's host proof passes:

```text
ACTIVITY_STEP_SQLITE_FAST 27 PASS NONEMPTY_LEGACY_OPTIN_ROLLBACK_REOPEN_STALE_REFRESH_NO_READ_WRITE
```

No AppDatabase, CI, schedule, remote, Android, or device files were changed by this increment.

## Actual production backup/restore boundary inspected

The production `AppDatabase` in ac1 has a frozen `SNAPSHOT_TABLES` list containing `paths` but not `activity_steps`. `encodeState`, `decodeRows`, `deleteRows`, `copyRows`, `tableSet`, `prepareRestore`, `confirmRestore`, `exportBackup`, and `restoreBackup` all operate on that frozen list. `BackupArchive` transports opaque state plus media references; it does not validate or know database relations. `BackupCodec` is the older TodoModel-only codec and is not the AppDatabase state wire.

Therefore a normal legacy archive cannot preserve candidate step IDs, order, or completion. The existing production restore path must not be allowed to replace a target containing candidate rows from such an archive.

## Increment implemented

`ActivityStepBackupCodec.java` is a portable, DB-only opt-in codec and explicit integration seam. It is not wired into `AppDatabase` and does not claim full backup support.

Wire contents:

- magic/version;
- revision;
- sorted activity parent IDs;
- ordered rows `(activity_id, step_id, position, title, completion)`;
- SHA-256 checksum and canonical re-encode check.

Completion tags are distinct:

- `UNKNOWN` = legacy path imported without history;
- `INCOMPLETE` = explicit false;
- `COMPLETED` = explicit true.

`validateRestore(current, archive, archiveHasCandidateSteps)` decodes and validates everything before a caller deletes/replaces target rows. `requireCompatibleArchive(targetHasCandidateSteps, archiveHasCandidateSteps)` rejects a paths-only archive before target changes when candidate rows would otherwise be lost.

The codec validates duplicate parents, duplicate stable identities, foreign-parent rows, contiguous per-owner positions, malformed UTF-8, checksum/partial data, and noncanonical bytes. It carries no media bytes: this is a DB-only candidate, not a full backup including media.

## Explicit integration seam for writer agent a81

A future Android/AppDatabase adapter should:

1. read `revision`, parent IDs, and `ActivityStepStore.read(...)` rows in one consistent snapshot;
2. construct `ActivityStepBackupCodec.State` and place its bytes beside the existing validated state archive;
3. mark the archive as candidate-step-bearing only when those bytes are present and valid;
4. before any destructive restore, call `validateRestore(currentStepState, incomingStepBytes, archiveHasCandidateSteps)`;
5. replace `activity_steps` only after the ordinary state/media archive has passed validation and in the same logical restore transaction;
6. include candidate step rows in backup/restore table snapshots, or reject old paths-only archives as this seam does.

The seam avoids overlapping `AppDatabase` changes. It is compatible with the stale-protection API: use `ActivityStepStore.readOrder` / revision snapshot for the source revision and preserve `UNKNOWN` values from `Record.completion`.

## Host proof

The codec verifier compiles the actual candidate codec and selector and executes:

```text
ACTIVITY_STEP_BACKUP_FAST 13 PASS DB_ONLY_CODEC_TRI_STATE_ATOMIC_GUARD_NO_MEDIA
```

Covered cases:

- populated source → archive file → different nonempty target → close/reopen;
- duplicate activity titles and duplicate step titles;
- UNKNOWN/INCOMPLETE/COMPLETED round-trip distinctly;
- archive bytes and old target state unchanged before publish;
- corrupt and partial archive rejection;
- legacy paths-only compatibility rejection before target replacement;
- duplicate parent references;
- foreign-parent step references;
- duplicate stable step references;
- all failure paths leave source archive and old target unchanged.

This proves codec/guard behavior only. It does not prove AppDatabase integration, media archive coupling, power-loss durability, Android SQLite behavior, UI wiring, or device behavior.
