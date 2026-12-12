#!/usr/bin/env bash
# Prepare the same SDK binary used for the subsequent acceleration probe. No APK build.
set -euo pipefail
sdk=${ANDROID_HOME:?missing ANDROID_HOME}; emulator="$sdk/emulator/emulator"
if [[ ! -x "$emulator" ]]; then
  manager="$sdk/cmdline-tools/latest/bin/sdkmanager"
  if [[ ! -x "$manager" ]]; then manager=$(command -v sdkmanager) || { echo 'SDK manager unavailable' >&2; exit 1; }; fi
  "$manager" --sdk_root="$sdk" --install emulator </dev/null
fi
[[ -x "$emulator" ]] || { echo "Missing executable after SDK setup: $emulator" >&2; exit 1; }
printf 'Executable: %s\n' "$emulator"
# Inspect the SDK QEMU binary, not just its launcher. Standalone ldd can
# differ from the launcher's bundled-library search; its list is diagnostic.
qemu="$sdk/emulator/qemu/linux-x86_64/qemu-system-x86_64"
if [[ -f "$qemu" ]]; then
  printf 'QEMU loader diagnostic: %s\n' "$qemu"
  libs="$sdk/emulator/lib64:$sdk/emulator/lib64/qt/lib"
  LC_ALL=C LD_LIBRARY_PATH="$libs${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" ldd "$qemu" || echo 'ldd failed; see actual launcher result below' >&2
fi
# Preserve the original exit code. This invocation, rather than ldd alone,
# determines whether the workflow can proceed to the separate KVM probe.
"$emulator" -version
