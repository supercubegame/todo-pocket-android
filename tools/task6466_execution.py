#!/usr/bin/env python3
"""Local/hosted review-only Task64+Task66 campaign producer.

The campaign performs exactly one Gradle build, seals one fresh app/test APK
pair, then runs four independent suite/API jobs concurrently. Device identity
is supplied by the caller; no emulator name or API-to-serial mapping is
hardcoded. The command adapter is injectable for producer tests.

This producer emits per-lane evidence only. Combined reporting and measurement
validation belong to the downstream a70 consumer described in
``docs/TASK6466_A70_PRODUCER_CONTRACT.md``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

APP_PACKAGE = "com.supercubegame.pockettodo.v12.preview"
TEST_PACKAGE = APP_PACKAGE + ".test"
RUNNER_CLASS = "com.supercubegame.pockettodo.Task6466UnifiedInstrumentation"
COMPONENT = TEST_PACKAGE + "/" + RUNNER_CLASS
GRADLE_PROPERTY = "-PpocketTask6466Runner=true"
BUILD_TASKS = ("assembleDebug", "assembleDebugAndroidTest")
APP_OUTPUT_DIR = Path("build/outputs/apk/debug")
TEST_OUTPUT_DIR = Path("build/outputs/apk/androidTest/debug")
APIS = (26, 34)
SUITES = ("task64", "task66")
LANES = tuple(f"{suite}-api{api}" for api in APIS for suite in SUITES)
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX32 = re.compile(r"^[0-9a-f]{32}$")
SERIAL = re.compile(r"^[A-Za-z0-9._:-]+$")


class CampaignError(Exception):
    pass


@dataclass(frozen=True)
class Completed:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class CommandAdapter(Protocol):
    """Minimal subprocess surface used by build/device producers and tests."""

    def run(self, argv: Sequence[str], *, cwd: Path | None = None) -> Completed: ...


class SubprocessAdapter:
    def run(self, argv: Sequence[str], *, cwd: Path | None = None) -> Completed:
        result = subprocess.run(list(argv), cwd=cwd, text=True,
                                capture_output=True, check=False)
        return Completed(result.returncode, result.stdout, result.stderr)

    def run_bytes(self, argv: Sequence[str], *, cwd: Path | None = None) -> Completed:
        result = subprocess.run(list(argv), cwd=cwd, capture_output=True, check=False)
        return Completed(result.returncode, result.stdout, result.stderr)


def require(ok: bool, message: str) -> None:
    if not ok:
        raise CampaignError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def clean_identity(root: Path) -> tuple[str, str]:
    require(not git(root, "status", "--porcelain"), "campaign source must be committed and clean")
    commit, tree = git(root, "rev-parse", "HEAD"), git(root, "rev-parse", "HEAD^{tree}")
    require(HEX40.fullmatch(commit) is not None and HEX40.fullmatch(tree) is not None,
            "campaign source identity is not 40-character lowercase hex")
    return commit, tree


def build_command() -> list[str]:
    return ["gradle", "--no-daemon", "--console=plain", GRADLE_PROPERTY, *BUILD_TASKS]


def _apk_paths(root: Path, role_dir: Path) -> set[Path]:
    return {p for p in (root / role_dir).glob("*.apk") if p.is_file()}


def _clear_role_apks(root: Path, role_dir: Path) -> list[str]:
    paths = sorted(_apk_paths(root, role_dir))
    for path in paths:
        path.unlink()
    return [str(path.relative_to(root)) for path in paths]


def discover_fresh_pair(root: Path, preexisting: Mapping[str, Sequence[str]] | None = None) -> tuple[Path, Path, dict[str, Any]]:
    """Discover exactly one freshly produced APK in each role directory.

    Names are intentionally not assumed. Existing APKs are removed before the
    build by ``run_campaign``; this second check rejects stale/extra outputs.
    """
    app_paths = sorted(_apk_paths(root, APP_OUTPUT_DIR))
    test_paths = sorted(_apk_paths(root, TEST_OUTPUT_DIR))
    require(len(app_paths) == 1,
            f"expected exactly one fresh app APK under {APP_OUTPUT_DIR}, found {len(app_paths)}")
    require(len(test_paths) == 1,
            f"expected exactly one fresh androidTest APK under {TEST_OUTPUT_DIR}, found {len(test_paths)}")
    details = {
        "app_role_directory": str(APP_OUTPUT_DIR),
        "android_test_role_directory": str(TEST_OUTPUT_DIR),
        "app_relative_path": str(app_paths[0].relative_to(root)),
        "android_test_relative_path": str(test_paths[0].relative_to(root)),
        "preexisting_removed": dict(preexisting or {}),
        "fresh_pair": True,
    }
    return app_paths[0], test_paths[0], details


def build_and_seal(root: Path, output: Path, adapter: CommandAdapter) -> dict[str, Any]:
    """Clear stale APKs, invoke Gradle once, then seal the discovered pair."""
    output.mkdir(parents=True, exist_ok=True)
    preexisting = {
        "app": _clear_role_apks(root, APP_OUTPUT_DIR),
        "android_test": _clear_role_apks(root, TEST_OUTPUT_DIR),
    }
    command = build_command()
    built = adapter.run(command, cwd=root)
    (output / "build.stdout.txt").write_text(built.stdout + ("\n" + built.stderr if built.stderr else ""))
    require(built.returncode == 0, f"one-build failed with exit {built.returncode}")
    app, test, discovery = discover_fresh_pair(root, preexisting)
    return {
        "app": {"path": str(app), "sha256": sha256(app)},
        "android_test": {"path": str(test), "sha256": sha256(test)},
        "discovery": discovery,
        "build_command": command,
    }


def _text(result: Completed) -> str:
    value = result.stdout
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return value.strip()


def _stderr(result: Completed) -> str:
    value = result.stderr
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _run_bytes(adapter: CommandAdapter, argv: Sequence[str], *, cwd: Path | None = None) -> Completed:
    binary = getattr(adapter, "run_bytes", None)
    if callable(binary):
        return binary(argv, cwd=cwd)
    result = adapter.run(argv, cwd=cwd)
    return Completed(result.returncode,
                     result.stdout if isinstance(result.stdout, bytes) else result.stdout.encode(),
                     result.stderr if isinstance(result.stderr, bytes) else result.stderr.encode())


def installed_readback(adapter: CommandAdapter, serial: str, package: str,
                       destination: Path) -> dict[str, Any]:
    paths = adapter.run(["adb", "-s", serial, "shell", "pm", "path", package])
    require(paths.returncode == 0, f"pm path failed for {package} on {serial}: {_stderr(paths).strip()}")
    remotes = [line.split("package:", 1)[1].strip() for line in _text(paths).splitlines()
               if line.startswith("package:")]
    require(len(remotes) == 1, f"expected exactly one installed path for {package} on {serial}, found {len(remotes)}")
    remote = remotes[0]
    data = _run_bytes(adapter, ["adb", "-s", serial, "exec-out", "cat", remote])
    require(data.returncode == 0, f"exec-out cat failed for {package} on {serial}: {_stderr(data).strip()}")
    payload = data.stdout if isinstance(data.stdout, bytes) else data.stdout.encode()
    require(payload, f"installed readback empty for {package} on {serial}")
    destination.parent.mkdir(parents=True, exist_ok=True); destination.write_bytes(payload)
    return {"package": package, "remote_path": remote, "path": str(destination),
            "bytes": len(payload), "sha256": sha256(destination)}


def inspect_device(adapter: CommandAdapter, serial: str, expected_api: int) -> dict[str, str]:
    """Require a real connected qemu device whose reported API matches lane."""
    require(SERIAL.fullmatch(serial) is not None, f"invalid device serial: {serial!r}")
    state = adapter.run(["adb", "-s", serial, "get-state"])
    require(state.returncode == 0 and _text(state) == "device",
            f"device {serial} is not connected/ready")
    props: dict[str, str] = {}
    for prop in ("ro.build.version.sdk", "ro.hardware", "ro.kernel.qemu"):
        result = adapter.run(["adb", "-s", serial, "shell", "getprop", prop])
        require(result.returncode == 0 and _text(result),
                f"device {serial} missing {prop}")
        props[prop] = _text(result)
    require(props["ro.build.version.sdk"] == str(expected_api),
            f"device {serial} reports API {props['ro.build.version.sdk']}, expected {expected_api}")
    require(props["ro.kernel.qemu"] == "1", f"device {serial} is not qemu")
    return {"serial": serial, "api": props["ro.build.version.sdk"],
            "hardware": props["ro.hardware"], "qemu": props["ro.kernel.qemu"]}


def install(adapter: CommandAdapter, serial: str, package: str, apk: Path) -> None:
    done = adapter.run(["adb", "-s", serial, "install", "-r", "-t", str(apk)])
    require(done.returncode == 0, f"install failed for {package} on {serial}: {done.stderr.strip()}")


def lane_parts(lane: str) -> tuple[str, int]:
    match = re.fullmatch(r"(task64|task66)-api(26|34)", lane)
    require(match is not None, f"invalid lane {lane!r}")
    return match.group(1), int(match.group(2))


def job_command(lane: str, serial: str, commit: str, tree: str, pair_nonce: str,
                run_id: str, run_attempt: str) -> list[str]:
    """Build one actual runner command from supplied lane/serial identity."""
    suite, api = lane_parts(lane)
    require(SERIAL.fullmatch(serial) is not None, f"invalid device serial: {serial!r}")
    require(HEX40.fullmatch(commit) and HEX40.fullmatch(tree), "source identity must be 40-char lowercase hex")
    require(HEX32.fullmatch(pair_nonce), "pair nonce must be 32-char lowercase hex")
    require(re.fullmatch(r"[0-9]{1,20}", run_id) is not None, "run id must be decimal")
    require(re.fullmatch(r"[1-9][0-9]{0,3}", run_attempt) is not None, "run attempt invalid")
    args = ["adb", "-s", serial, "shell", "am", "instrument", "-w", "-r",
            "-e", "suite", suite, "-e", "expectedApi", str(api),
            "-e", "sourceCommit", commit, "-e", "sourceTree", tree,
            "-e", "pairNonce", pair_nonce, "-e", "runId", run_id,
            "-e", "runAttempt", run_attempt, "-e", "nonce", f"{pair_nonce}-{api}"]
    if suite == "task66":
        args += ["-e", "fixture", f"task66-{lane}-{pair_nonce}"]
    return args + [COMPONENT]


def parse_serials(values: Sequence[str]) -> dict[str, str]:
    serials: dict[str, str] = {}
    for value in values:
        require("=" in value, "--serial expects lane=serial")
        lane, serial = value.split("=", 1)
        require(lane in LANES, f"--serial lane must be one of {LANES}, got {lane!r}")
        require(serial and SERIAL.fullmatch(serial) is not None, f"invalid serial for {lane}: {serial!r}")
        require(lane not in serials, f"duplicate serial mapping for {lane}")
        serials[lane] = serial
    require(set(serials) == set(LANES), f"provide exactly one --serial lane=serial for each lane: {LANES}")
    require(len(set(serials.values())) == len(LANES), "four lanes require four distinct device serials")
    return serials


def run_lanes(root: Path, output: Path, seal: Mapping[str, Any], serials: Mapping[str, str],
              commit: str, tree: str, pair_nonce: str, run_id: str, run_attempt: str,
              adapter: CommandAdapter) -> int:
    """Run all four lanes concurrently; one failure never cancels siblings."""
    require(set(serials) == set(LANES), "serial mapping does not cover all four lanes")
    require(len(set(serials.values())) == 4, "lane serials must be distinct")
    require(seal.get("discovery", {}).get("fresh_pair") is True,
            "lane installs require a freshly discovered sealed app/test pair")
    require(seal.get("app", {}).get("sha256") and seal.get("android_test", {}).get("sha256"),
            "lane installs require both sealed APK hashes")
    def artifact_path(item: Mapping[str, Any]) -> Path:
        path = Path(str(item["path"]))
        return path if path.is_absolute() else root / path
    app, test = artifact_path(seal["app"]), artifact_path(seal["android_test"])
    lane_root = output / "lanes"
    lane_root.mkdir(parents=True, exist_ok=True)

    def worker(lane: str) -> dict[str, Any]:
        suite, api = lane_parts(lane)
        lane_output = lane_root / lane
        lane_output.mkdir(parents=True, exist_ok=True)
        serial = serials[lane]
        report: dict[str, Any] = {"schema": 2, "lane": lane, "suite": suite, "api": api,
            "worker": {"worker_id": "worker-" + lane, "lane": lane, "suite": suite, "api": api, "clean": True},
            "serial": serial, "serial_scope": "local-runner-instance", "pair_nonce": pair_nonce,
            "source_commit": commit, "source_tree": tree, "run_id": run_id,
            "run_attempt": run_attempt, "fixture": f"task66-{lane}-{pair_nonce}" if suite == "task66" else "",
            "app_sha256": seal["app"]["sha256"], "android_test_sha256": seal["android_test"]["sha256"],
            "status": "FAIL"}
        try:
            device = inspect_device(adapter, serial, api)
            install(adapter, serial, APP_PACKAGE, app)
            install(adapter, serial, TEST_PACKAGE, test)
            readback = lane_output / "installed"
            installed = {"app": installed_readback(adapter, serial, APP_PACKAGE, readback / "app.apk"),
                         "android_test": installed_readback(adapter, serial, TEST_PACKAGE, readback / "android-test.apk")}
            for item in installed.values(): item["path"] = str(Path(item["path"]).relative_to(output))
            require(installed["app"]["sha256"] == seal["app"]["sha256"], "installed app bytes differ from sealed pair")
            require(installed["android_test"]["sha256"] == seal["android_test"]["sha256"], "installed androidTest bytes differ from sealed pair")
            command = job_command(lane, serial, commit, tree, pair_nonce, run_id, run_attempt)
            done = adapter.run(command, cwd=root)
            raw = done.stdout + ("\n" + done.stderr if done.stderr else "")
            raw_path = lane_output / "runner.raw.txt"
            raw_path.write_text(raw)
            report.update({"device": device, "installed_readback": installed, "installed_sha256": {k: v["sha256"] for k, v in installed.items()},
                           "command": command, "raw_evidence": str(raw_path.relative_to(output)),
                           "raw_sha256": sha256(raw_path), "process_exit": done.returncode,
                           "status": "PASS" if done.returncode == 0 and f"TASK6466_RESULT suite={suite} PASS" in raw else "FAIL"})
            if report["status"] != "PASS":
                report["error"] = "runner did not return the required PASS marker"
        except BaseException as error:
            report["error"] = f"{type(error).__name__}: {error}"
        (lane_output / "lane.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        return report

    reports: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="task6466-lane") as pool:
        futures = [pool.submit(worker, lane) for lane in LANES]
        for future in futures:
            # worker converts failures to lane reports; this observation itself
            # must not cancel or hide any sibling lane.
            reports.append(future.result())
    (output / "lanes.json").write_text(json.dumps(reports, indent=2, sort_keys=True) + "\n")
    return 0 if len(reports) == 4 and all(r["status"] == "PASS" for r in reports) else 1


def run_campaign(root: Path, pair_nonce: str, run_id: str, run_attempt: str,
                 output: Path, serials: Mapping[str, str],
                 adapter: CommandAdapter | None = None) -> int:
    require(HEX32.fullmatch(pair_nonce) is not None, "pair nonce must be 32 lowercase hex")
    require(re.fullmatch(r"[0-9]{1,20}", run_id) is not None, "run id must be decimal")
    require(re.fullmatch(r"[1-9][0-9]{0,3}", run_attempt) is not None, "run attempt invalid")
    require(set(serials) == set(LANES) and len(set(serials.values())) == 4,
            "campaign requires four distinct serials, one per suite/API lane")
    root, output = root.resolve(), output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    commit, tree = clean_identity(root)
    adapter = adapter or SubprocessAdapter()
    # No device inspection/install is reachable before this single fresh pair
    # has been built, discovered, hashed, and written into pair.json.
    seal = build_and_seal(root, output, adapter)
    for role in ("app", "android_test"):
        seal[role]["path"] = str(Path(seal[role]["path"]).relative_to(root))
    seal.update({"schema": 2, "mode": "ACTUAL", "source_commit": commit, "source_tree": tree,
                 "pair_nonce": pair_nonce, "run_id": run_id, "run_attempt": run_attempt,
                 "runner_component": COMPONENT, "app_package": APP_PACKAGE, "test_package": TEST_PACKAGE,
                 "serial_scope": "local-runner-instance",
                 "lanes": [{"lane": lane, "serial": serials[lane]} for lane in LANES],
                 "jobs": [{"suite": lane_parts(lane)[0], "api": lane_parts(lane)[1], "job_id": lane} for lane in LANES],
                 "workers": [{"worker_id": "worker-" + lane, "job_id": lane, "suite": lane_parts(lane)[0], "api": lane_parts(lane)[1], "clean": True} for lane in LANES]})
    (output / "pair.json").write_text(json.dumps(seal, indent=2, sort_keys=True) + "\n")
    return run_lanes(root, output, seal, serials, commit, tree, pair_nonce,
                     run_id, run_attempt, adapter)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pair-nonce", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-attempt", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--serial", action="append", default=[], metavar="LANE=SERIAL",
                        help="repeat exactly four times; lanes: task64-api26/task64-api34/task66-api26/task66-api34")
    args = parser.parse_args()
    try:
        serials = parse_serials(args.serial)
        return run_campaign(root=args.root, pair_nonce=args.pair_nonce,
                            run_id=args.run_id, run_attempt=args.run_attempt,
                            output=args.output, serials=serials)
    except CampaignError as error:
        print(f"TASK6466_CAMPAIGN FAIL {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
