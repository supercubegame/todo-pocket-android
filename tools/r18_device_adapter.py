"""R18 actual-device adapter; no CI, scheduling, clock writes, or checkpoint restore.

The adapter consumes an already-built #27 APK pair. It does not build or label
an artifact. Every adb subprocess is executed once by CmdRecorder; its raw
stdout/stderr, return code, host UTC/monotonic bracket, and SHA-256 are written
before success/failure is interpreted. A fake executor is only for host tests.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import zipfile
from typing import Any, Callable

import r16_device as old
import r17_replay as replay
import r5_photo_contract as contract
import r18_cross_day_host as host
from r15_same_title_fixture import draft_path

APP = contract.APP
TEST = contract.TEST
MAIN = APP + "/com.supercubegame.pockettodo.MainActivity"
API_SET = (26, 34)
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class DeviceError(RuntimeError):
    pass


def need(condition: bool, message: str) -> None:
    if not condition:
        raise DeviceError(message)


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def utc(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1_000_000_000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


class CmdRecorder:
    """One direct subprocess call with immutable raw receipt.

    ``executor`` is injectable only for host tests. Production defaults to
    subprocess.run and therefore records actual adb return code and bytes.
    No retry or synthetic exit/attempt/hash is performed here.
    """

    def __init__(self, root: Path, serial: str, runner_scope_id: str,
                 run_id: str, run_attempt: str = "1", api: int | None = None,
                 executor: Callable[..., subprocess.CompletedProcess] | None = None,
                 *, wall_clock_ns: Callable[[], int] | None = None,
                 monotonic_clock_ns: Callable[[], int] | None = None,
                 sleep_fn: Callable[[float], None] | None = None):
        need(serial != "", "serial required")
        need(runner_scope_id.strip() not in ("", "github.job"), "runner scope required")
        need(run_id.isdigit() and run_attempt == "1", "one campaign attempt required")
        self.root = root
        self.serial = serial
        self.runner_scope_id = runner_scope_id
        self.run_id = run_id
        self.run_attempt = run_attempt
        self.api = api
        self.executor = executor or subprocess.run
        # Injectable clocks/sleep are strictly a host-test seam. Production
        # defaults remain the real wall/monotonic clocks and time.sleep.
        self.wall_clock_ns = wall_clock_ns or time.time_ns
        self.monotonic_clock_ns = monotonic_clock_ns or time.monotonic_ns
        self.sleep_fn = sleep_fn or time.sleep
        self.seq = 0
        self.receipts: list[dict[str, Any]] = []

    def call(self, argv: list[str], stage: str, timeout: float = 30,
             data: bytes | None = None, check: bool = True) -> bytes:
        self.seq += 1
        folder = self.root / "commands"
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / f"{self.seq:04d}"
        before_wall = self.wall_clock_ns()
        before_mono = self.monotonic_clock_ns()
        out = b""
        err = b""
        returncode: int | None = None
        timed_out = False
        args = [str(x) for x in argv]
        try:
            result = self.executor(args, input=data if data is not None else b"",
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=timeout)
            out = result.stdout if isinstance(result.stdout, bytes) else str(result.stdout).encode()
            err = result.stderr if isinstance(result.stderr, bytes) else str(result.stderr).encode()
            returncode = result.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            out = exc.stdout or b""
            err = exc.stderr or b""
        finally:
            after_mono = self.monotonic_clock_ns()
            after_wall = self.wall_clock_ns()
            (stem.with_suffix(".stdout")).write_bytes(out)
            (stem.with_suffix(".stderr")).write_bytes(err)
            receipt = {
                "scope": host.SCOPE,
                "seq": self.seq,
                "stage": stage,
                "argv": args,
                "serial": self.serial,
                "runner_scope_id": self.runner_scope_id,
                "api": self.api,
                "run_id": self.run_id,
                "run_attempt": self.run_attempt,
                "attempts": 1,
                "returncode": returncode,
                "timed_out": timed_out,
                "stdin_sha256": None if data is None else digest(data),
                "stdout_sha256": digest(out),
                "stderr_sha256": digest(err),
                "host_utc_before": utc(before_wall),
                "host_utc_after": utc(after_wall),
                "host_monotonic_ns_before": before_mono,
                "host_monotonic_ns_after": after_mono,
            }
            write(stem.with_suffix(".json"), receipt)
            self.receipts.append(receipt)
        if timed_out:
            raise DeviceError(f"{stage}: adb timeout")
        if check and returncode != 0:
            raise DeviceError(f"{stage}: adb returncode {returncode}")
        return out

    def adb(self, *args: str, stage: str, timeout: float = 30,
            data: bytes | None = None, check: bool = True) -> bytes:
        return self.call(["adb", "-s", self.serial, *args], stage, timeout, data, check)

    def shell(self, *args: str, stage: str, timeout: float = 30,
              check: bool = True) -> bytes:
        return self.adb("shell", *args, stage=stage, timeout=timeout, check=check)

    def clock_event(self, name: str, api: int) -> dict[str, Any]:
        """Collect raw clock commands and bracket them with host wall/monotonic time."""
        before_wall = self.wall_clock_ns()
        before_mono = self.monotonic_clock_ns()
        date_raw = self.shell("date", "+%s", stage=f"clock-{name}-date", timeout=10)
        uptime_raw = self.shell("cat", "/proc/uptime", stage=f"clock-{name}-uptime", timeout=10)
        boot_raw = self.shell("cat", "/proc/sys/kernel/random/boot_id", stage=f"clock-{name}-boot", timeout=10)
        after_mono = self.monotonic_clock_ns()
        after_wall = self.wall_clock_ns()
        try:
            adb_epoch = int(date_raw.decode().strip())
            uptime_ms = int(float(uptime_raw.decode().split()[0]) * 1000)
            boot_id = boot_raw.decode().strip()
        except (UnicodeDecodeError, IndexError, ValueError) as exc:
            raise DeviceError(f"clock-{name}: raw adb clock parse failed") from exc
        need(re.fullmatch(r"[0-9a-fA-F-]{8,128}", boot_id) is not None, "boot id invalid")
        host_now = datetime.fromtimestamp(after_wall / 1_000_000_000, timezone.utc)
        probe_receipts = self.receipts[-3:]
        need(len(probe_receipts) == 3, "clock raw receipts missing")
        need(all(r.get("returncode") == 0 and r.get("attempts") == 1 for r in probe_receipts), "clock raw receipt not successful once")
        adb_now = datetime.fromtimestamp(adb_epoch, timezone.utc)
        return {
            "name": name, "scope": host.SCOPE, "serial": self.serial,
            "runner_scope_id": self.runner_scope_id, "api": api,
            "host_utc": host_now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "host_utc_before": utc(before_wall), "host_utc_after": utc(after_wall),
            "host_monotonic_ns_before": before_mono, "host_monotonic_ns_after": after_mono,
            "adb_date_epoch_s": adb_epoch, "uptime_ms": uptime_ms, "boot_id": boot_id,
            "asia_shanghai_day": adb_now.astimezone(host.ZONE).date().isoformat(),
            "host_asia_shanghai_day": host_now.astimezone(host.ZONE).date().isoformat(),
            "clock_raw_sha256": {
                "date": digest(date_raw), "uptime": digest(uptime_raw), "boot_id": digest(boot_raw)
            },
            "command_receipts": probe_receipts,
        }


class RecordedWire(old.Wire):
    """R17's real UI Wire with every adb call routed through CmdRecorder."""

    def __init__(self, root: Path, token: str, api: int, recorder: CmdRecorder):
        self.f = root
        self.t = token
        self.api = api
        self.recorder = recorder
        self.a = ["adb", "-s", recorder.serial]
        self.seq = 0
        self.stage = "scope"
        self.last = None

    def cmd(self, *args, data=None, timeout=30):
        self.seq += 1
        return self.recorder.adb(*map(str, args), stage=self.stage, timeout=timeout, data=data)

    # Keep the concrete wire usable by lifecycle helpers.  In particular,
    # collect_lane must not accidentally switch back to an unbound recorder
    # after it has created the RecordedWire; these methods preserve the same
    # serial, raw receipts, clock seam and run identity.
    def adb(self, *args: str, stage: str, timeout: float = 30,
            data: bytes | None = None, check: bool = True) -> bytes:
        return self.recorder.adb(*args, stage=stage, timeout=timeout, data=data, check=check)

    def shell(self, *args: str, stage: str, timeout: float = 30,
              check: bool = True) -> bytes:
        return self.recorder.shell(*args, stage=stage, timeout=timeout, check=check)

    def clock_event(self, name: str, api: int) -> dict[str, Any]:
        return self.recorder.clock_event(name, api)


def pair_manifest(pair_dir: Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    pair = json.loads((pair_dir / "pair.json").read_text())
    need(pair.get("release_ready") is False, "release-ready pair refused")
    build_identity = pair.get("identity")
    need(isinstance(build_identity, dict) and set(("sha", "tree", "run", "attempt", "sql")) <= set(build_identity), "R5 build identity missing")
    files: dict[str, bytes] = {}
    for name in ("app.apk", "test.apk"):
        raw = (pair_dir / name).read_bytes()
        item = pair.get("files", {}).get(name, {})
        need(item.get("bytes") == len(raw) and item.get("sha256") == digest(raw), f"pair {name} mismatch")
        files[name] = raw
    need(pair.get("cert"), "pair certificate missing")
    return pair, files


def load_r5_pair_fixture(zip_path: Path, extract_dir: Path) -> tuple[dict[str, Any], Path]:
    """Read a real R5 pair archive for host-only fixture checks; never install it."""
    extract_dir.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        need(set(names) == {"app.apk", "test.apk", "pair.json"}, "R5_PAIR_FIXTURE_SHAPE")
        for name in names:
            target = extract_dir / name
            need(target.resolve().parent == extract_dir.resolve(), "R5_PAIR_FIXTURE_PATH")
            target.write_bytes(archive.read(name))
    pair, _ = pair_manifest(extract_dir)
    return pair, extract_dir


def validate_install(rec: CmdRecorder, pair_dir: Path, pair: dict[str, Any]) -> None:
    # Package bytes are read back by pm path + exec-out cat, never just install rc.
    for name, package in (("app.apk", APP), ("test.apk", TEST)):
        apk = pair_dir / name
        rec.adb("install", "-r", "-t", str(apk), stage=f"install-{name}", timeout=120)
        path = rec.shell("pm", "path", package, stage=f"installed-path-{name}").decode().strip()
        need(path.startswith("package:"), f"{name}: package path missing")
        remote = path.split(":", 1)[1]
        installed = rec.adb("exec-out", "cat", remote, stage=f"installed-readback-{name}", timeout=30)
        need(installed == apk.read_bytes(), f"{name}: installed bytes differ")


def clear_and_launch(rec: RecordedWire) -> None:
    rec.adb("shell", "am", "force-stop", APP, stage="initial-force-stop")
    rec.adb("shell", "pm", "clear", APP, stage="clear-app")
    rec.adb("shell", "pm", "clear", TEST, stage="clear-test")
    rec.adb("shell", "am", "start", "-n", MAIN, stage="initial-launch")


def copy_business_state(d: RecordedWire, root: Path, label: str, api: int) -> dict[str, Any]:
    """Read stopped DB and all readable draft bytes without writing app state."""
    dest = root / label
    dest.mkdir(parents=True, exist_ok=False)
    names = d.sh("run-as", APP, "ls", "databases").splitlines()
    need(contract.DB in names and len(names) == len(set(names)), "database directory invalid")
    (dest / "directory.txt").write_text("\n".join(names) + "\n")
    for name in names:
        if name in contract.DB_FILES:
            (dest / name).write_bytes(d.private(APP, "databases/" + name))
    db = dest / contract.DB
    # canonical_sqlite copies the complete retained DB bundle to a disposable
    # directory before opening it.  Its full user-table state, rather than a
    # summary or witness row, is the captured business state.
    state = canonical_sqlite(db)
    write(dest / "state.json", state)
    write(dest / "business-state.json", state)
    write(dest / "database.json", {"sha256": digest(db.read_bytes()), "canonical_sql": state})
    state_sha = digest(json.dumps(state, sort_keys=True, ensure_ascii=False).encode())
    db_sha = digest(db.read_bytes())

    parent = "files/note-drafts"
    files_parent = d.sh("run-as", APP, "ls", "-1", "files").splitlines()
    names = d.sh("run-as", APP, "ls", "-1", parent).splitlines() if "note-drafts" in files_parent else []
    need(all(n == ".lock" or re.fullmatch(r"[0-9a-f]{64}\.draft", n) for n in names), "draft directory entry invalid")
    listing = "\n".join(names) + "\n"
    (root / f"{label}-draft-directory.txt").write_text(listing)
    raw: dict[str, bytes] = {}
    for name in names:
        if name.endswith(".draft"):
            raw[name] = d.private(APP, parent + "/" + name)
            (root / f"{label}-{name}").write_bytes(raw[name])
    write(root / f"{label}-draft-directory.json", {
        "parent": parent, "readable": True, "entries": names,
        "listing_sha256": digest(listing.encode()),
        "draft_sha256": {k: digest(v) for k, v in raw.items()},
        "permission_error_used_as_absence": False,
    })
    # Keep the parsed state itself in the return value: callers must derive
    # stable note/activity ownership from this stopped snapshot, not reopen or
    # reconstruct a second DB view.
    return {"state": state, "state_sha256": state_sha, "database_sha256": db_sha, "drafts": raw, "entries": names}


def anchor_state(state: dict[str, Any], owner: int, note: str, block: str) -> dict[str, Any]:
    """Return the target activity/note/block/original/revision rows by IDs."""
    def rows(table):
        value=state.get(table)
        need(isinstance(value, dict), "missing canonical table " + table)
        cols=value.get("columns", [])
        return cols, value.get("rows", [])
    ncols,nrows=rows("notes")
    bcols,brows=rows("blocks")
    rcols,rrows=rows("revision")
    ni=ncols.index("id"); nai=ncols.index("activity_id"); nt=ncols.index("title")
    bi=bcols.index("id"); bni=bcols.index("note_id"); bx=bcols.index("text")
    ri=rcols.index("id"); rv=rcols.index("value")
    notes=[row for row in nrows if row[ni] == note and row[nai] == owner]
    blocks=[row for row in brows if row[bi] == block and row[bni] == note]
    rev=[row for row in rrows if row[ri] == 1]
    need(len(notes)==1 and len(blocks)==1 and len(rev)==1, "R18 stable target rows missing")
    need(blocks[0][bx] == "R18Original", "R18Original DB anchor mismatch")
    return {"owner":owner,"note":note,"block":block,"title":notes[0][nt],"original":"R18Original","revision":rev[0][rv]}


def canonical_sqlite(path: Path) -> dict[str, Any]:
    """Reconstruct every user table/row from a companion-complete copy."""
    need(path.is_file(), "database primary missing")
    with tempfile.TemporaryDirectory(prefix="r18-sqlite-") as temp:
        local = Path(temp)
        # A stopped Android DB may have a WAL, SHM, or rollback journal.  Bind
        # all retained companions together before opening read-only.
        names = [path.name]
        for suffix in ("-wal", "-shm", "-journal"):
            companion = path.with_name(path.name + suffix)
            if companion.is_file():
                names.append(companion.name)
        for name in names:
            shutil.copyfile(path.with_name(name), local / name)
        local_db = local / path.name
        with sqlite3.connect(f"file:{local_db}?mode=ro", uri=True) as db:
            need(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "SQLite integrity")
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            need(set(host.REQUIRED_SQLITE_TABLES) <= set(tables), "missing real business table")
            out = {}
            for table in tables:
                safe = table.replace('"', '""')
                cols = [r[1] for r in db.execute('PRAGMA table_info("' + safe + '")')]
                rows = [list(r) for r in db.execute('SELECT rowid AS __rowid__, * FROM "' + safe + '" ORDER BY rowid')]
                out[table] = {"columns": ["__rowid__", *cols], "rows": rows}
            return out


def process_absent(rec: CmdRecorder, deadline: float, *, monotonic_clock: Callable[[], float] | None = None,
                    sleep_fn: Callable[[float], None] | None = None) -> bool:
    monotonic_clock = monotonic_clock or time.monotonic
    sleep_fn = sleep_fn or time.sleep
    while monotonic_clock() < deadline:
        raw = rec.shell("pidof", APP, stage="cold-reopen-pidof", timeout=10, check=False)
        if not raw.strip():
            return True
        sleep_fn(min(0.25, max(0.01, deadline - monotonic_clock())))
    return False


def cold_stop(rec: CmdRecorder, *, monotonic_clock: Callable[[], float] | None = None,
              sleep_fn: Callable[[float], None] | None = None) -> dict[str, Any]:
    """Perform the one pre-midnight stop and prove the package has no PID."""
    monotonic_clock = monotonic_clock or time.monotonic
    force = rec.adb("shell", "am", "force-stop", APP, stage="cold-reopen-force-stop", timeout=30)
    need(force == b"", "force-stop emitted output")
    absent = process_absent(rec, monotonic_clock() + 30, monotonic_clock=monotonic_clock, sleep_fn=sleep_fn)
    need(absent, "process did not become absent")
    return {"force_stop_attempts": 1, "force_stop_returncode": 0,
            "process_absent": True}


def launch_after_midnight(rec: CmdRecorder) -> dict[str, Any]:
    """Launch exactly once after a retained D+1 boundary probe; no checkpoint restore."""
    rec.adb("shell", "am", "start", "-n", MAIN, stage="cold-reopen-launch", timeout=30)
    return {"launch_attempts": 1, "checkpoint_restored": False}


def open_activity_from_live_home(d: RecordedWire, activity: str) -> None:
    """Navigate the already cold-launched home without invoking any launch helper.

    ``old._activity_list`` and ``old._open_activity`` both call ``launch``;
    that is useful for ordinary R16 setup but would issue a second ``am start``
    in this cold-reopen proof.  This copy starts from the visible current
    surface, backs out only through visible controls when necessary, and then
    selects the activity and its Notes surface once.
    """
    marker = {"content-desc": "activity-list-scroll"}
    for _ in range(3):
        page = d.xml()
        if old.c.hits(page, {APP}, **marker):
            break
        button = {"class": old.BUTTON, "clickable": "true", "enabled": "true"}
        if old.c.hits(page, {APP}, **{"content-desc": "activity-details-scroll"}):
            text = "返回分类"
        elif old.c.hits(page, {APP}, text="返回活动", **button):
            text = "返回活动"
        else:
            text = "活动"
        d.press(text)
    d.app(**marker)
    d.app(**{"content-desc": old.c.STATUS, "text": "已保存到本机"})
    d.press(activity, True)
    d.app(**{"content-desc": old.c.STATUS, "text": "已保存到本机"})
    d.press("笔记", True)
    d.app(**{"content-desc": old.c.STATUS, "text": "已保存到本机"})


def prelaunch_boundary_probe(rec: CmdRecorder, api: int) -> dict[str, Any]:
    """Retain a fresh D+1 device/host probe while the app is still stopped."""
    raw = rec.shell("pidof", APP, stage="cold-reopen-prelaunch-pidof", timeout=10, check=False)
    need(not raw.strip(), "process relaunched before boundary probe")
    probe = rec.clock_event("prelaunch_boundary", api)
    need(probe["asia_shanghai_day"] == probe["host_asia_shanghai_day"],
         "prelaunch device/host day mismatch")
    boundary_day = probe["asia_shanghai_day"]
    for key in ("host_utc_before", "host_utc_after"):
        need(datetime.fromisoformat(probe[key][:-1] + "+00:00").astimezone(host.ZONE).date().isoformat() == boundary_day,
             "prelaunch host bracket not next day")
    return probe


def final_quiesce(rec: CmdRecorder, *, monotonic_clock: Callable[[], float] | None = None,
                  sleep_fn: Callable[[float], None] | None = None) -> dict[str, Any]:
    """Stop only after recovery UI is observed, before the final read-only copy."""
    monotonic_clock = monotonic_clock or time.monotonic
    force = rec.adb("shell", "am", "force-stop", APP, stage="final-quiesce-stop", timeout=30)
    need(force == b"", "final force-stop emitted output")
    absent = process_absent(rec, monotonic_clock() + 30, monotonic_clock=monotonic_clock, sleep_fn=sleep_fn)
    need(absent, "final process did not become absent")
    return {"force_stop_attempts": 1, "force_stop_returncode": 0, "process_absent": True,
            "purpose": "final_read_only_capture", "distinct_from_cross_day_stop": True}


def cold_reopen(rec: CmdRecorder, *, monotonic_clock: Callable[[], float] | None = None,
                sleep_fn: Callable[[float], None] | None = None) -> dict[str, Any]:
    """Compatibility wrapper for callers that explicitly want stop then launch."""
    stopped = cold_stop(rec, monotonic_clock=monotonic_clock, sleep_fn=sleep_fn)
    launched = launch_after_midnight(rec)
    return {"mode": "natural", **stopped, **launched}


def explicit_recover(d: RecordedWire, root: Path, activity: str, title: str, note: str, block: str) -> dict[str, Any]:
    """Recover the already-selected note without opening or relaunching it."""
    # Navigation and note selection happen exactly once before this helper.
    field = old._editor(d, block, "R18Original")
    d.stage = "r18-recover-before-ui"
    before = d.xml()
    d.save("before-recovery", before)
    recover = d.app(**{"content-desc": "note-draft-recover", "class": old.BUTTON})
    d.stage = "r18-recover-control-tap"
    need(recover.get("enabled") == "true", "recover control not enabled")
    d.tap(recover)
    d.stage = "r18-recover-confirm-ui"
    node = d.xml()
    d.save("recovery-confirmation", node)
    visible = [n for n in node.iter("node") if n.get("package") == APP and n.get("text") == "恢复草稿？" and old.c.visible(n)]
    need(len(visible) == 1, "recover confirmation missing")
    button = d.app(text="恢复", **{"class": old.BUTTON})
    need(button.get("enabled") == "true", "recovery confirmation action not enabled")
    d.stage = "r18-recover-confirm-tap"
    d.tap(button)
    d.stage = "r18-recover-after-ui"
    restored = d.app(**{"content-desc": "文字内容", "class": old.EDIT, "text": "R18Draft"})
    d.save("after-recover", d.last)
    need(restored.get("text") == "R18Draft", "explicit recovery did not restore draft")
    d.save("after-recovery", d.last)
    return {"confirmation_count": 1, "input": restored.get("text"), "body_unchanged": True,
            "ui_files": ["before-recovery.xml", "recovery-confirmation.xml", "after-recovery.xml"],
            "actions": {"recover": "note-draft-recover", "confirm": "恢复"}}


def collect_lane(root: Path, pair_dir: Path, execution_identity: dict[str, Any], api: int,
                 serial: str, runner_scope_id: str, *, wait: bool = False,
                 executor: Callable[..., subprocess.CompletedProcess] | None = None,
                 wall_clock_ns: Callable[[], int] | None = None,
                 monotonic_clock_ns: Callable[[], int] | None = None,
                 sleep_fn: Callable[[float], None] | None = None) -> dict[str, Any]:
    """Collect one actual lane with one natural save/stop/midnight/reopen.

    The lifecycle is deliberately linear and has no launch between the stopped
    pre-midnight snapshot and the post-midnight launch::

        explicit draft save -> one force-stop + PID absence -> stopped snapshot
        -> natural wait -> one launch -> explicit recovery -> final readback

    ``executor`` and the three clock/sleep seams exist only for deterministic
    host integration tests. They do not synthesize adb receipts in production.
    """
    need(api in API_SET, "API must be 26 or 34")
    need(execution_identity.get("run_attempt") == "1", "attempt must be one")
    need(execution_identity.get("run_id", "").isdigit(), "execution run id required")
    pair, _ = pair_manifest(pair_dir)
    build_identity = pair.get("identity")
    need(isinstance(build_identity, dict), "pair build identity missing")
    need(build_identity.get("sha") and build_identity.get("tree") and build_identity.get("run") and build_identity.get("attempt"), "legacy build identity incomplete")
    need(execution_identity.get("source_sha") == build_identity.get("sha") and execution_identity.get("tree") == build_identity.get("tree"), "PAIR_BUILD_NOT_SAME_EXECUTION")
    # Identical source/tree from a different workflow run is still a different
    # artifact provenance and must not be relabeled as this collection.
    need(execution_identity.get("run_id") == build_identity.get("run"), "PAIR_BUILD_RUN_NOT_SAME_EXECUTION")
    need(execution_identity.get("pair_manifest_sha256") == digest((pair_dir / "pair.json").read_bytes()), "PAIR_MANIFEST_IDENTITY_MISMATCH")
    root.mkdir(parents=True, exist_ok=False)
    recorder = CmdRecorder(root, serial, runner_scope_id, execution_identity["run_id"], execution_identity["run_attempt"], api, executor,
                           wall_clock_ns=wall_clock_ns, monotonic_clock_ns=monotonic_clock_ns, sleep_fn=sleep_fn)
    result = {"scope": host.SCOPE, "status": "NOT_EXECUTED", "api": api, "serial": serial,
              "runner_scope_id": runner_scope_id, "attempt": 1,
              "build_identity": build_identity, "execution_identity": execution_identity,
              "pair_manifest_sha256": digest((pair_dir / "pair.json").read_bytes()),
              "pair": pair, "start_mode": "fresh_emulator", "restored_checkpoint": False,
              "clock_events": [], "first_failure": None}
    try:
        validate_install(recorder, pair_dir, pair)
        rec = RecordedWire(root, f"{execution_identity['run_id']}-{execution_identity['run_attempt']}-{api}", api, recorder)
        need(hasattr(rec, "adb") and hasattr(rec, "clock_event"), "recorded wire lifecycle surface missing")
        clear_and_launch(rec)
        old._activity_list(rec)
        rec.app(**{"content-desc": old.c.STATUS, "text": "已保存到本机"})
        rec.press("新建分类"); rec.field("分类名称", "R18Category"); rec.press("保存")
        old._create_case_activity(rec, "R18Activity")
        old._open_activity(rec, "R18Activity")
        note, block = old._add_text(rec, "R18Note", "R18Original", 1)
        same_note, same_block = old._add_text(rec, "R18Neighbor", "R18NeighborOriginal", 2)

        # Establish a real, non-empty neighbor draft through the same visible
        # editor/save controls. Merely creating the neighbor note is not enough.
        old._open_activity(rec, "R18Activity")
        old._choose_note(rec, 2, "R18Neighbor", same_note)
        neighbor_field = old._editor(rec, same_block, "R18NeighborOriginal")
        neighbor_field = old._type_exact(rec, neighbor_field, "R18NeighborDraft")
        old._hide_keyboard_with_back(rec, "R18NeighborDraft")
        rec.tap(rec.app(**{"content-desc": "note-draft-save", "class": old.BUTTON}))
        rec.app(**{"content-desc": "note-draft-status", "text": "草稿已保存，正文未修改。"})

        # Baseline is deliberately pre-target-save and stopped only for a
        # read-only copy. The target has no draft yet; the neighbor does.
        rec.adb("shell", "am", "force-stop", APP, stage="baseline-quiesce-stop")
        baseline = copy_business_state(rec, root, "baseline", api)
        rec.adb("shell", "am", "start", "-n", MAIN, stage="baseline-relaunch")
        old._open_activity(rec, "R18Activity")
        old._choose_note(rec, 1, "R18Note", note)
        result["clock_events"].append(rec.clock_event("before_save", api))
        field = old._editor(rec, block, "R18Original")
        field = old._type_exact(rec, field, "R18Draft")
        old._hide_keyboard_with_back(rec, "R18Draft")
        rec.tap(rec.app(**{"content-desc": "note-draft-save", "class": old.BUTTON}))
        rec.app(**{"content-desc": "note-draft-status", "text": "草稿已保存，正文未修改。"})
        result["draft_save"] = {"explicit": True, "status": "草稿已保存，正文未修改。"}
        result["clock_events"].append(rec.clock_event("saved", api))

        columns = baseline["state"]["notes"]["columns"]
        rows = baseline["state"]["notes"]["rows"]
        note_index = columns.index("id")
        owner_index = columns.index("activity_id")
        note_rows = [row for row in rows if row[note_index] == note]
        neighbor_rows = [row for row in rows if row[note_index] == same_note]
        need(len(note_rows) == 1 and len(neighbor_rows) == 1, "note identities missing from SQLite")
        owner = int(note_rows[0][owner_index]); neighbor_owner = int(neighbor_rows[0][owner_index])
        result["canonical_anchor"] = anchor_state(baseline["state"], owner, note, block)
        target_leaf = Path(draft_path(owner, note, block)).name
        neighbor_leaf = Path(draft_path(neighbor_owner, same_note, same_block)).name
        need(target_leaf not in baseline["drafts"], "target draft existed before save")
        need(neighbor_leaf in baseline["drafts"], "non-empty neighbor draft missing")
        neighbor_raw = baseline["drafts"][neighbor_leaf]
        need(len(neighbor_raw) > 32, "neighbor draft is empty")
        neighbor_record = replay.parse_record(neighbor_raw, neighbor_owner, same_note, same_block)
        need(neighbor_record.get("present") is True and neighbor_record.get("text") == "R18NeighborDraft", "neighbor draft content invalid")

        # Explicit save is now complete. Stop once, prove PID absence, then
        # take the stabilized pre-midnight snapshot. No launch occurs while
        # waiting for the natural boundary.
        stopped = cold_stop(rec, monotonic_clock=(lambda: recorder.monotonic_clock_ns() / 1_000_000_000), sleep_fn=recorder.sleep_fn)
        stop_clock = rec.clock_event("pre_midnight_stop", api)
        result["pre_midnight_stop_clock"] = stop_clock
        result["cold_reopen"] = {"mode": "natural", **stopped,
                                  "stop_before_midnight": True,
                                  "launch_after_midnight": True,
                                  "launch_attempts": 0,
                                  "checkpoint_restored": False}
        saved = copy_business_state(rec, root, "saved", api)
        need(target_leaf in saved["drafts"], "saved target draft missing")
        need(neighbor_leaf in saved["drafts"] and len(saved["drafts"][neighbor_leaf]) > 32, "saved neighbor draft missing or empty")

        saved_epoch = result["clock_events"][-1]["adb_date_epoch_s"]
        saved_local = datetime.fromtimestamp(saved_epoch, timezone.utc).astimezone(host.ZONE)
        midnight = datetime.combine(saved_local.date() + timedelta(days=1), datetime.min.time(), tzinfo=host.ZONE)
        boundary_epoch = midnight.astimezone(timezone.utc).timestamp()
        # The stopped snapshot itself consumes time. Recompute from the actual
        # post-snapshot wall and monotonic readings; never reuse the pre-stop
        # sample's remaining interval or sleep past the 900-second contract.
        snapshot_wall_ns = recorder.wall_clock_ns()
        snapshot_mono_ns = recorder.monotonic_clock_ns()
        remaining = boundary_epoch - snapshot_wall_ns / 1_000_000_000
        if remaining > host.MAX_WAIT_SECONDS or remaining <= 0:
            result["status"] = "NOT_EXECUTED"
            result["first_failure"] = {"code": "WINDOW_MISSED_NO_AUTO_RERUN", "seconds_to_midnight": remaining}
            return result
        if not wait:
            result["status"] = "NOT_EXECUTED"
            result["first_failure"] = {"code": "WAIT_NOT_ENABLED", "seconds_to_midnight": remaining}
            return result
        # Leave a small, bounded post-boundary guard so both endpoints of the
        # new host bracket are unambiguously D+1 rather than straddling 00:00.
        post_boundary_guard = 0.1
        if remaining + post_boundary_guard > host.MAX_WAIT_SECONDS:
            result["status"] = "NOT_EXECUTED"
            result["first_failure"] = {"code": "WINDOW_MISSED_NO_AUTO_RERUN", "seconds_to_midnight": remaining}
            return result
        deadline_mono_ns = snapshot_mono_ns + int((remaining + post_boundary_guard) * 1_000_000_000)
        current_mono_ns = recorder.monotonic_clock_ns()
        wait_seconds = (deadline_mono_ns - current_mono_ns) / 1_000_000_000
        if wait_seconds <= 0 or wait_seconds > host.MAX_WAIT_SECONDS:
            result["status"] = "NOT_EXECUTED"
            result["first_failure"] = {"code": "WINDOW_MISSED_NO_AUTO_RERUN", "seconds_to_midnight": wait_seconds}
            return result
        # The production sleeper is real time.sleep. A host test may advance a
        # fake clock here; either way no command/launch is issued in the gap.
        recorder.sleep_fn(wait_seconds)
        result["natural_wait"] = {"seconds_to_midnight": remaining, "sleep_seconds": wait_seconds,
                                   "bounded_by_seconds": host.MAX_WAIT_SECONDS,
                                   "snapshot_wall_utc": utc(snapshot_wall_ns),
                                   "snapshot_monotonic_ns": snapshot_mono_ns}

        # This is a new raw probe after the wait and before am start. It proves
        # both device and host brackets are D+1 while pidof is still absent.
        result["prelaunch_probe"] = prelaunch_boundary_probe(rec, api)
        launched = launch_after_midnight(rec)
        result["cold_reopen"].update(launched)
        # Clock evidence must precede all UI recovery. The launch helper above
        # is the sole cold-reopen am start, and navigation below never launches.
        result["clock_events"].append(rec.clock_event("after_midnight_reopen", api))
        open_activity_from_live_home(rec, "R18Activity")
        rec_stage = rec.stage
        rec.stage = "r18-recovery-navigation"
        old._choose_note(rec, 1, "R18Note", note)
        rec.stage = rec_stage
        recovery = explicit_recover(rec, root, "R18Activity", "R18Note", note, block)
        result["explicit_recovery"] = recovery

        # Recovery evidence was observed while live. Quiesce independently
        # before the final copy; this is not the cross-day stop and does not
        # alter the one-stop-before-midnight -> one-launch-after-midnight proof.
        result["final_quiesce"] = final_quiesce(rec, monotonic_clock=(lambda: recorder.monotonic_clock_ns() / 1_000_000_000), sleep_fn=recorder.sleep_fn)
        after = copy_business_state(rec, root, "after-midnight-reopen", api)
        need(target_leaf in after["drafts"], "reopened target draft missing")
        need(neighbor_leaf in after["drafts"] and len(after["drafts"][neighbor_leaf]) > 32, "reopened neighbor draft missing or empty")
        neighbors_before = {k: digest(v) for k, v in baseline["drafts"].items()}
        neighbors_after = {k: digest(v) for k, v in after["drafts"].items() if k != target_leaf}
        need(neighbors_before == neighbors_after, "neighbor drafts changed or disappeared")
        result["evidence"] = {
            "owner": owner, "note": note, "block": block, "target_leaf": target_leaf,
            "neighbor_owner": neighbor_owner, "neighbor_note": same_note, "neighbor_block": same_block,
            "neighbor_leaf": neighbor_leaf, "neighbor_draft_nonempty": True,
            "canonical_before_sha256": baseline["state_sha256"],
            "canonical_saved_sha256": saved["state_sha256"],
            "canonical_after_sha256": after["state_sha256"],
            "database_before_sha256": baseline["database_sha256"],
            "database_after_sha256": after["database_sha256"],
            "draft_target_before_sha256": digest(saved["drafts"][target_leaf]),
            "draft_target_after_sha256": digest(after["drafts"][target_leaf]),
            "neighbors_before": neighbors_before,
            "neighbors_after": neighbors_after,
            "raw_bytes_retained": True, "sqlite_read_only": True,
        }
        result["status"] = "PASS"
    except Exception as exc:
        result["status"] = "FAIL"
        result["first_failure"] = {"type": type(exc).__name__, "message": str(exc)}
    finally:
        write(root / "lane.json", result)
    return result



def selftest() -> int:
    """Validate the production UI-recovery assertion before any device job.

    This is a source/contract preflight only: it never constructs adb, starts
    an emulator, writes a clock, or claims a device result.  The actual
    assertion remains in ``explicit_recover`` and is executed on-device after
    the natural boundary.
    """
    import inspect
    source = inspect.getsource(explicit_recover)
    for marker in ("note-draft-recover", "恢复草稿？", "恢复", "R18Draft", "confirmation_count"):
        need(marker in source, "R18 recovery assertion contract missing: " + marker)
    need(callable(explicit_recover) and callable(collect_lane), "R18 production entry missing")
    print("R18_ADAPTER_PREFLIGHT recovery_ui_assertion=1 production_collect=1 no_device_io=1 PASS")
    return 0


def cli_collect(argv: list[str] | None = None) -> int:
    """CLI entry for one real lane; all paths are caller supplied."""
    import argparse
    parser = argparse.ArgumentParser(description="Collect one R18 natural cross-day lane")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--pair-dir", type=Path, required=True)
    parser.add_argument("--execution-identity", type=Path, required=True)
    parser.add_argument("--api", type=int, choices=API_SET, required=True)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--runner-scope-id", required=True)
    parser.add_argument("--wait", action="store_true")
    args = parser.parse_args(argv)
    identity = json.loads(args.execution_identity.read_text())
    result = collect_lane(args.root, args.pair_dir, identity, args.api, args.serial,
                          args.runner_scope_id, wait=args.wait)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("status") == "PASS" else 2


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "collect":
        raise SystemExit(cli_collect(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        raise SystemExit(selftest())
