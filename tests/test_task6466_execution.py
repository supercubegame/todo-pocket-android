#!/usr/bin/env python3
"""Controlled-adapter tests for the four-lane Task6466 producer."""
from __future__ import annotations
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import task6466_execution as producer

COMMIT = "8e4ac79ad3f5dc7fdfe35b6bb39fbb466465e2b9"
TREE = "991bffeb9aba0024606ea218605a90926e0d5749"
NONCE = "0123456789abcdef0123456789abcdef"
SERIALS = {lane: f"local-{i}" for i, lane in enumerate(producer.LANES)}
APIS = {serial: str(producer.lane_parts(lane)[1]) for lane, serial in SERIALS.items()}


class ControlledAdapter:
    def __init__(self, *, fail_lanes=()):
        self.fail_lanes = set(fail_lanes)
        self.calls = []
        self.lock = threading.Lock()
        self.runner_barrier = threading.Barrier(4)
        self.active = 0
        self.max_active = 0
        self.build_finished = False
        self.install_before_build = False
        self.binary_calls = []

    def run(self, argv, *, cwd=None):
        argv = list(argv)
        with self.lock:
            self.calls.append(argv)
            built = argv and argv[0] == "gradle"
            if built:
                root = Path(cwd)
                app = root / producer.APP_OUTPUT_DIR / "unassumed-debug-name.apk"
                test = root / producer.TEST_OUTPUT_DIR / "unassumed-test-name.apk"
                app.parent.mkdir(parents=True, exist_ok=True)
                test.parent.mkdir(parents=True, exist_ok=True)
                app.write_bytes(b"app-pair")
                test.write_bytes(b"test-pair")
                self.build_finished = True
                return producer.Completed(0, "BUILD CONTROLLED PASS\n", "")
            if "install" in argv:
                if not self.build_finished:
                    self.install_before_build = True
                return producer.Completed(0, "Success\n", "")
        serial = argv[2] if len(argv) > 2 and argv[:2] == ["adb", "-s"] else ""
        if argv[-1] == "get-state":
            return producer.Completed(0, "device\n", "")
        if "getprop" in argv:
            prop = argv[-1]
            values = {"ro.build.version.sdk": APIS[serial],
                      "ro.hardware": "ranchu", "ro.kernel.qemu": "1"}
            return producer.Completed(0, values[prop] + "\n", "")
        if "am" in argv and "instrument" in argv:
            lane = next(l for l in producer.LANES if SERIALS[l] == serial)
            with self.lock:
                self.active += 1
                self.max_active = max(self.max_active, self.active)
            try:
                self.runner_barrier.wait(timeout=3)
                time.sleep(0.01)
            finally:
                with self.lock:
                    self.active -= 1
            if lane in self.fail_lanes:
                return producer.Completed(1, "TASK6466_RESULT suite=%s FAIL\n" % lane.split("-", 1)[0], "controlled failure")
            return producer.Completed(0, "TASK6466_RESULT suite=%s PASS\n" % lane.split("-", 1)[0], "")
        if "install" in argv:
            return producer.Completed(0, "Success\n", "")
        if "pm" in argv and "path" in argv:
            package = argv[-1]
            suffix = "app" if package == producer.APP_PACKAGE else "test"
            return producer.Completed(0, f"package:/data/app/{suffix}.apk\n", "")
        return producer.Completed(0, "", "")

    def run_bytes(self, argv, *, cwd=None):
        if "exec-out" in argv and "cat" in argv:
            self.binary_calls.append(list(argv))
            remote = argv[-1]
            return producer.Completed(0, b"app-pair" if remote.endswith("app.apk") else b"test-pair", b"")
        return self.run(argv, cwd=cwd)


class ProducerTests(unittest.TestCase):
    def test_duplicate_serials_are_rejected(self):
        with self.assertRaises(producer.CampaignError):
            producer.parse_serials([f"{lane}=same" for lane in producer.LANES])

    def test_runner_command_uses_supplied_serial_and_lane(self):
        command = producer.job_command("task66-api34", "distinct-serial-34", COMMIT, TREE, NONCE, "7", "1")
        self.assertEqual(command[0:3], ["adb", "-s", "distinct-serial-34"])
        self.assertNotIn("emulator-api34", command)
        self.assertIn("task66", command)
        self.assertIn("34", command)
        self.assertEqual(command[-1], producer.COMPONENT)

    def test_four_jobs_concurrent_and_failure_isolated(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "campaign"
            root = Path(td) / "root"
            root.mkdir()
            app = root / "odd-app-name.apk"; test = root / "odd-test-name.apk"
            app.write_bytes(b"app-pair"); test.write_bytes(b"test-pair")
            seal = {"app": {"path": str(app), "sha256": producer.sha256(app)},
                    "android_test": {"path": str(test), "sha256": producer.sha256(test)},
                    "discovery": {"fresh_pair": True}}
            adapter = ControlledAdapter(fail_lanes={"task66-api34"})
            adapter.build_finished = True  # run_lanes receives an already sealed pair
            status = producer.run_lanes(root, output, seal, SERIALS, COMMIT, TREE, NONCE, "7", "1", adapter)
            self.assertEqual(status, 1)
            self.assertGreaterEqual(adapter.max_active, 4)
            self.assertFalse(adapter.install_before_build)
            self.assertEqual(sum("pm" in call and "path" in call for call in adapter.calls), 8)
            self.assertEqual(len(getattr(adapter, "binary_calls", [])), 8)  # direct lane test has a sealed pair already
            reports = json.loads((output / "lanes.json").read_text())
            self.assertEqual({r["lane"] for r in reports}, set(producer.LANES))
            self.assertEqual(sum(r["status"] == "PASS" for r in reports), 3)
            self.assertEqual(sum(r["status"] == "FAIL" for r in reports), 1)
            self.assertTrue(all(set(r["installed_readback"]) == {"app", "android_test"} for r in reports if r["status"] == "PASS"))
            self.assertTrue(any(r["lane"] == "task66-api34" and r["status"] == "FAIL" for r in reports))
            self.assertTrue(all((output / "lanes" / r["lane"] / "lane.json").is_file() for r in reports))

    def test_fresh_pair_rejects_extra_apk(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / producer.APP_OUTPUT_DIR).mkdir(parents=True)
            (root / producer.TEST_OUTPUT_DIR).mkdir(parents=True)
            (root / producer.APP_OUTPUT_DIR / "first.apk").write_bytes(b"a")
            (root / producer.APP_OUTPUT_DIR / "second.apk").write_bytes(b"b")
            (root / producer.TEST_OUTPUT_DIR / "one.apk").write_bytes(b"t")
            with self.assertRaises(producer.CampaignError):
                producer.discover_fresh_pair(root)

    def test_single_fresh_pair_before_any_install(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "root"
            root.mkdir()
            # Make a tiny clean git source so run_campaign can seal identity.
            import subprocess
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "source.txt").write_text("source")
            (root / ".gitignore").write_text("build/\n")
            subprocess.run(["git", "add", "source.txt", ".gitignore"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.email=test@example", "-c", "user.name=test", "commit", "-qm", "base"], cwd=root, check=True)
            (root / producer.APP_OUTPUT_DIR).mkdir(parents=True)
            (root / producer.TEST_OUTPUT_DIR).mkdir(parents=True)
            (root / producer.APP_OUTPUT_DIR / "stale.apk").write_bytes(b"stale")
            (root / producer.TEST_OUTPUT_DIR / "stale.apk").write_bytes(b"stale")
            output = Path(td) / "campaign"
            adapter = ControlledAdapter()
            status = producer.run_campaign(root, NONCE, "7", "1", output, SERIALS, adapter)
            self.assertEqual(status, 0)
            self.assertFalse(adapter.install_before_build)
            pair = json.loads((output / "pair.json").read_text())
            self.assertTrue(pair["discovery"]["fresh_pair"])
            self.assertEqual(pair["discovery"]["app_relative_path"], "build/outputs/apk/debug/unassumed-debug-name.apk")
            self.assertEqual(pair["discovery"]["android_test_relative_path"], "build/outputs/apk/androidTest/debug/unassumed-test-name.apk")
            self.assertTrue(all(json.loads((output / "lanes" / lane / "lane.json").read_text())["status"] == "PASS" for lane in producer.LANES))


if __name__ == "__main__":
    unittest.main()
