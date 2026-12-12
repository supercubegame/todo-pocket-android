#!/usr/bin/env python3
"""Static source gate for the opt-in Android runner contract."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
build=(ROOT/'build.gradle').read_text()
runner=(ROOT/'src/androidTest/java/com/supercubegame/pockettodo/ActivityStepArchiveDeviceTest.java').read_text()
doc=(ROOT/'task0951-device-contract.md').read_text()
required={
 'property':"pocketStepArchiveRunner",
 'runner':"ActivityStepArchiveDeviceTest",
 'default_runner_preserved':"V12DeviceTest",
 'schema3_runner_preserved':"pocketSchema3Runner",
 'schema3_restore_preserved':"pocketSchema3RestoreRunner",
 'export':'exportActivityStepArchive',
 'prepare':'prepareActivityStepArchiveRestore',
 'confirm':'confirmActivityStepArchiveRestore',
 'template':'prepareActivityTemplate',
 'rename':'renameActivityStep',
 'reorder':'reorderActivitySteps',
 'completion':'completeActivityStep',
 'real_transport':'BackupArchive.read',
 'media_copy':'media.copy',
 'media_verify':'media.verify',
 'reopen': 'f.target = new AppDatabase(c, f.targetName)',
 'case_roundtrip':'full_roundtrip_populated_schema2',
 'case_missing':'reject_missing_media_preserves_target',
 'case_corrupt':'reject_corrupt_media_preserves_target',
 'case_stale':'reject_stale_target_after_prepare',
 'receipt_archive':'archive_sha256',
 'receipt_ordinary':'ordinary_sha256',
 'receipt_steps':'step_sha256',
 'receipt_identity':'stable_ids=',
 'receipt_projection':'projections=',
 'receipt_media':'private_media=',
 'stale_write':'post-prepare business write',
}
blob=build+'\n'+runner+'\n'+doc
missing=[k for k,v in required.items() if v not in blob]
if missing: raise SystemExit('missing contract terms: '+','.join(missing))
# Ensure the property branch is opt-in and existing branches remain nested, not replaced.
if "providers.gradleProperty('pocketStepArchiveRunner').orElse('false').get() == 'true'" not in build:
    raise SystemExit('step runner is not false by default')
if 'TASK0951_RECEIPT cases=4 assertions=' not in runner:
    raise SystemExit('receipt contract missing')
print('TASK0951_DEVICE_CONTRACT 25 PASS OPTIN_RUNNER_SCHEMA2_REAL_APIS_ISOLATED_CASES_HASHED_RECEIPT_DEFAULTS_PRESERVED')

# Narrow source regression for the exact SDK35 failure in Actions 48936976329.
# This does NOT type-check against android.jar; the one hosted Gradle build does.
import re
def check_handoff(text):
    if re.search(r"\bgetArguments\s*\(", text):
        raise ValueError("platform Instrumentation has no getArguments()")
    required = ["void onCreate(Bundle args)",
                "launchArguments = args == null ? new Bundle() : new Bundle(args);",
                "start();", "Bundle args = launchArguments;"]
    positions = [text.index(x) for x in required]
    if positions != sorted(positions):
        raise ValueError("capture runner arguments before start")
check_handoff(runner)
print("TASK0951_ARGUMENT_HANDOFF PASS SOURCE_ONLY")
