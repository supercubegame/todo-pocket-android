"""Read-only replay for the R15 same-title device evidence.

Run from the repository's tools directory after the real device helper has
produced a folder.  It deliberately imports only helpers present at pinned R14
SHA (1983c1796a2facc5142ee0194fb63c01d2e425f4): r5_photo_contract and
r5_import_control.  It never starts CI and never edits a repository.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import r5_photo_contract as c
from r5_import_control import Archive, APP, UUID as UUID_PATTERN
from r15_same_title_fixture import PairContract, draft_path, validate_input_fixture, verify_draft, ordinary_base

STAGES = ("media-saved", "daily-draft", "daily-ledger", "saved", "after")
EDIT = "android.widget.EditText"
BUTTON = "android.widget.Button"
DEC = "content-desc"


def load(path: Path):
    return json.loads(path.read_bytes())


def node(root, **attrs):
    hits = visible_any(root, **attrs) if "visible_any" in globals() else []
    if len(hits) != 1: raise AssertionError("missing/ambiguous visible UI node: " + repr(attrs))
    return hits[0]


def visible_any(root, **attrs):
    def shown(n):
        try:
            left, top, right, bottom = c.bounds(n)
            return n.get("visible-to-user") != "false" and right > left and bottom > top
        except (AssertionError, ValueError):
            return False
    return [n for n in root.iter("node") if n.get("package") == APP and shown(n)
            and all(n.get(k) == v for k, v in attrs.items())]


def command_row(folder, points, key):
    if key not in points: raise AssertionError("missing saved/after action point: "+key)
    p=folder/"commands"/(f"{int(points[key]):04d}.json")
    if not p.is_file(): raise AssertionError("missing command evidence: "+key)
    row=load(p); argv=row.get("argv",[])
    if row.get("exit") != 0 or row.get("attempts") != 1: raise AssertionError("failed/retried command: "+key)
    return row

def verify_ui(folder: Path, points: dict, owners: dict, contract: PairContract, nonce: str):
    """Check stable IDs, exact B refusal, and explicit A recovery evidence."""
    arc = Archive(folder, nonce, points)
    stop=command_row(folder,points,"saved-after-force-stop")
    if stop.get("argv",[])[-3:] != ["am","force-stop",APP]: raise AssertionError("saved/after force-stop is not the app")
    for key in ("a-reopen.tap", "a-recover.tap", "a-recover-confirm.tap"):
        row=command_row(folder,points,key)
        if "tap" not in row.get("argv",[]): raise AssertionError("real recovery tap missing: " + key)
    reopened=arc.xml(points["saved-after-reopen"])
    node(reopened, **{DEC:"note-text-"+owners["a-block"], "text":contract.a_final()})
    base = arc.xml(points["a-body"])
    a_id = owners["a-note"]
    b_id = owners["b-note"]
    a_block = owners["a-block"]
    b_block = owners["b-block"]
    if not (re.fullmatch(UUID_PATTERN, a_id) and re.fullmatch(UUID_PATTERN, b_id) and a_id != b_id):
        raise AssertionError("same-title notes do not have distinct UUID identities")
    if not (re.fullmatch(UUID_PATTERN, a_block) and re.fullmatch(UUID_PATTERN, b_block) and a_block != b_block):
        raise AssertionError("text blocks do not have distinct UUID identities")
    for key, note in (("a-body", a_id), ("b-body", b_id)):
        root = arc.xml(points[key])
        node(root, **{DEC: "note-selected-id", "text": note})
    node(arc.xml(points["a-body"]), **{DEC: "note-text-" + a_block, "text": contract.a_body})
    node(arc.xml(points["b-body"]), **{DEC: "note-text-" + b_block, "text": contract.b_body})
    node(arc.xml(points["a-recovered"]), **{DEC: "note-draft-recover", "class": BUTTON})
    node(arc.xml(points["a-recovered-input"]), **{DEC: "文字内容", "class": EDIT, "text": contract.a_draft()})
    node(arc.xml(points["a-finished"]), **{DEC: "note-text-" + a_block, "text": contract.a_final()})
    # Disabled controls are not returned by c.hits()/c.one(). Inspect the raw
    # frame to prove B had the real button but it could not recover A's draft.
    bframe = arc.xml(points["b-no-recovery"])
    hits = visible_any(bframe, **{DEC: "note-draft-recover"})
    if len(hits) != 1 or hits[0].get("class") != BUTTON or hits[0].get("enabled") != "false":
        raise AssertionError("B did not show a disabled, non-recoverable draft control")
    status = visible_any(bframe, **{DEC: "note-draft-status"})
    if len(status) != 1 or status[0].get("text") != "暂无已保存草稿；正文不能为空。":
        raise AssertionError("B refusal status is missing or changed")
    confirm = arc.xml(points["a-recover-confirm"])
    node(confirm, text="恢复草稿？", **{"class": "android.widget.TextView"})
    node(confirm, text="恢复", **{"class": BUTTON})


def verify(folder: Path, manifest: str, api: int, nonce: str):
    record = load(folder / "record.json")
    points = record["points"]
    owners = record["owners"]
    if record.get("schema") != 1 or record.get("manifest") != manifest or record.get("api") != api:
        raise AssertionError("mixed R15 run, manifest, API, or candidate")
    identity = record.get("identity")
    if not isinstance(identity, dict) or c.token({"identity": identity}, manifest, api) != nonce or record.get("nonce") != nonce:
        raise AssertionError("same-title nonce is not derived from current identity/manifest/API")
    c.need(set(STAGES) <= set(record.get("stages", STAGES)), "missing R15 stage declaration")
    contract = PairContract()
    validate_input_fixture(nonce)
    arc = Archive(folder, nonce, points)
    verify_ui(folder, points, owners, contract, nonce)
    for stage in STAGES:
        c.stop_check(folder, stage, api)
        c.verify_snapshot(folder, stage)
    states = {stage: c.states(folder, stage) for stage in STAGES}
    base, drafted, bopen, saved, after = (states[s] for s in STAGES)
    # A/B notes are same-title siblings in one activity. The snapshots must
    # preserve both note IDs and all B content while the A text commits once.
    notes = base["notes"]
    rows = [n for n in notes if n[0] in (owners["a-note"], owners["b-note"])]
    if len(rows) != 2 or rows[0][1] != rows[1][1] or rows[0][2] != contract.title(nonce):
        raise AssertionError("A/B are not same-title siblings of one activity")
    def state_without_a_text(st):
        return [q for q in st["blocks"] if not (q[0] == owners["a-note"] and q[1] == owners["a-block"])]
    if state_without_a_text(drafted) != state_without_a_text(bopen):
        raise AssertionError("opening B changed unrelated blocks or B正文")
    if state_without_a_text(bopen) != state_without_a_text(saved):
        raise AssertionError("A recovery changed B or another note")
    if base["notes"] != drafted["notes"] or base["notes"] != bopen["notes"] or base["notes"] != saved["notes"]:
        raise AssertionError("note identity/title changed")
    # Draft save is a private file, not a DB block; after A commit only its
    # block changes. The B block and all other rows must remain byte-equivalent.
    a_before = [q for q in drafted["blocks"] if q[0] == owners["a-note"] and q[1] == owners["a-block"]]
    a_saved = [q for q in saved["blocks"] if q[0] == owners["a-note"] and q[1] == owners["a-block"]]
    if len(a_before) != 1 or len(a_saved) != 1 or a_before[0][4] != contract.a_body or a_saved[0][4] != contract.a_final():
        raise AssertionError("A body did not remain original until explicit recovery/save")
    if a_before[0][:4] != a_saved[0][:4] or a_before[0][5:] != a_saved[0][5:]:
        raise AssertionError("A block identity or metadata changed during text save")
    if after != saved:
        raise AssertionError("post-run readback differs from saved state")
    owner = rows[0][1]
    a_base = ordinary_base(owner, contract.title(nonce), owners["a-note"], owners["a-block"], contract.a_body)
    apath = draft_path(owner, owners["a-note"], owners["a-block"])
    bpath = draft_path(owner, owners["b-note"], owners["b-block"])
    before = folder / "draft-a-before.bin"
    during_b = folder / "draft-a-after-b.bin"
    cleared = folder / "draft-a-after-commit.bin"
    raw_before = arc.at("draft-a-before", ["exec-out", "run-as", APP, "cat", apath])
    raw_after_b = arc.at("draft-a-after-b", ["exec-out", "run-as", APP, "cat", apath])
    raw_cleared = arc.at("draft-a-after-commit", ["exec-out", "run-as", APP, "cat", apath])
    if before.read_bytes() != raw_before or during_b.read_bytes() != raw_after_b or cleared.read_bytes() != raw_cleared:
        raise AssertionError("saved draft files differ from their raw command outputs")
    if raw_before != raw_after_b:
        raise AssertionError("opening B rewrote A's private draft")
    token = verify_draft(raw_before, owner, owners["a-note"], owners["a-block"], a_base, contract.a_draft())
    verify_draft(raw_cleared, owner, owners["a-note"], owners["a-block"], a_base, None)
    # The on-device helper records B's expected absence with `test ! -e`; this
    # rejects a path/title fallback even when the UI frame is accidentally weak.
    receipt = load(folder / "draft-b-absence.json")
    if receipt.get("path") != bpath: raise AssertionError("wrong B draft path")
    if "listing_sha256" in receipt:
        parent, leaf = bpath.rsplit("/", 1)
        listing = arc.at("draft-b-absence", ["shell", "-n", "-T", "run-as", APP, "ls", "-1", parent])
        cmd_err = folder / "commands" / f"{int(points['draft-b-absence']):04d}.err"
        if cmd_err.read_bytes() or c.digest(listing) != receipt["listing_sha256"] or leaf.encode() in listing.splitlines() or apath.rsplit('/',1)[1].encode() not in listing.splitlines():
            raise AssertionError("B absence or A positive control not verified")
    elif arc.sh("draft-b-absence", "run-as", APP, "test", "!", "-e", bpath) != "" or receipt.get("stdout") != "":
        raise AssertionError("historical absence receipt mismatch")
    return {"scope": "same-title A draft -> B refusal -> A explicit recovery",
            "api": api, "a_note": owners["a-note"], "b_note": owners["b-note"],
            "a_block": owners["a-block"], "b_block": owners["b-block"],
            "a_draft_sha256": c.digest(before.read_bytes()),
            "a_draft_sha256_after_b": c.digest(during_b.read_bytes()),
            "a_cleared_sha256": c.digest(cleared.read_bytes()), "a_draft_token": token,
            "b_draft_path": draft_path(owner, owners["b-note"], owners["b-block"]),
            "snapshot_stages": list(STAGES), "read_only_replay": True, "app_path": apath,
            "artifacts": {
                "precondition": ["daily-draft/" + c.DB, "draft-a-before.bin", "a-body.xml"],
                "mutating_edit": ["daily-ledger/" + c.DB, "draft-a-after-b.bin", "b-no-recovery.xml"],
                "recovery_ui": ["a-recover-confirm.xml", "a-recovered-input.xml"],
                "final_after": ["after/" + c.DB, "saved/" + c.DB, "saved-after-reopen.xml", "draft-a-after-commit.bin"]
            }}


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit("usage: r15_same_title_replay.py EVIDENCE MANIFEST API NONCE")
    out = verify(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4])
    print(json.dumps(out, ensure_ascii=False, indent=2))
