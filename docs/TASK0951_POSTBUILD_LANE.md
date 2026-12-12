# #09/#51 joined postbuild lane

This lane is bound to the joined source revision, not the pre-join baseline. The source identity is sealed at APK production: clean Git commit and tree, run ID, exact app/test paths, sizes, and SHA-256 values.

## Build once

There is no Gradle wrapper in this repository. The opt-in command is external Gradle 8.9, exactly once:

```sh
python3 tools/task0951_postbuild_lane.py build-once \
  --source "$PWD" --gradle-bin gradle --log build/task0951-gradle.log
```

The command runs both tasks exactly once and passes `-PpocketStepArchiveRunner=true` exactly once:

```text
gradle --no-daemon --stacktrace assembleDebug assembleDebugAndroidTest -PpocketStepArchiveRunner=true
```

Before running, existing APKs in `build/outputs/apk/debug` and `build/outputs/apk/androidTest/debug` cause a fail-closed result. After running, each root contains exactly one APK; arbitrary or stale inputs are never selected.

## Sealed pair and workers

```sh
python3 tools/task0951_postbuild_lane.py seal \
  --source "$PWD" \
  --app build/outputs/apk/debug/<the-only-apk>.apk \
  --test build/outputs/apk/androidTest/debug/<the-only-apk>.apk \
  --out task0951-evidence/sealed-pair.json
python3 tools/task0951_postbuild_lane.py run \
  --pair task0951-evidence/sealed-pair.json --out task0951-evidence \
  --serial26 "$API26_SERIAL" --serial34 "$API34_SERIAL"
```

API26 and API34 workers run concurrently and independently install/hash-check both sealed APK roles. Each invokes `ActivityStepArchiveDeviceTest` once. A failed worker never cancels its sibling; the final file verdict is PASS only if both workers pass all four cases. Promotion is never automatic and `release_ready=false`.

## Receipt contract

The runner receives the sealed source commit/tree and run ID as instrumentation arguments and prints one final receipt plus one line per case. The joined runner preserves later cases when an earlier case fails and reports `status=FAIL` rather than losing individual evidence.

Required IDs:

- `full_roundtrip_populated_schema2`
- `reject_missing_media_preserves_target`
- `reject_corrupt_media_preserves_target`
- `reject_stale_target_after_prepare`

The validator requires actual 64-hex SHA-256 values and positive byte lengths. The normal case must match independent expected archive/ordinary/step fixture bytes, target before/after bytes, media IDs/lengths, stable IDs, and legacy projections. Rejection cases must prove ordinary and step target hashes/lengths are unchanged. Stale restore must carry post-write target hashes/lengths. PASS markers and words such as `archive`, `oldsteps`, `CHANGED`, or `SWAPPED` are not accepted as evidence.

Host selftest uses real synthetic bytes and hashes through the same producer/parser/verdict path, but is labeled `SIMULATION` and never claims Android evidence.
