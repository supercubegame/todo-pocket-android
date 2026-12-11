"""R15 real-UI changed-body stale-draft operation.

This module runs only inside an already provisioned API26/API34 device lane.
It creates all business rows through ordinary UI, then uses force-stop/relaunch
between the draft session and the independent formal edit. It never writes the
product DB, seeds rows, or treats a host boolean as evidence.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import r5_photo_contract as c
from r5_import_control import APP, Recorder
from r5_daily_resume import hide_keyboard
from r5_photo_device import Wire
from r15_same_title_device import BUTTON, EDIT, UUID
from r15_same_title_fixture import ChangedBodyContract, draft_path, validate_input_fixture

CONFLICT = ChangedBodyContract()
ORIGINAL = CONFLICT.original
DRAFT = CONFLICT.draft()
FORMAL = CONFLICT.formal
TITLE_PREFIX = CONFLICT.title


def _save_xml(root: Path, name: str, xml) -> str:
    path = root / "raw" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(xml).write(path, encoding="utf-8", xml_declaration=True)
    return str(path.relative_to(root))


def _copy_raw(root: Path, source: Path, name: str) -> str:
    # `name` is already repository-relative (normally raw/<file>); do not
    # prepend raw twice, or the record path and bytes diverge.
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source.read_bytes())
    return str(path.relative_to(root))


def _write_json(root: Path, name: str, value) -> str:
    path = root / "raw" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    return str(path.relative_to(root))


def _observe(d, rec, key: str, **attrs):
    node = d.app(tag=key, **attrs)
    rec.pin(key)
    return node


def _setup(d):
    d.launch(); d.press("活动"); d.press("新建分类"); d.field("分类名称", "R15Group"); d.press("保存")
    d.press("添加活动", True); d.field("活动名称", TITLE_PREFIX); d.press("保存")
    d.press(TITLE_PREFIX, True); d.press("笔记", True); d.press("新建笔记")
    d.field("笔记标题", TITLE_PREFIX); d.press("创建")
    d.press("加入文字"); d.field("文字内容", ORIGINAL); hide_keyboard(d); d.press("保存", True)
    body = d.app(scroll=True, text=ORIGINAL)
    note = d.app(**{"content-desc": "note-selected-id"}).get("text")
    desc = body.get("content-desc", "")
    if not UUID.fullmatch(note or "") or not desc.startswith("note-text-") or not UUID.fullmatch(desc[10:]):
        raise AssertionError("stable note/block IDs were not exposed")
    return note, desc[10:]


def _open_editor(d, note, block):
    d.launch(); d.press("活动"); d.press(TITLE_PREFIX, True); d.press("笔记", True)
    d.app(**{"content-desc": "note-selected-id", "text": note})
    d.tap(d.app(**{"content-desc": "note-edit-" + block, "class": BUTTON}))
    return d.app(**{"content-desc": "文字内容", "class": EDIT})


def _replace_and_commit(d, old, new):
    field = d.app(**{"content-desc": "文字内容", "class": EDIT, "text": old})
    d.tap(field)
    d.sh("input", "keyevent", "KEYCODE_MOVE_END")
    d.sh("input", "keyevent", *(["KEYCODE_DEL"] * (len(old) + 1)))
    if d.app(**{"content-desc": "文字内容", "class": EDIT}).get("text") != "":
        raise AssertionError("formal editor replacement did not clear old body")
    d.sh("input", "text", new)
    d.app(**{"content-desc": "文字内容", "class": EDIT, "text": new})
    hide_keyboard(d)
    d.tap(d.app(text="保存", **{"class": BUTTON}))
    d.app(scroll=True, **{"content-desc": "note-text-" + CURRENT_BLOCK[0], "text": new})


def _read_draft(d, owner, note, block):
    path = draft_path(owner, note, block)
    return path, d.private(APP, path)


def _descriptor(root: Path, rel: str) -> dict:
    p=root/rel
    if not p.is_file(): raise AssertionError("missing raw evidence " + rel)
    raw=p.read_bytes()
    import hashlib
    return {"path":rel,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}


def _snapshot_cell(root: Path, stage: str, draft_file: str | None, name: str) -> dict:
    stage_dir = root / stage
    db_candidates = [stage_dir / n for n in ("pocket-v12.db", "pocket-v12.db-wal") if (stage_dir / n).is_file()]
    if not db_candidates:
        raise AssertionError("missing stopped database evidence for " + stage)
    cell = {"stage": stage, "db": [str(p.relative_to(root)) for p in db_candidates]}
    if draft_file:
        p = root / draft_file
        if not p.is_file(): raise AssertionError("missing draft raw evidence " + draft_file)
        cell["draft"] = draft_file
    return {"name": name, **cell}


def run(root: Path, m: dict, manifest: str, api: int):
    if api not in (26, 34): raise AssertionError("R15 requires API26/API34")
    import r5_photo_contract as photo
    nonce = photo.token(m, manifest, api)
    # Do not relax Wire.field; fail host-side if any producer value would be
    # rejected by the pinned R14 fixture input guard.
    validate_input_fixture(nonce)
    root.mkdir(parents=True, exist_ok=False)
    d = Wire(root, nonce, api); info = {"schema": 1, "scope": "changed-body-stale-draft",
        "manifest": manifest, "api": api, "nonce": nonce, "identity": m["identity"],
        "title": TITLE_PREFIX, "original": ORIGINAL, "draft": DRAFT, "formal": FORMAL,
        "points": {}}
    rec = Recorder(root, d, info); rec.save()
    global CURRENT_BLOCK
    try:
        d.stage = "changed-body-setup"
        note, block = _setup(d); CURRENT_BLOCK = (block,)
        info.update({"note": note, "block": block, "title": TITLE_PREFIX}); rec.save()
        d.snap("media-saved")

        # Session 1: save a private draft, then cancel. This must be a real UI action.
        _open_editor(d, note, block)
        field = d.app(**{"content-desc": "文字内容", "class": EDIT, "text": ORIGINAL}); d.tap(field)
        d.sh("input", "keyevent", "KEYCODE_MOVE_END"); d.sh("input", "text", CONFLICT.draft_suffix)
        if d.app(**{"content-desc": "文字内容", "class": EDIT, "text": DRAFT}).get("text") != DRAFT:
            raise AssertionError("draft text differs from ORIGINAL + draft suffix")
        save_draft = d.app(**{"content-desc": "note-draft-save", "class": BUTTON}); d.tap(save_draft)
        _observe(d, rec, "draft-saved", **{"content-desc": "note-draft-status", "text": "草稿已保存，正文未修改。"})
        d.tap(d.app(text="取消", **{"class": BUTTON})); rec.pin("draft-cancel.tap")
        before = d.snap("daily-draft")
        owner = next(n[1] for n in before["notes"] if n[0] == note)
        draft_slot, raw_before = _read_draft(d, owner, note, block)
        raw_before_path = root / "raw" / "draft-before.bin"; raw_before_path.parent.mkdir(exist_ok=True); raw_before_path.write_bytes(raw_before)
        info["draft_slot"] = draft_slot; rec.save()

        # Independent formal path: force-stop and re-enter without touching Recover.
        stop1 = d.sh("am", "force-stop", APP); rec.pin("formal-force-stop")
        if stop1 != "": raise AssertionError("force-stop emitted unexpected stderr/stdout")
        _open_editor(d, note, block)
        _replace_and_commit(d, ORIGINAL, FORMAL)
        formal = d.snap("daily-ledger")
        _, raw_after_formal = _read_draft(d, owner, note, block)
        raw_after_path = root / "raw" / "draft-after-formal.bin"; raw_after_path.write_bytes(raw_after_formal)
        if raw_after_formal != raw_before:
            raise RuntimeError("UNATTESTABLE_BY_CURRENT_UI: formal save auto-cleared or rewrote old draft")

        # Recovery attempt after the formal edit. Capture the actual failure UI XML.
        d.sh("am", "force-stop", APP); rec.pin("recovery-force-stop")
        _open_editor(d, note, block)
        _observe(d, rec, "recovery-canonical", **{"content-desc": "文字内容", "class": EDIT, "text": FORMAL})
        _copy_raw(root, root / "recovery-canonical.xml", "raw/recovery-canonical.xml")
        d.tap(d.app(**{"content-desc": "note-draft-recover", "class": BUTTON})); rec.pin("recover.tap")
        _observe(d, rec, "recover-confirm-dialog", text="恢复草稿？", **{"class": "android.widget.TextView"})
        _copy_raw(root, root / "recover-confirm-dialog.xml", "raw/recover-confirm-dialog.xml")
        d.app(text="恢复", **{"class": BUTTON})
        d.tap(d.app(text="恢复", **{"class": BUTTON})); rec.pin("recover-confirm.tap")
        failure = d.app(tag="recovery-refusal", **{"content-desc": "note-draft-status", "class": "android.widget.TextView"})
        if failure.get("text") != "操作未完成：正文或草稿可能已变化，请保留输入并重新打开。":
            raise AssertionError("recovery did not expose the required failure status")
        recovery_xml = _save_xml(root, "recovery-refusal.xml", d.last)
        d.app(**{"content-desc": "文字内容", "class": EDIT, "text": FORMAL})
        final = d.snap("saved")
        _, raw_final = _read_draft(d, owner, note, block)
        raw_final_path = root / "raw" / "draft-final.bin"; raw_final_path.write_bytes(raw_final)
        # Explicit saved -> force-stop -> relaunch -> UI replay before after copy.
        d.sh("am", "force-stop", APP); rec.pin("saved-after-force-stop")
        _open_editor(d, note, block)
        d.app(**{"content-desc": "文字内容", "class": EDIT, "text": FORMAL})
        d.tap(d.app(text="取消", **{"class": BUTTON})); rec.pin("saved-after-reopen.cancel.tap")
        d.snap("after")

        final_cell = _snapshot_cell(root, "saved", str(raw_final_path.relative_to(root)), "final_after")
        final_cell["db"].append(_descriptor(root, "after/pocket-v12.db"))
        info["cells"] = [
            _snapshot_cell(root, "daily-draft", str(raw_before_path.relative_to(root)), "precondition"),
            _snapshot_cell(root, "daily-ledger", str(raw_after_path.relative_to(root)), "mutating_edit"),
            {"name": "recovery_ui", "ui": recovery_xml},
            final_cell,
        ]
        record_now = json.loads((root / "record.json").read_text())
        info["points"] = record_now.get("points", {})
        rec.save(); (root / "record.json").write_text(json.dumps(info, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        return info
    except Exception as exc:
        (root / "first-failure.json").write_text(json.dumps({"stage": d.stage, "error": str(exc), "attempts": 1}, ensure_ascii=False, indent=2) + "\n")
        raise
