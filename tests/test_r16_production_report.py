"""Host harness for the actual a17 R16 production run and report.

This is an evidence-shape adapter, not Android acceptance: it runs the real
``r16_device.run`` scheduler, injects controllable case actions, creates the
same raw-file shapes, then passes the untouched API26/API34 roots to the real
schema-2 report.  No flat producer and no remote/device write are involved.
"""
from __future__ import annotations
import hashlib, json, sqlite3, tempfile
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import r16_device as producer
import r16_replay as report

IDENTITY = {"sha": "a" * 40, "tree": "b" * 40, "run": "18", "attempt": "1", "sql": "c" * 64}
MANIFEST = "d" * 64
ARTIFACT = {"identity": IDENTITY, "release_ready": False, "files": {"app.apk": {}, "test.apk": {}}}
TABLES = report.TABLES

def put(p, v): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(v, sort_keys=True, ensure_ascii=False, indent=2) + "\n")
def sha(b): return hashlib.sha256(b).hexdigest()

def state_db(p, note, block, owner, title):
    db = sqlite3.connect(p); db.execute("PRAGMA foreign_keys=ON")
    for t in TABLES:
        if t == "notes": db.execute("CREATE TABLE notes(id TEXT, activity_id INTEGER, title TEXT)")
        elif t == "blocks": db.execute("CREATE TABLE blocks(note_id TEXT, id TEXT, text TEXT)")
        elif t == "activities": db.execute("CREATE TABLE activities(id INTEGER)")
        else: db.execute('CREATE TABLE "' + t + '"(id TEXT)')
    db.execute("INSERT INTO activities VALUES(?)", (owner,)); db.execute("INSERT INTO notes VALUES(?,?,?)", (note, owner, title)); db.execute("INSERT INTO blocks VALUES(?,?,?)", (note, block, "R16Original")); db.commit(); db.close()

def listing(case, label, entries, leaf=None):
    raw = "\n".join(entries) + "\n"; put(case / (label + "-draft-directory.json"), {"parent":"files/note-drafts", "readable":True, "entries":entries, "listing_sha256":sha(raw.encode()), "permission_error_used_as_absence":False}); (case / (label + "-draft-directory.txt")).write_text(raw)
    if leaf: (case / (label + "-" + leaf)).write_bytes(b"draft-bytes-R16")

def commands(root):
    stages = ["stop-and-copy-baseline", "draft-directory-baseline", "draft-directory-draft-saved", "draft-directory-after-empty-reject", "draft-directory-after-unsaved-cancel"]
    (root / "commands").mkdir(parents=True, exist_ok=True)
    for i, stage in enumerate(stages, 1):
        base = root / "commands" / f"{i:04d}"; out = b"<hierarchy><node text='R16Original'/></hierarchy>" if i == 1 else b""; err = b""; base.with_suffix('.out').write_bytes(out); base.with_suffix('.err').write_bytes(err); put(base.with_suffix('.json'), {"stage":stage, "attempts":1, "stdout":sha(out), "stderr":sha(err)})

class FakeWire:
    def __init__(self, root, token, api): self.f = root; self.api = api; self.last = None; self.stage = "host-adapter"

def make_case(root, name, api):
    case = root / "cases" / name; case.mkdir(parents=True)
    note = ("1" * 8 + "-1111-4111-8111-111111111111") if name == "empty-save" else ("2" * 8 + "-2222-4222-8222-222222222222")
    block = ("3" * 8 + "-3333-4333-8333-333333333333") if name == "empty-save" else ("4" * 8 + "-4444-4444-8444-444444444444")
    leaf = "a" * 64 + ".draft"; title = "R16Empty" if name == "empty-save" else "R16Cancel"
    for stage in ("baseline", "after-empty-reject" if name == "empty-save" else "after-unsaved-cancel"):
        d = case / stage; d.mkdir(); state_db(d / "pocket-v12.db", note, block, 7, title); (d / "directory.txt").write_text("pocket-v12.db\n")
    put(case / "identities.json", {"owner":7, "note":note, "block":block, "title":title, "draft_leaf":leaf, "draft_path":"files/note-drafts/"+leaf})
    if name == "empty-save":
        listing(case, "baseline", []); listing(case, "draft-saved", [leaf], leaf); listing(case, "after-empty-reject", [leaf], leaf)
        value = {"labels":["empty_save_with_draft_rejected_readonly"], "before": report.case_state(case,"baseline")[1], "after": report.case_state(case,"after-empty-reject")[1], "draft_leaf":leaf, "draft_path":"files/note-drafts/"+leaf, "draft_before_sha256":sha(b"draft-bytes-R16"), "draft_after_sha256":sha(b"draft-bytes-R16"), "identities":{"owner":7,"note":note,"block":block,"title":title}}
    else:
        listing(case, "baseline", []); listing(case, "after-unsaved-cancel", []); (case / "reopened.xml").write_text("<hierarchy><node text='R16Original'/></hierarchy>")
        value = {"labels":["unsaved_cancel_return_reopen_readonly","keyboard_back_distinct_from_cancel"], "before":report.case_state(case,"baseline")[1], "after":report.case_state(case,"after-unsaved-cancel")[1], "draft_leaf":leaf, "draft_path":"files/note-drafts/"+leaf, "target_absence_proof":{"entries":[],"readable":True,"permission_error_used_as_absence":False}, "keyboard":{"purpose":"hide_ime_only"}, "cancel":{"method":"visible_button_tap"}, "identities":{"owner":7,"note":note,"block":block,"title":title}}
    put(case / "result.json", {"schema":1,"label":name,"status":"PASS","attempt":1,"directory":"cases/"+name, **value})

def empty_parent_listing_check():
    class ParentOnly:
        def __init__(self, root): self.f=root; self.stage="host"; self.calls=[]; self.seq=0; (root/"commands").mkdir(exist_ok=True)
        def sh(self, *args):
            self.calls.append(args); self.seq+=1; (self.f/"commands"/f"{self.seq:04d}.err").write_bytes(b"")
            # files exists but note-drafts does not: successful parent listing.
            return "" if args[-1] == "files" else (_ for _ in ()).throw(AssertionError("child listing attempted"))
    with tempfile.TemporaryDirectory(prefix="r16-empty-parent-") as td:
        d=ParentOnly(Path(td)); receipt, raw=producer.draft_listing(d, Path(td), "baseline")
        assert receipt["readable"] is True and receipt["entries"] == [] and raw == {}
        assert d.calls == [("run-as", producer.APP, "ls", "-1", "files")]
    assert '_choose_note(d, 1, ids[\"title\"], ids[\"note\"])' in Path(producer.__file__).read_text()


def run():
    empty_parent_listing_check()
    old = {k:getattr(producer,k) for k in ("Wire","_shared_preflight","_empty_case","_unsaved_case","_reset_case_surface")}
    producer.Wire = FakeWire; producer._shared_preflight = lambda d: {"activity":"R16Activity","category":"R16Category"}; producer._reset_case_surface = lambda d: None
    def empty(d, case, context):
        commands(case.parents[1]); make_case(case.parents[1], "empty-save", d.api); return json.loads((case / "result.json").read_text())
    def cancel(d, case, context):
        make_case(case.parents[1], "unsaved-cancel", d.api); return json.loads((case / "result.json").read_text())
    producer._empty_case, producer._unsaved_case = empty, cancel
    try:
        with tempfile.TemporaryDirectory(prefix="r16-prod-report-") as td:
            results = Path(td) / "results"
            for api in (26, 34):
                root = results / ("device-" + str(api)) / "r16"; root.parent.mkdir(parents=True)
                producer.run(root, IDENTITY, MANIFEST, api, wire_factory=FakeWire)
                # Make no copy/reordering: these are the actual producer roots.
            out = report.report(results, IDENTITY, MANIFEST, ARTIFACT)
            assert set(out) == {"26", "34"}
            # Production scheduling failure: the second actual action still runs.
            seen=[]
            producer.schedule_cases(lambda: {"ready":True}, ((producer.CASE_EMPTY, lambda c: seen.append(producer.CASE_EMPTY)), (producer.CASE_CANCEL, lambda c: seen.append(producer.CASE_CANCEL))), fault_case=producer.CASE_EMPTY)
            assert seen == [producer.CASE_CANCEL]
            print("R16_PRODUCTION_REPORT host_run=2 real_run=1 report_same_dirs=1 schema2=1 empty_parent_listing=1 independent_cancel_ordinal=1 case_fault_continues=1 android_e2e=NOT_CLAIMED PASS")
    finally:
        for k,v in old.items(): setattr(producer,k,v)

if __name__ == "__main__": run()
