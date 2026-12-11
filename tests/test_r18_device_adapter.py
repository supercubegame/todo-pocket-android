"""Synthetic-only tests for R18 CmdRecorder; never invoke adb/CI or a clock write."""
from __future__ import annotations
from pathlib import Path
import json
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
from r18_device_adapter import CmdRecorder, DeviceError


def main():
    calls=[]
    def fake(argv, input, stdout, stderr, timeout):
        calls.append((argv, timeout))
        if len(calls) == 1: return subprocess.CompletedProcess(argv, 0, b"1796313590\n", b"")
        return subprocess.CompletedProcess(argv, 7, b"raw-out\n", b"raw-err\n")
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        rec=CmdRecorder(root, "emulator-5554", "runner-opaque-api26", "50000000001", "1", 26, fake)
        out=rec.adb("shell", "date", "+%s", stage="clock-date", timeout=10)
        assert out == b"1796313590\n" and len(calls)==1
        receipt=json.loads((root/"commands/0001.json").read_text())
        assert receipt["seq"] == 1 and receipt["returncode"] == 0 and receipt["attempts"] == 1
        assert receipt["serial"] == "emulator-5554" and receipt["runner_scope_id"] == "runner-opaque-api26"
        assert receipt["stdout_sha256"] == __import__("hashlib").sha256(out).hexdigest()
        assert receipt["stderr_sha256"] == __import__("hashlib").sha256(b"").hexdigest()
        assert receipt["host_monotonic_ns_after"] >= receipt["host_monotonic_ns_before"]
        assert receipt["host_utc_after"] >= receipt["host_utc_before"]
        try:
            rec.adb("shell", "date", "+%s", stage="forced-failure")
        except DeviceError:
            pass
        else: raise AssertionError("nonzero raw adb result was accepted")
        failed=json.loads((root/"commands/0002.json").read_text())
        assert failed["returncode"] == 7 and failed["attempts"] == 1
        assert len(calls)==2, "recorder must not retry"
    print("R18_ADAPTER synthetic_cmd_recorder=1 raw_rc=1 raw_attempt=1 raw_hash=1 host_bracket=1 no_retry=1 PASS")

if __name__ == "__main__": main()
