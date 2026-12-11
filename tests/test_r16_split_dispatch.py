"""Host-only tests for the real R16 production case scheduler.

No Android constructor is replaced or made to fail here.  These tests inject at
schedule_cases(), the same production dispatch boundary used by run().
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import r16_device as r16  # noqa: E402


def _cases(called):
    return (
        (r16.CASE_EMPTY, lambda _: called.append(r16.CASE_EMPTY)),
        (r16.CASE_CANCEL, lambda _: called.append(r16.CASE_CANCEL)),
    )


def test_both_cases_pass_once():
    called = []
    got = r16.schedule_cases(lambda: {"ready": True}, _cases(called))
    assert got["attempts"] == {r16.CASE_EMPTY: 1, r16.CASE_CANCEL: 1}
    assert [x["status"] for x in got["cases"]] == ["PASS", "PASS"]
    assert called == [r16.CASE_EMPTY, r16.CASE_CANCEL]


def test_first_case_failure_does_not_skip_second():
    called = []
    got = r16.schedule_cases(lambda: {"ready": True}, _cases(called), fault_case=r16.CASE_EMPTY)
    assert [x["status"] for x in got["cases"]] == ["FAIL", "PASS"]
    assert called == [r16.CASE_CANCEL]
    assert got["attempts"] == {r16.CASE_EMPTY: 1, r16.CASE_CANCEL: 1}
    assert "injected R16 case failure: empty-save" == got["cases"][0]["first_failure"]["message"]


def test_second_case_failure_keeps_first_case_result():
    called = []
    got = r16.schedule_cases(lambda: {"ready": True}, _cases(called), fault_case=r16.CASE_CANCEL)
    assert [x["status"] for x in got["cases"]] == ["PASS", "FAIL"]
    assert called == [r16.CASE_EMPTY]
    assert got["attempts"] == {r16.CASE_EMPTY: 1, r16.CASE_CANCEL: 1}


def test_shared_preflight_failure_runs_no_case():
    called = []
    def fail():
        raise RuntimeError("preflight boom")
    got = r16.schedule_cases(fail, _cases(called))
    assert got["cases"] == []
    assert got["attempts"] == {}
    assert called == []
    assert got["shared"]["first_failure"]["message"] == "preflight boom"


def test_injected_shared_failure_runs_no_case():
    called = []
    got = r16.schedule_cases(lambda: {"ready": True}, _cases(called), fault_shared=True)
    assert got["cases"] == []
    assert got["attempts"] == {}
    assert called == []
