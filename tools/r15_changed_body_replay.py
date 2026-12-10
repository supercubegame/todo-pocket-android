"""Read-only semantic replay for changed_body_stale_draft."""
from __future__ import annotations
import hashlib, json, struct
from pathlib import Path
from xml.etree import ElementTree as ET
import r5_photo_contract as c
from r5_import_control import APP
from r15_same_title_fixture import ChangedBodyContract, validate_input_fixture, verify_draft, ordinary_base, draft_slot

STAGES = ("daily-draft", "daily-ledger", "saved", "after")

def _raw(root, rel):
    """Read a path or a strict path/length/SHA descriptor from the archive.

    Older R17 records use a plain path for most artifacts but a descriptor for
    the duplicate ``after`` database.  Treating that descriptor as a path was
    the original #17 replay crash and, worse, skipped its promised byte/hash
    check.  Keep the archive immutable and verify the descriptor here.
    """
    descriptor = rel if isinstance(rel, dict) else None
    if descriptor is not None:
        if set(descriptor) != {"path", "bytes", "sha256"}:
            raise AssertionError("raw descriptor has extra/missing fields")
        rel = descriptor["path"]
        if type(descriptor["bytes"]) is not int or not isinstance(descriptor["sha256"], str):
            raise AssertionError("raw descriptor shape invalid: " + repr(rel))
        if len(descriptor["sha256"]) != 64 or any(ch not in "0123456789abcdef" for ch in descriptor["sha256"]):
            raise AssertionError("raw descriptor hash invalid: " + repr(rel))
    if not isinstance(rel, str) or not rel or rel.startswith("/") or ".." in Path(rel).parts:
        raise AssertionError("raw evidence path escapes case root: " + repr(rel))
    p = root / rel
    if not p.is_file(): raise AssertionError("missing raw evidence: " + rel)
    raw = p.read_bytes()
    if descriptor is not None:
        if len(raw) != descriptor["bytes"]:
            raise AssertionError("raw byte count mismatch: " + rel)
        if hashlib.sha256(raw).hexdigest() != descriptor["sha256"]:
            raise AssertionError("raw hash mismatch: " + rel)
    return raw

def _target(st, note, block):
    rows = [x for x in st["blocks"] if x[0] == note and x[1] == block]
    if len(rows) != 1: raise AssertionError("changed-body target row missing/ambiguous")
    return rows[0]

def _check_cells(folder, cells):
    if [x.get("name") for x in cells or []] != ["precondition", "mutating_edit", "recovery_ui", "final_after"]:
        raise AssertionError("changed-body four-cell order missing")
    seen = set()
    for cell in cells:
        if not isinstance(cell, dict):
            raise AssertionError("changed-body cell is not an object")
        name = cell["name"]
        if name == "recovery_ui":
            rel = cell.get("ui")
            if not isinstance(rel, str):
                raise AssertionError("recovery UI path missing")
            raw = _raw(folder, rel)
            root = ET.fromstring(raw)
            hits = [n for n in root.iter("node") if n.get("package") == APP and n.get("content-desc") == "note-draft-status" and n.get("text") == "操作未完成：正文或草稿可能已变化，请保留输入并重新打开。" and n.get("class") == "android.widget.TextView" and n.get("visible-to-user") != "false" and n.get("bounds") != "[0,0][0,0]"]
            if len(hits) != 1: raise AssertionError("raw recovery refusal UI missing/hidden/wrong type")
            seen.add(rel)
            continue
        dbs = cell.get("db", [])
        if not dbs: raise AssertionError("raw DB cell missing")
        for rel in [*dbs, *([cell["draft"]] if cell.get("draft") else [])]:
            path = rel.get("path") if isinstance(rel, dict) else rel
            if path in seen: raise AssertionError("duplicate raw artifact across cells: " + str(path))
            seen.add(path)
            _raw(folder, rel)

def _command(folder, points, key, *, tap=True):
    if key not in points: raise AssertionError("missing action point: "+key)
    p=folder/"commands"/(f"{int(points[key]):04d}.json")
    if not p.is_file(): raise AssertionError("missing action command: "+key)
    row=json.loads(p.read_bytes()); argv=row.get("argv",[])
    if row.get("exit") != 0 or row.get("attempts") != 1 or not isinstance(argv,list) or (tap and "tap" not in argv):
        raise AssertionError("action was not a single successful real action: "+key)
    return row


def _visible(root, **attrs):
    hits=[n for n in root.iter("node") if n.get("package")==APP and n.get("visible-to-user")!="false" and n.get("bounds")!="[0,0][0,0]" and all(n.get(k)==v for k,v in attrs.items())]
    if len(hits)!=1: raise AssertionError("missing/ambiguous visible node: "+repr(attrs))
    return hits[0]

def verify(folder: Path, manifest: str, api: int, nonce: str):
    rec = json.loads((folder / "record.json").read_bytes())
    if rec.get("schema") != 1 or rec.get("scope") != "changed-body-stale-draft": raise AssertionError("wrong changed-body scope")
    if rec.get("manifest") != manifest or rec.get("api") != api or rec.get("nonce") != nonce: raise AssertionError("mixed run/manifest/API")
    identity = rec.get("identity")
    if not isinstance(identity, dict) or c.token({"identity": identity}, manifest, api) != nonce:
        raise AssertionError("changed-body nonce is not derived from current identity/manifest/API")
    note, block, title = rec["note"], rec["block"], rec["title"]
    contract = ChangedBodyContract()
    validate_input_fixture(nonce)
    if (title != contract.title or rec.get("original", contract.original) != contract.original
            or rec.get("formal", contract.formal) != contract.formal):
        raise AssertionError("changed-body input contract mismatch")
    _check_cells(folder, rec.get("cells"))
    points=rec.get("points",{})
    stop= _command(folder,points,"saved-after-force-stop",tap=False)
    if stop.get("argv",[])[-3:] != ["am","force-stop",APP]: raise AssertionError("saved/after force-stop is not the app")
    for key in ("recover.tap","recover-confirm.tap"):
        _command(folder,points,key)
    def evidence_path(*names):
        for name in names:
            if (folder / name).is_file():
                return name
        raise AssertionError("missing raw UI evidence: " + ", ".join(names))
    canonical_path = evidence_path("raw/recovery-canonical.xml", "recovery-canonical.xml")
    confirm_path = evidence_path("raw/recover-confirm-dialog.xml", "recover-confirm-dialog.xml")
    refusal_path = evidence_path("raw/recovery-refusal.xml", "recovery-refusal.xml")
    canonical=ET.fromstring(_raw(folder,canonical_path))
    _visible(canonical, **{"content-desc":"文字内容", "class":"android.widget.EditText", "text":contract.formal})
    dialog=ET.fromstring(_raw(folder,confirm_path))
    _visible(dialog, **{"class":"android.widget.TextView", "text":"恢复草稿？"})
    _visible(dialog, **{"class":"android.widget.Button", "text":"恢复"})
    refusal=ET.fromstring(_raw(folder,refusal_path))
    _visible(refusal, **{"content-desc":"note-draft-status", "class":"android.widget.TextView", "text":"操作未完成：正文或草稿可能已变化，请保留输入并重新打开。"})
    for stage in STAGES: c.stop_check(folder, stage, api)
    states = {stage: c.states(folder, stage) for stage in STAGES}
    before, formal, final, after = (states["daily-draft"], states["daily-ledger"], states["saved"], states["after"])
    owner_rows = [n for n in before["notes"] if n[0] == note]
    if len(owner_rows) != 1 or owner_rows[0][2] != title: raise AssertionError("wrong target note")
    old, new, fin = _target(before, note, block), _target(formal, note, block), _target(final, note, block)
    if old[4] != contract.original or new[4] != contract.formal or fin[4] != contract.formal: raise AssertionError("wrong canonical text sequence")
    if formal["revision"] != [(1, before["revision"][0][1] + 1)] or final != formal: raise AssertionError("formal/refusal changed revision or state")
    if after != final: raise AssertionError("post-recovery/readback SQLite state changed")
    unrelated=lambda st:[x for x in st["blocks"] if x[:2] != (note,block)]
    if unrelated(before) != unrelated(formal): raise AssertionError("formal edit changed unrelated blocks")
    owner = owner_rows[0][1]
    apath = "files/note-drafts/" + hashlib.sha256(draft_slot(owner,note,block)).hexdigest() + ".draft"
    raw_before, raw_formal, raw_final = (_raw(folder, "raw/"+x) for x in ("draft-before.bin","draft-after-formal.bin","draft-final.bin"))
    if not (raw_before == raw_formal == raw_final): raise AssertionError("old draft raw bytes changed")
    base = ordinary_base(owner, title, note, block, contract.original)
    token = verify_draft(raw_before, owner, note, block, base, contract.draft())
    return {"id":"changed_body_stale_draft", "status":"PASS", "replay":"raw_sqlite_wire_ui", "token":token,
            "draft_sha256":hashlib.sha256(raw_before).hexdigest(), "canonical_before":old[4],
            "canonical_after_formal":new[4], "canonical_after_refusal":fin[4],
            "revision_before":before["revision"][0][1], "revision_after_formal":formal["revision"][0][1],
            "four_raw_cells":[x["name"] for x in rec["cells"]],
            "artifacts": {
                "precondition": ["daily-draft/pocket-v12.db", "raw/draft-before.bin"],
                "mutating_edit": ["daily-ledger/pocket-v12.db", "raw/draft-after-formal.bin"],
                "recovery_ui": [canonical_path, confirm_path, refusal_path],
                "final_after": ["saved/pocket-v12.db", "after/pocket-v12.db", "raw/draft-final.bin"]
            }}

if __name__ == "__main__":
    import sys
    if len(sys.argv) != 5: raise SystemExit("usage: r15_changed_body_replay.py EVIDENCE MANIFEST API NONCE")
    print(json.dumps(verify(Path(sys.argv[1]),sys.argv[2],int(sys.argv[3]),sys.argv[4]),ensure_ascii=False,indent=2))
