"""Host-only route self-test for the R16 two-case workflow.

It is deliberately not Android acceptance.  It checks that the actual device
entry point, exact ASCII fixture contract, first-failure path, and one-build /
dual-API workflow wiring remain present and cannot silently be shrunk.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEVICE = ROOT / "tools/r16_device.py"
REPLAY = ROOT / "tools/r16_replay.py"
WORKFLOW = ROOT / ".github/workflows/r5-ci.yml"
NOTE_JAVA = ROOT / "src/main/java/com/supercubegame/pockettodo/NoteEditorScreen.java"
ACTIVITY_JAVA = ROOT / "src/main/java/com/supercubegame/pockettodo/ActivitiesScreen.java"
WIRE = ROOT / "tools/r5_photo_device.py"


def need(value, msg):
    if not value:
        raise AssertionError(msg)


def selftest():
    device = DEVICE.read_text()
    replay = REPLAY.read_text()
    workflow = WORKFLOW.read_text()
    dispatcher = (ROOT / "tools/r5_ci.py").read_text()
    note_java = NOTE_JAVA.read_text()
    activity_java = ACTIVITY_JAVA.read_text()
    wire = WIRE.read_text()
    ast.parse(device)
    ast.parse(replay)
    calls = [n for n in ast.walk(ast.parse(dispatcher)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "r16_run"]
    need(len(calls) == 1 and isinstance(calls[0].args[1], ast.Name) and calls[0].args[1].id == "x", "R16 receipt must use the current flat identity")
    need(workflow.count("assembleDebug assembleDebugAndroidTest lintDebug") == 1,
         "R16 route must reuse exactly one R5 Gradle build invocation")
    need("matrix:\n        api: [26, 34]" in workflow, "dual API matrix missing")
    need("r16-text-cancel" in dispatcher and "python3 tools/r5_ci.py device" in workflow, "R16 must use the R5 device entry point")
    need("python3 tools/r5_ci.py report" in workflow and "r16_replay" in dispatcher, "independent R5 report route missing")
    need("tests/test_r16_production_report.py" in workflow and "tests/test_r16_split_dispatch.py" in workflow,
         "R16 production/report and scheduler host tests are not wired into workflow")
    need("pull_request:" in workflow and "workflow_dispatch:" in workflow, "R5 event route missing")
    need("note-drafts-r16.yml" not in workflow, "standalone R16 workflow must not be used")
    for value in ("R16Original", "R16Draft", "R16Unsaved", "R16Empty", "R16Cancel", "R16Category", "R16Activity", "R16EmptyActivity", "R16CancelActivity"):
        need(value in device, "fixture missing " + value)
        need(re.search(r"[A-Za-z0-9]" + re.escape(value) + r"[A-Za-z0-9]", device) is None,
             "fixture is embedded in a larger token")
    need("fixture_text(\"R16!\")" in device, "hyphen negative control missing")
    need("KEYCODE_BACK" in device and 'd.app(text=\"取消\",' in device, "editor Back/Cancel checks were flattened")
    need("visible_button_tap" in device and "keyboard_back_is_not_cancel" in device,
         "Back and Cancel distinction missing")
    need("SELECT id,title FROM notes WHERE activity_id=? ORDER BY rowid" in note_java,
         "note list is not activity-owned rowid order")
    need("index+1" in note_java and "s.ids.indexOf(s.noteId)" in note_java,
         "note header ordinal is not source index+1")
    need('host.button("切换笔记"' in note_java and 'host.button("返回活动"' in note_java,
         "note header action wiring missing")
    need('host.button("添加活动"' in activity_java and 'host.editor("新建活动","活动名称"' in activity_java,
         "case activity creation action wiring missing")
    need("def launch(self):" in wire and "am','start','-W','-n'" in wire and "def press(self,text" in wire,
         "Wire launch/press interface changed")
    need("permission_error_used_as_absence" in device and "ls", "parent-listing absence proof missing")
    gate = (ROOT / "tools/r5_control_gate.py").read_text()
    need("R23_HEAD = '5eb648d1d5c63ece2f27080404c79ed3594579f5'" in gate and "r16-text-cancel" in gate, "R16 parent gate missing")
    need("approved_parent=approved" in gate and "R16: R23_HEAD" in gate, "direct-parent admission missing")
    need("first_failure" in device and "injected R16 case failure" in device,
         "first failure / case fault injection path missing")
    need("def schedule_cases(" in device and "fault_shared" in device,
         "production split scheduler/shared preflight gate missing")
    need('d.cmd("install"' not in device and "apk_path" not in device,
         "R16 route must not reinstall an upstream-installed APK")
    need("Wire.save returns None" in device and "note-draft-status" in device,
         "Wire return/status-node contracts missing")
    tree = ast.parse(device)
    names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    need({"run", "snapshot", "draft_listing", "selftest"} <= names, "device helper entry functions missing")
    labels = set(re.findall(r'"([a-z_]+(?:_[a-z]+)+)"', device))
    need("empty_save_with_draft_rejected_readonly" in labels and "unsaved_cancel_return_reopen_readonly" in labels,
         "two R16 labels missing")
    print("R16_ROUTE_HOST workflow_one_build=1 dual_api=1 split_dispatch=1 case_fault_continues=1 shared_block=1 no_reinstall=1 PASS; not Android execution")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("selftest",))
    args = parser.parse_args()
    selftest()
