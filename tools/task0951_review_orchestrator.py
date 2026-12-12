#!/usr/bin/env python3
"""#09/#51 review orchestration for the fixed a84 source.

The existing a84 executor (tools/task0951_postbuild_lane.py) remains the sole
owner of APK installation, instrumentation, receipt parsing, and case
validation. This standalone layer owns publication preflight, portable pair
sealing, device identity, and final raw-evidence replay. It never edits R18 or
any other workflow.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
from typing import Any, Callable

AUTHORIZED_REPOSITORY = "supercubegame/todo-pocket-android"
AUTHORIZED_PARENT = "a83c47d70a15b1bd7dd5c0a6f34badd8730a6dc5"
AUTHORIZED_BASE_TREE = "8680ebc8359d3a54f38a404722271c8d5bb5dd10"
ROUTE_BRANCH = "candidate/task0951-tables"
GRADLE = "8.9"
PROPERTY = "-PpocketStepArchiveRunner=true"
TASKS = ("assembleDebug", "assembleDebugAndroidTest")
APP_PACKAGE = "com.supercubegame.pockettodo.v12.preview"
TEST_PACKAGE = APP_PACKAGE + ".test"
RUNNER = TEST_PACKAGE + "/com.supercubegame.pockettodo.ActivityStepArchiveDeviceTest"
RUNNER_CLASS = "com.supercubegame.pockettodo.ActivityStepArchiveDeviceTest"
APIS = (26, 34)
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def canon(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canon(value))


def fail(message: str) -> None:
    raise RuntimeError(message)


def require_hex(value: Any, pattern: re.Pattern[str], label: str) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        fail(f"invalid {label}")


def run(command: list[str], *, cwd: Path | None = None, timeout: int = 120, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, text=True, capture_output=True, timeout=timeout, check=check)


def git(repo: Path, *args: str) -> str:
    return run(["git", "-C", str(repo), *args], timeout=60).stdout.strip()


def remote_matches(repo: Path, expected: str) -> bool:
    remotes = []
    for name in ("origin",):
        try:
            remotes.append(git(repo, "remote", "get-url", name))
        except subprocess.CalledProcessError:
            pass
    return any(expected in url.replace(".git", "") for url in remotes)


def preflight(repo: Path, expected_head: str, expected_parent: str = AUTHORIZED_PARENT,
              expected_base_tree: str = AUTHORIZED_BASE_TREE, expected_branch: str = ROUTE_BRANCH,
              expected_repository: str = AUTHORIZED_REPOSITORY, allow_missing_remote: bool = False,
              expected_ref: str | None = None) -> dict[str, Any]:
    """Verify actual runtime HEAD/tree against external authorization criteria.

    The candidate head is intentionally not hard-coded: expected_head is the
    runtime GITHUB_SHA. This avoids a self-referential hash while binding the
    pushed commit to the authorized parent and repository.
    """
    for value, pattern, label in ((expected_head, HEX40, "expected head"),
                                  (expected_parent, HEX40, "expected parent"),
                                  (expected_base_tree, HEX40, "expected base tree")):
        require_hex(value, pattern, label)
    if expected_parent != AUTHORIZED_PARENT or expected_base_tree != AUTHORIZED_BASE_TREE:
        fail("external authorization criteria do not match fixed a84 source")
    if expected_repository != AUTHORIZED_REPOSITORY:
        fail("repository is not authorized")
    actual_head = git(repo, "rev-parse", "HEAD")
    actual_tree = git(repo, "rev-parse", "HEAD^{tree}")
    actual_parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
    if actual_head != expected_head:
        fail(f"runtime HEAD mismatch: {actual_head} != {expected_head}")
    if actual_parents != [expected_parent]:
        fail(f"runtime parent mismatch: {actual_parents} != {[expected_parent]}")
    if git(repo, "rev-parse", f"{expected_parent}^{{tree}}") != expected_base_tree:
        fail("authorized parent tree mismatch")
    expected_ref = expected_ref or ("refs/heads/" + expected_branch)
    if expected_ref != "refs/heads/" + expected_branch:
        fail(f"runtime ref mismatch: {expected_ref}")
    try:
        branch = git(repo, "symbolic-ref", "--short", "HEAD")
    except subprocess.CalledProcessError:
        # actions/checkout ref:${{ github.sha }} intentionally leaves detached HEAD;
        # bind the detached commit to the independently supplied GITHUB_REF.
        branch = "(detached:" + expected_ref + ")"
    if branch != expected_branch and not branch.startswith("(detached:"):
        fail(f"runtime branch mismatch: {branch} != {expected_branch}")
    status = git(repo, "status", "--porcelain", "--untracked-files=all", "--ignored")
    if status:
        fail("runtime checkout is dirty: " + status[:4000])
    remote_ok = remote_matches(repo, expected_repository)
    if not remote_ok and not allow_missing_remote:
        fail("runtime checkout origin does not identify authorized repository")
    return {"repository": expected_repository, "branch": branch, "commit": actual_head,
            "tree": actual_tree, "parent": expected_parent, "base_tree": expected_base_tree,
            "remote_verified": remote_ok, "clean": True}


def source_identity(source: Path, expected_parent: str = AUTHORIZED_PARENT,
                    expected_base_tree: str = AUTHORIZED_BASE_TREE,
                    expected_ref: str | None = None) -> dict[str, Any]:
    head = git(source, "rev-parse", "HEAD")
    tree = git(source, "rev-parse", "HEAD^{tree}")
    parents = git(source, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
    if parents != [expected_parent]:
        fail(f"candidate source parent mismatch: {parents}")
    if git(source, "rev-parse", f"{expected_parent}^{{tree}}") != expected_base_tree:
        fail("candidate source authorized base tree mismatch")
    dirty = git(source, "status", "--porcelain", "--untracked-files=all", "--ignored")
    if dirty:
        fail("candidate source is dirty: " + dirty[:4000])
    expected_ref = expected_ref or ("refs/heads/" + ROUTE_BRANCH)
    if expected_ref != "refs/heads/" + ROUTE_BRANCH:
        fail("candidate source ref mismatch")
    return {"commit": head, "tree": tree, "parent": expected_parent,
            "base_tree": expected_base_tree, "repository": AUTHORIZED_REPOSITORY,
            "branch": ROUTE_BRANCH, "expected_ref": expected_ref, "clean": True}


def aapt_path() -> str:
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    candidates = [Path(sdk) / "build-tools" / "35.0.0" / "aapt"] if sdk else []
    candidates.extend([Path("aapt"), Path("apkanalyzer")])
    for path in candidates:
        if path.name == "aapt" and (path.is_file() and os.access(path, os.X_OK) or shutil.which(str(path))):
            return str(path)
        if path.name == "apkanalyzer" and shutil.which(str(path)):
            return str(path)
    fail("pinned build-tools 35.0.0 aapt is unavailable")


def manifest_check(app: Path, test: Path, out: Path) -> dict[str, Any]:
    tool = aapt_path()
    if Path(tool).name == "aapt":
        app_dump = run([tool, "dump", "badging", str(app)], timeout=30).stdout
        test_dump = run([tool, "dump", "badging", str(test)], timeout=30).stdout
        xml_dump = run([tool, "dump", "xmltree", str(test), "AndroidManifest.xml"], timeout=30).stdout
    else:
        app_dump = run([tool, "manifest", "application-id", str(app)], timeout=30).stdout
        test_dump = run([tool, "manifest", "application-id", str(test)], timeout=30).stdout
        xml_dump = run([tool, "manifest", "print", str(test)], timeout=30).stdout
    if APP_PACKAGE not in app_dump or TEST_PACKAGE not in test_dump:
        fail("actual APK package identity mismatch")
    if RUNNER_CLASS not in xml_dump:
        fail("ActivityStepArchiveDeviceTest is not registered in actual test APK manifest")
    result = {"app_package": APP_PACKAGE, "test_package": TEST_PACKAGE,
              "runner": RUNNER_CLASS, "app_sha256": sha_file(app), "test_sha256": sha_file(test),
              "tool": Path(tool).name}
    write_json(out, result)
    return result


def portable_pair(source: Path, app: Path, test: Path, out: Path, run_id: str, expected_ref: str | None = None) -> dict[str, Any]:
    identity = source_identity(source, expected_ref=expected_ref)
    out.mkdir(parents=True, exist_ok=True)
    app_dst, test_dst = out / "app.apk", out / "test.apk"
    shutil.copyfile(app, app_dst); shutil.copyfile(test, test_dst)
    manifest = manifest_check(app_dst, test_dst, out / "manifest.json")
    pair: dict[str, Any] = {"schema": "TASK0951_PORTABLE_PAIR_V2", "run_id": run_id,
        "source": identity, "build": {"gradle": GRADLE, "property": PROPERTY, "tasks": list(TASKS)},
        "pair_roles": ["app", "test"],
        "app": {"path": "app.apk", "sha256": sha_file(app_dst), "bytes": app_dst.stat().st_size, "package": APP_PACKAGE},
        "test": {"path": "test.apk", "sha256": sha_file(test_dst), "bytes": test_dst.stat().st_size, "package": TEST_PACKAGE},
        "manifest": manifest}
    pair["pair_sha256"] = sha_bytes(canon(pair))
    write_json(out / "pair.json", pair)
    return pair


def read_pair(pair_path: Path, pair_dir: Path | None = None) -> dict[str, Any]:
    pair = json.loads(pair_path.read_text())
    body = dict(pair); digest = body.pop("pair_sha256", None)
    if digest != sha_bytes(canon(body)):
        fail("portable pair digest mismatch")
    if pair.get("schema") != "TASK0951_PORTABLE_PAIR_V2" or pair.get("pair_roles") != ["app", "test"]:
        fail("invalid portable pair schema")
    source = pair.get("source", {})
    for key, pattern in (("commit", HEX40), ("tree", HEX40), ("parent", HEX40), ("base_tree", HEX40)):
        require_hex(source.get(key), pattern, "pair source " + key)
    if source.get("parent") != AUTHORIZED_PARENT or source.get("base_tree") != AUTHORIZED_BASE_TREE:
        fail("portable pair is not bound to fixed a84 base")
    if source.get("repository") != AUTHORIZED_REPOSITORY or source.get("branch") != ROUTE_BRANCH or source.get("expected_ref") != "refs/heads/" + ROUTE_BRANCH:
        fail("portable pair route identity mismatch")
    if pair.get("build") != {"gradle": GRADLE, "property": PROPERTY, "tasks": list(TASKS)}:
        fail("portable pair build contract mismatch")
    base = pair_dir or pair_path.parent
    for role in ("app", "test"):
        item = pair[role]; rel = item.get("path")
        if not isinstance(rel, str) or Path(rel).is_absolute() or ".." in Path(rel).parts:
            fail(f"non-portable {role} path")
        require_hex(item.get("sha256"), HEX64, role + " digest")
        path = (base / rel).resolve()
        if path.parent != base.resolve() or not path.is_file():
            fail(f"missing relocated {role} APK")
        if path.stat().st_size != item.get("bytes") or sha_file(path) != item["sha256"]:
            fail(f"relocated {role} APK differs from pair")
    return pair


def import_executor():
    override = os.environ.get("TASK0951_EXECUTOR")
    root = Path(override).resolve().parent if override else Path(__file__).resolve().parents[1] / "tools"
    sys.path.insert(0, str(root))
    import task0951_postbuild_lane as executor  # fixed a84 executor; not edited here
    return executor


def adb(serial: str, *args: str, timeout: int = 60, transport: Callable | None = None) -> subprocess.CompletedProcess[str]:
    call = transport or (lambda argv, to: subprocess.run(["adb", "-s", serial, *argv], text=True,
                                                           capture_output=True, timeout=to, check=True))
    return call(list(args), timeout)


def device_identity(serial: str, api: int, transport: Callable | None = None,
                    runner_scope_id: str = "") -> dict[str, Any]:
    state = adb(serial, "get-state", timeout=30, transport=transport).stdout.strip()
    sdk = adb(serial, "shell", "getprop", "ro.build.version.sdk", timeout=30, transport=transport).stdout.strip()
    boot = adb(serial, "shell", "getprop", "sys.boot_completed", timeout=30, transport=transport).stdout.strip()
    devboot = adb(serial, "shell", "getprop", "dev.bootcomplete", timeout=30, transport=transport).stdout.strip()
    avd = adb(serial, "shell", "getprop", "ro.boot.qemu.avd_name", timeout=30, transport=transport).stdout.strip()
    if state != "device" or sdk != str(api) or boot != "1" or devboot not in ("", "1"):
        fail(f"real emulator identity mismatch state={state!r} sdk={sdk!r} boot={boot!r} devboot={devboot!r}")
    return {"serial": serial, "runner_scope_id": runner_scope_id, "expected_api": api,
            "state": state, "sdk": sdk, "boot_completed": boot, "dev_boot_completed": devboot, "avd": avd}


def worker(pair_path: Path, out: Path, serial: str, api: int, runner_scope_id: str,
           runner: str = RUNNER, transport: Callable | None = None,
           manifest_fn: Callable | None = None, execution_id: str | None = None) -> dict[str, Any]:
    executor = import_executor()
    out.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"schema": "TASK0951_REVIEW_WORKER_V2", "api": api,
        "scope": "ANDROID", "runner_scope_id": runner_scope_id, "serial": serial,
        "status": "FAIL", "runner_invocations": 0, "started_ns": time.time_ns()}
    raw_path = out / "runner.raw"
    try:
        pair = read_pair(pair_path, pair_path.parent)
        result["pair_sha256"] = pair["pair_sha256"]
        check_manifest = manifest_fn or manifest_check
        check_manifest(pair_path.parent / pair["app"]["path"], pair_path.parent / pair["test"]["path"], out / "manifest-readback.json")
        before = device_identity(serial, api, transport, runner_scope_id)
        write_json(out / "device-identity-before.json", before)
        adbexec = executor.AdbExecutor(serial, transport=transport) if transport else executor.AdbExecutor(serial)
        # Resolve only the invocation view. Never rewrite the signed-by-digest receipt.
        install_inputs = {role: {"path": str((pair_path.parent / pair[role]["path"]).resolve())}
                          for role in ("app", "test")}
        adbexec.install(install_inputs, out)
        got = adbexec.installed_pair(pair, out)
        if got.get("app") != pair["app"]["sha256"] or got.get("test") != pair["test"]["sha256"]:
            fail("installed APK pair differs from portable pair")
        attempt = 1
        nonce = execution_id or pair["run_id"]
        raw = adbexec.run_once(runner, dict(pair, run_id=nonce), api, attempt)
        raw_path.write_text(raw)
        result.update({"runner_invocations": adbexec.invocations, "qemu": adbexec.qemu,
                       "nonce": nonce, "attempt": attempt})
        rows = executor.parse_receipt(raw, "ANDROID", api, pair["source"], adbexec.qemu, nonce, attempt)
        executor.validate_cases(rows, "ANDROID", executor.expected_fixture(), strict_fixture=False)
        after = device_identity(serial, api, transport, runner_scope_id)
        write_json(out / "device-identity-after.json", after)
        result["cases"] = rows
        result["status"] = "PASS"
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        if not raw_path.exists(): raw_path.write_text("TASK0951_WORKER_NO_RAW_EVIDENCE\n")
    result["finished_ns"] = time.time_ns()
    write_json(out / "worker-result.json", result)
    return result


def find_one(root: Path, name: str) -> Path | None:
    hits = sorted(root.rglob(name))
    return hits[0] if len(hits) == 1 else None


def report(collected: Path, out: Path) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"schema": "TASK0951_REVIEW_REPORT_V2", "verdict": "FAIL",
        "release_ready": False, "promotion": "NEVER_AUTOMATIC", "workers": [], "created_ns": time.time_ns()}
    try:
        pair_file = find_one(collected, "pair.json")
        if pair_file is None: fail("exactly one retained portable pair is required")
        pair = read_pair(pair_file, pair_file.parent)
        result["pair_sha256"] = pair["pair_sha256"]; result["source"] = pair["source"]
        executor = import_executor(); all_pass = True
        for api in APIS:
            lane = collected / f"task0951-worker-api-{api}"
            candidates = list(lane.rglob("worker-result.json")) if lane.is_dir() else []
            item: dict[str, Any] = {"api": api, "status": "FAIL"}
            if candidates != [lane / "worker-result.json"]:
                item["error"] = "missing or duplicate worker result"; all_pass = False; result["workers"].append(item); continue
            result_file = candidates[0]; worker_result = json.loads(result_file.read_text())
            item.update({"status": worker_result.get("status", "FAIL"),
                         "runner_scope_id": worker_result.get("runner_scope_id"),
                         "result": str(result_file.relative_to(collected))})
            raw = result_file.parent / "runner.raw"
            try:
                if not worker_result.get("runner_scope_id") or not worker_result.get("serial"):
                    fail("worker scope/serial identity missing")
                text = raw.read_text()
                if worker_result.get("api") != api or worker_result.get("pair_sha256") != pair["pair_sha256"] or worker_result.get("nonce") != pair["run_id"]:
                    fail("worker API, pair digest or nonce mismatch")
                rows = executor.parse_receipt(text, "ANDROID", api, pair["source"],
                                              worker_result.get("qemu", ""), worker_result.get("nonce", ""),
                                              int(worker_result.get("attempt", 0)))
                executor.validate_cases(rows, "ANDROID", executor.expected_fixture(), strict_fixture=False)
                if worker_result.get("status") != "PASS" or worker_result.get("runner_invocations") != 1:
                    fail("worker did not record one passing invocation")
                item["raw_sha256"] = sha_bytes(raw.read_bytes()); item["raw_cases"] = len(rows)
            except Exception as error:
                item["status"] = "FAIL"; item["error"] = f"raw replay: {type(error).__name__}: {error}"
            if item["status"] != "PASS": all_pass = False
            result["workers"].append(item)
        result["verdict"] = "PASS" if all_pass and len(result["workers"]) == 2 else "FAIL"
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
    write_json(out / "report.json", result)
    return result


def controlled_pair(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "app.apk").write_bytes(b"controlled-app-apk")
    (root / "test.apk").write_bytes(b"controlled-test-apk")
    source = {"commit": "a" * 40, "tree": "b" * 40, "parent": AUTHORIZED_PARENT,
              "base_tree": AUTHORIZED_BASE_TREE, "repository": AUTHORIZED_REPOSITORY,
              "branch": ROUTE_BRANCH, "expected_ref": "refs/heads/" + ROUTE_BRANCH, "clean": True}
    pair = {"schema": "TASK0951_PORTABLE_PAIR_V2", "run_id": "controlled-run",
        "source": source, "build": {"gradle": GRADLE, "property": PROPERTY, "tasks": list(TASKS)},
        "pair_roles": ["app", "test"],
        "app": {"path": "app.apk", "sha256": sha_file(root / "app.apk"), "bytes": (root / "app.apk").stat().st_size, "package": APP_PACKAGE},
        "test": {"path": "test.apk", "sha256": sha_file(root / "test.apk"), "bytes": (root / "test.apk").stat().st_size, "package": TEST_PACKAGE},
        "manifest": {"app_package": APP_PACKAGE, "test_package": TEST_PACKAGE, "runner": RUNNER_CLASS}}
    pair["pair_sha256"] = sha_bytes(canon(pair)); write_json(root / "pair.json", pair)
    return root / "pair.json"


class ControlledBinaryAdb:
    """Binary-like adb transport: same AdbExecutor calls, no substitute runner."""
    def __init__(self, pair_dir: Path, api: int, variant: str = "good"):
        self.pair_dir, self.api, self.variant = pair_dir, api, variant
        self.calls: list[list[str]] = []
        self.serial = "emulator-5554"
    def __call__(self, args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        stdout = ""
        if args == ["get-state"]: stdout = "device\n"
        elif args[:3] == ["shell", "getprop", "ro.build.version.sdk"]: stdout = f"{self.api}\n"
        elif args[:3] == ["shell", "getprop", "sys.boot_completed"]: stdout = "1\n"
        elif args[:3] == ["shell", "getprop", "dev.bootcomplete"]: stdout = "1\n"
        elif args[:3] == ["shell", "getprop", "ro.boot.qemu.avd_name"]: stdout = f"controlled-api{self.api}\n"
        elif args[:2] == ["install", "-r"]:
            apk = Path(args[-1]); wanted = (self.pair_dir / apk.name).resolve()
            if not apk.is_file() or apk.resolve() != wanted:
                fail(f"ADB install input not present at sealed artifact path: {apk}")
            stdout = "Success\n"
        elif args[:3] == ["shell", "pm", "path"]:
            pkg = args[3]; stdout = f"package:/data/app/{pkg}/base.apk\n"
        elif args[:1] == ["pull"]:
            remote, destination = args[1], Path(args[2])
            source = self.pair_dir / ("test.apk" if TEST_PACKAGE in remote else "app.apk")
            destination.write_bytes(source.read_bytes())
            stdout = "1 file pulled\n"
        elif args[:3] == ["shell", "am", "instrument"]:
            executor = import_executor(); fx = executor.expected_fixture()
            # Read the exact scalar args sent by AdbExecutor, including nonce and attempt.
            tokens = {args[i]: args[i + 1] for i in range(len(args) - 1) if args[i].startswith("-e")}
            nonce = tokens.get("-e", "controlled-run")
            # Explicit positions are used because duplicate -e keys are legal.
            values = {args[i + 1]: args[i + 2] for i in range(len(args) - 2) if args[i] == "-e"}
            nonce = values.get("task0951Nonce", "controlled-run"); attempt = values.get("task0951Attempt", "1")
            qemu = values.get("task0951Qemu", self.serial)
            if self.variant == "malformed": return subprocess.CompletedProcess(args, 0, "TASK0951_RECEIPT status=PASS\n", "")
            lines = [executor.sim_line(case, fx) for case in executor.CASES]
            lines.append(f"TASK0951_RECEIPT cases=4 assertions=20 status=PASS android_api={self.api} sdk={self.api} qemu={qemu} nonce={nonce} attempt={attempt} source_commit={'a'*40} source_tree={'b'*40} run_id={nonce}")
            stdout = "\n".join(lines) + "\n"
        return subprocess.CompletedProcess(args, 0, stdout, "")


def selftest(out: Path) -> None:
    """Host rehearsal through actual a84 AdbExecutor + controlled binary transport."""
    if out.exists(): shutil.rmtree(out)
    pair = controlled_pair(out / "relocated")
    pair_dir = pair.parent
    def manifest_fn(app: Path, test: Path, dest: Path) -> dict[str, Any]:
        if sha_file(app) != json.loads(pair.read_text())["app"]["sha256"]: fail("controlled app hash")
        evidence = {"app_package": APP_PACKAGE, "test_package": TEST_PACKAGE, "runner": RUNNER_CLASS,
                    "app_sha256": sha_file(app), "test_sha256": sha_file(test), "tool": "controlled-aapt"}
        write_json(dest, evidence); return evidence
    results = []
    for api in APIS:
        scope = f"controlled-host-{api}"  # serial is deliberately identical across workers
        transport = ControlledBinaryAdb(pair_dir, api)
        r = worker(pair, out / "workers" / f"api{api}", transport.serial, api, scope,
                   transport=transport, manifest_fn=manifest_fn)
        results.append(r)
        if r["status"] != "PASS" or r["runner_invocations"] != 1: fail(f"controlled worker failed: {r}")
        if not any(call[:2] == ["install", "-r"] for call in transport.calls): fail("install path not exercised")
        if not any(call[:3] == ["shell", "am", "instrument"] for call in transport.calls): fail("instrument path not exercised")
    collected = out / "collected"; collected.mkdir()
    for name in ("pair.json", "app.apk", "test.apk"): shutil.copyfile(pair_dir / name, collected / name)
    for api in APIS: shutil.copytree(out / "workers" / f"api{api}", collected / f"task0951-worker-api-{api}")
    good = report(collected, out / "good-report")
    if good["verdict"] != "PASS": fail(f"controlled replay failed: {good}")
    malformed = out / "malformed"; shutil.copytree(collected, malformed)
    (malformed / "task0951-worker-api-34" / "runner.raw").write_text("TASK0951_RECEIPT status=PASS\n")
    bad = report(malformed, out / "malformed-report")
    if bad["verdict"] != "FAIL": fail("malformed raw receipt accepted")
    wrong = json.loads((collected / "pair.json").read_text()); wrong["app"]["sha256"] = "0" * 64
    write_json(out / "wrong-pair.json", wrong)
    try: read_pair(out / "wrong-pair.json", collected)
    except Exception: pass
    else: fail("wrong pair accepted")
    print("TASK0951_REVIEW_SELFTEST PASS FIXED_SOURCE_CONTROLLED_ADB_EXECUTOR REAL_CASES_NONCE_ATTEMPT_INSTALLED_HASHES_RELOCATED_REPLAY_MALFORMED_RAW_WRONG_PAIR")


def main() -> None:
    parser = argparse.ArgumentParser(); sub = parser.add_subparsers(dest="command", required=True)
    q = sub.add_parser("preflight"); q.add_argument("--repo", type=Path, required=True); q.add_argument("--expected-head", required=True); q.add_argument("--expected-parent", default=AUTHORIZED_PARENT); q.add_argument("--expected-base-tree", default=AUTHORIZED_BASE_TREE); q.add_argument("--expected-branch", default=ROUTE_BRANCH); q.add_argument("--expected-ref", default=None); q.add_argument("--repository", default=AUTHORIZED_REPOSITORY)
    q = sub.add_parser("build"); q.add_argument("--expected-head", required=True); q.add_argument("--scratch", type=Path, required=True); q.add_argument("--source", type=Path, required=True); q.add_argument("--out", type=Path, required=True); q.add_argument("--log", type=Path, required=True); q.add_argument("--run-id", required=True); q.add_argument("--expected-ref", default=None)
    q = sub.add_parser("worker"); q.add_argument("--pair", type=Path, required=True); q.add_argument("--out", type=Path, required=True); q.add_argument("--serial", required=True); q.add_argument("--api", type=int, choices=APIS); q.add_argument("--runner-scope", required=True); q.add_argument("--runner", default=RUNNER)
    q = sub.add_parser("report"); q.add_argument("--collected", type=Path, required=True); q.add_argument("--out", type=Path, required=True)
    q = sub.add_parser("selftest"); q.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "preflight":
        print(json.dumps(preflight(args.repo, args.expected_head, args.expected_parent, args.expected_base_tree, args.expected_branch, args.repository, expected_ref=args.expected_ref), sort_keys=True))
    elif args.command == "build":
        preflight(args.source, args.expected_head, allow_missing_remote=False, expected_ref=args.expected_ref)
        # preflight/source_identity run before any output directory or log is created.
        executor = import_executor(); built = executor.build_once(args.source, "gradle", args.log, scratch=args.scratch)
        preflight(args.source, args.expected_head, expected_ref=args.expected_ref)
        pair = portable_pair(args.source, Path(built["app"]), Path(built["test"]), args.out, args.run_id, args.expected_ref)
        print(json.dumps({"pair_sha256": pair["pair_sha256"], "source": pair["source"]}, sort_keys=True))
    elif args.command == "worker":
        result = worker(args.pair, args.out, args.serial, args.api, args.runner_scope, args.runner)
        print(json.dumps({"api": args.api, "status": result["status"], "runner_invocations": result.get("runner_invocations", 0)}, sort_keys=True))
        if result["status"] != "PASS": raise SystemExit(1)
    elif args.command == "report":
        result = report(args.collected, args.out); print(json.dumps(result, sort_keys=True))
        if result["verdict"] != "PASS": raise SystemExit(1)
    else:
        selftest(args.out)


if __name__ == "__main__": main()
