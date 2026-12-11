"""Host-only R18 PR wiring checks; no Actions, adb, emulator, or Android claim."""
from __future__ import annotations
import copy
from pathlib import Path
import json
import subprocess
import sys
try:
    import yaml
except ImportError:
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import r5_control_gate as gate

HEAD = "f" * 40
REPO = gate.REPO

def event(before=gate.R18_PARENT, *, number=8, action="synchronize", branch=gate.BRANCH):
    repo = {"full_name": REPO}
    return {"action": action, "before": before, "after": HEAD, "number": number,
            "pull_request": {"number": number,
              "base": {"ref": "main", "repo": repo.copy()},
              "head": {"ref": branch, "repo": repo.copy(), "sha": HEAD}}}

def reject(call, text):
    try:
        call()
    except (ValueError, KeyError, AssertionError) as exc:
        assert text in str(exc), (text, str(exc))
    else:
        raise AssertionError("accepted invalid R18 input: " + text)

def main():
    assert gate.scope("pull_request", REPO, event()) == gate.R18
    assert gate.scope("pull_request", REPO, event(gate.R18_PARENT, number=9)) == gate.OUTSIDE
    assert gate.scope("pull_request", REPO, event("0" * 40)) == gate.REQUIRED
    assert gate.scope("pull_request", REPO, event(action="opened")) == gate.OUTSIDE
    assert gate.scope("pull_request", REPO, event(branch="other")) == gate.OUTSIDE
    assert gate.R18_PARENT == "0b64adf8c7f2b2c1eacbc423cbc0fda4cadb2219"
    assert gate.R18_TREE == "e60c8f642ce1031ec2444b315a4c1f676d4c1e26"

    # The first-attempt and direct-parent checks are admission checks, not a
    # permissive event filter.  A rerun cannot spend the one R18 window.
    original_git = gate.git
    try:
        gate.git = lambda *args: (HEAD.encode() if args == ("rev-parse", "HEAD")
                                  else gate.R18_TREE.encode() if args == ("rev-parse", gate.R18_PARENT + "^{tree}")
                                  else b"tree 4\nparent " + gate.R18_PARENT.encode() + b"\n\n")
        reject(lambda: gate.admit(event(), HEAD, "2", approved_parent=gate.R18_PARENT),
               "controls are first-attempt only")
        reject(lambda: gate.admit(event("0" * 40), HEAD, "1", approved_parent=gate.R18_PARENT),
               "direct-parent")
    finally:
        gate.git = original_git

    workflow_path = ROOT / ".github/workflows/r5-ci.yml"
    if yaml is not None:
        workflow = yaml.safe_load(workflow_path.read_text())
    else:
        workflow = json.loads(subprocess.check_output([
            "ruby", "-rjson", "-ryaml", "-e",
            "puts JSON.generate(YAML.safe_load(File.read(ARGV[0]), aliases: true))",
            str(workflow_path)]))
    jobs = workflow["jobs"]
    assert set(jobs) == {"host", "build", "device", "import-control", "import-comparison", "report"}
    assert "r18-device" not in jobs and "r18-report" not in jobs
    device = jobs["device"]
    assert device["strategy"] == {"fail-fast": False, "matrix": {"api": [26, 34]}}
    import json
    device_text = json.dumps(device, ensure_ascii=False)
    assert "python3 tools/r5_ci.py r18-device" in device_text
    assert "python3 tools/r5_ci.py device" in device_text
    report_text = "\n".join(step.get("run", "") for step in jobs["report"]["steps"])
    assert "tools/r18_cross_day_host.py report" in report_text
    assert "r18-lanes/api26/lane.json" in report_text
    assert "r18-lanes/api34/lane.json" in report_text
    assert "GITHUB_SHA" not in Path(ROOT / "tools/r5_ci.py").read_text().split("def r18_device():", 1)[1].split("def r18_report():", 1)[0]
    ci = Path(ROOT / "tools/r5_ci.py").read_text()
    assert '"r18-evidence"' in ci
    print("R18_WIRING route=parent+pr8+synchronize+attempt1 only=1 build=1 devices=2 report=1 old_business_skipped=1 checked_out_head=1 merge_sha_rejected=1 artifact_root=1 PASS")

if __name__ == "__main__":
    main()
