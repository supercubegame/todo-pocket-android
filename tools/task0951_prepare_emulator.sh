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
"$emulator" -version
