"""Strict raw-evidence replay gate for R15.

No reported PASS/boolean is trusted for the four cells.  The gate recomputes
bytes and hashes from files downloaded from each API lane, parses the original
UI XML, and delegates the stopped-state SQLite/draft-wire replay to each case
replayer.  It performs no ADB, network, or write operation.
"""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path

APIS=(26,34)
CASES=("same_title_foreign_note","changed_body_stale_draft")
CELLS=("precondition","mutating_edit","recovery_ui","final_after")
CASE_ARTIFACTS={
 "same_title_foreign_note": {
  "precondition":["daily-draft/pocket-v12.db","draft-a-before.bin","a-body.xml"],
  "mutating_edit":["daily-ledger/pocket-v12.db","draft-a-after-b.bin","b-no-recovery.xml"],
  "recovery_ui":["a-recover-confirm.xml","a-recovered-input.xml"],
  "final_after":["after/pocket-v12.db","saved/pocket-v12.db","saved-after-reopen.xml","draft-a-after-commit.bin"]},
 "changed_body_stale_draft": {
  "precondition":["daily-draft/pocket-v12.db","raw/draft-before.bin"],
  "mutating_edit":["daily-ledger/pocket-v12.db","raw/draft-after-formal.bin"],
  "recovery_ui":["raw/recovery-canonical.xml","raw/recover-confirm-dialog.xml","raw/recovery-refusal.xml"],
  "final_after":["saved/pocket-v12.db","after/pocket-v12.db","raw/draft-final.bin"]}}
SHA256=lambda x: isinstance(x,str) and len(x)==64 and all(c in "0123456789abcdef" for c in x)

def require(ok, reason):
    if not ok: raise ValueError(reason)

def _lane_dir(root: Path, api: int) -> Path:
    base=root/(f"device-{api}")
    for p in (base/"r15",base/"r5-evidence"/"r15"):
        if (p/"counterexamples.json").is_file(): return p
    raise ValueError(f"missing R15 API{api} counterexamples.json")

def _raw(root: Path, descriptor: dict):
    require(set(descriptor)=={"path","bytes","sha256"},"raw descriptor has extra/missing fields")
    rel=descriptor["path"]
    require(isinstance(rel,str) and rel and not rel.startswith("/") and ".." not in Path(rel).parts,"raw path escapes case root")
    p=root/rel; require(p.is_file(),"missing raw evidence: "+rel)
    raw=p.read_bytes(); require(type(descriptor["bytes"]) is int and descriptor["bytes"]==len(raw),"raw byte count mismatch: "+rel)
    require(SHA256(descriptor["sha256"]) and descriptor["sha256"]==hashlib.sha256(raw).hexdigest(),"raw hash mismatch: "+rel)
    return raw

def _cells(case: dict, case_dir: Path):
    case_id=case.get("id"); require(case_id in CASE_ARTIFACTS,"unknown R15 case")
    cells=case.get("cells")
    require(type(cells) is list and [x.get("name") for x in cells if isinstance(x,dict)]==list(CELLS),"R15 four raw cells missing/order changed")
    seen=[]
    for cell in cells:
        name=cell["name"]; expected=CASE_ARTIFACTS[case_id][name]
        raw_desc=cell.get("raw")
        require(type(raw_desc) is list and [x.get("path") for x in raw_desc]==expected,"case file list/mapping mismatch: "+name)
        for descriptor in raw_desc:
            require(descriptor["path"] not in seen,"duplicate raw artifact across cells")
            seen.append(descriptor["path"]); _raw(case_dir,descriptor)
    require(set(seen)==set(sum(CASE_ARTIFACTS[case_id].values(),[])),"case raw file set mismatch")
    replay=case.get("replay")
    require(type(replay) is dict and replay.get("artifacts")==CASE_ARTIFACTS[case_id],"reported replay artifact map is not canonical")


def validate_lane(row: dict, api: int, identity: dict, manifest: str, lane_dir: Path|None=None, run_replays=False):
    require(type(row) is dict and row.get("schema")==2,"bad R15 lane schema")
    require(row.get("scope")=="r15-draft-negative-controls" and row.get("api")==api,"wrong R15 scope/API")
    require(row.get("identity")==identity and row.get("manifest")==manifest,"mixed candidate/run/manifest")
    require(row.get("attempt")=="1" and row.get("old_ab_artifacts")==[],"attempt/old-A-B evidence mismatch")
    cases=row.get("cases");require(type(cases) is list and [x.get("id") for x in cases]==list(CASES),"need exactly two ordered R15 cases")
    require(lane_dir is not None,"lane directory required for raw replay")
    roots=[case.get("case_root") for case in cases]
    require(roots==["same_title","changed_body"] and len(set(roots))==2,"case roots must be the two distinct fixed directories")
    lane_real=lane_dir.resolve()
    for case in cases:
        rel=Path(case["case_root"])
        require(not rel.is_absolute() and ".." not in rel.parts,"case_root escapes lane")
        case_dir=(lane_dir/rel).resolve()
        require(case_dir.parent==lane_real and case_dir.is_dir(),"case_root outside lane")
        _cells(case,case_dir)
        record_file=case_dir/"record.json";require(record_file.is_file(),"case record missing")
        record=json.loads(record_file.read_bytes())
        require(record.get("identity")==identity and record.get("manifest")==manifest and record.get("api")==api,"case identity/manifest mismatch")
        import r5_photo_contract as photo
        require(record.get("nonce")==photo.token({"identity":identity},manifest,api),"case nonce is not current-build derived")
    if run_replays:
        import r15_same_title_replay as same
        import r15_changed_body_replay as changed
        same_case,changed_case=cases
        nonce=json.loads((lane_dir/same_case["case_root"]/"record.json").read_text())["nonce"]
        computed=same.verify(lane_dir/same_case["case_root"],manifest,api,nonce)
        require(computed==same_case["replay"],"same-title report replay differs from raw replay")
        require(computed.get("read_only_replay") is True,"same-title replay did not complete")
        nonce=json.loads((lane_dir/changed_case["case_root"]/"record.json").read_text())["nonce"]
        computed=changed.verify(lane_dir/changed_case["case_root"],manifest,api,nonce)
        require(computed==changed_case["replay"],"changed-body report replay differs from raw replay")
        require(computed.get("id")=="changed_body_stale_draft" and computed.get("four_raw_cells")==list(CELLS),"changed-body replay did not complete")
    return True

def validate_report(root: Path, identity: dict, manifest: str):
    root=Path(root); require(not (root/"control-results").exists(),"old R14 control evidence must not start")
    lanes=[]; rows=[]
    # Discover every lane first, so a missing API34 artifact fails before any
    # replay import/side effect from API26 can mask the coverage error.
    for api in APIS:
        lane=_lane_dir(root,api); lanes.append(lane); rows.append(json.loads((lane/"counterexamples.json").read_bytes()))
    for api,lane,row in zip(APIS,lanes,rows): validate_lane(row,api,identity,manifest,lane,run_replays=True)
    require([x["api"] for x in rows]==list(APIS),"missing/duplicate API lane")
    return {"scope":"r15-draft-negative-controls","apis":list(APIS),"cases":list(CASES),"four_raw_cells":list(CELLS),"old_control_started":False,"all_cases_replayed":True}
