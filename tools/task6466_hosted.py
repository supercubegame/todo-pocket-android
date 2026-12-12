#!/usr/bin/env python3
"""Portable implementation for the inactive Task64/Task66 hosted proposal.

The workflow invokes this tool in three separate phases: ``build`` runs one
Gradle invocation and seals one APK pair; ``worker`` consumes that pair on one
isolated hosted runner and emits one suite/API report; ``report`` combines four
worker directories.  It intentionally never starts an emulator itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from task6466_execution import (  # local module; keep the existing producer contract intact
    APP_PACKAGE, TEST_PACKAGE, RUNNER_CLASS, COMPONENT, BUILD_TASKS,
    GRADLE_PROPERTY, APIS, SUITES, LANES, CampaignError, Completed,
    inspect_device, install, installed_readback, job_command,
)

AAPT_RELATIVE = Path("build-tools/35.0.0/aapt")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX32 = re.compile(r"^[0-9a-f]{32}$")
RUN = re.compile(r"^[0-9]{1,20}$")
ATTEMPT = re.compile(r"^[1-9][0-9]{0,3}$")
SERIAL = re.compile(r"^[A-Za-z0-9._:-]+$")


def fail(message: str) -> None:
    raise CampaignError(message)


def need(value: bool, message: str) -> None:
    if not value:
        fail(message)


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(argv: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=cwd, text=True, capture_output=True, check=False)


def identity(root: Path) -> tuple[str, str]:
    clean = run(["git", "-C", str(root), "status", "--porcelain"])
    need(clean.returncode == 0 and not clean.stdout.strip(), "source checkout must be committed and clean")
    commit = run(["git", "-C", str(root), "rev-parse", "HEAD"])
    tree = run(["git", "-C", str(root), "rev-parse", "HEAD^{tree}"])
    need(commit.returncode == 0 and tree.returncode == 0, "unable to resolve source identity")
    c, t = commit.stdout.strip(), tree.stdout.strip()
    need(HEX40.fullmatch(c) is not None and HEX40.fullmatch(t) is not None, "invalid source identity")
    return c, t


def aapt_path() -> Path:
    explicit = os.environ.get("TASK6466_AAPT")
    if explicit:
        return Path(explicit)
    home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    need(home is not None, "ANDROID_HOME or ANDROID_SDK_ROOT is required")
    return Path(home) / "build-tools" / "35.0.0" / "aapt"


def validate_apks(app: Path, test: Path) -> dict[str, Any]:
    aapt = aapt_path()
    need(aapt.is_file() and os.access(aapt, os.X_OK), f"missing pinned aapt: {aapt}")
    def badging(apk: Path) -> str:
        result = run([str(aapt), "dump", "badging", str(apk)])
        need(result.returncode == 0, f"aapt badging failed for {apk}: {result.stderr.strip()}")
        return result.stdout
    app_badging, test_badging = badging(app), badging(test)
    need(f"package: name='{APP_PACKAGE}'" in app_badging, "app APK package is not exact preview package")
    need(f"package: name='{TEST_PACKAGE}'" in test_badging, "test APK package is not exact instrumentation package")
    xml = run([str(aapt), "dump", "xmltree", str(test), "AndroidManifest.xml"])
    need(xml.returncode == 0, f"aapt manifest dump failed: {xml.stderr.strip()}")
    need(RUNNER_CLASS in xml.stdout, "test APK does not declare the exact Task6466 runner")
    return {"app_package": APP_PACKAGE, "test_package": TEST_PACKAGE,
            "runner_class": RUNNER_CLASS, "aapt": str(aapt),
            "app_badging": app_badging[:4096], "test_badging": test_badging[:4096]}


def discover(root: Path) -> tuple[Path, Path]:
    app_dir = root / "build/outputs/apk/debug"
    test_dir = root / "build/outputs/apk/androidTest/debug"
    apps = sorted(x for x in app_dir.glob("*.apk") if x.is_file())
    tests = sorted(x for x in test_dir.glob("*.apk") if x.is_file())
    need(len(apps) == 1, f"expected exactly one app APK, found {len(apps)}")
    need(len(tests) == 1, f"expected exactly one androidTest APK, found {len(tests)}")
    return apps[0], tests[0]


def clear_outputs(root: Path) -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for key, rel in (("app", Path("build/outputs/apk/debug")),
                     ("android_test", Path("build/outputs/apk/androidTest/debug"))):
        folder = root / rel
        old = sorted(x for x in folder.glob("*.apk") if x.is_file()) if folder.is_dir() else []
        values[key] = [str(x.relative_to(root)) for x in old]
        for path in old:
            path.unlink()
    return values


def build(args: argparse.Namespace) -> int:
    root, out = args.root.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    commit, tree = identity(root)
    need(HEX32.fullmatch(args.pair_nonce) is not None, "pair nonce must be 32 lowercase hex")
    need(RUN.fullmatch(args.run_id) is not None and ATTEMPT.fullmatch(args.run_attempt) is not None,
         "invalid run identity")
    removed = clear_outputs(root)
    command = ["gradle", "--no-daemon", "--console=plain", GRADLE_PROPERTY, *BUILD_TASKS]
    result = run(command, cwd=root)
    (out / "build.log").write_text(result.stdout + ("\n" + result.stderr if result.stderr else ""))
    need(result.returncode == 0, f"one Gradle invocation failed with exit {result.returncode}")
    app, test = discover(root)
    validation = validate_apks(app, test)
    sealed = out / "sealed"
    if sealed.exists():
        shutil.rmtree(sealed)
    sealed.mkdir(parents=True)
    shutil.copyfile(app, sealed / "app.apk")
    shutil.copyfile(test, sealed / "android-test.apk")
    pair = {"schema": 3, "mode": "HOSTED_ACTUAL", "source_commit": commit,
            "source_tree": tree, "pair_nonce": args.pair_nonce, "run_id": args.run_id,
            "run_attempt": args.run_attempt, "app_package": APP_PACKAGE,
            "test_package": TEST_PACKAGE, "runner_class": RUNNER_CLASS,
            "runner_component": COMPONENT, "serial_scope": "per-hosted-runner",
            "artifacts": {"app": {"path": "sealed/app.apk", "sha256": sha(sealed / "app.apk"), "bytes": (sealed / "app.apk").stat().st_size},
                          "android_test": {"path": "sealed/android-test.apk", "sha256": sha(sealed / "android-test.apk"), "bytes": (sealed / "android-test.apk").stat().st_size}},
            "discovery": {"fresh_pair": True, "removed": removed,
                          "app_source": str(app.relative_to(root)), "android_test_source": str(test.relative_to(root))},
            "validation": validation,
            "jobs": [{"job_id": lane, "suite": lane.split("-api")[0], "api": int(lane.split("-api")[1])} for lane in LANES],
            "workers": [{"worker_id": "worker-" + lane, "job_id": lane, "clean": True} for lane in LANES]}
    (out / "pair.json").write_text(json.dumps(pair, indent=2, sort_keys=True) + "\n")
    return 0


def load_pair(sealed: Path) -> dict[str, Any]:
    try:
        pair = json.loads((sealed / "pair.json").read_text())
    except Exception as error:
        fail(f"unable to load hosted pair seal: {error}")
    need(pair.get("schema") == 3 and pair.get("mode") == "HOSTED_ACTUAL", "invalid hosted pair seal")
    need(pair.get("artifacts", {}).get("app", {}).get("path") == "sealed/app.apk", "app seal path changed")
    need(pair.get("artifacts", {}).get("android_test", {}).get("path") == "sealed/android-test.apk", "test seal path changed")
    for role, name in (("app", "app.apk"), ("android_test", "android-test.apk")):
        p = sealed / "sealed" / name
        need(p.is_file() and sha(p) == pair["artifacts"][role]["sha256"], f"sealed {role} bytes/hash mismatch")
    return pair


def text(result: Completed) -> str:
    value = result.stdout
    return value.decode(errors="replace") if isinstance(value, bytes) else str(value).strip()


def worker(args: argparse.Namespace) -> int:
    root, sealed, out = args.root.resolve(), args.sealed.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    pair = load_pair(sealed)
    lane = f"{args.suite}-api{args.api}"
    need(lane in LANES, f"invalid suite/API lane {lane}")
    serial = args.serial
    need(SERIAL.fullmatch(serial) is not None, "invalid adb serial")
    commit, tree = identity(root)
    need((commit, tree) == (pair["source_commit"], pair["source_tree"]), "worker checkout differs from sealed source")
    report: dict[str, Any] = {"schema": 3, "mode": "HOSTED_ACTUAL", "status": "FAIL",
        "job_id": lane, "lane": lane, "suite": args.suite, "api": args.api,
        "worker": {"worker_id": "worker-" + lane, "job_id": lane, "suite": args.suite, "api": args.api, "clean": True},
        "serial": serial, "serial_scope": "per-hosted-runner", "runner_id": os.environ.get("GITHUB_JOB", lane),
        "pair_nonce": pair["pair_nonce"], "source_commit": commit, "source_tree": tree,
        "run_id": pair["run_id"], "run_attempt": pair["run_attempt"],
        "fixture": f"task66-{lane}-{pair['pair_nonce']}" if args.suite == "task66" else "",
        "app_sha256": pair["artifacts"]["app"]["sha256"], "android_test_sha256": pair["artifacts"]["android_test"]["sha256"]}
    try:
        adapter = __import__("task6466_execution").SubprocessAdapter()
        device = inspect_device(adapter, serial, args.api)
        install(adapter, serial, APP_PACKAGE, sealed / "sealed" / "app.apk")
        install(adapter, serial, TEST_PACKAGE, sealed / "sealed" / "android-test.apk")
        installed_dir = out / "installed"
        installed = {"app": installed_readback(adapter, serial, APP_PACKAGE, installed_dir / "app.apk"),
                     "android_test": installed_readback(adapter, serial, TEST_PACKAGE, installed_dir / "android-test.apk")}
        for role, item in installed.items():
            item["path"] = str(Path(item["path"]).resolve().relative_to(out))
            need(item["sha256"] == pair["artifacts"][role]["sha256"], f"installed {role} bytes differ from sealed APK")
        command = job_command(lane, serial, commit, tree, pair["pair_nonce"], pair["run_id"], pair["run_attempt"])
        done = adapter.run(command, cwd=root)
        raw = (done.stdout if isinstance(done.stdout, str) else done.stdout.decode(errors="replace")) + ("\n" + done.stderr if done.stderr else "")
        raw_path = out / "runner.raw.txt"; raw_path.write_text(raw)
        report.update({"device": device, "installed_readback": installed,
                       "installed_sha256": {k: v["sha256"] for k, v in installed.items()},
                       "command": command, "raw_evidence": "runner.raw.txt", "raw_sha256": sha(raw_path),
                       "process_exit": done.returncode,
                       "status": "PASS" if done.returncode == 0 and f"TASK6466_RESULT suite={args.suite} PASS" in raw else "FAIL"})
        if report["status"] != "PASS":
            report["error"] = "runner did not return the required PASS marker"
    except BaseException as error:
        report["error"] = f"{type(error).__name__}: {error}"
    (out / "lane.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 0 if report["status"] == "PASS" else 1


def report(args: argparse.Namespace) -> int:
    root, sealed, out = args.root.resolve(), args.sealed.resolve(), args.output.resolve()
    pair = load_pair(sealed)
    commit, tree = identity(root)
    errors: list[str] = []
    if (commit, tree) != (pair["source_commit"], pair["source_tree"]):
        errors.append("final-report checkout differs from sealed source")
    jobs: list[dict[str, Any]] = []
    for lane in LANES:
        lane_dir = out / lane
        path = lane_dir / "lane.json"
        if not path.is_file():
            errors.append(f"missing worker report {lane}"); continue
        try:
            row = json.loads(path.read_text())
            need(row.get("job_id") == lane and row.get("lane") == lane, f"{lane} identity mismatch")
            need(row.get("source_commit") == pair["source_commit"] and row.get("source_tree") == pair["source_tree"], f"{lane} source mismatch")
            need(row.get("pair_nonce") == pair["pair_nonce"], f"{lane} pair nonce mismatch")
            need(row.get("serial_scope") == "per-hosted-runner", f"{lane} serial scope missing")
            need(row.get("status") == "PASS", f"{lane} worker status {row.get('status')!r}")
            need(row.get("app_sha256") == pair["artifacts"]["app"]["sha256"] and row.get("android_test_sha256") == pair["artifacts"]["android_test"]["sha256"], f"{lane} sealed hashes mismatch")
            for role in ("app", "android_test"):
                item = row.get("installed_readback", {}).get(role, {})
                rb = lane_dir / item.get("path", "")
                need(rb.is_file() and sha(rb) == pair["artifacts"][role]["sha256"], f"{lane} installed {role} readback mismatch")
            raw = lane_dir / row.get("raw_evidence", "")
            need(raw.is_file() and sha(raw) == row.get("raw_sha256"), f"{lane} raw evidence mismatch")
            from task6466_postbuild import parse_dispatch, parse_task64, parse_task66
            suite, api_text = lane.split("-api"); api = int(api_text)
            lines = [x.removeprefix("INSTRUMENTATION_RESULT: stream=") for x in raw.read_text().splitlines()]
            stream = "\n".join(lines)
            parse_dispatch(stream, suite, api, pair)
            (parse_task64 if suite == 'task64' else parse_task66)(stream,suite,api,pair)
            need(lines.count(f"TASK6466_RESULT suite={suite} PASS")==1 and row.get('process_exit')==0,'missing unique instrument success')
            need(row.get('run_id')==pair['run_id'] and row.get('run_attempt')==pair['run_attempt'],'worker run mismatch')
            jobs.append({"job_id": lane, "status": "PASS", "serial": row.get("serial"), "runner_id": row.get("runner_id")})
        except BaseException as error:
            errors.append(f"{lane}: {error}")
            jobs.append({"job_id": lane, "status": "FAIL", "error": str(error)})
    result = {"schema": 3, "mode": "HOSTED_ACTUAL", "acceptance_class": "HOSTED_EMULATOR_REPLAY", "host_only": False, "release_ready": False,
              "status": "PASS" if len(jobs) == 4 and not errors else "FAIL", "pair": pair, "jobs": jobs, "errors": errors,
              "serial_scope": "per-hosted-runner"}
    (out / "final-report.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return 0 if result["status"] == "PASS" else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build"); b.add_argument("--root", type=Path, required=True); b.add_argument("--output", type=Path, required=True); b.add_argument("--pair-nonce", required=True); b.add_argument("--run-id", required=True); b.add_argument("--run-attempt", required=True)
    w = sub.add_parser("worker"); w.add_argument("--root", type=Path, required=True); w.add_argument("--sealed", type=Path, required=True); w.add_argument("--output", type=Path, required=True); w.add_argument("--suite", choices=SUITES, required=True); w.add_argument("--api", type=int, choices=APIS, required=True); w.add_argument("--serial", default="emulator-5554")
    r = sub.add_parser("report"); r.add_argument("--root", type=Path, required=True); r.add_argument("--sealed", type=Path, required=True); r.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        return {"build": build, "worker": worker, "report": report}[args.command](args)
    except CampaignError as error:
        print(f"TASK6466_HOSTED FAIL {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
