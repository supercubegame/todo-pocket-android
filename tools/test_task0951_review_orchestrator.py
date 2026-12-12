#!/usr/bin/env python3
"""Host-only wiring gate for the fixed-a84 candidate route."""
from pathlib import Path
import os, subprocess, tempfile, importlib.util

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tools" / "task0951_review_orchestrator.py"
DRIVER_MOD_SPEC = importlib.util.spec_from_file_location("task0951_review_orchestrator", ROOT / "tools" / "task0951_review_orchestrator.py")
DRIVER_MOD = importlib.util.module_from_spec(DRIVER_MOD_SPEC); DRIVER_MOD_SPEC.loader.exec_module(DRIVER_MOD)
controlled_pair = DRIVER_MOD.controlled_pair
read_pair = DRIVER_MOD.read_pair
A84 = ROOT / "tools" / "task0951_postbuild_lane.py"
if not A84.is_file():
    A84 = Path("/home/user/work/1017403962440981170/joined-source/tools/task0951_postbuild_lane.py")

def wiring_main() -> None:
    assert A84.is_file(), "fixed a84 executor input is missing"
    env = dict(os.environ, TASK0951_EXECUTOR=str(A84), PYTHONDONTWRITEBYTECODE="1")
    with tempfile.TemporaryDirectory(prefix="task0951-review-selftest-") as tmp:
        result = subprocess.run(["python3", str(DRIVER), "selftest", "--out", str(Path(tmp) / "evidence")], text=True, capture_output=True, env=env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        required = ("FIXED_SOURCE_CONTROLLED_ADB_EXECUTOR", "REAL_CASES_NONCE_ATTEMPT",
                    "INSTALLED_HASHES", "RELOCATED_REPLAY", "MALFORMED_RAW", "WRONG_PAIR")
        assert all(token in result.stdout for token in required), result.stdout
    source = DRIVER.read_text()
    assert "AdbExecutor" in source and "ControlledBinaryAdb" in source
    assert "FakeExecutor" not in source
    workflow = (ROOT / ".github/workflows/task0951-review.yml").read_text()
    assert "workflow_dispatch" not in workflow
    assert "branches: [candidate/task0951-device]" in workflow
    assert "pull_request:" not in workflow and "schedule:" not in workflow
    assert "--expected-head \"$GITHUB_SHA\"" in workflow
    assert "name: '#09/#51 fixed-a84 candidate review'" in workflow
    assert "tee task0951-jdk.log" not in workflow and "tee task0951-preflight.json" not in workflow
    assert 'TASK0951_EXECUTOR: "$GITHUB_WORKSPACE' not in workflow
    assert "--out task0951-worker" not in workflow and "--out task0951-pair" not in workflow
    assert "${{ runner.temp }}/task0951-pair/" in workflow and "${{ runner.temp }}/task0951-report/" in workflow
    print("TASK0951_REVIEW_ORCHESTRATOR_WIRING PASS FIXED_A84 REAL_TRANSPORT NO_FAKE_EXECUTOR PUSH_ONLY")

def test_detached_preflight_and_download_layouts() -> None:
    """Exercise the YAML-equivalent checkout/tee path without touching its clone."""
    import json, shutil, tempfile
    from pathlib import Path
    import importlib.util
    with tempfile.TemporaryDirectory(prefix="task0951-yaml-equivalent-") as td:
        root = Path(td); clone = root / "clone"; outside = root / "runner-temp"
        subprocess.run(["git", "clone", "--no-local", ".", str(clone)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "-C", str(clone), "checkout", "--detach", "HEAD"], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["git", "-C", str(clone), "remote", "set-url", "origin", "https://github.com/supercubegame/todo-pocket-android.git"], check=True)
        out = outside / "task0951-pair"; out.mkdir(parents=True)
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        head = subprocess.check_output(["git", "-C", str(clone), "rev-parse", "HEAD"], text=True).strip()
        command = ("set -euo pipefail; PYTHONDONTWRITEBYTECODE=1 python3 tools/task0951_review_orchestrator.py preflight "
                   f"--repo {clone} --expected-head {head} --expected-parent 44acad5fa9801dbb5d8eba433f450c67423fa566 "
                   f"--expected-base-tree 5c8f325021319df9b0e995a2f4a2146e9105dd6b "
                   "--expected-branch candidate/task0951-device --expected-ref refs/heads/candidate/task0951-device "
                   f"--repository supercubegame/todo-pocket-android | tee {out / 'preflight.json'}")
        subprocess.run(["bash", "-c", command], cwd=ROOT, env=env, text=True, check=True)
        assert json.loads((out / "preflight.json").read_text())["branch"].startswith("(detached:")
        assert subprocess.check_output(["git", "-C", str(clone), "status", "--porcelain", "--untracked-files=all"], text=True) == ""
        # Direct artifact download layout: pair files are directly below destination.
        pair_root = out / "direct"; pair_path = pair_root / "pair.json"
        pair_root.mkdir(); controlled_pair(pair_root)
        read_pair(pair_path, pair_root)
        # Artifact-download pattern layout: each artifact has its own directory.
        nested = out / "nested" / "task0951-pair"; nested.mkdir(parents=True)
        for name in ("pair.json", "app.apk", "test.apk"):
            shutil.copyfile(pair_root / name, nested / name)
        read_pair(nested / "pair.json", nested)
        assert not list(clone.rglob("__pycache__"))


def main() -> None:
    # Existing integration check above, then the detached-checkout/layout check.
    wiring_main()
    test_detached_preflight_and_download_layouts()
    print("TASK0951_YAML_EQUIVALENT_PREFLIGHT PASS DETACHED_HEAD_GITHUB_REF_TEE_OUTSIDE_CHECKOUT_DIRECT_AND_NESTED_DOWNLOAD_LAYOUTS_NO_PYCACHE")

if __name__ == "__main__":
    main()
