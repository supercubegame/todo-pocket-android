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
    p = root / rel
    if not p.is_file(): raise AssertionError("missing raw evidence: " + rel)
    return p.read_bytes()

def _target(st, note, block):
    rows = [x for x in st["blocks"] if x[0] == note and x[1] == block]
    if len(rows) != 1: raise AssertionError("changed-body target row missing/ambiguous")
    return rows[0]

def _check_cells(folder, cells):
    if [x.get("name") for x in cells or []] != ["precondition", "mutating_edit", "recovery_ui", "final_after"]:
        raise AssertionError("changed-body four-cell order missing")
    for cell in cells:
        if cell["name"] == "recovery_ui":
            raw = _raw(folder, cell["ui"])
            root = ET.fromstring(raw)
            hits = [n for n in root.iter("node") if n.get("package") == APP and n.get("content-desc") == "note-draft-status" and n.get("text") == "操作未完成：正文或草稿可能已变化，请保留输入并重新打开。" and n.get("class") == "android.widget.TextView" and n.get("visible-to-user") != "false" and n.get("bounds") != "[0,0][0,0]"]
            if len(hits) != 1: raise AssertionError("raw recovery refusal UI missing/hidden/wrong type")
            continue
        dbs = cell.get("db", [])
        if not dbs: raise AssertionError("raw DB cell missing")
        for rel in dbs + ([cell["draft"]] if cell.get("draft") else []): _raw(folder, rel)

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
    canonical=ET.fromstring(_raw(folder,"raw/recovery-canonical.xml"))
    _visible(canonical, **{"content-desc":"文字内容", "class":"android.widget.EditText", "text":contract.formal})
    dialog=ET.fromstring(_raw(folder,"raw/recover-confirm-dialog.xml"))
    _visible(dialog, **{"class":"android.widget.TextView", "text":"恢复草稿？"})
    _visible(dialog, **{"class":"android.widget.Button", "text":"恢复"})
    refusal=ET.fromstring(_raw(folder,"raw/recovery-refusal.xml"))
    _visible(refusal, **{"content-desc":"note-draft-status", "class":"android.widget.TextView", "text":"操作未完成：正文或草稿可能已变化，请保留输入并重新打开。"})
    for stage in STAGES: c.stop_check(folder, stage, api)
    states = {stage: c.states(folder, stage) for stage in STAGES}
    before, formal, final = states["daily-draft"], states["daily-ledger"], states["saved"]
    owner_rows = [n for n in before["notes"] if n[0] == note]
    if len(owner_rows) != 1 or owner_rows[0][2] != title: raise AssertionError("wrong target note")
    old, new, fin = _target(before, note, block), _target(formal, note, block), _target(final, note, block)
    if old[4] != contract.original or new[4] != contract.formal or fin[4] != contract.formal: raise AssertionError("wrong canonical text sequence")
    if formal["revision"] != [(1, before["revision"][0][1] + 1)] or final != formal: raise AssertionError("formal/refusal changed revision or state")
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
                "recovery_ui": ["raw/recovery-canonical.xml", "raw/recover-confirm-dialog.xml", "raw/recovery-refusal.xml"],
                "final_after": ["saved/pocket-v12.db", "raw/draft-final.bin", "after/pocket-v12.db"]
            }}

if __name__ == "__main__":
    import sys
    if len(sys.argv) != 5: raise SystemExit("usage: r15_changed_body_replay.py EVIDENCE MANIFEST API NONCE")
    print(json.dumps(verify(Path(sys.argv[1]),sys.argv[2],int(sys.argv[3]),sys.argv[4]),ensure_ascii=False,indent=2))
