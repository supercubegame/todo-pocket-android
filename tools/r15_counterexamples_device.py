"""Single API26/API34 lane adapter for the two R15 counterexamples.

The two cases run in separate app-data namespaces by an observed `pm clear`
with an independent readback before each UI scenario. The old R14 A/B control
is not called. Each case emits four raw evidence cells and is replayed before
counterexamples.json is written.
"""
from __future__ import annotations
import hashlib, json, shutil
from pathlib import Path
from r5_import_control import APP
import r5_photo_contract as c
from r15_same_title_device import Wire
from r15_same_title_device import run as run_same_title
from r15_same_title_replay import verify as replay_same_title
from r15_changed_body_device import run as run_changed_body
from r15_changed_body_replay import verify as replay_changed_body


def _clear_data(root: Path, api: int, nonce: str):
    root.mkdir(parents=True, exist_ok=False)
    d = Wire(root, nonce, api)
    out = d.sh("pm", "clear", APP)
    if out != "Success": raise AssertionError("pm clear was not acknowledged")
    # A cleared package must not expose the previous app DB or draft files.
    listing = d.sh("run-as", APP, "sh", "-c", "ls databases files/note-drafts 2>/dev/null || true")
    if listing.strip(): raise AssertionError("case data was not isolated before UI setup")
    (root / "isolation.json").write_text(json.dumps({"package": APP, "pm_clear_stdout": out, "post_clear_listing": listing}, indent=2) + "\n")
    return d


def _raw(root: Path, rel: str):
    p = root / rel
    if not p.is_file(): raise AssertionError("four-cell raw file missing: " + str(p))
    raw = p.read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _cells(case: str, root: Path):
    if case == "same_title_foreign_note":
        specs = [
            ("precondition", ["daily-draft/pocket-v12.db"], ["draft-a-before.bin"]),
            ("mutating_edit", ["daily-ledger/pocket-v12.db"], ["draft-a-after-b.bin"]),
            ("recovery_ui", [], ["a-recover-confirm.xml", "a-recovered-input.xml"]),
            ("final_after", ["after/pocket-v12.db", "saved/pocket-v12.db"], ["saved-after-reopen.xml", "draft-a-after-commit.bin"]),
        ]
    elif case == "changed_body_stale_draft":
        specs = [
            ("precondition", ["daily-draft/pocket-v12.db"], ["raw/draft-before.bin"]),
            ("mutating_edit", ["daily-ledger/pocket-v12.db"], ["raw/draft-after-formal.bin"]),
            ("recovery_ui", [], ["raw/recovery-canonical.xml", "raw/recover-confirm-dialog.xml", "raw/recovery-refusal.xml"]),
            ("final_after", ["saved/pocket-v12.db"], ["raw/draft-final.bin"]),
        ]
    else: raise ValueError(case)
    out=[]
    for name,dbs,files in specs:
        row={"name":name,"raw":[]}
        for rel in dbs+files: row["raw"].append(_raw(root, rel))
        out.append(row)
    return out


def run(root: Path, m: dict, manifest: str, api: int):
    if api not in (26,34): raise AssertionError("R15 API lane must be 26 or 34")
    root.mkdir(parents=True, exist_ok=False)
    identity=m["identity"]; nonce=f'{identity["run"]}-{identity["attempt"]}-{api}-r15'
    same_root=root / "same_title"; changed_root=root / "changed_body"
    _clear_data(root / "isolation-same", api, nonce + "-same")
    run_same_title(same_root, m, manifest, api)
    same_replay = replay_same_title(same_root, manifest, api, c.token(m, manifest, api))
    same_cells = _cells("same_title_foreign_note", same_root)
    _clear_data(root / "isolation-changed", api, nonce + "-changed")
    run_changed_body(changed_root, m, manifest, api)
    changed_replay = replay_changed_body(changed_root, manifest, api, json.loads((changed_root/'record.json').read_text())["nonce"])
    changed_cells = _cells("changed_body_stale_draft", changed_root)
    cases = [
        {"id":"same_title_foreign_note", "case_root":"same_title", "replay":same_replay, "cells":same_cells},
        {"id":"changed_body_stale_draft", "case_root":"changed_body", "replay":changed_replay, "cells":changed_cells},
    ]
    report={"schema":2,"scope":"r15-draft-negative-controls","api":api,"identity":identity,
            "manifest":manifest,"attempt":identity["attempt"],"old_ab_artifacts":[],"cases":cases}
    (root / "counterexamples.json").write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    return report
