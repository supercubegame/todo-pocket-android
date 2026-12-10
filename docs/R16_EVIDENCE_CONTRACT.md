# R16 split-case evidence contract

`tools/r16_device.py` is the device producer. It does not install an APK: the
R5 upstream lane installs the attested pair and reads it back before entering
this route. This document fixes the paths consumed by a report/replay agent;
this change does not modify `report` or CI.

## Dispatch contract

1. The shared preflight creates only `R16Category` / `R16Activity` and verifies
the normal saved status. If it fails, `cases` is empty and no case initializer
or case action is called.
2. The production dispatcher then schedules exactly these labels, in order:
`empty-save`, `unsaved-cancel`. Each label is attempted once. A case exception
is retained as that case's first failure and the next label is still attempted.
3. Each case creates and opens its own activity (`R16EmptyActivity` or
`R16CancelActivity`) before creating its one note. This is intentional: the
Java note screen orders notes by activity-owned `rowid` and renders the header
as `index + 1`; sharing one activity would make case 2 ordinal 2 after
`R16Empty` exists. Both cases therefore use ordinal 1 and still verify the
stable `note-selected-id` UUID.
4. Overall `result.json.status` is `PASS` only when shared preflight and both
case results are `PASS`. A case failure never creates a success marker.

## Fixed paths

For a device root `<root>`:

```
<root>/result.json                    # exactly one aggregate, schema 2
# The lane contains exactly three result files: the aggregate below and the two fixed case results.
<root>/first-failure.json             # aggregate first failure when not PASS
<root>/commands/                      # raw Wire command receipts (unchanged Wire format)
<root>/cases/empty-save/
<root>/cases/empty-save/result.json   # case result, schema 1
<root>/cases/empty-save/first-failure.json   # only when this case fails
<root>/cases/empty-save/identities.json
<root>/cases/empty-save/baseline/     # stopped DB + stop.json + state.json
<root>/cases/empty-save/after-empty-reject/
<root>/cases/empty-save/draft-saved-draft-directory.txt
<root>/cases/empty-save/draft-saved-draft-directory.json
<root>/cases/empty-save/after-empty-reject-draft-directory.txt
<root>/cases/empty-save/after-empty-reject-draft-directory.json
<root>/cases/unsaved-cancel/
<root>/cases/unsaved-cancel/result.json
<root>/cases/unsaved-cancel/first-failure.json # only when this case fails
<root>/cases/unsaved-cancel/identities.json
<root>/cases/unsaved-cancel/baseline/
<root>/cases/unsaved-cancel/after-unsaved-cancel/
<root>/cases/unsaved-cancel/reopened.xml
<root>/cases/unsaved-cancel/after-unsaved-cancel-draft-directory.txt
<root>/cases/unsaved-cancel/after-unsaved-cancel-draft-directory.json
```

`baseline/` and each `after-*` directory contain `pocket-v12.db`, any allowed
SQLite companions, `directory.txt`, `stop.json`, and independently parsed
`state.json`. The case's `result.json` records `before`/`after` state hashes. A lane must contain exactly one aggregate plus exactly the two case result files; nested or duplicate `result.json` files are rejected.
Draft directory JSON has `parent`, `readable`, `entries`, SHA-256 values, and
`permission_error_used_as_absence: false`. Draft bytes are retained beside the
listing with `<listing-label>-<64hex>.draft` names.

The aggregate result has `case_directories`, `scenario_runs`,
`shared_preflight`, `labels`, and `first_failure`. `scenario_runs` is
`{"empty_save": 1, "unsaved_cancel": 1}` whenever both scheduled attempts
were made, including a failing run. Case failure records preserve the original
exception type, message, stage, and traceback; cleanup is best effort and
cannot replace the first failure.

## UI evidence rules

The empty-body assertion uses the production `note-draft-status` TextView,
whose source writes `validation.setText("内容不能为空")`; it is not a Toast
assertion. Text replacement uses observed text plus real `KEYCODE_DEL` events
and `input text`, never `EditText.setText`. `KEYCODE_BACK` is used only to
hide the IME; cancellation is a fresh visible owned `取消` button tap. Note and
block identities are UUIDs read from `note-selected-id` and
`note-text-<uuid>` selectors. `Wire.save` is treated as a side effect returning
`None`; callers read `d.last` or the named XML file after saving.
