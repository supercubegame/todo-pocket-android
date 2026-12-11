#!/usr/bin/env python3
"""Strict host tests for every R15 Wire.field/input text fixture value."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tools"))
import r15_input_preflight as p  # noqa: E402

result = p.run("b" * 32)
assert result["status"] == "PASS"
assert result["regex"] == r"[A-Za-z0-9]+"
assert result["same_title"]["title"] == "Samebbbbbbbb"
assert result["same_title"]["a_body"] == "Aoriginal"
assert result["same_title"]["a_draft"] == "Aoriginaldraft"
assert result["same_title"]["b_body"] == "Boriginal"
assert result["same_title"]["a_final"] == "Aoriginaldraftdone"
assert result["changed_body"] == {
    "title": "R15Conflict", "original": "R15original",
    "draft": "R15originalolddraft", "formal": "R15formalv2",
}
assert " " not in result["draft_path"] and ":" not in result["draft_path"]
assert set(result["java_title_anchors"]) == {"Same Title", "Same:Title"}
assert all(len(v) == 64 for v in result["java_title_anchors"].values())
p.check_sources()
print("PASS: R15 every Wire.field/input text value is fixture-safe; title, colon/space and draft-path checks enforced")
