#!/usr/bin/env python3
"""Host-only R15 input-value preflight.

This checker is intentionally narrower than product validation: it proves that
all values sent through the pinned R14 ``Wire.field``/``input text`` fixture
remain accepted by its existing ``[A-Za-z0-9]+`` guard.  It does not replace
Android UI or claim a device result.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from r15_same_title_fixture import (
    ChangedBodyContract,
    PairContract,
    WIRE_INPUT,
    draft_path,
    ordinary_base,
    validate_input_fixture,
)

ROOT = Path(__file__).resolve().parents[1]
PRODUCERS = (
    ROOT / "tools" / "r15_same_title_device.py",
    ROOT / "tools" / "r15_changed_body_device.py",
)
REPLAYS = (
    ROOT / "tools" / "r15_same_title_replay.py",
    ROOT / "tools" / "r15_changed_body_replay.py",
)
WIRE_SOURCE = ROOT / "tools" / "r5_photo_device.py"
# These were the values rejected by the previous host/device attempt.  Keeping
# them here makes accidental reintroduction fail before any build or device.
FORBIDDEN_OLD = (
    "A-original", "B-original", "-draft", "-done",
    "R15-original", "-old-draft", "R15-formal-v2",
)


def _call_names(tree: ast.AST, name: str) -> list[ast.Call]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == name]


def check_sources() -> dict[str, object]:
    for path in (*PRODUCERS, *REPLAYS):
        if not path.is_file():
            raise AssertionError(f"missing R15 source: {path}")
    for path in (*PRODUCERS, *REPLAYS):
        tree = ast.parse(path.read_text(), filename=str(path))
        literals = {n.value for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        for old in FORBIDDEN_OLD:
            if old in literals:
                raise AssertionError(f"stale rejected fixture literal {old!r} in {path.name}")
    # Both producers must call the strict preflight; neither may redefine or
    # loosen the Wire helper's regex.
    expected_labels = {"分类名称", "活动名称", "笔记标题", "文字内容"}
    producer_summary = {}
    for path in PRODUCERS:
        tree = ast.parse(path.read_text(), filename=str(path))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and ((isinstance(n.func, ast.Name) and n.func.id == "validate_input_fixture")
                      or (isinstance(n.func, ast.Attribute) and n.func.attr == "validate_input_fixture"))]
        if len(calls) != 1:
            raise AssertionError(f"{path.name} must call validate_input_fixture exactly once")
        fields = _call_names(tree, "field")
        labels = {c.args[0].value for c in fields
                  if c.args and isinstance(c.args[0], ast.Constant)}
        if labels != expected_labels:
            raise AssertionError(f"{path.name} setup/editor field labels incomplete: {labels!r}")
        inputs = [c for c in _call_names(tree, "sh")
                  if len(c.args) >= 3 and all(isinstance(c.args[i], ast.Constant)
                                               for i in (0, 1))
                  and c.args[0].value == "input" and c.args[1].value == "text"]
        if len(inputs) != 2:
            raise AssertionError(f"{path.name} expected exactly two input-text editor mutations, got {len(inputs)}")
        producer_summary[path.name] = {"field_labels": sorted(labels), "input_text_calls": len(inputs)}
    if not WIRE_SOURCE.is_file():
        raise AssertionError(f"pinned Wire source missing: {WIRE_SOURCE}")
    wire_text = WIRE_SOURCE.read_text()
    if wire_text.count("re.fullmatch('[A-Za-z0-9]+',v)") != 1:
        raise AssertionError("Wire.field restriction is missing/duplicated/changed")
    if wire_text.count("self.sh('input','text',v)") != 1:
        raise AssertionError("Wire.field no longer sends the validated value")
    return {"producers": [p.name for p in PRODUCERS],
            "producer_calls": producer_summary,
            "replays": [p.name for p in REPLAYS],
            "old_values_rejected": list(FORBIDDEN_OLD)}


def run(nonce: str = "a" * 32) -> dict[str, object]:
    for good in ("Aoriginal", "R15formalv2", "Groupaaaaaaaa"):
        if WIRE_INPUT.fullmatch(good) is None:
            raise AssertionError(f"Wire fixture regex rejected valid value {good!r}")
    for bad in ("Same Title", "Same:Title", "A-original", "", "中文"):
        if WIRE_INPUT.fullmatch(bad) is not None:
            raise AssertionError(f"Wire fixture regex accepted invalid value {bad!r}")
    values = validate_input_fixture(nonce)
    pair = PairContract()
    changed = ChangedBodyContract()
    if pair.a_draft() != "Aoriginaldraft" or pair.a_final() != "Aoriginaldraftdone":
        raise AssertionError("same-title derived text contract drift")
    if changed.draft() != "R15originalolddraft":
        raise AssertionError("changed-body derived text contract drift")
    # Same-title identity is title-based in the UI only; draft storage remains
    # the Java owner/note/block hash and therefore cannot contain punctuation.
    note = "01234567-89ab-cdef-0123-456789abcdef"
    block = "fedcba98-7654-3210-fedc-ba9876543210"
    path = draft_path(7, note, block)
    if not re.fullmatch(r"files/note-drafts/[0-9a-f]{64}\.draft", path):
        raise AssertionError("draft path contains unexpected colon/space or shape")
    # Java's ordinaryTextBase frames the title as UTF-16 units.  Verify that
    # punctuation/space titles remain representable in the anchor; they are
    # not sent via Wire.field in this fixture and must not be normalized away.
    anchors = {title: ordinary_base(7, title, note, block, pair.a_body)
               for title in ("Same Title", "Same:Title")}
    if any(not re.fullmatch(r"[0-9a-f]{64}", value) for value in anchors.values()):
        raise AssertionError("colon/space title anchor digest shape changed")
    return {"status": "PASS", "scope": "host_input_fixture_only",
            "regex": WIRE_INPUT.pattern, "values": values,
            "same_title": {"title": pair.title(nonce), "a_body": pair.a_body,
                            "a_draft": pair.a_draft(), "b_body": pair.b_body,
                            "a_final": pair.a_final()},
            "changed_body": {"title": changed.title, "original": changed.original,
                             "draft": changed.draft(), "formal": changed.formal},
            "draft_path": path, "java_title_anchors": anchors}


def main() -> None:
    result = {"source_check": check_sources(), "preflight": run()}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
