# PocketTodo #09/#51 bounded full archive candidate

## Working entry

The explicit opt-in entry points are:

```java
int ActivityStepStore.installAndMigrate(SQLiteDatabase db);
void AppDatabase.exportActivityStepArchive(Path destination, MediaRepository media);
AppDatabase.ActivityStepRestorePlan AppDatabase.prepareActivityStepArchiveRestore(
    Path archive, Path stagingRoot, long byteBudget);
void AppDatabase.confirmActivityStepArchiveRestore(
    ActivityStepRestorePlan plan, MediaRepository media);
```

`exportActivityStepArchive` and the two restore methods are available only on
ordinary schema-2 `AppDatabase` with `activity_steps` installed. The default
constructor/UI and ordinary uninstalled path are unchanged. A restore target
must already be nonempty and have the opt-in table; an old paths-only archive or
an archive without the full envelope is rejected before target mutation.

## Artifact and schema contract

`BackupArchive.write` emits the existing ZIP artifact: `manifest.txt`,
`state.bin`, and one `media/<sha256>` per registered immutable reference.
`state.bin` is a canonical `ActivityStepFullArchive` envelope (`PTFA`, version
1, lengths, ordinary AppDatabase state bytes, `ActivityStepBackupCodec` step
bytes, SHA-256). The ordinary bytes are the existing `PTDB` codec, preserving
all business tables, typed cells, row IDs, private note flags, and media
references. The step section preserves activity parents, stable IDs, position,
title, revision, and `UNKNOWN`/`INCOMPLETE`/`COMPLETED` completion tags.

Restore validates the ZIP, envelope, ordinary candidate, exact media registry,
legacy `paths` projection, step parents/order, and stale source bytes before
publishing any blob. It publishes verified immutable media via
`MediaRepository.copy`/`verify`, then replaces ordinary rows and
`activity_steps` plus the `paths` projection in one SQLite transaction. Existing
backup destinations are never overwritten by `BackupArchive.write`.

Limits are the existing 8 MiB `BackupArchive` state budget, 1 MiB step codec
budget, caller-supplied total ZIP budget, and `MediaRepository`'s caller-supplied
blob budget. This is a host/Android-source candidate: power-loss durability,
SAF delivery, APK/device execution, and schema-3/4 adapters remain outside
this bounded entry.
