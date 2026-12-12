# Task 09/#51 opt-in step-store review

Base inspected: staged R18 tree `2ce7af35e2821a426157db3660314feb5d2c2b27` from the pinned `ac1ab6879675e80f1cc82494c03dc05ef4a0c796` export pointer. This is a review candidate only; the default constructor/UI remains unchanged.

## What the legacy schema actually contains

The frozen schema defines:

```sql
paths(activity_id INTEGER, position INTEGER, text TEXT,
      PRIMARY KEY(activity_id, position))
```

It has no stable step ID and no completion column/history. `paths` order is persisted by `position`; the existing validators require contiguous positions. Same-title rows are therefore distinct only by `(activity_id, position)` in legacy data. A label is not an identity.

The candidate adds, only when explicitly invoked:

```sql
activity_steps(
  activity_id INTEGER REFERENCES activities(id) ON DELETE CASCADE,
  step_id TEXT,
  position INTEGER,
  title TEXT,
  completed INTEGER NULL, -- NULL = unknown legacy state
  PRIMARY KEY(activity_id, step_id),
  UNIQUE(activity_id, position)
)
```

Each imported row gets a migration identity `legacy-<activity_id>-<legacy_path_rowid>`. This is a new local identity, not a claim that the old app historically had that ID. Existing completion/history is not reconstructed: imported `completed` is SQL `NULL` and selector completion is `UNKNOWN`. Only an explicit `markCompleted` call writes `0` or `1`.

## Candidate API

`ActivityStepStore.installAndMigrate(db)` is opt-in and atomic. It creates/imports the candidate table, validates rows, and bumps the existing `revision` once. Invalid nonempty legacy rows roll back the table and revision. Re-running an already validated install is read-only.

- `read`: ordered snapshot only; no table creation, repair, completion, or revision write.
- `markCompleted`: explicit one-step write by immutable `step_id`; preserves all other rows.
- `reorder`: accepts the exact observed ID order; uses temporary offset positions, then writes the requested order by ID; labels and completion stay with IDs.
- `rename`: updates one label by ID; position, ID, and completion are checked on readback.
- `Record.selectorStep()`: feeds the earlier `ActivityResumeSelector`, preserving the persisted string ID (`stepStableId`) and tri-state completion. The selector keeps its older numeric `stepId` compatibility field, but production routing must use `stepStableId`.

## Every production `paths` writer inspected

The candidate does **not** silently wire these writers:

1. `AppDatabase.orderedStrings("paths", activity, values)` / `savePath`: deletes every legacy path row and reinserts `(activity_id, position, text)`.
2. `AppDatabase.confirmActivityStrings`: the guarded ordinary activity-path editor performs the same delete/reinsert after its snapshot check.
3. `AppDatabase.confirmActivityTemplate`: creates a new activity and inserts copied paths with new positions.
4. Frozen schema creation/migration: `createSchema2` and `migrateSchema1To2` define/add the old `paths` table only.
5. Backup/restore: `encodeState`/`decodeRows`, `SNAPSHOT_TABLES`, `deleteRows`, comparison snapshots, and restore replacement include the frozen `paths` table but not `activity_steps`.
6. `prepareActivityTemplate`, `prepareActivityStrings`, read validators, and activity screens read legacy paths only. A full production-source search found no other `paths` writer outside `AppDatabase`; Android tests call the public writers but are not production writers.

Consequently, after opt-in, calling an existing legacy path writer can diverge the candidate table. This is intentional and explicit in this review patch: no production writer, UI route, default DB opening path, backup wire, CI, schedule, or R18 lane was changed. Before product use, a separate follow-up must choose one of:

- route every path edit/template/restore operation through a candidate-aware adapter in the same transaction; or
- make `activity_steps` the canonical path source and version the backup format together.

Neither is claimed here. Existing legacy backups do not contain candidate IDs/completion and cannot restore them; candidate rows would be omitted by current backup/restore. There is no safe automatic merge rule for that omission.

## Proof scope and result

`tools/verify_activity_step_store.py` uses Python `sqlite3` for a real temporary nonempty legacy database with two activities, same-title steps, and two independent row sets. It verifies migration, NULL ambiguity, explicit completion, reorder, rename, close/reopen durability, no-write reads, malformed-row rollback, and malformed existing-table refusal. It separately compiles the actual `ActivityResumeSelector.java` from this checkout and verifies UNKNOWN completion routes to review rather than inventing incomplete history.

Observed receipts:

```text
ACTIVITY_STEP_SQLITE_FAST 18 PASS NONEMPTY_LEGACY_OPTIN_ROLLBACK_REOPEN_NO_READ_WRITE
ACTIVITY_STEP_SELECTOR_FAST 4 PASS ACTUAL_SELECTOR_UNKNOWN_COMPLETION
ACTIVITY_STEP_REAL_DB_FAST 3 PATHS PASS NONEMPTY_LEGACY_MIGRATION_UNKNOWN_COMPLETION_REOPEN
```

The optional `--legacy-db <copy>` probe was also run on a real nonempty staged
legacy SQLite artifact containing three persisted `paths` rows. It copied the
artifact before opening it, migrated all three rows, confirmed all imported
completion values stayed NULL, closed/reopened, and confirmed the rows and
revision remained durable. That artifact did not contain two same-title steps;
the exact nonempty fixture covers that case, so the real-artifact run must not
be read as evidence for duplicate-title behavior.

This is host SQLite/Java evidence only. It does not certify Android SQLite API compilation, native UI affordance, migration on a user device, backup compatibility, process death/power-loss behavior, or any existing production writer after opt-in.

## Stale-edit protection review

`readOrder(db, activityId)` returns `OrderSnapshot(activityId, revision, stepIds)` from one read transaction. The revision and ordered IDs are therefore one consistent editor observation.

`reorder(db, observed, from, to)` opens its own write transaction and, before any position update, checks both:

1. current `revision == observed.revision`; and
2. current ordered IDs exactly equal `observed.stepIds`.

A mismatch returns `ReorderOutcome.STALE_REFRESH_REQUIRED` or `ORDER_CHANGED_REFRESH_REQUIRED` with the current revision. The transaction commits no row or revision changes. A same-position request returns `NO_CHANGE`; only a verified intentional reorder returns `CHANGED` and bumps revision.

The source audit found no production caller of `ActivityStepStore` because the class is opt-in and not wired into `TodayScreen`, `ActivitiesScreen`, `AppDatabase`, or any backup/restore route. The host test calls the API mirror directly and is the only current caller. Before UI integration, the caller must retain the `OrderSnapshot`, map refresh outcomes to an explicit “数据已变化，请刷新后重试” state, discard the stale drag, call `readOrder` again, and only then submit a new reorder. It must not retry the same stale snapshot automatically.

## Opt-in writer/template bridge review

When `activity_steps` is installed, `AppDatabase` now exposes stable-ID-aware wrappers:

- `readActivityStepOrder`
- `reorderActivitySteps`
- `renameActivityStep`
- `completeActivityStep`

The reorder, rename, and explicit completion paths update the candidate and legacy `paths` projection in one transaction. Legacy `paths` has no completion field, so completion is represented only in `activity_steps`; the transaction still refuses if the legacy row count does not match the candidate instead of silently diverging.

`confirmActivityTemplate` detects the installed candidate and copies canonical steps with fresh `copy-<newActivity>-<ordinal>` IDs, preserving source labels/completion and writing the new legacy projection. Source rows and neighboring activities are untouched.

Unsupported/fail-closed paths:

- Existing `savePath(...)` is rejected after installation because its text-only input cannot identify a same-title stable step.
- Existing `confirmActivityStrings(...)` for `paths` is rejected after installation for the same ambiguity. The tag editor remains unchanged.
- Existing template creation is covered only through `confirmActivityTemplate`; it must see a fully installed, row-count-consistent candidate table.
- Backup/restore is not integrated in this patch. Existing backup encoders and restore replacement omit `activity_steps`; a restore after opt-in is therefore unsupported rather than silently projected. Backup ownership remains with the sibling scope.
- No UI route invokes the new wrappers; no full native feature claim is made.

The bridge is inactive on uninstalled/default databases, preserving previous legacy behavior.
