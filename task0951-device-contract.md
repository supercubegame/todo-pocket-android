# PocketTodo #09/#51 device archive contract

## Exact source and runner switch

- Reviewed export index tree: `c8a9f3342b680f6e1074cebc6316adfe189686c7`
- Pointer: `/home/user/work/task0951-full-reviewed-path`
- Runner Gradle property: `-PpocketStepArchiveRunner=true`
- Runner class: `com.supercubegame.pockettodo.ActivityStepArchiveDeviceTest`
- Exact build-selection argument: `-PpocketStepArchiveRunner=true`
- The selected runner takes no required instrumentation key/value arguments; it executes all four case IDs in order.
- Default runner and existing `pocketSchema3Runner` / `pocketSchema3RestoreRunner` behavior are unchanged.

## Exact case IDs

1. `full_roundtrip_populated_schema2`
2. `reject_missing_media_preserves_target`
3. `reject_corrupt_media_preserves_target`
4. `reject_stale_target_after_prepare`

## Fixture isolation

Each case uses a unique schema-2 database name and unique private media/archive
root under `context.getFilesDir()/task0951-device/<case-id>/`. No production
or shared database is reused. The fixture uses two same-title steps, stable-ID
rename/reorder/completion, real `prepareActivityTemplate`/`confirmActivityTemplate`,
private/shared media references, and separate populated source/target databases.

## Receipt bytes

The runner prints one `TASK0951_CASE` line per case and a final
`TASK0951_RECEIPT` line. Hashes are SHA-256 of the actual ZIP, ordinary state
bytes, step bytes, source/target checkpoint bytes, and copied media bytes. The
receipt is not a PASS-only flag: it records exact byte identities and measured
sizes. Android execution is currently `NOT_RUN` unless an emulator/device host
runs the selected runner.
