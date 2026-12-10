"""R15 device helper: real UI only, read-only remote evidence.

This is a focused addition to the pinned R14 device stack.  It uses existing
`r5_photo_device.Wire`, `r5_photo_contract`, `r5_import_control.Recorder`, and
`r5_daily_resume.hide_keyboard`; it does not seed SQLite, push code, start CI,
or invoke Gradle.  Call `run(...)` only from an already authorized device lane.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import r5_photo_contract as c
from r5_import_control import APP, Recorder
from r5_daily_resume import hide_keyboard
from r5_photo_device import Wire
from r15_same_title_fixture import PairContract, draft_path, validate_input_fixture

EDIT = "android.widget.EditText"
BUTTON = "android.widget.Button"
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def select_note(d, title: str, index: int, note: str):
    """Select by displayed ordinal, then verify the stable ID returned by UI."""
    d.launch(); d.press("活动"); d.press("Campaign" + d.t[:8], True); d.press("笔记", True)
    d.press("切换笔记"); d.press(f"{index}. {title}")
    d.app(**{"content-desc": "note-selected-id", "text": note})


def add_text(d, text: str):
    d.press("加入文字"); d.field("文字内容", text); hide_keyboard(d); d.press("保存", True)
    d.app(scroll=True, text=text)


def text_block(d, text: str) -> str:
    n = d.app(scroll=True, text=text)
    desc = n.get("content-desc", "")
    if not desc.startswith("note-text-") or not UUID.fullmatch(desc[10:]):
        raise AssertionError("ordinary text has no stable note-text UUID")
    return desc[10:]


def observe(d, r: Recorder, key: str, **attrs):
    # Wire.app(tag=...) stores the complete hierarchy, not only the matched node.
    root = d.app(tag=key, **attrs)
    r.pin(key)
    return d.last


def observe_disabled(d, r: Recorder, key: str, desc: str):
    root = d.xml()
    hits = [n for n in root.iter("node") if n.get("package") == APP
            and n.get("content-desc") == desc and n.get("visible-to-user") != "false"
            and n.get("bounds") != "[0,0][0,0]"]
    if len(hits) != 1:
        raise AssertionError("missing disabled control: " + desc)
    r.pin(key); d.save(key, root)
    return hits[0], root


def append_and_save_draft(d, r: Recorder, old: str, draft: str, note_block: str):
    n = d.app(**{"content-desc": "文字内容", "class": EDIT, "text": old})
    d.tap(n); r.pin("a-editor-open.tap")
    focus = d.app(**{"content-desc": "文字内容", "class": EDIT, "text": old})
    if focus.get("focused") != "true":
        raise AssertionError("text field did not own input focus")
    r.pin("a-focus"); d.sh("input", "keyevent", "KEYCODE_MOVE_END"); r.pin("a-focus.end")
    d.sh("input", "text", draft[len(old):]); r.pin("a-focus.type")
    observe(d, r, "a-draft-input", **{"content-desc": "文字内容", "class": EDIT, "text": draft})
    tap = d.app(**{"content-desc": "note-draft-save", "class": BUTTON})
    d.tap(tap); r.pin("a-save-draft.tap")
    observe(d, r, "a-draft-status", **{"content-desc": "note-draft-status", "text": "草稿已保存，正文未修改。"})
    cancel = d.app(text="取消", **{"class": BUTTON}); d.tap(cancel); r.pin("a-cancel.tap")


def run(root: Path, m: dict, manifest: str, api: int):
    """Execute only the same-title UI scenario; returns replay JSON."""
    if api not in (26, 34):
        raise AssertionError("R15 requires API26 or API34")
    t = c.token(m, manifest, api)
    # Keep the pinned [A-Za-z0-9]+ Wire.field/input text guard unchanged.
    validate_input_fixture(t)
    root.mkdir(parents=True, exist_ok=False)
    d = Wire(root, t, api)
    contract = PairContract(); title = contract.title(t)
    info = {"schema": 1, "manifest": manifest, "api": api, "nonce": t,
            "identity": m["identity"], "points": {}, "owners": {}, "stages": ["media-saved", "daily-draft", "daily-ledger", "saved", "after"]}
    rec = Recorder(root, d, info); rec.save()
    try:
        # Existing app entry path; all writes below are user-visible UI actions.
        d.launch(); d.press("活动"); d.press("新建分类"); d.field("分类名称", "Group" + t[:8]); d.press("保存")
        d.press("添加活动", True); d.field("活动名称", "Campaign" + t[:8]); d.press("保存"); d.press("Campaign" + t[:8], True); d.press("笔记", True)
        d.press("新建笔记"); d.field("笔记标题", title); d.press("创建")
        a_note = d.app(**{"content-desc": "note-selected-id"}).get("text")
        if not UUID.fullmatch(a_note): raise AssertionError("A note ID absent")
        add_text(d, contract.a_body); a_block = text_block(d, contract.a_body)
        d.press("新建笔记"); d.field("笔记标题", title); d.press("创建")
        b_note = d.app(**{"content-desc": "note-selected-id"}).get("text")
        if not UUID.fullmatch(b_note) or a_note == b_note: raise AssertionError("B is not a distinct same-title note")
        add_text(d, contract.b_body); b_block = text_block(d, contract.b_body)
        info["owners"].update({"a-note": a_note, "b-note": b_note, "a-block": a_block, "b-block": b_block}); rec.save()
        d.snap("media-saved")
        select_note(d, title, 1, a_note); observe(d, rec, "a-body", **{"content-desc": "note-text-" + a_block, "text": contract.a_body})
        d.tap(d.app(**{"content-desc": "note-edit-" + a_block, "class": BUTTON})); rec.pin("a-edit.tap")
        append_and_save_draft(d, rec, contract.a_body, contract.a_draft(), a_block)
        owner = 0
        # Existing snapshot helper performs stop-and-copy and read-only DB checks.
        pre = d.snap("daily-draft"); owner = next(n[1] for n in pre["notes"] if n[0] == a_note)
        a_path = draft_path(owner, a_note, a_block); b_path = draft_path(owner, b_note, b_block)
        rec.cmd("draft-a-before", "exec-out", "run-as", APP, "cat", a_path)
        (root / "draft-a-before.bin").write_bytes((root / "commands" / f"{d.seq:04d}.out").read_bytes())
        # B is selected by ordinal and stable ID, never by title alone.
        select_note(d, title, 2, b_note); observe(d, rec, "b-body", **{"content-desc": "note-text-" + b_block, "text": contract.b_body})
        d.tap(d.app(**{"content-desc": "note-edit-" + b_block, "class": BUTTON})); rec.pin("b-edit.tap")
        observe(d, rec, "b-canonical", **{"content-desc": "文字内容", "class": EDIT, "text": contract.b_body})
        _, _ = observe_disabled(d, rec, "b-no-recovery", "note-draft-recover")
        observe(d, rec, "b-refusal", **{"content-desc": "note-draft-status", "text": "暂无已保存草稿；正文不能为空。"})
        parent, leaf = b_path.rsplit('/', 1)
        listing = rec.cmd("draft-b-absence", "shell", "-n", "-T", "run-as", APP, "ls", "-1", parent)
        if (root / "commands" / f"{d.seq:04d}.err").read_bytes() or leaf.encode() in listing.splitlines() or a_path.rsplit('/',1)[1].encode() not in listing.splitlines():
            raise AssertionError("B absence unproven or A positive control missing")
        (root / "draft-b-absence.json").write_text(json.dumps({"path": b_path, "listing_sha256": c.digest(listing)}) + "\n")
        cancel = d.app(text="取消", **{"class": BUTTON}); d.tap(cancel); rec.pin("b-cancel.tap")
        after_b = d.snap("daily-ledger")
        rec.cmd("draft-a-after-b", "exec-out", "run-as", APP, "cat", a_path)
        (root / "draft-a-after-b.bin").write_bytes((root / "commands" / f"{d.seq:04d}.out").read_bytes())
        # Return to A and recover explicitly. The confirmation and restored input
        # are separately observed; no automatic replacement is accepted.
        select_note(d, title, 1, a_note); d.tap(d.app(**{"content-desc": "note-edit-" + a_block, "class": BUTTON})); rec.pin("a-reopen.tap")
        observe(d, rec, "a-recovered", **{"content-desc": "note-draft-recover", "class": BUTTON})
        d.tap(d.app(**{"content-desc": "note-draft-recover", "class": BUTTON})); rec.pin("a-recover.tap")
        observe(d, rec, "a-recover-confirm", text="恢复草稿？", **{"class": "android.widget.TextView"})
        d.tap(d.app(text="恢复", **{"class": BUTTON})); rec.pin("a-recover-confirm.tap")
        observe(d, rec, "a-recovered-input", **{"content-desc": "文字内容", "class": EDIT, "text": contract.a_draft()})
        f = d.app(**{"content-desc": "文字内容", "class": EDIT, "text": contract.a_draft()}); d.tap(f); rec.pin("a-focus-final")
        d.sh("input", "keyevent", "KEYCODE_MOVE_END"); rec.pin("a-focus-final.end"); d.sh("input", "text", contract.final_suffix); rec.pin("a-focus-final.type")
        observe(d, rec, "a-finished-input", **{"content-desc": "文字内容", "class": EDIT, "text": contract.a_final()})
        d.tap(d.app(text="保存", **{"class": BUTTON})); rec.pin("a-commit.tap")
        observe(d, rec, "a-finished", **{"content-desc": "note-text-" + a_block, "text": contract.a_final()})
        d.snap("saved"); rec.cmd("draft-a-after-commit", "exec-out", "run-as", APP, "cat", a_path)
        (root / "draft-a-after-commit.bin").write_bytes((root / "commands" / f"{d.seq:04d}.out").read_bytes())
        # Explicit saved -> force-stop -> relaunch -> UI replay before after copy.
        d.sh("am", "force-stop", APP); rec.pin("saved-after-force-stop")
        select_note(d, title, 1, a_note)
        observe(d, rec, "saved-after-reopen", **{"content-desc": "note-text-" + a_block, "text": contract.a_final()})
        d.tap(d.app(text="返回活动", **{"class": BUTTON})); rec.pin("saved-after-reopen.cancel.tap")
        d.snap("after")
        (root / "owners.json").write_text(json.dumps(info["owners"], indent=2) + "\n")
        # Replay is intentionally separate; this call only makes the helper
        # convenient when the parent explicitly asks for a local readback.
        return info
    except Exception as exc:
        (root / "first-failure.json").write_text(json.dumps({"attempts": 1, "stage": getattr(d, "stage", "r15"), "error": str(exc)}, indent=2) + "\n")
        raise
