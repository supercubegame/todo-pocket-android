# Task 71 native candidate schema contract

This document is the handoff boundary for the independent backup assignment. It is data-layer contract only; it does not implement or modify backup/restore.

## Version and activation

- Candidate SQLite `user_version`: **5**.
- Source accepted for migration: exact origin-aware **schema 3** only (the v1.2 startup layout: the 18 historical tables plus `blocks.original_asset_id`).
- New candidate files are created at schema 5.
- `Task71Store.openCandidate(context, name)` is the only activation factory and requires a `task71-*.db` name. The default `pocket-v12.db` route does not instantiate it.
- v2 is refused pending backup coverage. v4 is refused and remains owned by `Schema4Store`; there is no v4→v5 route.
- Downgrade is refused.

## New objects

```sql
CREATE TABLE rebate_allocations(
 event_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(event_id))>0),
 owner_activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE RESTRICT,
 planned_ledger_id TEXT NOT NULL REFERENCES ledger(id) ON DELETE RESTRICT,
 income_ledger_id TEXT UNIQUE REFERENCES ledger(id) ON DELETE RESTRICT,
 cents INTEGER NOT NULL CHECK(typeof(cents)='integer' AND cents>0),
 CHECK(income_ledger_id IS NULL OR length(trim(income_ledger_id))>0)
);
CREATE INDEX rebate_allocations_by_plan ON rebate_allocations(planned_ledger_id);
```

The Java source exposes the complete trigger/view SQL as public constants in `Task71Store`: `VALIDATE_TRIGGER_DDL`, `IMMUTABLE_UPDATE_DDL`, `APPEND_ONLY_DELETE_DDL`, `PROTECT_LINKED_LEDGER_DDL`, and `BALANCE_VIEW_DDL`.

`income_ledger_id IS NULL` means expiry and must never be encoded as an income reversal. A non-NULL link must reference an existing `ledger` row with `kind='INCOME'`, the same `activity_id` as `owner_activity_id`, and equal cents. A planned row must be `kind='PLANNED'`, belong to `owner_activity_id`, and have sufficient unallocated cents.

## Atomic APIs

- `recordReceipt(Receipt)` uses one SQLite transaction for revision increment, `batches` row, `INCOME` ledger row, and non-NULL allocation link. Any trigger, FK, duplicate-ID, batch, or mismatch failure rolls the entire operation back.
- `expire(eventId, ownerActivityId, plannedLedgerId, cents)` uses one transaction for revision increment and the NULL-income allocation only. It writes no ledger cash row.
- Both APIs use stable caller-supplied IDs and preserve retry semantics for an identical event/batch. No title/date/amount auto-matching is permitted.
- Every successful operation increments `revision`; receipt `batches.revision` records the same next revision.

## Backup obligations

A future backup format must preserve every historical table and row plus `rebate_allocations`, including event IDs, owner/activity IDs, planned ledger IDs, nullable income IDs, cents, and allocation insertion order/row identity as applicable. It must validate links and trigger invariants before replacement, preserve v2/v3/v4 readers, and reject a candidate that omits this table. No backup files were changed in this assignment.
