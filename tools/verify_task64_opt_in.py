#!/usr/bin/env python3
"""Host-only Task64 opt-in wiring checks; never runs Gradle, Android, or adb."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
RUNNER_CLASS = "com.supercubegame.pockettodo.Task64OptInInstrumentation"
COMPONENT = "com.supercubegame.pockettodo.v12.preview.test/" + RUNNER_CLASS
GRADLE_ARGUMENT = "-PpocketTask64Runner=true"
GRADLE_TASK = "assembleDebugAndroidTest"
ASSET_ROOT = ROOT / "src/androidTest/assets/task64-v2"
REQUIRED_ASSETS = ("manifest.txt", "normal.txt", "normal.hex")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def wiring():
    build = (ROOT / "build.gradle").read_text()
    driver = (ROOT / "tools/task64_execution.py").read_text()
    runner = ROOT / "src/androidTest/java/com/supercubegame/pockettodo/Task64OptInInstrumentation.java"
    phase = ROOT / "src/androidTest/java/com/supercubegame/pockettodo/Task64OptInPhase.java"
    source = runner.read_text()
    phase_source = phase.read_text()
    require("pocketTask64Runner" in build, "missing opt-in Gradle property")
    require("assembleDebug" in driver and "assembleDebugAndroidTest" in driver,
            "one-build command does not contain both APK tasks")
    require("-PpocketTask64Runner=true" in driver, "driver missing opt-in property")
    require("providers.gradleProperty('pocketTask64Runner').orElse('false').get() == 'true'" in build,
            "Task64 property is not exact true-only selection")
    require(RUNNER_CLASS in build, "wrong expected instrumentation runner class")
    require("com.supercubegame.pockettodo.V12DeviceTest" in build, "default runner was removed")
    require("pocketSchema3Runner" in build and "pocketSchema3RestoreRunner" in build, "existing runner branches changed")
    require(COMPONENT.endswith("/" + RUNNER_CLASS), "wrong expected instrumentation component")
    require("Task64OptInInstrumentation" in source and "Task64OptInPhase.run" in source,
            "runner does not invoke Task64 phase")
    require("getContext()" in phase_source and "getTargetContext()" in phase_source,
            "asset/target context split missing")
    require("getAssets().open(path)" in phase_source and "task64-v2/manifest.txt" in phase_source,
            "runtime packaged asset check missing")
    require("TASK64_DEVICE_RESULT PASS" in phase_source,
            "device pass marker missing")
    for name in REQUIRED_ASSETS:
        require((ASSET_ROOT / name).is_file(), f"missing source asset {name}")
    print(f"TASK64_WIRING gradle_arg={GRADLE_ARGUMENT} tasks=assembleDebug,assembleDebugAndroidTest component={COMPONENT} PASS")
    print("TASK64_ASSETS source_root=src/androidTest/assets/task64-v2 packaged_relative=task64-v2 PASS")


def evidence_passes(text, device=False):
    marker = "TASK64_DEVICE_RESULT PASS" if device else "TASK64_HOST_RESULT"
    return marker in text and "PASS" in text


def selftest_evidence():
    host = "TASK64_HOST_RESULT vectors=7 shared_wire_fixture=PASS android_icu_execution=NOT_RUN"
    device = "TASK64_DEVICE_SCOPE api=26 expectedApi=26 hardware=ranchu\nTASK64_DEVICE_RESULT PASS"
    require(evidence_passes(host), "host evidence positive failed")
    require(evidence_passes(device, device=True), "device evidence positive failed")
    require(not evidence_passes("", device=True), "missing device evidence incorrectly passes")
    require(not evidence_passes("TASK64_DEVICE_SCOPE api=26 expectedApi=26 hardware=ranchu", device=True),
            "scope-only evidence incorrectly passes")
    require(not evidence_passes("TASK64_HOST_RESULT vectors=7 PASS", device=True),
            "host evidence incorrectly satisfies device status")
    print("TASK64_EVIDENCE host_status=PASS device_status=PASS missing_evidence=REJECT PASS")


def main():
    wiring()
    selftest_evidence()


if __name__ == "__main__":
    main()
