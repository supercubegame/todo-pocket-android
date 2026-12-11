"""Controlled two-lane R18 integration: collect_lane -> raw files -> report replay.

No adb/CI/device is used. The executor, clocks, sleeper, UI seam, and stopped
snapshot source are controlled, while the production collect_lane, recorder,
raw receipt writer, campaign validator, and independent file-backed report all
run unchanged.
"""
from __future__ import annotations
import hashlib, json, shutil, sqlite3, subprocess, sys, tempfile, zipfile, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import r18_cross_day_host as host
import r18_device_adapter as adapter
import r16_device as old
from r15_same_title_fixture import draft_bytes, draft_path

PAIR_ZIP = Path(os.environ["R18_PAIR_FIXTURE"]) if os.environ.get("R18_PAIR_FIXTURE") else None
RUN = "48692152539"
BOOT = {26: "1" * 32, 34: "2" * 32}
TARGET_NOTE = "11111111-1111-4111-8111-111111111111"
TARGET_BLOCK = "22222222-2222-4222-8222-222222222222"
NEIGHBOR_NOTE = "33333333-3333-4333-8333-333333333333"
NEIGHBOR_BLOCK = "44444444-4444-4444-8444-444444444444"
TOKEN = "55555555-5555-4555-8555-555555555555"
BASE = "a" * 64


BUSINESS_TABLES = ("revision", "categories", "applications", "activities", "paths", "tags",
                   "batches", "ledger", "checkins", "media", "notes", "blocks", "fields",
                   "field_options", "field_values", "field_notes", "todos", "legacy_imports")

def make_state():
    state = {name: {"columns": ["id"], "rows": []} for name in BUSINESS_TABLES}
    state["revision"] = {"columns": ["id", "value"], "rows": [[1, 7]]}
    state["notes"] = {"columns": ["id", "activity_id", "title"], "rows": [[TARGET_NOTE, 7, "R18Note"], [NEIGHBOR_NOTE, 7, "R18Neighbor"]]}
    state["blocks"] = {"columns": ["note_id", "id", "text"], "rows": [[TARGET_NOTE, TARGET_BLOCK, "R18Original"], [NEIGHBOR_NOTE, NEIGHBOR_BLOCK, "R18NeighborOriginal"]]}
    return state


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def make_snapshot(root: Path, label: str, drafts: dict[str, bytes]):
    folder = root / label
    folder.mkdir()
    state = make_state()
    for value in state.values():
        if isinstance(value, dict) and value.get('columns') and value['columns'][0] != '__rowid__':
            value['columns'] = ['__rowid__', *value['columns']]
            value['rows'] = [[i, *row] for i, row in enumerate(value.get('rows', []), 1)]
    (folder / "state.json").write_text(json.dumps(state, sort_keys=True, ensure_ascii=False) + "\n")
    with sqlite3.connect(folder / "pocket-v12.db") as db:
        for table in BUSINESS_TABLES:
            if table == "revision": ddl = "CREATE TABLE revision(id INTEGER, value INTEGER)"
            elif table == "notes": ddl = "CREATE TABLE notes(id TEXT, activity_id INTEGER, title TEXT)"
            elif table == "blocks": ddl = "CREATE TABLE blocks(note_id TEXT, id TEXT, text TEXT)"
            else: ddl = 'CREATE TABLE "' + table + '"(id TEXT)'
            db.execute(ddl)
        db.execute("INSERT INTO revision VALUES (1, 7)")
        db.execute("INSERT INTO notes VALUES (?,7,?), (?,7,?)", (TARGET_NOTE, "R18Note", NEIGHBOR_NOTE, "R18Neighbor"))
        db.execute("INSERT INTO blocks VALUES (?,?,?), (?,?,?)", (TARGET_NOTE, TARGET_BLOCK, "R18Original", NEIGHBOR_NOTE, NEIGHBOR_BLOCK, "R18NeighborOriginal"))
        db.commit()
    with sqlite3.connect(folder / "pocket-v12.db") as db:
        canonical = {}
        for table in BUSINESS_TABLES:
            cols = [r[1] for r in db.execute('PRAGMA table_info("' + table + '")')]
            rows = [list(r) for r in db.execute('SELECT rowid AS __rowid__, * FROM "' + table + '" ORDER BY rowid')]
            canonical[table] = {"columns": ["__rowid__", *cols], "rows": rows}
    (folder / "directory.txt").write_text("pocket-v12.db\n")
    db_raw = (folder / "pocket-v12.db").read_bytes()
    (folder / "business-state.json").write_text(json.dumps(state, sort_keys=True) + "\n")
    (folder / "database.json").write_text(json.dumps({"sha256": sha(db_raw), "canonical_sql": canonical}, sort_keys=True) + "\n")
    entries = [".lock", *sorted(drafts)]
    listing = "\n".join(entries) + "\n"
    (root / f"{label}-draft-directory.txt").write_text(listing)
    for name, raw in drafts.items():
        (root / f"{label}-{name}").write_bytes(raw)
    (root / f"{label}-draft-directory.json").write_text(json.dumps({
        "parent": "files/note-drafts", "readable": True, "entries": entries,
        "listing_sha256": sha(listing.encode()),
        "draft_sha256": {name: sha(raw) for name, raw in drafts.items()},
        "permission_error_used_as_absence": False,
    }, sort_keys=True) + "\n")
    state_sha = sha(json.dumps(state, sort_keys=True, ensure_ascii=False).encode())
    return {"state": state, "state_sha256": state_sha, "drafts": drafts, "entries": entries}


def main():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        selected = os.environ.get("R18_PAIR_FIXTURE")
        if selected:
            pair, pair_dir = adapter.load_r5_pair_fixture(Path(selected), td / "pair")
        else:
            fixture = td / "portable-pair.zip"
            identity = {"sha": "a" * 40, "tree": "b" * 40, "run": RUN, "attempt": "1", "sql": "c" * 64}
            pair = {"identity": identity, "cert": "1" * 64, "release_ready": False, "files": {"app.apk": {"bytes": 3, "sha256": sha(b"app")}, "test.apk": {"bytes": 4, "sha256": sha(b"test")}}}
            with zipfile.ZipFile(fixture, "w") as z:
                z.writestr("app.apk", b"app"); z.writestr("test.apk", b"test"); z.writestr("pair.json", json.dumps(pair))
            pair, pair_dir = adapter.load_r5_pair_fixture(fixture, td / "pair")
        manifest_sha = sha((pair_dir / "pair.json").read_bytes())
        execution = {"source_sha": pair["identity"]["sha"], "tree": pair["identity"]["tree"],
                     "run_id": pair["identity"]["run"], "run_attempt": "1",
                     "pair_manifest_sha256": manifest_sha}
        original = {
            name: getattr(old, name) for name in (
                "_activity_list", "_create_case_activity", "_open_activity", "_choose_note",
                "_add_text", "_editor", "_type_exact", "_hide_keyboard_with_back")
        }
        original_copy = adapter.copy_business_state
        original_recover = adapter.explicit_recover
        original_live_navigation = adapter.open_activity_from_live_home
        original_wire = {name: getattr(adapter.RecordedWire, name) for name in ("app", "press", "field", "tap")}
        try:
            # Keep actual collect_lane flow but make visible UI observations
            # deterministic and side-effect free.
            old._activity_list = lambda d: None
            old._create_case_activity = lambda d, activity: None
            old._open_activity = lambda d, activity: None
            old._choose_note = lambda d, ordinal, title, note: None
            old._add_text = lambda d, title, value, ordinal: (
                (TARGET_NOTE, TARGET_BLOCK) if title == "R18Note" else (NEIGHBOR_NOTE, NEIGHBOR_BLOCK))
            old._editor = lambda d, block, body: {"text": body}
            old._type_exact = lambda d, field, value: {"text": value}
            old._hide_keyboard_with_back = lambda d, expected: {"field_text": expected}
            def fake_recover(d, root, activity, title, note, block):
                d.recorder.adb("shell", "input", "tap", "1", "1", stage="r18-recover-control-tap")
                d.recorder.adb("shell", "input", "tap", "1", "1", stage="r18-recover-confirm-tap")
                (root / "before-recovery.xml").write_text('<hierarchy><node package="com.supercubegame.pockettodo.v12.preview" content-desc="note-draft-recover" class="android.widget.Button" enabled="true" bounds="[0,0][2,2]" /></hierarchy>')
                (root / "recovery-confirmation.xml").write_text('<hierarchy><node package="com.supercubegame.pockettodo.v12.preview" text="恢复草稿？" /><node package="com.supercubegame.pockettodo.v12.preview" text="恢复" class="android.widget.Button" enabled="true" bounds="[0,0][2,2]" /></hierarchy>')
                (root / "after-recovery.xml").write_text('<hierarchy><node package="com.supercubegame.pockettodo.v12.preview" content-desc="文字内容" class="android.widget.EditText" text="R18Draft" /></hierarchy>')
                return {"confirmation_count": 1, "input": "R18Draft", "body_unchanged": True, "ui_files": ["before-recovery.xml", "recovery-confirmation.xml", "after-recovery.xml"], "actions": {"recover":"note-draft-recover", "confirm":"恢复"}}
            adapter.explicit_recover = fake_recover
            # This test controls UI observations; the production helper is
            # covered by raw launch-order replay and is bypassed only here.
            adapter.open_activity_from_live_home = lambda d, activity: None
            # UI actions are controlled observations; lifecycle adb still goes
            # through RecordedWire -> CmdRecorder and is recorded normally.
            adapter.RecordedWire.app = lambda self, tag=None, scroll=False, **attrs: dict(attrs)
            adapter.RecordedWire.press = lambda self, text, scroll=False: None
            adapter.RecordedWire.field = lambda self, key, value: None
            adapter.RecordedWire.tap = lambda self, node: None

            def fake_copy(d, root, label, api):
                target = draft_bytes(7, TARGET_NOTE, TARGET_BLOCK, TOKEN, BASE, "R18Draft")
                neighbor = draft_bytes(7, NEIGHBOR_NOTE, NEIGHBOR_BLOCK, TOKEN, BASE, "R18NeighborDraft")
                drafts = {Path(draft_path(7, NEIGHBOR_NOTE, NEIGHBOR_BLOCK)).name: neighbor}
                if label != "baseline":
                    drafts[Path(draft_path(7, TARGET_NOTE, TARGET_BLOCK)).name] = target
                snapshot = make_snapshot(root, label, drafts)
                snapshot["database_sha256"] = sha((root / label / "pocket-v12.db").read_bytes())
                return snapshot
            adapter.copy_business_state = fake_copy

            class Clock:
                # 23:59:50 Asia/Shanghai, then a fake sleeper advances 11 s.
                def __init__(self):
                    self.wall = 1796313590 * 1_000_000_000
                    self.mono = 10_000 * 1_000_000_000
                def wall_ns(self): return self.wall
                def mono_ns(self): return self.mono
                def sleep(self, seconds):
                    self.wall += int(seconds * 1_000_000_000)
                    self.mono += int(seconds * 1_000_000_000)

            lanes = []
            for api in (26, 34):
                clock = Clock()
                apk_bytes = {"app.apk": (pair_dir / "app.apk").read_bytes(),
                             "test.apk": (pair_dir / "test.apk").read_bytes()}
                def fake(argv, input, stdout, stderr, timeout, _clock=clock, _api=api, _apk=apk_bytes):
                    args = list(argv)
                    if "date" in args and "+%s" in args:
                        out = (str(int(_clock.wall / 1_000_000_000)) + "\n").encode()
                    elif "/proc/uptime" in args:
                        out = (str(1000 + (_clock.mono - 10_000 * 1_000_000_000) / 1_000_000_000) + " 0.00\n").encode()
                    elif "/proc/sys/kernel/random/boot_id" in args:
                        out = (BOOT[_api] + "\n").encode()
                    elif "pm" in args and "path" in args:
                        out = (b"package:/data/app/fake/test.apk\n" if args[-1].endswith(".test")
                               else b"package:/data/app/fake/base.apk\n")
                    elif "exec-out" in args and "cat" in args:
                        out = _apk["test.apk"] if args[-1].endswith("test.apk") else _apk["app.apk"]
                    elif "pidof" in args:
                        out = b""
                    else:
                        out = b""
                    return subprocess.CompletedProcess(args, 0, out, b"")
                root = td / f"lane-{api}"
                lane = adapter.collect_lane(root, pair_dir, execution, api, f"emulator-{api}", f"runner-api{api}",
                                            wait=True, executor=fake, wall_clock_ns=clock.wall_ns,
                                            monotonic_clock_ns=clock.mono_ns, sleep_fn=clock.sleep)
                assert lane["status"] == "PASS", lane
                assert lane["cold_reopen"]["force_stop_attempts"] == 1
                assert lane["cold_reopen"]["launch_attempts"] == 1
                assert lane["evidence"]["neighbor_draft_nonempty"] is True
                lanes.append(lane)

            campaign = {"scope": host.SCOPE, "build_identity": pair["identity"],
                        "execution_identity": execution, "pair": pair,
                        "campaign_attempt": 1, "lanes": lanes}
            report = host.replay_campaign_artifacts(campaign, [td / "lane-26", td / "lane-34"])
            assert report["status"] == "PASS"
            assert all(x["status"] == "PASS" for x in report["lanes"])
            # Change the retained raw date and update both metadata hashes. The
            # independent report must still reject stale event.adb_date_epoch_s.
            event = lanes[0]["clock_events"][0]
            receipt = event["command_receipts"][0]
            seq = receipt["seq"]
            changed = b"1796313591\n"
            (td / "lane-26" / "commands" / f"{seq:04d}.stdout").write_bytes(changed)
            new_hash = sha(changed)
            receipt["stdout_sha256"] = new_hash
            event["clock_raw_sha256"]["date"] = new_hash
            meta_path = td / "lane-26" / "commands" / f"{seq:04d}.json"
            metadata = json.loads(meta_path.read_text()); metadata["stdout_sha256"] = new_hash
            meta_path.write_text(json.dumps(metadata))
            try:
                host.replay_campaign_artifacts(campaign, [td / "lane-26", td / "lane-34"])
            except host.ContractError as exc:
                assert str(exc) == "RAW_CLOCK_DATE_MISMATCH"
            else:
                raise AssertionError("changed raw clock with updated metadata was accepted")
            print("R18_E2E controlled_executor=1 controlled_clock=1 controlled_sleep=1 collect_lane=2 raw_replay=1 independent_report=1 neighbor_nonempty=1 stop_before_midnight=1 launch_after_midnight=1 stale_clock_rejected=1 PASS")
        finally:
            for name, value in original.items(): setattr(old, name, value)
            for name, value in original_wire.items(): setattr(adapter.RecordedWire, name, value)
            adapter.copy_business_state = original_copy
            adapter.explicit_recover = original_recover
            adapter.open_activity_from_live_home = original_live_navigation


if __name__ == "__main__": main()
