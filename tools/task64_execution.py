#!/usr/bin/env python3
"""Task64-only one-build/two-API-lane execution and evidence reporter.

No command in this module runs Gradle or adb during host selftest. The future
run path is explicit and uses one build invocation, then two independent lane
invocations. Reports never promote a PASS from a missing/mismatched artifact.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

APP_PACKAGE = "com.supercubegame.pockettodo.v12.preview"
TEST_PACKAGE = APP_PACKAGE + ".test"
RUNNER_CLASS = "com.supercubegame.pockettodo.Task64OptInInstrumentation"
COMPONENT = TEST_PACKAGE + "/" + RUNNER_CLASS
GRADLE_PROPERTY = "-PpocketTask64Runner=true"
BUILD_TASKS = ("assembleDebug", "assembleDebugAndroidTest")
APP_OUTPUT_DIR = Path("build/outputs/apk/debug")
TEST_OUTPUT_DIR = Path("build/outputs/apk/androidTest/debug")
CASES = (
    "pending_chinese_composition_not_truncated",
    "boundary_commit_accepts_previous_text",
    "over_limit_commit_restores_last_committed_state",
    "synthetic_styled_paste_plain_text_only",
    "visible_96_finish_vs_commit_boundary",
)
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX32 = re.compile(r"^[0-9a-f]{32}$")
SHA64 = re.compile(r"[0-9a-f]{64}")
RUN_ID = re.compile(r"^[0-9]{1,20}$")
RUN_ATTEMPT = re.compile(r"^[1-9][0-9]{0,3}$")


class EvidenceError(Exception):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def clean_identity(root: Path) -> tuple[str, str]:
    require(not git(root, "status", "--porcelain"), "source tree is not clean")
    commit = git(root, "rev-parse", "HEAD")
    tree = git(root, "rev-parse", "HEAD^{tree}")
    require(HEX40.fullmatch(commit) is not None, "invalid source commit")
    require(HEX40.fullmatch(tree) is not None, "invalid source tree")
    return commit, tree


def pair_dir(root: Path, nonce: str) -> Path:
    require(HEX32.fullmatch(nonce) is not None, "pair nonce must be 32 lowercase hex characters")
    return root / "build" / "task64" / nonce


def run_identity(run_id: str, run_attempt: str) -> None:
    require(RUN_ID.fullmatch(run_id) is not None, "run id must be 1-20 decimal digits")
    require(RUN_ATTEMPT.fullmatch(run_attempt) is not None,
            "run attempt must be 1-4 decimal digits and nonzero")


def artifact_paths(root: Path) -> tuple[Path, Path]:
    """Require exactly one fresh APK in each root-project output role directory."""
    app = sorted((root / APP_OUTPUT_DIR).glob("*.apk"))
    test = sorted((root / TEST_OUTPUT_DIR).glob("*.apk"))
    require(len(app) == 1, f"expected exactly one app APK in {APP_OUTPUT_DIR}, found {len(app)}")
    require(len(test) == 1, f"expected exactly one androidTest APK in {TEST_OUTPUT_DIR}, found {len(test)}")
    return app[0], test[0]


def build_command(root: Path) -> list[str]:
    return ["gradle", "--no-daemon", "--console=plain", GRADLE_PROPERTY, *BUILD_TASKS]


def make_plan(root: Path, nonce: str, run_id: str, run_attempt: str) -> dict[str, Any]:
    pair_dir(root, nonce)
    run_identity(run_id, run_attempt)
    commit, tree = clean_identity(root)
    return {
        "schema": 1,
        "suite": "task64",
        "source_commit": commit,
        "source_tree": tree,
        "pair_nonce": nonce, "run_id": run_id, "run_attempt": run_attempt,
        "build_cwd": str(root),
        "build_command": build_command(root),
        "artifact_layout": {"app_directory": str(APP_OUTPUT_DIR), "android_test_directory": str(TEST_OUTPUT_DIR),
                             "exactly_one_apk_per_role": True},
        "runner_component": COMPONENT,
        "lanes": [
            {"api": api, "lane_nonce": f"{nonce}-{api}",
             "adb_instrument": ["adb", "-s", f"emulator-api{api}", "shell", "am", "instrument", "-w", "-r",
                                "-e", "expectedApi", str(api), "-e", "pairNonce", nonce,
                                "-e", "sourceCommit", commit, "-e", "sourceTree", tree,
                                "-e", "runId", run_id,
                                "-e", "runAttempt", run_attempt, "-e", "nonce", f"{nonce}-{api}", COMPONENT]}
            for api in (26, 34)
        ],
        "execution": "PLAN_ONLY_NO_BUILD_NO_DEVICE",
    }


def adb(serial: str, *args: str, capture: bool = True) -> subprocess.CompletedProcess[str]:
    command = ["adb", "-s", serial, *args]
    return subprocess.run(command, text=True, capture_output=capture, check=False)


def install_and_readback(serial: str, package: str, apk: Path, destination: Path) -> str:
    installed = adb(serial, "install", "-r", str(apk))
    require(installed.returncode == 0, f"install failed for {package}: {installed.stderr.strip()}")
    paths = adb(serial, "shell", "pm", "path", package)
    require(paths.returncode == 0, f"pm path failed for {package}")
    remote = next((line.split("package:", 1)[1].strip()
                   for line in paths.stdout.splitlines() if line.startswith("package:")), "")
    require(remote, f"installed APK path missing for {package}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    pulled = subprocess.run(["adb", "-s", serial, "pull", remote, str(destination)],
                            text=True, capture_output=True, check=False)
    require(pulled.returncode == 0 and destination.is_file(), f"APK readback failed for {package}")
    return sha256(destination)


def runtime_identity(raw: str) -> dict[str, Any]:
    line = next((x for x in raw.splitlines() if x.startswith("TASK64_RUNTIME_ID ")), "")
    values: dict[str, Any] = {}
    for token in line.split()[1:]:
        if "=" not in token: continue
        key, value = token.split("=", 1)
        values[key] = int(value) if key == "api" and value.isdigit() else value
    return {"api": values.get("api"), "hardware": values.get("hardware"),
            "fingerprint": values.get("fingerprint", ""),
            "target_package": values.get("targetPackage", ""),
            "test_package": values.get("testPackage", "")}


def run_lane(root: Path, pair: Path, seal: dict[str, Any], api: int, serial: str,
              overlap: threading.Barrier | None = None,
              instrumentation_ready: threading.Event | None = None) -> None:
    lane_nonce = f"{seal['pair_nonce']}-{api}"
    readback = pair / f"readback-{api}"
    app_source = root / seal["artifacts"]["app"]["path"]
    test_source = root / seal["artifacts"]["android_test"]["path"]
    app_sha = install_and_readback(serial, seal["app_package"], app_source, readback / "app.apk")
    test_sha = install_and_readback(serial, seal["test_package"], test_source, readback / "android-test.apk")
    if overlap is not None:
        overlap.wait(timeout=60)
    # This is deliberately set only after the setup barrier returns. If setup
    # fails before this point, the worker joins the barrier on behalf of the
    # failed lane so the surviving lane can still reach instrumentation.
    if instrumentation_ready is not None:
        instrumentation_ready.set()
    command = ["adb", "-s", serial, "shell", "am", "instrument", "-w", "-r",
               "-e", "expectedApi", str(api), "-e", "sourceCommit", seal["source_commit"],
               "-e", "sourceTree", seal["source_tree"], "-e", "pairNonce", seal["pair_nonce"],
               "-e", "runId", seal["run_id"], "-e", "runAttempt", seal["run_attempt"],
               "-e", "nonce", lane_nonce, COMPONENT]
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    raw = pair / f"raw-{api}.txt"
    raw.write_text(completed.stdout + ("\n" + completed.stderr if completed.stderr else ""))
    lane = {"schema": 2, "status": "PASS" if completed.returncode == 0 else "FAIL",
            "api": api, "serial": serial, "pair_nonce": seal["pair_nonce"], "run_id": seal["run_id"], "run_attempt": seal["run_attempt"],
            "lane_nonce": lane_nonce, "run_id": seal["run_id"], "run_attempt": seal["run_attempt"],
            "source_commit": seal["source_commit"], "source_tree": seal["source_tree"], "runtime": runtime_identity(raw.read_text()),
            "installed": {"app_path": str((readback / "app.apk").relative_to(pair)),
                          "android_test_path": str((readback / "android-test.apk").relative_to(pair)),
                          "app_sha256": app_sha, "android_test_sha256": test_sha},
            "raw_evidence": raw.name, "raw_sha256": sha256(raw),
            "process_exit": completed.returncode, "command": command}
    (pair / f"lane-{api}.json").write_text(json.dumps(lane, indent=2, sort_keys=True) + "\n")


def run_lane_failure(pair: Path, seal: dict[str, Any], api: int, error: BaseException) -> None:
    raw = pair / f"raw-{api}.txt"
    raw.write_text(f"TASK64_LANE_ERROR api={api} error={type(error).__name__}: {error}\n")
    lane = {"schema": 2, "status": "FAIL", "api": api, "pair_nonce": seal.get("pair_nonce"),
            "lane_nonce": f"{seal.get('pair_nonce', '')}-{api}", "run_id": seal.get("run_id"), "run_attempt": seal.get("run_attempt"), "source_commit": seal.get("source_commit"),
            "source_tree": seal.get("source_tree"), "installed": {}, "runtime": {},
            "raw_evidence": raw.name, "raw_sha256": sha256(raw), "process_exit": None,
            "error": f"{type(error).__name__}: {error}"}
    (pair / f"lane-{api}.json").write_text(json.dumps(lane, indent=2, sort_keys=True) + "\n")


def run_parallel_lanes(root: Path, pair: Path, seal: dict[str, Any], serial26: str, serial34: str,
                       lane_runner=run_lane) -> None:
    overlap = threading.Barrier(2)
    def worker(api: int, serial: str) -> None:
        instrumentation_ready = threading.Event()
        try:
            lane_runner(root, pair, seal, api, serial, overlap, instrumentation_ready)
        except BaseException as error:
            # A setup/install/readback failure happens before the barrier. Do
            # not abort it: join as the failed lane so the healthy lane can
            # pass and invoke instrumentation. A post-barrier failure must not
            # enter a second barrier generation.
            if not instrumentation_ready.is_set():
                try:
                    overlap.wait(timeout=60)
                except BaseException:
                    pass
            run_lane_failure(pair, seal, api, error)
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="task64-lane") as pool:
        futures = [pool.submit(worker, 26, serial26), pool.submit(worker, 34, serial34)]
        # Both futures are observed; one failure cannot cancel or hide the other lane.
        for future in futures: future.result()



def clear_output_apks(root: Path) -> None:
    for directory in (root / APP_OUTPUT_DIR, root / TEST_OUTPUT_DIR):
        if directory.is_dir():
            for apk in directory.glob("*.apk"):
                apk.unlink()


def run_two_lanes(root: Path, nonce: str, run_id: str, run_attempt: str, serial26: str, serial34: str) -> int:
    commit, tree = clean_identity(root)
    clear_output_apks(root)
    completed = subprocess.run(build_command(root), text=True, capture_output=True, check=False)
    if completed.returncode != 0:
        raise EvidenceError("one-build failed; raw build output retained by caller")
    seal_path = seal_pair(root, nonce, run_id, run_attempt)
    pair = seal_path.parent
    seal = json.loads(seal_path.read_text())
    run_parallel_lanes(root, pair, seal, serial26, serial34)
    result, code = report(pair)
    print(json.dumps(result, indent=2, sort_keys=True))
    return code

def seal_pair(root: Path, nonce: str, run_id: str, run_attempt: str) -> Path:
    pair_dir(root, nonce)
    run_identity(run_id, run_attempt)
    commit, tree = clean_identity(root)
    out = pair_dir(root, nonce)
    out.mkdir(parents=True, exist_ok=False)
    app, test = artifact_paths(root)
    seal = {
        "schema": 2, "suite": "task64", "project_root": str(root), "source_commit": commit, "source_tree": tree,
        "pair_nonce": nonce, "run_id": run_id, "run_attempt": run_attempt, "app_package": APP_PACKAGE, "test_package": TEST_PACKAGE,
        "artifacts": {"app": {"path": str(app.relative_to(root)), "sha256": sha256(app)},
                      "android_test": {"path": str(test.relative_to(root)), "sha256": sha256(test)}},
        "build_command": build_command(root), "runner_component": COMPONENT,
        "lanes": {str(api): {"expected_api": api, "lane_nonce": f"{nonce}-{api}"}
                  for api in (26, 34)},
    }
    (out / "sealed-pair.json").write_text(json.dumps(seal, indent=2, sort_keys=True) + "\n")
    return out / "sealed-pair.json"



def validate_lane(seal: dict[str, Any], lane: dict[str, Any], pair_root: Path,
                  project_root: Path | None = None) -> list[str]:
    errors: list[str] = []
    def check(ok: bool, text: str) -> None:
        if not ok: errors.append(text)
    api = lane.get("api")
    lane_nonce = lane.get("lane_nonce", "")
    check(lane.get("status") == "PASS", "lane status is not PASS")
    check(lane.get("process_exit") == 0, "runner process exit was not zero")
    runtime = lane.get("runtime", {})
    installed = lane.get("installed", {})
    check(api in (26, 34), "lane API must be 26 or 34")
    check(str(api) in seal.get("lanes", {}), "lane API absent from sealed pair")
    check(lane_nonce == f"{seal.get('pair_nonce')}-{api}", "lane nonce mismatch")
    check(lane.get("pair_nonce") == seal.get("pair_nonce"), "pair nonce mismatch")
    check(lane.get("source_commit") == seal.get("source_commit"), "source commit mismatch")
    check(lane.get("source_tree") == seal.get("source_tree"), "source tree mismatch")
    check(RUN_ID.fullmatch(str(seal.get("run_id", ""))) is not None
          and lane.get("run_id") == seal.get("run_id"), "run id mismatch")
    check(RUN_ATTEMPT.fullmatch(str(seal.get("run_attempt", ""))) is not None
          and lane.get("run_attempt") == seal.get("run_attempt"), "run attempt mismatch")
    check(runtime.get("api") == api, "runtime SDK mismatch")
    check(runtime.get("hardware") == "ranchu", "runtime is not ranchu emulator")
    check(runtime.get("target_package") == seal.get("app_package"), "target package mismatch")
    check(runtime.get("test_package") == seal.get("test_package"), "test package mismatch")
    check(bool(runtime.get("fingerprint")), "runtime fingerprint missing")
    if project_root is not None:
        app_source = project_root / seal.get("artifacts", {}).get("app", {}).get("path", "")
        test_source = project_root / seal.get("artifacts", {}).get("android_test", {}).get("path", "")
        check(app_source.is_file() and sha256(app_source) == seal.get("artifacts", {}).get("app", {}).get("sha256"),
              "sealed app APK missing or changed after build")
        check(test_source.is_file() and sha256(test_source) == seal.get("artifacts", {}).get("android_test", {}).get("sha256"),
              "sealed androidTest APK missing or changed after build")
    app_raw = pair_root / installed.get("app_path", "")
    test_raw = pair_root / installed.get("android_test_path", "")
    check(app_raw.is_file(), "installed app APK readback missing")
    check(test_raw.is_file(), "installed androidTest APK readback missing")
    if app_raw.is_file():
        actual_app = sha256(app_raw)
        check(actual_app == seal.get("artifacts", {}).get("app", {}).get("sha256"),
              "installed app APK bytes do not match sealed APK")
        check(installed.get("app_sha256") == actual_app, "installed app hash metadata mismatches raw APK")
    if test_raw.is_file():
        actual_test = sha256(test_raw)
        check(actual_test == seal.get("artifacts", {}).get("android_test", {}).get("sha256"),
              "installed androidTest APK bytes do not match sealed APK")
        check(installed.get("android_test_sha256") == actual_test, "installed test hash metadata mismatches raw APK")
    raw_name = lane.get("raw_evidence")
    raw = pair_root / raw_name if isinstance(raw_name, str) else Path("/")
    check(raw.is_file(), "raw evidence missing")
    if raw.is_file():
        check(lane.get("raw_sha256") == sha256(raw), "raw evidence checksum mismatch")
        text = raw.read_text(errors="replace")
        check("TASK64_DEVICE_RESULT PASS" in text, "device result PASS marker missing")
        check("TASK64_RUNTIME_ID" in text, "runtime identity evidence missing")
        check(f"api={api}" in text and f"expectedApi={api}" in text, "runtime API evidence mismatch")
        check(f"pairNonce={seal.get('pair_nonce')}" in text, "raw pair nonce missing")
        check(f"laneNonce={lane_nonce}" in text, "raw lane nonce missing")
        check(f"sourceCommit={seal.get('source_commit')}" in text and f"sourceTree={seal.get('source_tree')}" in text,
              "raw source identity mismatch")
        check(f"runId={seal.get('run_id')}" in text and f"runAttempt={seal.get('run_attempt')}" in text,
              "raw run/attempt identity mismatch")
        check("genuine_ime_ui=false" in text, "genuine IME status missing")
        check("TASK64_INPUT_SCOPE" in text, "input scope evidence missing")
        measured = [line for line in text.splitlines() if line.startswith("TASK64_INPUT_MEASURE ")]
        check(bool(measured), "measured input evidence missing")
        check(all("graphemes=" in line and re.search(r"graphemes=[0-9]+", line)
                  and "text_sha256=" in line and SHA64.search(line)
                  and re.search(r"selection=[0-9]+:[0-9]+", line) for line in measured),
              "measured grapheme/sha256/selection value missing")
        check(any("finish=accepted" in line and "commit=refused" in line for line in measured),
              "finish/commit boundary measurement missing")
        for case in CASES:
            check(f"TASK64_INPUT_CASE {case} PASS" in text, f"case missing or not PASS: {case}")
        check("TASK64_OPT_IN_RESULT FAIL" not in text, "runner failure retained in raw evidence")
    return errors


def report(pair: Path) -> tuple[dict[str, Any], int]:
    errors: list[str] = []
    lane_status: dict[str, str] = {}
    seal_path = pair / "sealed-pair.json"
    try:
        require(seal_path.is_file(), "sealed pair missing")
        seal = json.loads(seal_path.read_text())
        require(seal.get("schema") == 2 and seal.get("suite") == "task64", "wrong seal schema")
        require(HEX40.fullmatch(seal.get("source_commit", "")) is not None, "sealed source commit invalid")
        require(HEX40.fullmatch(seal.get("source_tree", "")) is not None, "sealed source tree invalid")
        require(HEX32.fullmatch(seal.get("pair_nonce", "")) is not None, "sealed pair nonce invalid")
        project_root = Path(seal.get("project_root", seal_path.parents[3]))
        for api in (26, 34):
            path = pair / f"lane-{api}.json"
            if not path.is_file():
                lane_status[str(api)] = "MISSING"
                errors.append(f"api={api}: lane evidence missing")
                continue
            try:
                lane = json.loads(path.read_text())
                lane_status[str(api)] = lane.get("status", "MISSING")
                errors.extend(f"api={api}: {x}" for x in validate_lane(seal, lane, pair, project_root))
                if lane_status[str(api)] != "PASS": errors.append(f"api={api}: lane status={lane_status[str(api)]}")
            except (OSError, json.JSONDecodeError) as error:
                lane_status[str(api)] = "INVALID"
                errors.append(f"api={api}: invalid lane evidence: {error}")
        if set(lane_status) != {"26", "34"}: errors.append("two independent API lane statuses required")
    except (EvidenceError, OSError, json.JSONDecodeError) as error:
        errors.append(str(error))
    result = {"schema": 2, "suite": "task64", "status": "PASS" if not errors else "FAIL",
              "pair": str(pair), "lane_status": lane_status, "errors": errors}
    pair.mkdir(parents=True, exist_ok=True)
    (pair / "report.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result, 0 if not errors else 2



def fake_lane(pair: Path, seal: dict[str, Any], api: int, app_sha: str, test_sha: str) -> None:
    readback = pair / f"readback-{api}"
    readback.mkdir(parents=True, exist_ok=True)
    # The selftest supplies the exact bytes via companion files before calling this helper.
    (readback / "app.apk").write_bytes((pair.parent / "fixture-app.apk").read_bytes())
    (readback / "android-test.apk").write_bytes((pair.parent / "fixture-test.apk").read_bytes())
    raw = pair / f"raw-{api}.txt"
    lines = [f"TASK64_RUNTIME_ID api={api} hardware=ranchu fingerprint=fake-{api} testPackage={TEST_PACKAGE} targetPackage={APP_PACKAGE} sourceCommit={seal['source_commit']} sourceTree={seal['source_tree']} pairNonce={seal['pair_nonce']} laneNonce={seal['pair_nonce']}-{api} runId={seal['run_id']} runAttempt={seal['run_attempt']}",
             f"TASK64_DEVICE_SCOPE api={api} expectedApi={api} hardware=ranchu sourceCommit={seal['source_commit']} sourceTree={seal['source_tree']} pairNonce={seal['pair_nonce']} laneNonce={seal['pair_nonce']}-{api} runId={seal['run_id']} runAttempt={seal['run_attempt']}",
             "TASK64_INPUT_SCOPE target_activity_context=true test_driven_input_connection=true third_party_chinese_ime_ui=false genuine_ime_ui=false system_clipboard_read=false PASS",
             "TASK64_INPUT_MEASURE case=visible_96_boundary graphemes=96 finish=accepted commit=refused unchanged_bytes=true selection=96:96 text_sha256=" + "0" * 64]
    lines += [f"TASK64_INPUT_CASE {case} PASS" for case in CASES]
    lines.append("TASK64_DEVICE_RESULT PASS")
    raw.write_text("\n".join(lines) + "\n")
    lane = {"schema": 1, "status": "PASS", "api": api, "pair_nonce": seal["pair_nonce"], "run_id": seal["run_id"], "run_attempt": seal["run_attempt"],
            "lane_nonce": f"{seal['pair_nonce']}-{api}", "source_commit": seal["source_commit"],
            "source_tree": seal["source_tree"], "runtime": {"api": api, "hardware": "ranchu",
            "fingerprint": f"fake-{api}", "target_package": APP_PACKAGE, "test_package": TEST_PACKAGE},
            "installed": {"app_path": f"readback-{api}/app.apk", "android_test_path": f"readback-{api}/android-test.apk",
                          "app_sha256": app_sha, "android_test_sha256": test_sha},
            "raw_evidence": raw.name, "raw_sha256": sha256(raw), "process_exit": 0}
    (pair / f"lane-{api}.json").write_text(json.dumps(lane, indent=2, sort_keys=True) + "\n")


def overlap_failure_selftest() -> None:
    barrier = threading.Barrier(2)
    arrived: list[int] = []
    release = threading.Event()
    failures: list[str] = []
    lock = threading.Lock()
    def lane(api: int) -> None:
        with lock: arrived.append(api)
        barrier.wait(timeout=5)
        release.wait(timeout=5)
        if api == 26: raise RuntimeError("synthetic API26 failure")
    def worker(api: int) -> None:
        try: lane(api)
        except BaseException as error:
            with lock: failures.append(f"{api}:{type(error).__name__}")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, 26), pool.submit(worker, 34)]
        # Both lanes must reach the barrier before either is released; API34
        # continues despite API26's isolated failure.
        release.set()
        for future in futures: future.result()
    require(sorted(arrived) == [26, 34], "parallel lanes did not overlap at barrier")
    require(failures == ["26:RuntimeError"], "lane failure leaked or hid the other lane")
    print("TASK64_CONCURRENCY_SELFTEST overlap=TRUE failure_isolation=PASS")


def early_setup_failure_selftest(pair: Path, seal: dict[str, Any]) -> None:
    """Exercise the real lane coordinator with one pre-barrier setup failure."""
    negative = pair / "early-setup-failure"
    negative.mkdir()
    healthy_instrumented = threading.Event()

    def fake_lane(root: Path, lane_pair: Path, lane_seal: dict[str, Any], api: int, serial: str,
                  overlap: threading.Barrier, instrumentation_ready: threading.Event) -> None:
        if api == 26:
            raise RuntimeError("synthetic API26 setup failure before instrumentation")
        overlap.wait(timeout=5)
        instrumentation_ready.set()
        healthy_instrumented.set()
        raw = lane_pair / "raw-34.txt"
        raw.write_text("TASK64_FAKE_INSTRUMENT api=34 PASS\n")
        lane = {"schema": 2, "status": "PASS", "api": 34, "serial": serial,
                "pair_nonce": lane_seal["pair_nonce"], "run_id": lane_seal["run_id"],
                "run_attempt": lane_seal["run_attempt"],
                "lane_nonce": f"{lane_seal['pair_nonce']}-34",
                "source_commit": lane_seal["source_commit"],
                "source_tree": lane_seal["source_tree"], "raw_evidence": raw.name,
                "raw_sha256": sha256(raw), "process_exit": 0}
        (lane_pair / "lane-34.json").write_text(json.dumps(lane, sort_keys=True) + "\n")

    run_parallel_lanes(root=pair.parent, pair=negative, seal=seal, serial26="setup-fail",
                       serial34="healthy", lane_runner=fake_lane)
    require(healthy_instrumented.is_set(), "healthy lane did not reach instrumentation")
    for name in ("lane-26.json", "raw-26.txt", "lane-34.json", "raw-34.txt"):
        require((negative / name).is_file(), f"early-failure receipt missing: {name}")
    failed = json.loads((negative / "lane-26.json").read_text())
    healthy = json.loads((negative / "lane-34.json").read_text())
    require(failed["status"] == "FAIL" and healthy["status"] == "PASS",
            "early setup failure did not preserve both lane outcomes")
    print("TASK64_EARLY_SETUP_NEGATIVE failed_before_instrumentation=1 healthy_instrumented=1 receipts=2 PASS")


def selftest() -> None:
    with tempfile.TemporaryDirectory(prefix="task64-report-") as temp:
        root = Path(temp); (root / "build/outputs/apk/debug").mkdir(parents=True)
        (root / "build/outputs/apk/androidTest/debug").mkdir(parents=True)
        (root / "build/outputs/apk/debug/app-debug.apk").write_bytes(b"app-pair")
        (root / "build/outputs/apk/androidTest/debug/app-debug-androidTest.apk").write_bytes(b"test-pair")
        # File-backed reporter selftest uses a synthetic git identity only in
        # this temporary fixture; the real driver requires a clean git checkout.
        nonce = "0123456789abcdef0123456789abcdef"
        pair = root / "pair"; pair.mkdir()
        app, test = root / "fixture-app.apk", root / "fixture-test.apk"
        app.write_bytes(b"app-pair"); test.write_bytes(b"test-pair")
        seal = {"schema": 2, "suite": "task64", "project_root": str(root), "source_commit": "a" * 40, "source_tree": "b" * 40,
                "pair_nonce": nonce, "run_id": "123", "run_attempt": "1", "app_package": APP_PACKAGE, "test_package": TEST_PACKAGE,
                "artifacts": {"app": {"path": "fixture-app.apk", "sha256": sha256(app)}, "android_test": {"path": "fixture-test.apk", "sha256": sha256(test)}},
                "lanes": {str(api): {"expected_api": api, "lane_nonce": f"{nonce}-{api}"} for api in (26, 34)}}
        (pair / "sealed-pair.json").write_text(json.dumps(seal))
        fake_lane(pair, seal, 26, sha256(app), sha256(test)); fake_lane(pair, seal, 34, sha256(app), sha256(test))
        result, code = report(pair); require(code == 0 and result["status"] == "PASS", "positive file report failed")
        overlap_failure_selftest()
        early_setup_failure_selftest(pair, seal)
        for label, mutate in (("missing", lambda: (pair / "lane-34.json").unlink()),
                              ("mismatch", lambda: (json.loads((pair / "lane-26.json").read_text()) | {"installed": {"app_sha256": "0" * 64}}))):
            if label == "missing":
                mutate()
            else:
                lane = json.loads((pair / "lane-26.json").read_text()); lane["installed"]["app_sha256"] = "0" * 64
                (pair / "lane-26.json").write_text(json.dumps(lane))
            result, code = report(pair)
            require(code == 2 and result["status"] == "FAIL" and result["errors"], f"{label} artifact incorrectly passed")
            if label == "missing": fake_lane(pair, seal, 34, sha256(app), sha256(test))
        print("TASK64_REPORT_SELFTEST positive=PASS missing_artifact=REJECT mismatched_apk=REJECT PASS")


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan"); plan.add_argument("--root", type=Path, default=Path.cwd()); plan.add_argument("--nonce", required=True); plan.add_argument("--run-id", required=True); plan.add_argument("--run-attempt", required=True)
    seal = sub.add_parser("seal"); seal.add_argument("--root", type=Path, default=Path.cwd()); seal.add_argument("--nonce", required=True); seal.add_argument("--run-id", required=True); seal.add_argument("--run-attempt", required=True)
    rep = sub.add_parser("report"); rep.add_argument("--pair-dir", type=Path, required=True)
    run = sub.add_parser("run"); run.add_argument("--root", type=Path, default=Path.cwd()); run.add_argument("--nonce", required=True); run.add_argument("--run-id", required=True); run.add_argument("--run-attempt", required=True); run.add_argument("--serial-26", required=True); run.add_argument("--serial-34", required=True)
    sub.add_parser("selftest")
    args = parser.parse_args()
    if args.command == "plan": print(json.dumps(make_plan(args.root.resolve(), args.nonce, args.run_id, args.run_attempt), indent=2, sort_keys=True)); return 0
    if args.command == "seal": print(seal_pair(args.root.resolve(), args.nonce, args.run_id, args.run_attempt)); return 0
    if args.command == "report":
        result, code = report(args.pair_dir.resolve()); print(json.dumps(result, indent=2, sort_keys=True)); return code
    if args.command == "run":
        return run_two_lanes(args.root.resolve(), args.nonce, args.run_id, args.run_attempt, args.serial_26, args.serial_34)
    selftest(); return 0


if __name__ == "__main__": raise SystemExit(main())
