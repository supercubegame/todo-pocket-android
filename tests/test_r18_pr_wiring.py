"""Host-only R18 PR wiring checks; no Actions, adb, emulator, or Android claim."""
from __future__ import annotations
import copy
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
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
    # Unknown qualifying parents retain the established REQUIRED admission path;
    # the actual plan subprocess below must then refuse before writing output.
    assert gate.scope("pull_request", REPO, event("0" * 40)) == gate.REQUIRED
    assert gate.scope("pull_request", REPO, event(action="opened")) == gate.OUTSIDE
    assert gate.scope("pull_request", REPO, event(branch="other")) == gate.OUTSIDE
    assert gate.R18_PARENT == "fa0a01c39fd2aacca8d82adc60efae7a3ec30af1"
    assert gate.R18_TREE == "ac1ab6879675e80f1cc82494c03dc05ef4a0c796"

    # The first-attempt and direct-parent checks are admission checks, not a
    # permissive event filter.  A rerun cannot spend the one R18 window.
    # The published parent object is unavailable in this checkout. Build a
    # temporary local child whose commit header names the exact published
    # parent; this is a fixture-only positive admission, not a claim that the
    # published commit was locally fetched.
    with tempfile.TemporaryDirectory(prefix="r18-parent-fixture-") as td:
        repo = Path(td)
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        fixture_tree = subprocess.check_output(["git", "mktree"], cwd=repo, input="",
                                               text=True).strip()
        env = {**os.environ, "GIT_AUTHOR_NAME": "r18-fixture", "GIT_AUTHOR_EMAIL": "fixture@invalid",
               "GIT_COMMITTER_NAME": "r18-fixture", "GIT_COMMITTER_EMAIL": "fixture@invalid"}
        commit = (f"tree {fixture_tree}\nparent {gate.R18_PARENT}\n"
                  "author r18-fixture <fixture@invalid> 0 +0000\n"
                  "committer r18-fixture <fixture@invalid> 0 +0000\n\n"
                  "R18 review fixture\n").encode()
        # hash-object writes a valid local child whose parent line names the
        # unavailable published object; no remote object is fetched.
        child = subprocess.check_output(["git", "hash-object", "-t", "commit", "-w", "--stdin"],
                                        cwd=repo, input=commit).decode().strip()
        subprocess.run(["git", "update-ref", "refs/heads/fixture", child], cwd=repo, check=True)
        subprocess.run(["git", "symbolic-ref", "HEAD", "refs/heads/fixture"], cwd=repo, check=True)
        original_git = gate.git
        def fixture_git(*args):
            if args == ("rev-parse", gate.R18_PARENT + "^{tree}"):
                return (gate.R18_TREE + "\n").encode()
            return subprocess.check_output(["git", *args], cwd=repo)
        gate.git = fixture_git
        try:
            fixture_event = event(gate.R18_PARENT)
            fixture_event["after"] = child
            fixture_event["pull_request"]["head"]["sha"] = child
            gate.admit(fixture_event, child, "1", approved_parent=gate.R18_PARENT,
                       approved_tree=gate.R18_TREE)
            reject(lambda: gate.admit(fixture_event, child, "2", approved_parent=gate.R18_PARENT,
                                      approved_tree=gate.R18_TREE), "controls are first-attempt only")
            bad_parent_event = event("0" * 40)
            bad_parent_event["after"] = child
            bad_parent_event["pull_request"]["head"]["sha"] = child
            reject(lambda: gate.admit(bad_parent_event, child, "1", approved_parent=gate.R18_PARENT,
                                      approved_tree=gate.R18_TREE), "direct-parent")
            def wrong_tree(*args):
                if args == ("rev-parse", gate.R18_PARENT + "^{tree}"):
                    return ("0" * 40 + "\n").encode()
                return fixture_git(*args)
            gate.git = wrong_tree
            reject(lambda: gate.admit(fixture_event, child, "1", approved_parent=gate.R18_PARENT,
                                      approved_tree=gate.R18_TREE), "approved parent tree mismatch")
        finally:
            gate.git = original_git

    reject(lambda: gate.admit(event(gate.R18_PARENT), "a" * 40, "1",
                              approved_parent=gate.R18_PARENT, approved_tree=gate.R18_TREE),
           "candidate != checked-out PR head")
    assert gate.scope("workflow_dispatch", REPO, {}) == gate.OUTSIDE

    # Exercise the actual plan entry point, not only scope(). An unknown
    # qualifying parent must exit nonzero, emit refusal text, and leave the
    # output file empty, so needs: host suppresses build and device.
    with tempfile.TemporaryDirectory(prefix="r18-plan-") as td:
        td = Path(td)
        candidate = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        event_file = td / "event.json"
        event_file.write_text(json.dumps({
            "action": "synchronize", "before": "0" * 40, "after": candidate,
            "number": 8, "pull_request": {"number": 8,
              "base": {"ref": "main", "repo": {"full_name": REPO}},
              "head": {"ref": gate.BRANCH, "repo": {"full_name": REPO}, "sha": candidate}}
        }))
        output = td / "github-output"
        summary = td / "summary"
        env = {**os.environ, "PYTHONPATH": str(ROOT / "tools"),
               "GITHUB_EVENT_PATH": str(event_file), "GITHUB_EVENT_NAME": "pull_request",
               "GITHUB_REPOSITORY": REPO, "CANDIDATE": candidate,
               "GITHUB_RUN_ATTEMPT": "1", "GITHUB_OUTPUT": str(output),
               "GITHUB_STEP_SUMMARY": str(summary)}
        refused = subprocess.run([sys.executable, "tools/r5_control_gate.py", "plan"],
                                 cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
        assert refused.returncode != 0
        assert refused.stdout == ""
        assert "R5 control gate refused:" in refused.stderr
        assert "direct-parent" in refused.stderr
        assert not output.exists() or output.read_text() == ""

        # An explicit approved R14 transition remains a successful OUTSIDE
        # plan and still emits its mode; this prevents broad trigger disabling.
        r14_event = json.loads(event_file.read_text())
        r14_event["before"] = gate.R14_HEAD
        event_file.write_text(json.dumps(r14_event))
        output.write_text("")
        allowed = subprocess.run([sys.executable, "tools/r5_control_gate.py", "plan"],
                                 cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
        assert allowed.returncode == 0, allowed.stderr
        assert allowed.stdout.strip() == "API26 A/B election: outside"
        assert output.read_text() == "control_mode=outside\n"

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
    device_text = json.dumps(device, ensure_ascii=False)
    assert "python3 tools/r5_ci.py r18-device" not in device_text
    assert "python3 tools/r5_ci.py device" not in device_text
    runner = next(step for step in device["steps"]
                  if step.get("uses", "").startswith("reactivecircus/android-emulator-runner@"))
    assert runner["uses"] == "reactivecircus/android-emulator-runner@e89f39f1abbbd05b1113a29cf4db69e7540cae5a"
    script = runner["with"]["script"]
    assert script == 'python3 tools/r5_ci.py "$R5_DEVICE_ROUTE"'
    assert "\n" not in script and " if " not in script and "fi" not in script
    route_expr = device["env"]["R5_DEVICE_ROUTE"]
    assert route_expr == "${{ needs.host.outputs.control_mode == 'r18-cross-business-day' && 'r18-device' || 'device' }}"

    # The pinned action invokes its script through /usr/bin/sh -c.  Running
    # each line of the old scalar separately reproduces the observed first
    # error and the stray standalone `fi`; the fixed scalar is one command.
    legacy = """if [ "$R5_MODE" = 'r18-cross-business-day' ]; then
  python3 tools/r5_ci.py r18-device
else
  python3 tools/r5_ci.py device
fi"""
    first = subprocess.run(["/usr/bin/sh", "-c", legacy.splitlines()[0]],
                           env={**os.environ, "R5_MODE": gate.R18},
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True)
    assert first.returncode != 0 and 'expecting "fi"' in first.stderr
    stray_fi = subprocess.run(["/usr/bin/sh", "-c", legacy.splitlines()[-1]],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True)
    assert stray_fi.returncode != 0 and "unexpected" in stray_fi.stderr

    modes = (gate.R18, gate.REQUIRED, gate.OUTSIDE, gate.PAIR, gate.NEXT,
             gate.R16, gate.R17)
    with tempfile.TemporaryDirectory() as td:
        fake = Path(td) / "python3"
        fake.write_text("#!/usr/bin/env sh\nprintf '%s\n' \"$@\" >\"$RUNNER_ARGS\"\nprintf 'controlled runner failure\n' >&2\nexit 23\n")
        fake.chmod(0o755)
        for mode in modes:
            record = Path(td) / (mode + ".args")
            env = {**os.environ, "PATH": td + os.pathsep + os.environ["PATH"],
                   "R5_DEVICE_ROUTE": "r18-device" if mode == gate.R18 else "device",
                   "RUNNER_ARGS": str(record)}
            result = subprocess.run(["/usr/bin/sh", "-c", script], cwd=ROOT,
                                    env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True)
            assert result.returncode == 23, (mode, result.returncode, result.stderr)
            assert result.stdout == ""
            assert result.stderr == "controlled runner failure\n"
            assert record.read_text().splitlines() == ["tools/r5_ci.py", env["R5_DEVICE_ROUTE"]]

    report_text = "\n".join(step.get("run", "") for step in jobs["report"]["steps"])
    assert "tools/r18_cross_day_host.py report" in report_text
    assert "r18-lanes/api26/lane.json" in report_text
    assert "r18-lanes/api34/lane.json" in report_text
    assert "GITHUB_SHA" not in Path(ROOT / "tools/r5_ci.py").read_text().split("def r18_device():", 1)[1].split("def r18_report():", 1)[0]
    # A failed host plan has no output, so build/device cannot run through
    # their ordinary needs edges; report alone is explicitly always().
    assert jobs["build"]["needs"] == "host" and "if" not in jobs["build"]
    assert jobs["device"]["needs"] == ["host", "build"] and "if" not in jobs["device"]
    assert jobs["report"]["if"] == "always()"
    failed_host = {"host": "failure"}
    def runnable(name):
        job = jobs[name]
        if job.get("if") == "always()":
            return True
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        return all(failed_host.get(dep) == "success" for dep in needs)
    assert runnable("build") is False
    assert runnable("device") is False
    assert runnable("report") is True
    ci = Path(ROOT / "tools/r5_ci.py").read_text()
    assert '"r18-evidence"' in ci
    print("R18_WIRING route=parent+pr8+synchronize+attempt1 only=1 build=1 devices=2 report=1 old_business_skipped=1 checked_out_head=1 merge_sha_rejected=1 artifact_root=1 runner_single_command=1 original_parse_error=1 route_matrix=7 rc_stderr=1 exact_parent_fixture=1 wrong_tree=1 unknown_head=1 plan_refusal=1 dag_suppression=1 r14_outside_plan=1 PASS")

if __name__ == "__main__":
    main()
