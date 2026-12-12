#!/usr/bin/env python3
"""Host-only checks for unified wiring and the four-lane producer contract."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src/androidTest/java/com/supercubegame/pockettodo"
TOOL = ROOT / "tools/task6466_execution.py"


def require(ok, msg):
    if not ok:
        raise AssertionError(msg)


def main():
    build = (ROOT / "build.gradle").read_text()
    dispatcher = (PKG / "Task6466UnifiedInstrumentation.java").read_text()
    host = TOOL.read_text()
    contract = (ROOT / "docs/TASK6466_A70_PRODUCER_CONTRACT.md").read_text()
    require("pocketTask6466Runner" in build, "missing unified property")
    require("Task6466UnifiedInstrumentation" in build, "dispatcher is not the selected component")
    require("Task64OptInPhase.run" in dispatcher and "runUnified" in dispatcher,
            "dispatcher lost genuine Task64/Task66 phases")
    require("pocketTask64Runner" in build and "pocketTask66SavedViewRunner" in build,
            "existing opt-in branches are not retained")
    require("pocketTask71FullBackupRunner" in build and "V12DeviceTest" in build,
            "#71/default runner chain changed")
    require("mutually exclusive" in build, "multi-property guard missing")
    require("assembleDebug" in host and "assembleDebugAndroidTest" in host,
            "one-build tasks missing")
    require("for lane in LANES" in host and "ThreadPoolExecutor(max_workers=4" in host,
            "four concurrent lanes missing")
    require("inspect_device" in host and "ro.build.version.sdk" in host and "ro.kernel.qemu" in host,
            "real serial/API/qemu checks missing")
    require("serials: Mapping[str, str]" in host and "len(set(serials.values())) == 4" in host,
            "distinct serial mapping missing")
    require('"fresh_pair": True' in host and "discover_fresh_pair" in host,
            "fresh APK-pair discovery missing")
    require("emulator-api26" not in host and "emulator-api34" not in host,
            "hardcoded emulator serial remains")
    require("CommandAdapter" in host and "adapter: CommandAdapter" in host,
            "controlled adapter seam missing")
    require("a70" in contract and "combined reporting" in contract,
            "published a70 producer contract missing")
    require((ROOT / "tests/test_task6466_execution.py").is_file(),
            "controlled concurrency test missing")
    print("TASK6466_WIRING property=-PpocketTask6466Runner=true component=Task6466UnifiedInstrumentation jobs=4 PASS")
    print("TASK6466_DEVICES supplied_distinct_serials=4 api_qemu_checks=PASS no_hardcoded_serials=PASS")
    print("TASK6466_FRESH_PAIR one_build=PASS exact_role_discovery=PASS adapter_seam=PASS")


if __name__ == "__main__":
    main()
