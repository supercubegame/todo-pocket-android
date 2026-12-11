"""R16 real-UI text-editor checks.

Exactly two scenarios are run on one fresh API26/API34 emulator lane:
* an existing block with an explicitly saved draft is cleared through real key
  events and an empty canonical save is refused;
* an existing block is edited without saving a draft, the keyboard is returned
  with KEYCODE_BACK, then the editor is cancelled and the activity is reopened.

No SQLite rows are seeded or changed by this module.  All business writes use
ordinary product UI.  Stopped SQLite copies, draft directory listings, raw
positive-control bytes and UI XML are evidence; the replay validator is
independent of the live run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
import traceback
from pathlib import Path

import r5_photo_contract as c
from r5_photo_device import Wire
from verify_process_control import snapshot_stop26, stop_verified
from r15_same_title_fixture import draft_path

APP = c.APP
API_SET = (26, 34)
BUTTON = "android.widget.Button"
EDIT = "android.widget.EditText"
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
ASCII_TEXT = re.compile(r"[A-Za-z0-9]+")
TABLES = (
    "revision", "categories", "applications", "activities", "paths", "tags",
    "batches", "ledger", "checkins", "media", "notes", "blocks", "fields",
    "field_options", "field_values", "field_notes", "todos", "legacy_imports",
)


def need(value: bool, message: str):
    if not value:
        raise AssertionError(message)


def fixture_text(value: str) -> str:
    """The Wire.field fixture contract: no punctuation, whitespace or hyphens."""
    need(type(value) is str and ASCII_TEXT.fullmatch(value) is not None,
         "R16 fixture text must be ASCII alphanumeric only")
    return value


def _write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def _db_state(path: Path):
    """Return all business rows with rowid and column names for strict replay."""
    with sqlite3.connect(path) as db:
        need(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SQLite integrity")
        out = {}
        for table in TABLES:
            cols = [r[1] for r in db.execute('PRAGMA table_info("' + table + '")')]
            need(cols, "missing table " + table)
            rows = db.execute('SELECT rowid AS __rowid__, * FROM "' + table + '" ORDER BY rowid').fetchall()
            out[table] = {"columns": ["__rowid__", *cols], "rows": [list(r) for r in rows]}
        return out


def snapshot(d: Wire, root: Path, label: str, api: int):
    """Force-stop once, acquire DB companions, and independently parse all business tables."""
    d.stage = "stop-and-copy-" + label
    dest = root / label
    dest.mkdir(parents=True, exist_ok=False)
    stop_file = dest / "stop.json"
    if api == 26:
        snapshot_stop26("adb", "emulator-5554", APP, emit=lambda value: _write_json(stop_file, value))
    else:
        stop_verified("adb", "emulator-5554", APP, emit=lambda value: _write_json(stop_file, value))
    names = d.sh("run-as", APP, "ls", "databases").splitlines()
    need(names.count("pocket-v12.db") == 1, "database directory missing primary")
    need(len(names) == len(set(names)), "duplicate database directory entries")
    (dest / "directory.txt").write_text("\n".join(names) + "\n")
    for name in names:
        # LedgerChangeChecks creates a separate UUID-v4 database, never a note DB companion.
        if re.fullmatch(r"ledger-check-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}[.]db", name):
            continue  # retained in directory.txt, not part of the primary snapshot
        need(name in c.DB_FILES, "unexpected database companion " + name)
        (dest / name).write_bytes(d.private(APP, "databases/" + name))
    local = dest / "pocket-v12.db"
    state = _db_state(local)
    _write_json(dest / "state.json", state)
    digest = hashlib.sha256(json.dumps(state, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"label": label, "state": state, "state_sha256": digest,
            "directory": names, "path": str(dest.relative_to(root))}


def draft_listing(d: Wire, root: Path, label: str):
    """List the readable parent, never use permission failure as absence proof."""
    d.stage = "draft-directory-" + label
    parent = "files/note-drafts"
    # An untouched app may not have created note-drafts yet.  In that case
    # successfully list its readable parent and treat the child as empty; a
    # failed child lookup is never used as absence proof.
    def listed(path):
        entries = d.sh("run-as", APP, "ls", "-1", path).splitlines()
        err = d.f / "commands" / f"{d.seq:04d}.err"
        need(err.read_bytes() == b"", "directory listing emitted stderr: " + path)
        need(len(entries) == len(set(entries)), "duplicate directory entry: " + path)
        return entries
    parent_entries = listed("files")
    (root / (label + "-files-parent.txt")).write_text("\n".join(parent_entries) + "\n")
    if "note-drafts" in parent_entries:
        names = listed(parent)
    else:
        names = []
    need(all(n == ".lock" or re.fullmatch(r"[0-9a-f]{64}[.]draft", n) for n in names),
         "unexpected note-drafts directory entry")
    listing = "\n".join(names) + "\n"
    p = root / (label + "-draft-directory.txt")
    p.write_text(listing)
    raw = {}
    for name in names:
        if name.endswith(".draft"):
            raw[name] = d.private(APP, parent + "/" + name)
            (root / (label + "-" + name)).write_bytes(raw[name])
    receipt = {"parent": parent, "readable": True, "entries": names,
               "listing_sha256": hashlib.sha256(listing.encode()).hexdigest(),
               "draft_sha256": {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()},
               "permission_error_used_as_absence": False}
    _write_json(root / (label + "-draft-directory.json"), receipt)
    return receipt, raw


def _selected(d: Wire, note: str):
    node = d.app(**{"content-desc": "note-selected-id", "text": note})
    need(UUID.fullmatch(node.get("text", "")) is not None, "stable note UUID absent")
    return node


def _note_body(d: Wire, text: str):
    node = d.app(scroll=True, text=text)
    desc = node.get("content-desc", "")
    need(desc.startswith("note-text-") and UUID.fullmatch(desc[10:]) is not None,
         "stable text block UUID absent")
    return desc[10:]


def _activity_list(d: Wire):
    d.launch()
    marker = {"content-desc": "activity-list-scroll"}
    for _ in range(3):
        page = d.xml()
        if c.hits(page, {c.APP}, **marker):
            return
        button = {"class": BUTTON, "clickable": "true", "enabled": "true"}
        if c.hits(page, {c.APP}, **{"content-desc": "activity-details-scroll"}):
            text = "返回分类"
        elif c.hits(page, {c.APP}, text="返回活动", **button):
            text = "返回活动"
        else:
            text = "活动"
        d.tap(d.app(text=text, **button))
    d.app(**marker)


def _open_activity(d: Wire, activity: str):
    """Open one activity whose note list is isolated to this case.

    NoteEditorScreen renders ``index + 1`` from the activity-owned ORDER BY
    rowid list.  Sharing R16Activity would make the second case ordinal 2 after
    R16Empty exists; each case therefore gets its own activity and can safely
    assert ordinal 1 without selecting a prior note by title alone.
    """
    _activity_list(d)
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})
    d.press(activity, True)
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})
    d.press("笔记", True)
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})


def _create_case_activity(d: Wire, activity: str):
    """Create a fresh activity through the product UI, not SQLite/setup SQL."""
    _activity_list(d)
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})
    d.press("添加活动", True)
    d.field("活动名称", fixture_text(activity))
    d.press("保存")
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})


def _choose_note(d: Wire, ordinal: int, title: str, note: str):
    d.press("切换笔记")
    d.press(str(ordinal) + ". " + title)
    _selected(d, note)


def _add_text(d: Wire, title: str, value: str, ordinal: int):
    d.press("新建笔记")
    d.field("笔记标题", fixture_text(title))
    d.press("创建")
    d.app(**{"content-desc": "note-current", "text": title + " · " + str(ordinal) + " / " + str(ordinal)})
    note = _selected(d, d.app(**{"content-desc": "note-selected-id"}).get("text")).get("text")
    d.press("加入文字")
    d.field("文字内容", fixture_text(value))
    # This is setup only. It still uses the real key event to make the native
    # dialog action visible, never EditText.setText or a host fake.
    d.sh("input", "keyevent", "KEYCODE_BACK")
    d.app(**{"content-desc": "文字内容", "text": value, "class": EDIT})
    d.press("保存")
    body = d.app(scroll=True, **{"content-desc": "note-text-" + "x"}) if False else d.app(scroll=True, text=value)
    block = body.get("content-desc", "")[10:]
    need(UUID.fullmatch(block) is not None, "setup text block UUID")
    return note, block


def _editor(d: Wire, block: str, body: str):
    button = d.app(scroll=True, **{"content-desc": "note-edit-" + block, "class": BUTTON})
    d.tap(button)
    return d.app(**{"content-desc": "文字内容", "class": EDIT, "text": body})


def _clear_by_keys(d: Wire, field, old: str):
    need(field.get("text") == old, "clear precondition changed")
    d.tap(field)
    d.sh("input", "keyevent", "KEYCODE_MOVE_END")
    # Delete exactly the observed characters; never rely on setText/select-all.
    d.sh("input", "keyevent", *( ["KEYCODE_DEL"] * len(old)))
    cleared = d.app(**{"content-desc": "文字内容", "class": EDIT, "text": ""})
    need(cleared.get("text", "") == "", "real key clear did not empty EditText")
    return cleared


def _type_exact(d: Wire, field, value: str):
    """Replace the observed text with real key events and verify exact result."""
    fixture_text(value)
    old = field.get("text", "")
    if old:
        field = _clear_by_keys(d, field, old)
    d.tap(field)
    d.sh("input", "text", value)
    return d.app(**{"content-desc": "文字内容", "class": EDIT, "text": value})


def _hide_keyboard_with_back(d: Wire, expected: str):
    before = d.sh("dumpsys", "input_method")
    shown = bool(re.search(r"(?:mInputShown|isInputViewShown)\s*=\s*true", before))
    if shown:
        d.sh("input", "keyevent", "KEYCODE_BACK")
    field = d.app(**{"content-desc": "文字内容", "class": EDIT, "text": expected})
    need(field.get("text") == expected, "keyboard Back altered real field")
    return {"keyboard_was_shown": shown, "purpose": "hide_ime_only", "field_text": expected}


def _cancel_editor(d: Wire):
    # Text cancel is an owned visible Android button; do not send Back here.
    cancel = d.app(text="取消", **{"class": BUTTON})
    d.tap(cancel)
    return {"method": "visible_button_tap", "text": "取消", "keyboard_back_is_not_cancel": True}


def _return_activity(d: Wire):
    d.press("返回活动")
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})


CASE_EMPTY = "empty-save"
CASE_CANCEL = "unsaved-cancel"
CASE_NAMES = (CASE_EMPTY, CASE_CANCEL)


class R16RunFailure(RuntimeError):
    """Raised only after both scheduled cases have had their one attempt."""


def _case_failure(d, case_root: Path, exc: BaseException):
    """Persist the first exception without replacing it with cleanup errors."""
    first = {"type": type(exc).__name__, "message": str(exc),
             "stage": getattr(d, "stage", "case-entry"),
             "traceback": traceback.format_exc()[-12000:]}
    _write_json(case_root / "first-failure.json", first)
    if d is not None and d.last is not None:
        try:
            # Wire.save returns None; the evidence is the named file, not its return.
            d.save("-".join((str(case_root.name), "last-observed")), d.last)
        except Exception:
            pass
    return first


def _shared_preflight(d):
    """Set up only shared product state; no case-owned note or block is created."""
    # The activity is not present on a fresh lane, so do not call _open_activity
    # until after this one-time category/activity creation succeeds.
    _activity_list(d)
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})
    d.press("新建分类")
    d.field("分类名称", "R16Category")
    d.press("保存")
    d.press("添加活动", True)
    d.field("活动名称", "R16Activity")
    d.press("保存")
    d.app(**{"content-desc": c.STATUS, "text": "已保存到本机"})
    return {"activity": "R16Activity", "category": "R16Category"}


def _case_setup(d, case_root: Path, title: str, ordinal: int):
    """Create and baseline one case-owned note/block after shared preflight."""
    activity = "R16EmptyActivity" if title == "R16Empty" else "R16CancelActivity"
    _create_case_activity(d, activity)
    _open_activity(d, activity)
    note, block = _add_text(d, title, "R16Original", 1)
    # Opening/cancelling once creates the readable draft parent. This is setup,
    # and proves later target absence with a successful parent listing.
    _editor(d, block, "R16Original")
    _cancel_editor(d)
    baseline = snapshot(d, case_root, "baseline", d.api)
    listing, files = draft_listing(d, case_root, "baseline")
    slot = draft_path(_owner_from_state(baseline["state"], note), note, block)
    leaf = slot.rsplit("/", 1)[1]
    need(leaf not in files, "case setup unexpectedly has a target draft")
    ids = {"owner": _owner_from_state(baseline["state"], note), "note": note,
           "block": block, "title": title, "activity": activity, "draft_leaf": leaf,
           "draft_path": slot}
    _write_json(case_root / "identities.json", ids)
    return {"baseline": baseline, "baseline_listing": listing,
            "baseline_files": files, "ids": ids}


def _owner_from_state(state, note):
    columns = state["notes"]["columns"]
    activity_index = columns.index("activity_id")
    id_index = columns.index("id")
    rows = [row for row in state["notes"]["rows"] if row[id_index] == note]
    need(len(rows) == 1 and type(rows[0][activity_index]) is int
         and rows[0][activity_index] > 0, "stable positive activity owner missing")
    return rows[0][activity_index]


def _assert_status_node(d, text):
    # NoteEditorScreen writes validation.setText(), content-desc note-draft-status;
    # this is deliberately not a Toast lookup (the source has no Toast here).
    node = d.app(**{"content-desc": "note-draft-status", "class": "android.widget.TextView",
                    "text": text})
    need(node.get("text") == text, "wrong note draft validation status")
    return node


def _empty_case(d, case_root: Path, preflight):
    setup = _case_setup(d, case_root, "R16Empty", 1)
    baseline, ids = setup["baseline"], setup["ids"]
    _open_activity(d, ids["activity"]); _choose_note(d, 1, ids["title"], ids["note"])
    field = _editor(d, ids["block"], "R16Original")
    field = _type_exact(d, field, "R16Draft")
    _hide_keyboard_with_back(d, "R16Draft")
    d.tap(d.app(**{"content-desc": "note-draft-save", "class": BUTTON}))
    d.app(**{"content-desc": "note-draft-status", "text": "草稿已保存，正文未修改。"})
    saved_listing, saved_files = draft_listing(d, case_root, "draft-saved")
    leaf = ids["draft_leaf"]
    need(leaf in saved_files, "saved draft positive control missing")
    draft_before = saved_files[leaf]
    _clear_by_keys(d, d.app(**{"content-desc": "文字内容", "class": EDIT, "text": "R16Draft"}), "R16Draft")
    d.tap(d.app(text="保存", **{"class": BUTTON}))
    _assert_status_node(d, "内容不能为空")
    need(d.app(**{"content-desc": "文字内容", "class": EDIT, "text": ""}).get("text") == "",
         "empty-save refusal lost real field")
    need(d.app(**{"content-desc": "note-draft-recover", "class": BUTTON}).get("enabled") == "true",
         "saved draft was lost on empty-save refusal")
    _cancel_editor(d); _return_activity(d)
    after = snapshot(d, case_root, "after-empty-reject", d.api)
    listing_after, files_after = draft_listing(d, case_root, "after-empty-reject")
    need(after["state"] == baseline["state"], "empty save changed case business state")
    need(files_after.get(leaf) == draft_before, "empty save changed existing draft bytes")
    return {"labels": ["empty_save_with_draft_rejected_readonly"],
            "before": baseline["state_sha256"], "after": after["state_sha256"],
            "draft_path": ids["draft_path"], "draft_leaf": leaf,
            "draft_before_sha256": hashlib.sha256(draft_before).hexdigest(),
            "draft_after_sha256": hashlib.sha256(files_after[leaf]).hexdigest(),
            "directory_before": saved_listing, "directory_after": listing_after,
            "identities": ids}


def _unsaved_case(d, case_root: Path, preflight):
    setup = _case_setup(d, case_root, "R16Cancel", 2)
    baseline, ids = setup["baseline"], setup["ids"]
    _open_activity(d, ids["activity"]); _choose_note(d, 1, ids["title"], ids["note"])
    field = _editor(d, ids["block"], "R16Original")
    _type_exact(d, field, "R16Unsaved")
    keyboard = _hide_keyboard_with_back(d, "R16Unsaved")
    cancel = _cancel_editor(d); _return_activity(d)
    d.app(**{"content-desc": "activity-details-scroll"})
    d.app(scroll=True, **{"content-desc": "note-count-" + str(ids["owner"])})
    d.tap(d.app(scroll=True, text="笔记", **{"class": BUTTON, "enabled": "true", "clickable": "true"}))
    _choose_note(d, 1, ids["title"], ids["note"])
    d.app(scroll=True, **{"content-desc": "note-text-" + ids["block"], "text": "R16Original"})
    # Wire.save is an evidence side effect and returns None. Read d.last after it.
    reopened_root = d.last
    need(reopened_root is not None, "reopened UI root missing")
    # Wire.save writes under its own evidence root and returns None. Copy the
    # named receipt into this case's fixed directory after checking the root.
    d.save("unsaved-cancel-reopened", reopened_root)
    shutil.copyfile(d.f / "unsaved-cancel-reopened.xml", case_root / "reopened.xml")
    need(not any(n.get("text") == "R16Unsaved" for n in reopened_root.iter("node")),
         "unsaved field leaked into reopened note")
    after = snapshot(d, case_root, "after-unsaved-cancel", d.api)
    listing_after, files_after = draft_listing(d, case_root, "after-unsaved-cancel")
    leaf = ids["draft_leaf"]
    need(leaf not in files_after, "unsaved cancel created a draft")
    # Compare only this case's baseline files; unrelated earlier-case files are
    # retained but cannot turn this case into a success.
    for name, raw in setup["baseline_files"].items():
        need(files_after.get(name) == raw, "unsaved cancel changed another draft")
    need(after["state"] == baseline["state"], "unsaved cancel changed case business state")
    return {"labels": ["unsaved_cancel_return_reopen_readonly", "keyboard_back_distinct_from_cancel"],
            "before": baseline["state_sha256"], "after": after["state_sha256"],
            "draft_path": ids["draft_path"], "draft_leaf": leaf,
            "target_absence_proof": listing_after, "keyboard": keyboard, "cancel": cancel,
            "identities": ids}


def _reset_case_surface(d):
    """Return to a clean product surface without altering persisted case state."""
    try:
        d.sh("am", "force-stop", APP)
        d.launch()
    except Exception:
        # Never replace an original case failure with boundary cleanup noise.
        pass


def schedule_cases(shared_preflight, cases, *, fault_case=None, fault_shared=False):
    """The production case dispatcher: shared gate first, then each case once.

    Faults are applied after construction, at this scheduling boundary. Thus the
    host injection tests the same entry used by ``run`` and never a constructor.
    A shared failure produces zero case attempts; a case failure is retained and
    does not prevent later cases from being scheduled.
    """
    if fault_shared:
        try:
            raise RuntimeError("injected shared preflight failure")
        except Exception as exc:
            return {"shared": {"status": "FAIL", "first_failure":
                               {"type": type(exc).__name__, "message": str(exc)}},
                    "cases": [], "attempts": {}}
    try:
        context = shared_preflight()
    except Exception as exc:
        return {"shared": {"status": "FAIL", "first_failure":
                           {"type": type(exc).__name__, "message": str(exc)}},
                "cases": [], "attempts": {}}
    outcomes, attempts = [], {}
    for label, action in cases:
        attempts[label] = attempts.get(label, 0) + 1
        try:
            if fault_case == label:
                raise RuntimeError("injected R16 case failure: " + label)
            value = action(context)
            outcomes.append({"label": label, "status": "PASS", "value": value})
        except Exception as exc:
            outcomes.append({"label": label, "status": "FAIL", "first_failure":
                             {"type": type(exc).__name__, "message": str(exc),
                              "traceback": traceback.format_exc()[-12000:]}})
    return {"shared": {"status": "PASS", "context": context}, "cases": outcomes,
            "attempts": attempts}


def run(root: Path, identity: dict, manifest: str, api: int, wire_factory=Wire, *,
        fault_case=None, fault_shared=False):
    need(api in API_SET, "R16 only API26/API34")
    token_identity = identity if "identity" in identity else {"identity": identity}
    t = c.token(token_identity, manifest, api)
    root.mkdir(parents=True, exist_ok=False)
    d = None
    result = {"schema": 2, "scope": "R16_EMPTY_SAVE_WITH_DRAFT_AND_UNSAVED_CANCEL_RETURN",
              "api": api, "identity": identity, "manifest": manifest, "nonce": t,
              "labels": [], "status": "FAIL", "first_failure": None,
              "release_ready": False, "scenario_runs": {"empty_save": 0, "unsaved_cancel": 0},
              "case_directories": {CASE_EMPTY: "cases/empty-save", CASE_CANCEL: "cases/unsaved-cancel"}}
    try:
        # Upstream has already installed and read back the exact APK. This route
        # only opens the installed product; it intentionally has no install call.
        d = wire_factory(root, t, api)
        case_root = root / "cases"
        case_root.mkdir()
        cases = ((CASE_EMPTY, lambda context: _empty_case(d, case_root / CASE_EMPTY, context)),
                 (CASE_CANCEL, lambda context: _unsaved_case(d, case_root / CASE_CANCEL, context)))
        scheduled = schedule_cases(lambda: _shared_preflight(d), cases,
                                   fault_case=fault_case, fault_shared=fault_shared)
        result["shared_preflight"] = scheduled["shared"]
        if scheduled["shared"]["status"] != "PASS":
            result["first_failure"] = scheduled["shared"]["first_failure"]
        for outcome in scheduled["cases"]:
            label = outcome["label"]
            key = "empty_save" if label == CASE_EMPTY else "unsaved_cancel"
            result["scenario_runs"][key] += 1
            case_dir = case_root / label
            record = {"schema": 1, "label": label, "status": outcome["status"],
                      "attempt": result["scenario_runs"][key], "directory": str(case_dir.relative_to(root))}
            if outcome["status"] == "PASS":
                record.update(outcome["value"])
                result["labels"].extend(record.get("labels", []))
            else:
                failure = {"type": outcome["first_failure"]["type"],
                           "message": outcome["first_failure"]["message"],
                           "stage": getattr(d, "stage", "case"),
                           "traceback": outcome["first_failure"].get("traceback", "")}
                _write_json(case_dir / "first-failure.json", failure)
                if d is not None and d.last is not None:
                    try:
                        tag = label + "-last-observed"
                        d.save(tag, d.last)
                        shutil.copyfile(d.f / (tag + ".xml"), case_dir / "last-observed.xml")
                    except Exception:
                        pass
                record["first_failure"] = failure
                if result["first_failure"] is None:
                    result["first_failure"] = failure
            _write_json(case_dir / "result.json", record)
            _reset_case_surface(d)
        if scheduled["shared"]["status"] == "PASS" and all(x["status"] == "PASS" for x in scheduled["cases"]):
            result["status"] = "PASS"
        else:
            raise R16RunFailure(result["first_failure"] or "R16 case failure")
    except Exception as exc:
        if result["first_failure"] is None:
            result["first_failure"] = {"type": type(exc).__name__, "message": str(exc),
                                       "stage": getattr(d, "stage", "entry"),
                                       "traceback": traceback.format_exc()[-12000:]}
        _write_json(root / "first-failure.json", result["first_failure"])
        raise
    finally:
        result["checks"] = len(result["labels"])
        _write_json(root / "result.json", result)
    return result


def selftest():
    need(fixture_text("R16Original") == "R16Original", "alphanumeric fixture control")
    try:
        fixture_text("R16!")
    except AssertionError:
        pass
    else:
        raise AssertionError("punctuation fixture accepted")
    # These are the actual production scheduling cases, not a constructor fault.
    def ok():
        return "ready"
    def case(label):
        return lambda context: (context.append(label), label)[1]
    for fault in (None, CASE_EMPTY, CASE_CANCEL):
        context, called = [], []
        cases = ((CASE_EMPTY, lambda c: (called.append(CASE_EMPTY), "empty")[1]),
                 (CASE_CANCEL, lambda c: (called.append(CASE_CANCEL), "cancel")[1]))
        got = schedule_cases(lambda: context, cases, fault_case=fault)
        need(got["attempts"] == {CASE_EMPTY: 1, CASE_CANCEL: 1}, "case was not attempted exactly once")
        if fault is None:
            need([x["status"] for x in got["cases"]] == ["PASS", "PASS"], "both cases did not pass")
            need(called == [CASE_EMPTY, CASE_CANCEL], "both passing cases did not run")
        else:
            need([x["status"] for x in got["cases"]] == ["FAIL", "PASS"] if fault == CASE_EMPTY
                 else ["PASS", "FAIL"], "injected case failure did not continue")
            need(called == ([CASE_CANCEL] if fault == CASE_EMPTY else [CASE_EMPTY]),
                 "faulted case call count wrong")
    blocked = schedule_cases(lambda: (_ for _ in ()).throw(RuntimeError("preflight")), cases)
    need(blocked["cases"] == [] and blocked["attempts"] == {}, "shared preflight failure ran a case")
    blocked = schedule_cases(ok, cases, fault_shared=True)
    need(blocked["cases"] == [] and blocked["attempts"] == {}, "injected shared failure ran a case")
    print("R16_HOST_SPLIT scheduler=production-entry cases=2 each_once=1 case1_continue=1 both_pass=1 shared_block=1 constructor_fault=0 PASS; device execution pending")

def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("selftest")
    runp = sub.add_parser("device")
    runp.add_argument("--pair", type=Path, required=True)
    runp.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "selftest":
        selftest(); return
    manifest = json.loads(args.pair.read_text())
    api = int(manifest["api"])
    need(str(api) == __import__("os").environ.get("TEST_API", str(api)), "API manifest mismatch")
    run(args.out, manifest["identity"], manifest["manifest_sha256"], api)


if __name__ == "__main__":
    main()
