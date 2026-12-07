#!/usr/bin/env python3
"""Signed release APK gate for Pocket Todo v1.2 (standard library only).

  selftest   host controls; needs no key, network, device or Android SDK
  keystore   decode the secret keystore, open it, compare its certificate SHA-256 with the owner's value
  build      Gradle assembleRelease; retries only a dependency-resolution 429 while configuring
  apk        verify the exact built APK and write release-out/
  device     install and launch that exact APK on a fresh emulator (--api 26 or 34)

No command prints a secret. A failure names what was NOT verified; a failure is never a pass.
"""
import argparse
import base64
import binascii
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

PACKAGE = 'com.supercubegame.pockettodo.v12'
VERSION_CODE = 3
VERSION_NAME = '1.2'
MIN_SDK = 26
TARGET_SDK = 34
APP_LABEL = '口袋待办'
# Public value supplied by the owner: keytool SHA256 fingerprint of the NEW release key.
OWNER_FINGERPRINT = ('D6:F2:82:50:87:E9:0A:73:E4:46:A5:04:7E:F3:5E:19:'
                     '19:4C:C2:9A:A0:1D:08:D3:04:EE:22:64:9D:04:67:49')
APK_NAME = 'PocketTodo-v1.2.apk'
OUT = Path('release-out')
EVIDENCE = Path('device-evidence')
SECRET_NAMES = ('RELEASE_KEYSTORE_BASE64', 'RELEASE_STORE_PASSWORD', 'RELEASE_KEY_ALIAS', 'RELEASE_KEY_PASSWORD')
# Measured on this project's 320x640 CI emulator: real app screens are 37 to 68 KB, blank frames about 1.6 KB.
# The floor only catches an empty frame. It says nothing about layout quality.
MIN_SCREENSHOT_BYTES = 10000
SIG_BLOCK_MAGIC = b'APK Sig Block 42'
V2_ID = 0x7109871a
V3_ID = 0xf05368c0


class Gate(Exception):
    """A check failed. The message starts with a stable code, then an optional detail."""

    def __init__(self, code, detail=''):
        super().__init__(code + (' ' + detail if detail else ''))


def need(condition, code, detail=''):
    if not condition:
        raise Gate(code + (' ' + detail if detail else ''))


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def normalize_fingerprint(text):
    value = re.sub(r'[:\s]', '', text).lower()
    need(re.fullmatch(r'[0-9a-f]{64}', value), 'FINGERPRINT_SHAPE')
    return value


EXPECTED_CERT = normalize_fingerprint(OWNER_FINGERPRINT)


def summary(text):
    target = os.environ.get('GITHUB_STEP_SUMMARY')
    if target:
        with open(target, 'a', encoding='utf-8') as stream:
            stream.write(text + '\n')
    print(text, flush=True)


# ---------------------------------------------------------------- secrets

def secret_values(env):
    """Values worth scanning for in uploaded text. The alias is skipped: it can be a short ordinary word."""
    values = []
    for name in SECRET_NAMES:
        value = env.get(name, '')
        if name != 'RELEASE_KEY_ALIAS' and len(value) >= 8:
            values.append(value)
    return values


def assert_no_secrets(paths, values):
    for path in paths:
        data = Path(path).read_bytes()
        for value in values:
            need(value.encode('utf-8') not in data, 'SECRET_IN_OUTPUT', Path(path).name)


def decode_keystore(secret):
    kept = [line.strip() for line in secret.replace('\r', '').split('\n')
            if line.strip() and not line.strip().startswith('-----')]
    compact = re.sub(r'\s+', '', ''.join(kept))
    need(compact != '', 'KEYSTORE_SECRET_EMPTY')
    try:
        raw = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        raise Gate('KEYSTORE_SECRET_NOT_BASE64')
    need(len(raw) >= 256, 'KEYSTORE_TOO_SMALL')
    need(raw[:4] == b'\xfe\xed\xfe\xed' or raw[:1] == b'\x30', 'KEYSTORE_UNKNOWN_FORMAT')
    return raw


def keytool_fingerprint(text):
    found = re.findall(r'^\s*SHA256:\s*((?:[0-9A-Fa-f]{2}:){31}[0-9A-Fa-f]{2})\s*$', text, re.M)
    need(found, 'KEYTOOL_FINGERPRINT_MISSING')
    return normalize_fingerprint(found[0])


def check_secret_whitespace(env):
    """Gradle reads these three values raw, so a pasted trailing newline would break signing in a confusing way."""
    for name in ('RELEASE_STORE_PASSWORD', 'RELEASE_KEY_ALIAS', 'RELEASE_KEY_PASSWORD'):
        value = env.get(name, '')
        need(value == value.strip(), 'SECRET_HAS_SURROUNDING_WHITESPACE', name + ' (paste it again without a trailing newline or space)')


# ---------------------------------------------------------------- APK checks

def check_signature(text, expected):
    certs = re.findall(r'^Signer #(\d+) certificate SHA-256 digest: ([0-9a-f]{64})$', text, re.M)
    need(len(certs) == 1 and re.search(r'^Number of signers: 1$', text, re.M), 'APK_SIGNER_COUNT', str(len(certs)))
    schemes = dict(re.findall(r'^Verified using (v[0-9.]+) scheme \([^)]*\): (true|false)$', text, re.M))
    need(schemes.get('v2') == 'true' or schemes.get('v3') == 'true', 'APK_SCHEME_V2_V3_MISSING', repr(schemes))
    need(certs[0][1] == expected, 'APK_CERT_MISMATCH', 'expected %s got %s' % (expected, certs[0][1]))
    return certs[0][1], schemes


def check_badging(text):
    package = re.findall(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", text, re.M)
    need(len(package) == 1, 'APK_PACKAGE_LINE', str(len(package)))
    name, code, version = package[0]
    need(name == PACKAGE, 'APK_PACKAGE_NAME', name)
    need(int(code) == VERSION_CODE and version == VERSION_NAME, 'APK_VERSION', code + '/' + version)
    minimum = re.findall(r"^sdkVersion:'(\d+)'$", text, re.M)
    target = re.findall(r"^targetSdkVersion:'(\d+)'$", text, re.M)
    need(minimum == [str(MIN_SDK)] and target == [str(TARGET_SDK)], 'APK_SDK_RANGE', '%s/%s' % (minimum, target))
    need(not re.search(r'^application-debuggable\b', text, re.M), 'APK_DEBUGGABLE')
    labels = re.findall(r"^application-label:'([^']*)'$", text, re.M)
    need(labels == [APP_LABEL], 'APK_LABEL', repr(labels))
    activities = re.findall(r"^launchable-activity: name='([^']+)'", text, re.M)
    need(len(activities) == 1, 'APK_LAUNCHER_ACTIVITY', str(len(activities)))
    return dict(package=name, version_code=int(code), version_name=version, min_sdk=int(minimum[0]),
                target_sdk=int(target[0]), label=labels[0], launch_activity=activities[0])


def check_permissions(text):
    need('uses-permission' not in text, 'APK_UNEXPECTED_PERMISSION')


def lp(data):
    return struct.pack('<I', len(data)) + data


def read_lp(data, pos, end):
    need(pos + 4 <= end, 'SIGBLOCK_TRUNCATED')
    (size,) = struct.unpack_from('<I', data, pos)
    need(pos + 4 + size <= end, 'SIGBLOCK_TRUNCATED')
    return data[pos + 4:pos + 4 + size], pos + 4 + size


def apk_signing_certificates(path):
    """SHA-256 of each signer's own certificate from the APK signing block (v3 if present, else v2).
    Reads the file itself, independent of apksigner and of its printed text."""
    data = Path(path).read_bytes()
    eocd = data.rfind(b'PK\x05\x06')
    need(eocd >= 0 and eocd + 22 <= len(data), 'SIGBLOCK_NO_EOCD')
    (cd_offset,) = struct.unpack_from('<I', data, eocd + 16)
    need(24 <= cd_offset <= len(data) and data[cd_offset - 16:cd_offset] == SIG_BLOCK_MAGIC, 'SIGBLOCK_MISSING')
    (size,) = struct.unpack_from('<Q', data, cd_offset - 24)
    start = cd_offset - size - 8
    need(size >= 24 and start >= 0, 'SIGBLOCK_BOUNDS')
    (first,) = struct.unpack_from('<Q', data, start)
    need(first == size, 'SIGBLOCK_SIZE_FIELDS')
    pos, end = start + 8, cd_offset - 24
    pairs = {}
    while pos < end:
        need(pos + 12 <= end, 'SIGBLOCK_PAIR_TRUNCATED')
        (length,) = struct.unpack_from('<Q', data, pos)
        need(length >= 4 and pos + 8 + length <= end, 'SIGBLOCK_PAIR_BOUNDS')
        (ident,) = struct.unpack_from('<I', data, pos + 8)
        pairs[ident] = data[pos + 12:pos + 8 + length]
        pos += 8 + length
    need(pos == end, 'SIGBLOCK_PAIR_END')
    scheme = V3_ID if V3_ID in pairs else V2_ID
    need(scheme in pairs, 'SIGBLOCK_NO_V2_V3')
    value = pairs[scheme]
    signers, _ = read_lp(value, 0, len(value))
    found = []
    pos = 0
    while pos < len(signers):
        signer, pos = read_lp(signers, pos, len(signers))
        signed, _ = read_lp(signer, 0, len(signer))
        _digests, at = read_lp(signed, 0, len(signed))
        certs, _ = read_lp(signed, at, len(signed))
        cert, _ = read_lp(certs, 0, len(certs))
        found.append(sha256_hex(cert))
    return ('v3' if scheme == V3_ID else 'v2'), found


def synthetic_apk(certs, scheme_id=V2_ID, magic=SIG_BLOCK_MAGIC):
    """A tiny zip with a hand-built signing block. Only for controls; not installable."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        archive.writestr('a.txt', 'hello')
    raw = buf.getvalue()
    eocd = raw.rfind(b'PK\x05\x06')
    (cd_offset,) = struct.unpack_from('<I', raw, eocd + 16)
    signed = lp(b'') + lp(b''.join(lp(c) for c in certs)) + lp(b'')
    signer = lp(signed) + lp(b'') + lp(b'')
    value = lp(lp(signer))
    pair = struct.pack('<Q', 4 + len(value)) + struct.pack('<I', scheme_id) + value
    size = len(pair) + 8 + 16
    block = struct.pack('<Q', size) + pair + struct.pack('<Q', size) + magic
    new = raw[:cd_offset] + block + raw[cd_offset:]
    at = new.rfind(b'PK\x05\x06')
    return new[:at + 16] + struct.pack('<I', cd_offset + len(block)) + new[at + 20:]


# ---------------------------------------------------------------- device output checks

def check_install_output(text):
    need('Success' in text and 'Failure' not in text, 'INSTALL_FAILED', text.strip()[-200:].replace('\n', ' | '))


def parse_pm_path(text):
    paths = re.findall(r'^package:(/\S+\.apk)\s*$', text, re.M)
    need(len(paths) == 1, 'PM_PATH_AMBIGUOUS', str(len(paths)))
    return paths[0]


def check_package_dump(text):
    need(re.search(r'(?m)^\s*versionCode=%d\b' % VERSION_CODE, text) is not None, 'DUMPSYS_VERSION_CODE')
    need(re.search(r'(?m)^\s*versionName=%s\s*$' % re.escape(VERSION_NAME), text) is not None, 'DUMPSYS_VERSION_NAME')
    flag_lines = [line for line in text.splitlines() if re.match(r'\s*(?:pkgFlags|flags)=\[', line)]
    need(all('DEBUGGABLE' not in line for line in flag_lines), 'DUMPSYS_DEBUGGABLE')
    return len(flag_lines)


def check_start_output(text):
    need(re.search(r'(?m)^Status: ok\s*$', text) is not None, 'LAUNCH_STATUS_NOT_OK', text.strip()[-200:].replace('\n', ' | '))
    need(re.search(r'(?m)^(?:Error|Exception)\b', text) is None, 'LAUNCH_ERROR_LINE')


def find_resumed(text, package=PACKAGE):
    for line in text.splitlines():
        if 'ResumedActivity' in line and 'ActivityRecord{' in line and (' ' + package + '/') in line:
            return line.strip()
    return None


def check_no_crash(logcat, package=PACKAGE):
    escaped = re.escape(package) + r'(?![\w.])'
    need(re.search(r'FATAL EXCEPTION[^\n]*\n[^\n]*Process: ' + escaped, logcat) is None, 'APP_CRASHED')
    need(re.search(r'ANR in ' + escaped, logcat) is None, 'APP_ANR')


def check_screenshot(data):
    need(data[:8] == b'\x89PNG\r\n\x1a\n', 'SCREENSHOT_NOT_PNG')
    need(len(data) >= MIN_SCREENSHOT_BYTES, 'SCREENSHOT_LOOKS_BLANK', '%d bytes' % len(data))


# ---------------------------------------------------------------- Gradle build with a bounded dependency-429 retry

def rate_limited_configuration(text):
    # Same predicate as the proven debug build step: retry dependency configuration only.
    # Never replay a failed task, lint, or any device test.
    if text.count("* What went wrong:") != 1 or text.count("* Try:") != 1:
        return False
    if re.search(r"(?m)^> Task |^.*(?:error:|AssertionError|OutOfMemoryError)", text):
        return False
    body = text.split("* What went wrong:", 1)[1].split("* Try:", 1)[0]
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if not lines or not re.fullmatch(r"A problem occurred configuring root project '[^'\n]+'\.", lines[0]):
        return False
    url = r"https://(?:repo1\.maven\.org/maven2|repo\.maven\.apache\.org/maven2|plugins\.gradle\.org/m2)/[A-Za-z0-9_./+-]+"
    leaf = r"> Could not (?:GET|HEAD) '" + url + r"'\. Received status code 429 from server: Too Many Requests"
    containers = (
        r"> Could not resolve all (?:artifacts|files) for configuration ':classpath'\.",
        r"> Could not resolve [A-Za-z0-9_.+-]+:[A-Za-z0-9_.+-]+:[A-Za-z0-9_.+-]+\.",
        r"> Could not get resource '" + url + r"'\.",
        r"Required by:", r"project : > [A-Za-z0-9_.:+> -]+",
        r"> There are [1-9][0-9]* more failures with identical causes\.",
    )
    found = 0
    for line in lines[1:]:
        if re.fullmatch(leaf, line):
            found += 1
        elif not any(re.fullmatch(pattern, line) for pattern in containers):
            return False
    return found > 0 and re.search(r"(?m)^BUILD FAILED in .+$", text) is not None


def execute_build(command, invoke, pause, emit, allow_config_retry=True):
    attempts = []
    for number in range(1, 4):
        code, text = invoke(command, number)
        retryable = code != 0 and rate_limited_configuration(text)
        wait = (60, 180)[number - 1] if allow_config_retry and retryable and number < 3 else 0
        attempts.append({"attempt": number, "returncode": code,
                         "dependency_429_only": retryable, "retry_wait_seconds": wait})
        if code == 0 or not wait:
            emit(attempts)
            return code
        pause(wait)
    raise AssertionError("unreachable retry exit")


# ---------------------------------------------------------------- adb with bounded, recorded retries

def text_of(data):
    return data.decode('utf-8', errors='replace')


class Adb:
    """Every call is retried a few times and every attempt is recorded. API 26 has shown unexplained
    empty exit-255 replies on adb shell, so a retry here is a transport guard, not a hidden pass."""

    def __init__(self, adb, serial, runner=subprocess.run, sleep=time.sleep):
        self.adb, self.serial, self.runner, self.sleep = adb, serial, runner, sleep
        self.attempts = []

    def __call__(self, *args, timeout=30, tries=3):
        last = ''
        for number in range(1, tries + 1):
            try:
                done = self.runner([self.adb, '-s', self.serial] + [str(a) for a in args],
                                   capture_output=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                last = 'timeout after %ss' % timeout
                self.attempts.append({'args': [str(a) for a in args[:3]], 'attempt': number, 'result': last})
            else:
                self.attempts.append({'args': [str(a) for a in args[:3]], 'attempt': number, 'rc': done.returncode})
                if done.returncode == 0:
                    return done.stdout
                last = 'rc=%d stdout=%r stderr=%r' % (done.returncode, done.stdout[-120:], done.stderr[-120:])
            if number < tries:
                self.sleep(3)
        raise Gate('ADB_FAILED', ' '.join(str(a) for a in args[:3]) + ' ' + last)


def run_checked(args, timeout=60, capture=False, **kwargs):
    print('+ ' + ' '.join(map(str, args)), flush=True)
    return subprocess.run(list(map(str, args)), check=True, timeout=timeout, text=True,
                          stdout=subprocess.PIPE if capture else None, **kwargs)


def tool_text(command, code, timeout=60):
    try:
        done = subprocess.run([str(part) for part in command], capture_output=True, timeout=timeout)
    except (subprocess.TimeoutExpired, FileNotFoundError) as error:
        raise Gate(code + ' ' + type(error).__name__)
    out = text_of(done.stdout)
    need(done.returncode == 0, code, 'rc=%d %s' % (done.returncode, (out + text_of(done.stderr))[-400:].replace('\n', ' | ')))
    return out


# ---------------------------------------------------------------- commands

def cmd_keystore():
    missing = [name for name in SECRET_NAMES if not os.environ.get(name)]
    need(not missing, 'RELEASE_SECRET_MISSING',
         ', '.join(missing) + '. Nothing was built or signed (this is not a pass).')
    check_secret_whitespace(os.environ)
    path = Path(os.environ['POCKET_RELEASE_KEYSTORE'])
    need(path.parent.is_dir() and not path.exists(), 'KEYSTORE_PATH')
    raw = decode_keystore(os.environ['RELEASE_KEYSTORE_BASE64'])
    descriptor = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as stream:
        stream.write(raw)
    keytool = shutil.which('keytool')
    need(keytool, 'KEYTOOL_NOT_FOUND')
    # The alias and store password reach keytool through argv and the environment only; nothing is echoed.
    done = subprocess.run([keytool, '-list', '-v', '-keystore', str(path),
                           '-alias', os.environ['RELEASE_KEY_ALIAS'], '-storepass:env', 'RELEASE_STORE_PASSWORD'],
                          capture_output=True, timeout=90)
    combined = text_of(done.stdout) + text_of(done.stderr)
    if done.returncode != 0:
        if re.search(r'password was incorrect|Keystore was tampered|password too short', combined, re.I):
            code = 'KEYSTORE_PASSWORD_REJECTED'
        elif re.search(r'does not exist', combined, re.I):
            code = 'KEY_ALIAS_NOT_FOUND'
        else:
            code = 'KEYTOOL_FAILED'
        raise Gate(code + ' rc=%d' % done.returncode)
    out = text_of(done.stdout)
    need('PrivateKeyEntry' in out, 'KEY_ENTRY_NOT_PRIVATE')
    actual = keytool_fingerprint(out)
    need(actual == EXPECTED_CERT, 'KEYSTORE_FINGERPRINT_MISMATCH', 'expected %s got %s' % (EXPECTED_CERT, actual))
    summary('KEYSTORE_OK certificate sha256 %s matches the owner value; keystore bytes %d (key password is proven by the Gradle signing step)'
            % (actual, len(raw)))


def cmd_build():
    keystore = Path(os.environ.get('POCKET_RELEASE_KEYSTORE', ''))
    need(keystore.is_file(), 'KEYSTORE_FILE_MISSING', 'run the keystore step first')
    for name in ('RELEASE_STORE_PASSWORD', 'RELEASE_KEY_ALIAS', 'RELEASE_KEY_PASSWORD'):
        need(os.environ.get(name), 'RELEASE_SECRET_MISSING', name)
    need(os.environ.get('POCKET_STABLE_SIGNING') is None, 'PREVIEW_SIGNING_MODE_SET')
    log = Path('build.log')
    log.write_bytes(b'')
    command = ['gradle', '--no-daemon', '--console=plain', 'assembleRelease']

    def invoke(cmd, number):
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        with log.open('ab') as stream:
            stream.write(('\nBUILD_ATTEMPT %d\n' % number).encode() + done.stdout)
        shown = text_of(done.stdout)
        print(shown, flush=True)
        return done.returncode, shown

    records = []
    code = execute_build(command, invoke, time.sleep, records.extend)
    Path('build-attempts.json').write_text(json.dumps(
        {'scope': 'BUILD_CONFIGURATION_RETRY_NOT_DEVICE_RETRY', 'command': command,
         'commit': os.environ.get('GITHUB_SHA'), 'run_id': os.environ.get('GITHUB_RUN_ID'),
         'attempts': records}, indent=2) + '\n')
    assert_no_secrets([log, Path('build-attempts.json')], secret_values(os.environ))
    need(code == 0, 'GRADLE_ASSEMBLE_RELEASE_FAILED', 'rc=%d attempts=%d (see build.log)' % (code, len(records)))
    summary('BUILD_OK assembleRelease succeeded after %d attempt(s)' % len(records))


def second_witness(apk, expected=EXPECTED_CERT):
    """Read the signer certificate straight from the APK. Informational unless it disagrees."""
    try:
        scheme, found = apk_signing_certificates(apk)
    except Gate as unavailable:
        return {'status': 'UNAVAILABLE', 'detail': str(unavailable)}
    need(found == [expected], 'WITNESS2_CERT_MISMATCH', repr(found))
    return {'status': 'AGREES', 'scheme': scheme, 'certificates': found}


def cmd_apk():
    tools = Path(os.environ['ANDROID_HOME']) / 'build-tools' / '35.0.0'
    apks = sorted(Path('build/outputs/apk/release').glob('*.apk'))
    need(len(apks) == 1, 'RELEASE_APK_COUNT', str(len(apks)))
    source = apks[0]
    signature = tool_text([tools / 'apksigner', 'verify', '--verbose', '--print-certs', source], 'APKSIGNER_FAILED')
    badging = tool_text([tools / 'aapt', 'dump', 'badging', source], 'AAPT_BADGING_FAILED')
    permissions = tool_text([tools / 'aapt', 'dump', 'permissions', source], 'AAPT_PERMISSIONS_FAILED')
    digest, schemes = check_signature(signature, EXPECTED_CERT)
    identity = check_badging(badging)
    check_permissions(permissions)
    witness = second_witness(source)
    raw = source.read_bytes()
    sha = sha256_hex(raw)
    OUT.mkdir(exist_ok=False)
    shutil.copyfile(source, OUT / APK_NAME)
    need(sha256_hex((OUT / APK_NAME).read_bytes()) == sha, 'COPY_CHANGED_BYTES')
    (OUT / 'SHA256SUMS.txt').write_text('%s  %s\n' % (sha, APK_NAME))
    (OUT / 'signature.txt').write_text(signature, encoding='utf-8')
    (OUT / 'badging-and-permissions.txt').write_text(badging + '\n' + permissions, encoding='utf-8')
    tree = subprocess.run(['git', 'rev-parse', 'HEAD^{tree}'], capture_output=True, text=True)
    record = dict(identity, certificate_sha256=digest, expected_certificate_sha256=EXPECTED_CERT,
                  signature_schemes=schemes, second_witness=witness, apk=APK_NAME, apk_sha256=sha, apk_bytes=len(raw),
                  commit=os.environ.get('GITHUB_SHA'), ref=os.environ.get('GITHUB_REF'),
                  run_id=os.environ.get('GITHUB_RUN_ID'), run_attempt=os.environ.get('GITHUB_RUN_ATTEMPT'),
                  tree=tree.stdout.strip() if tree.returncode == 0 else None,
                  scope='SIGNED_RELEASE_BUILD_HOST_CHECKS_ONLY_DEVICE_INSTALL_IS_A_SEPARATE_JOB')
    (OUT / 'identity.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (OUT / 'COMMIT.txt').write_text('%s\n' % os.environ.get('GITHUB_SHA'))
    assert_no_secrets([p for p in OUT.iterdir() if p.suffix in ('.txt', '.json')], secret_values(os.environ))
    summary('APK_VERIFIED %s sha256 %s (%d bytes); signer certificate %s equals the owner value; package %s, version %s (%d), '
            'not debuggable, no permissions, label %s; second witness: %s'
            % (APK_NAME, sha, len(raw), digest, PACKAGE, VERSION_NAME, VERSION_CODE, APP_LABEL, witness['status']))


def wait_for_package_service(adb):
    for _ in range(12):
        try:
            if 'package:' in text_of(adb('shell', 'pm', 'path', 'android', tries=1, timeout=20)):
                return
        except Gate:
            pass
        time.sleep(5)
    raise Gate('PACKAGE_SERVICE_NOT_READY')


def cmd_device(api, apk_path, identity_path):
    need(api in (26, 34), 'API_UNSUPPORTED', str(api))
    need(os.environ.get('GITHUB_ACTIONS') == 'true', 'DISPOSABLE_RUNNER_ONLY')
    apk = Path(apk_path)
    identity = json.loads(Path(identity_path).read_text(encoding='utf-8'))
    raw = apk.read_bytes()
    digest = sha256_hex(raw)
    need(digest == identity['apk_sha256'] and len(raw) == identity['apk_bytes'], 'APK_NOT_THE_VERIFIED_BYTES')
    need(identity['package'] == PACKAGE and identity['certificate_sha256'] == EXPECTED_CERT, 'IDENTITY_FILE_MISMATCH')
    sums = (apk.parent / 'SHA256SUMS.txt').read_text(encoding='utf-8').split()
    need(sums == [digest, apk.name], 'SHA256SUMS_MISMATCH')
    serial = 'emulator-5554'
    sdk = Path(os.environ['ANDROID_HOME'])
    base = Path(os.environ['RUNNER_TEMP']) / ('pocket-release-avd-%s-%d' % (os.environ['GITHUB_RUN_ID'], api))
    avd_home = base / 'avd'
    base.mkdir(parents=True, exist_ok=False)
    avd_home.mkdir()
    for key, value in (('ANDROID_USER_HOME', base), ('ANDROID_EMULATOR_HOME', base), ('ANDROID_AVD_HOME', avd_home)):
        os.environ[key] = str(value)
    tools = sdk / 'cmdline-tools/latest/bin'
    emulator = sdk / 'emulator/emulator'
    adb_path = sdk / 'platform-tools/adb'
    os.environ['PATH'] = str(adb_path.parent) + os.pathsep + os.environ['PATH']
    EVIDENCE.mkdir(exist_ok=False)
    result = {'api': api, 'ok': False, 'apk_sha256': digest, 'package': PACKAGE}
    run_checked(['sudo', 'chmod', '666', '/dev/kvm'])
    image = 'system-images;android-%d;google_apis;x86_64' % api
    run_checked([tools / 'sdkmanager', 'emulator', image], timeout=360)
    name = 'pocket-release-ci'
    avd = avd_home / (name + '.avd')
    run_checked([tools / 'avdmanager', 'create', 'avd', '--name', name, '--path', avd, '--package', image],
                input='no\n', timeout=90)
    need((avd / 'config.ini').is_file(), 'AVD_NOT_CREATED')
    (avd_home / (name + '.ini')).write_text('avd.ini.encoding=UTF-8\npath=%s\ntarget=android-%d\n' % (avd, api))
    listed = run_checked([emulator, '-list-avds'], capture=True).stdout.splitlines()
    need(name in listed, 'AVD_NOT_DISCOVERED', repr(listed))
    log = open(str(EVIDENCE / 'emulator.log'), 'w')
    proc = subprocess.Popen([str(emulator), '-avd', name, '-port', '5554', '-no-window', '-no-metrics',
                             '-no-audio', '-no-boot-anim', '-no-snapshot', '-gpu', 'swiftshader_indirect',
                             '-memory', '2048', '-camera-back', 'none', '-camera-front', 'none'],
                            stdout=log, stderr=subprocess.STDOUT)
    adb = Adb(str(adb_path), serial)
    try:
        deadline = time.monotonic() + 240
        last = 'no probe yet'
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                log.flush()
                raise Gate('EMULATOR_EXITED_BEFORE_BOOT', Path(EVIDENCE / 'emulator.log').read_text()[-1500:])
            try:
                probe = subprocess.run([str(adb_path), '-s', serial, 'shell', 'getprop', 'sys.boot_completed'],
                                       capture_output=True, text=True, timeout=min(10, max(0.1, deadline - time.monotonic())))
                last = 'rc=%d stdout=%s stderr=%s' % (probe.returncode, probe.stdout.strip(), probe.stderr[-300:])
                if probe.returncode == 0 and probe.stdout.strip() == '1':
                    break
            except subprocess.TimeoutExpired:
                last = 'boot probe timed out; emulator alive=%s' % (proc.poll() is None)
                print('BOOT_RETRY', last, flush=True)
            time.sleep(min(2, max(0, deadline - time.monotonic())))
        else:
            raise Gate('EMULATOR_BOOT_TIMEOUT', last)
        props = {key: text_of(adb('shell', 'getprop', key)).strip()
                 for key in ('ro.kernel.qemu', 'ro.build.version.sdk', 'ro.product.cpu.abi')}
        result['properties'] = props
        need(props['ro.kernel.qemu'] == '1' and props['ro.build.version.sdk'] == str(api), 'NOT_THE_MATRIX_EMULATOR', repr(props))
        wait_for_package_service(adb)
        check_install_output(text_of(adb('install', '-r', str(apk), timeout=240, tries=2)))
        installed_path = parse_pm_path(text_of(adb('shell', 'pm', 'path', PACKAGE)))
        installed = adb('exec-out', 'cat', installed_path, timeout=120)
        result['installed_sha256'] = sha256_hex(installed)
        need(result['installed_sha256'] == digest, 'INSTALLED_APK_NOT_EXACT')
        dump = text_of(adb('shell', 'dumpsys', 'package', PACKAGE, timeout=60))
        (EVIDENCE / 'package-dump.txt').write_text(dump, encoding='utf-8')
        result['flag_lines_seen'] = check_package_dump(dump)
        started = text_of(adb('shell', 'am', 'start', '-W', '-n', PACKAGE + '/' + identity['launch_activity'], timeout=90))
        (EVIDENCE / 'launch.txt').write_text(started, encoding='utf-8')
        check_start_output(started)
        resumed = None
        limit = time.monotonic() + 30
        while time.monotonic() < limit:
            resumed = find_resumed(text_of(adb('shell', 'dumpsys', 'activity', 'activities', timeout=60)))
            if resumed:
                break
            time.sleep(2)
        need(resumed, 'APP_NOT_RESUMED')
        result['resumed'] = resumed
        time.sleep(3)
        shot = adb('exec-out', 'screencap', '-p', timeout=60)
        (EVIDENCE / 'screenshot.png').write_bytes(shot)
        check_screenshot(shot)
        result['screenshot_bytes'] = len(shot)
        logcat = text_of(adb('logcat', '-d', timeout=90))
        (EVIDENCE / 'logcat-tail.txt').write_text(logcat[-300000:], encoding='utf-8')
        check_no_crash(logcat)
        result['ok'] = True
        summary('DEVICE_RELEASE_OK api=%d installed the exact APK %s, launched %s, resumed, no crash or ANR in logcat, screenshot %d bytes'
                % (api, digest, identity['launch_activity'], len(shot)))
    except Gate as failure:
        result['failure'] = str(failure)
        raise
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        log.close()
        result['adb_attempts'] = adb.attempts
        (EVIDENCE / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print('EMULATOR_PROCESS_EXITED', proc.returncode, flush=True)


# ---------------------------------------------------------------- host controls

SIGNATURE_SAMPLE = """Verifies
Verified using v1 scheme (JAR signing): false
Verified using v2 scheme (APK Signature Scheme v2): true
Verified using v3 scheme (APK Signature Scheme v3): false
Verified using v3.1 scheme (APK Signature Scheme v3.1): false
Verified using v4 scheme (APK Signature Scheme v4): false
Verified for SourceStamp: false
Number of signers: 1
Signer #1 certificate DN: CN=Pocket Todo
Signer #1 certificate SHA-256 digest: @DIGEST@
Signer #1 certificate SHA-1 digest: 4b07f4c5dae206e381d925d299acf810e0e0bfa6
Signer #1 certificate MD5 digest: 89047fb6b8acbda7b49ff7b4a895489e
Signer #1 key algorithm: RSA
Signer #1 key size (bits): 4096
Signer #1 public key SHA-256 digest: 3108a61f569ed1a973aa17a2081f878794d061b6256e837aa3dab721f61734f1
Signer #1 public key SHA-1 digest: 2da21ead9517d2c694cc53f59448fee1c0a737f8
Signer #1 public key MD5 digest: 3f2e604ff42836afad6ccb6b1bd50838
"""

BADGING_SAMPLE = """package: name='com.supercubegame.pockettodo.v12' versionCode='3' versionName='1.2' platformBuildVersionName='15' platformBuildVersionCode='35' compileSdkVersion='35' compileSdkVersionCodename='15'
sdkVersion:'26'
targetSdkVersion:'34'
application-label:'口袋待办'
application-icon-160:'res/drawable/ic_launcher.xml'
application: label='口袋待办' icon='res/drawable/ic_launcher.xml'
launchable-activity: name='com.supercubegame.pockettodo.MainActivity'  label='' icon=''
feature-group: label=''
  uses-feature: name='android.hardware.faketouch'
  uses-implied-feature: name='android.hardware.faketouch' reason='default feature for all apps'
main
other-activities
supports-screens: 'small' 'normal' 'large' 'xlarge'
supports-any-density: 'true'
locales: '--_--'
densities: '160'
"""

KEYTOOL_SAMPLE = """Alias name: sample-alias
Creation date: Dec 7, 2026
Entry type: PrivateKeyEntry
Certificate chain length: 1
Certificate[1]:
Owner: CN=Pocket Todo, O=supercubegame, C=CN
Issuer: CN=Pocket Todo, O=supercubegame, C=CN
Serial number: 6f1c2d3e
Certificate fingerprints:
\t SHA1: 11:22:33:44:55:66:77:88:99:AA:BB:CC:DD:EE:FF:00:11:22:33:44
\t SHA256: @FP@
Signature algorithm name: SHA384withRSA
"""

PACKAGE_DUMP_SAMPLE = """Packages:
  Package [com.supercubegame.pockettodo.v12] (a1b2c3d):
    userId=10089
    versionCode=3 minSdk=26 targetSdk=34
    versionName=1.2
    splits=[base]
    apkSigningVersion=2
    @FLAGS@
"""

START_SAMPLE_OK = """Starting: Intent { cmp=com.supercubegame.pockettodo.v12/com.supercubegame.pockettodo.MainActivity }
Status: ok
Activity: com.supercubegame.pockettodo.v12/com.supercubegame.pockettodo.MainActivity
ThisTime: 812
TotalTime: 812
WaitTime: 830
Complete
"""

GOOD_429 = """FAILURE: Build failed with an exception.
* What went wrong:
A problem occurred configuring root project 'fixture'.
> Could not resolve all artifacts for configuration ':classpath'.
   > Could not resolve org.example:example:1.0.
     Required by:
         project : > org.example:plugin:1.0
      > Could not get resource 'https://repo.maven.apache.org/maven2/org/example/example/1.0/example-1.0.pom'.
         > Could not GET 'https://repo.maven.apache.org/maven2/org/example/example/1.0/example-1.0.pom'. Received status code 429 from server: Too Many Requests
* Try:
> Run with --stacktrace option to get the stack trace.
BUILD FAILED in 2m 18s
"""


def selftest():
    counts = {'positive': 0, 'negative': 0}

    def ok(function, *args):
        function(*args)
        counts['positive'] += 1

    def bad(function, *args):
        try:
            function(*args)
        except Gate:
            counts['negative'] += 1
        else:
            raise AssertionError('control survived: %s' % function.__name__)

    def mutate(text, old, new):
        assert old in text, 'mutation did not apply: ' + old
        return text.replace(old, new, 1)

    # failure messages read as 'CODE detail'
    assert str(Gate('ADB_FAILED', 'shell echo rc=255')) == 'ADB_FAILED shell echo rc=255' and str(Gate('X')) == 'X'
    counts['positive'] += 1

    # owner fingerprint
    assert EXPECTED_CERT == 'd6f2825087e90a73e446a5047ef35e19194cc29aa01d08d304ee22649d046749'
    ok(normalize_fingerprint, OWNER_FINGERPRINT)
    for broken in ('D6:F2', 'zz' * 32, '00' * 31, '00' * 33):
        bad(normalize_fingerprint, broken)

    # keystore secret decoding
    blob = b'\x30' + bytes(range(256))
    plain = base64.b64encode(blob).decode()
    wrapped = '\n'.join(plain[i:i + 64] for i in range(0, len(plain), 64))
    pem = '-----BEGIN KEYSTORE-----\r\n' + wrapped.replace('\n', '\r\n') + '\r\n-----END KEYSTORE-----\r\n'
    for variant in (plain, wrapped, pem):
        assert decode_keystore(variant) == blob
        counts['positive'] += 1
    jks = base64.b64encode(b'\xfe\xed\xfe\xed' + bytes(300)).decode()
    ok(decode_keystore, jks)
    for broken in ('', '!!!not base64!!!', base64.b64encode(b'\x30' * 10).decode(),
                   base64.b64encode(b'\x99' + bytes(300)).decode()):
        bad(decode_keystore, broken)

    # keytool output
    sample = KEYTOOL_SAMPLE.replace('@FP@', OWNER_FINGERPRINT)
    assert keytool_fingerprint(sample) == EXPECTED_CERT
    counts['positive'] += 1
    bad(keytool_fingerprint, mutate(sample, 'SHA256:', 'SHA512:'))
    bad(keytool_fingerprint, mutate(sample, OWNER_FINGERPRINT, OWNER_FINGERPRINT[:-3]))

    # apksigner output
    good_sig = SIGNATURE_SAMPLE.replace('@DIGEST@', EXPECTED_CERT)
    ok(check_signature, good_sig, EXPECTED_CERT)
    bad(check_signature, good_sig, '0' * 64)
    bad(check_signature, mutate(good_sig, EXPECTED_CERT, '1' * 64), EXPECTED_CERT)
    bad(check_signature, mutate(good_sig, 'Number of signers: 1', 'Number of signers: 2'), EXPECTED_CERT)
    bad(check_signature, good_sig + 'Signer #2 certificate SHA-256 digest: ' + '2' * 64 + '\n', EXPECTED_CERT)
    bad(check_signature, mutate(good_sig, '(APK Signature Scheme v2): true', '(APK Signature Scheme v2): false'), EXPECTED_CERT)

    # aapt output
    ok(check_badging, BADGING_SAMPLE)
    for old, new in (("name='com.supercubegame.pockettodo.v12'", "name='com.supercubegame.pockettodo.v12.preview'"),
                     ("versionCode='3'", "versionCode='2'"), ("versionName='1.2'", "versionName='1.1'"),
                     ("sdkVersion:'26'", "sdkVersion:'24'"), ("targetSdkVersion:'34'", "targetSdkVersion:'35'"),
                     ("application-label:'口袋待办'", "application-label:'口袋待办·预览'"),
                     ("application: label=", "application-debuggable\napplication: label="),
                     ("launchable-activity: name='com.supercubegame.pockettodo.MainActivity'  label='' icon=''\n", '')):
        bad(check_badging, mutate(BADGING_SAMPLE, old, new))
    bad(check_badging, BADGING_SAMPLE + BADGING_SAMPLE.splitlines()[0] + '\n')
    ok(check_permissions, 'package: ' + PACKAGE + '\n')
    bad(check_permissions, "package: x\nuses-permission: name='android.permission.INTERNET'\n")
    bad(check_permissions, "package: x\nuses-permission-sdk-23: name='android.permission.READ_EXTERNAL_STORAGE'\n")

    # APK signing block reader (independent of apksigner)
    cert = b'certificate-one'
    cert_sha = sha256_hex(cert)
    with tempfile.TemporaryDirectory() as tmp:
        def write(name, data):
            path = Path(tmp) / name
            path.write_bytes(data)
            return path
        v2 = write('v2.apk', synthetic_apk([cert]))
        v3 = write('v3.apk', synthetic_apk([cert], scheme_id=V3_ID))
        assert apk_signing_certificates(v2) == ('v2', [cert_sha]) and apk_signing_certificates(v3) == ('v3', [cert_sha])
        counts['positive'] += 2
        assert second_witness(v2, cert_sha) == {'status': 'AGREES', 'scheme': 'v2', 'certificates': [cert_sha]}
        counts['positive'] += 1
        assert second_witness(write('nosig.apk', zipfile_bytes()))['status'] == 'UNAVAILABLE'
        counts['positive'] += 1
        bad(second_witness, v2, EXPECTED_CERT)
        bad(apk_signing_certificates, write('magic.apk', synthetic_apk([cert], magic=b'APK Sig Block 43')))
        bad(apk_signing_certificates, write('plain.apk', zipfile_bytes()))
        bad(apk_signing_certificates, write('junk.apk', b'not an apk at all' * 5))
        pristine = synthetic_apk([cert])
        eocd_at = pristine.rfind(b'PK\x05\x06')
        cd_at = struct.unpack_from('<I', pristine, eocd_at + 16)[0]
        size_at = struct.unpack_from('<Q', pristine, cd_at - 24)[0]
        for label, offset, xor in (('trailing-size', cd_at - 24, 0x01), ('first-size', cd_at - size_at - 8, 0x01),
                                   ('pair-length', cd_at - size_at, 0x7f), ('pair-length-huge', cd_at - size_at + 7, 0x01),
                                   ('eocd-offset', eocd_at + 16, 0x05)):
            broken = bytearray(pristine)
            broken[offset] ^= xor
            assert bytes(broken) != pristine
            bad(apk_signing_certificates, write(label + '.apk', bytes(broken)))
        other = write('other.apk', synthetic_apk([b'some other certificate']))
        assert apk_signing_certificates(other)[1] == [sha256_hex(b'some other certificate')]
        counts['positive'] += 1
        bad(second_witness, other)

    # Gradle dependency 429 handling (same predicate and retry shape as the proven debug build)
    assert rate_limited_configuration(GOOD_429)
    counts['positive'] += 1
    variants = ['', GOOD_429.replace('429', '403'), GOOD_429.replace('429', '500'),
                GOOD_429.replace('repo.maven.apache.org', 'untrusted.example'),
                GOOD_429.replace("A problem occurred configuring root project 'fixture'.", "Execution failed for task ':compileReleaseJavaWithJavac'."),
                GOOD_429 + '> Task :compileReleaseJavaWithJavac FAILED\n', GOOD_429 + 'error: cannot find symbol\n',
                GOOD_429 + 'AssertionError\n', GOOD_429.replace('* What went wrong:', 'missing section'),
                GOOD_429.replace('* Try:', 'missing boundary'), GOOD_429.replace('BUILD FAILED', 'BUILD SUCCESSFUL'),
                GOOD_429.replace('   > Could not resolve org.example:example:1.0.',
                                 '   > Could not resolve org.example:example:1.0.\n      > Permission denied'),
                GOOD_429 + GOOD_429]
    for variant in variants:
        assert variant != GOOD_429 and not rate_limited_configuration(variant)
        counts['negative'] += 1
    cases = [([(0, 'BUILD SUCCESSFUL')], 0, []), ([(1, GOOD_429), (0, 'BUILD SUCCESSFUL')], 0, [60]),
             ([(1, GOOD_429)] * 3, 1, [60, 180]), ([(7, 'compile error')], 7, []),
             ([(1, GOOD_429), (9, 'compile error')], 9, [60])] + [([(2, variant)], 2, []) for variant in variants]
    for answers, expected, waits in cases:
        calls, sleeps, receipts = [], [], []

        def invoke(command, number, answers=answers, calls=calls):
            assert command == ['gradle', 'assembleRelease'] and number == len(calls) + 1
            calls.append(number)
            return answers[number - 1]
        assert execute_build(['gradle', 'assembleRelease'], invoke, sleeps.append, receipts.extend) == expected
        assert len(calls) == len(answers) and sleeps == waits
        assert [row['returncode'] for row in receipts] == [row[0] for row in answers]
        counts['positive'] += 1

    # adb transport guard
    class Done:
        def __init__(self, code, out=b'', err=b''):
            self.returncode, self.stdout, self.stderr = code, out, err

    def scripted(answers):
        queue = list(answers)

        def runner(command, **kwargs):
            item = queue.pop(0)
            if item == 'timeout':
                raise subprocess.TimeoutExpired(command, kwargs.get('timeout'))
            return item
        return runner
    pauses = []
    guard = Adb('adb', 'emulator-5554', scripted([Done(255), Done(255), Done(0, b'fine')]), pauses.append)
    assert guard('shell', 'echo') == b'fine' and pauses == [3, 3] and len(guard.attempts) == 3
    counts['positive'] += 1
    guard = Adb('adb', 'emulator-5554', scripted(['timeout', Done(0, b'late')]), lambda seconds: None)
    assert guard('shell', 'echo') == b'late'
    counts['positive'] += 1
    for answers in ([Done(255)] * 3, ['timeout'] * 3):
        guard = Adb('adb', 'emulator-5554', scripted(answers), lambda seconds: None)
        bad(guard, 'shell', 'echo')
    guard = Adb('adb', 'emulator-5554', scripted([Done(1)]), lambda seconds: pauses.append('slept'))
    try:
        guard('shell', 'x', tries=1)
    except Gate:
        counts['negative'] += 1
    assert 'slept' not in pauses

    # device output checks
    ok(check_install_output, 'Performing Streamed Install\nSuccess\n')
    bad(check_install_output, 'Performing Streamed Install\nFailure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]\n')
    bad(check_install_output, 'Success\nFailure [INSTALL_FAILED_VERIFICATION_FAILURE]\n')
    bad(check_install_output, '')
    assert parse_pm_path('package:/data/app/~~abc==/com.supercubegame.pockettodo.v12-xyz==/base.apk\n').endswith('base.apk')
    counts['positive'] += 1
    bad(parse_pm_path, '')
    bad(parse_pm_path, 'package:/a/base.apk\npackage:/b/split.apk\n')
    for flags in ('flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ]', 'pkgFlags=[ HAS_CODE ALLOW_CLEAR_USER_DATA ]'):
        ok(check_package_dump, PACKAGE_DUMP_SAMPLE.replace('@FLAGS@', flags))
    bad(check_package_dump, PACKAGE_DUMP_SAMPLE.replace('@FLAGS@', 'flags=[ DEBUGGABLE HAS_CODE ]'))
    bad(check_package_dump, PACKAGE_DUMP_SAMPLE.replace('@FLAGS@', 'flags=[ HAS_CODE ]').replace('versionName=1.2', 'versionName=1.1'))
    bad(check_package_dump, PACKAGE_DUMP_SAMPLE.replace('@FLAGS@', 'flags=[ HAS_CODE ]').replace('versionCode=3', 'versionCode=2'))
    ok(check_start_output, START_SAMPLE_OK)
    bad(check_start_output, 'Starting: Intent { cmp=x }\nError type 3\nError: Activity class {x} does not exist.\n')
    bad(check_start_output, mutate(START_SAMPLE_OK, 'Status: ok', 'Status: timeout'))
    activity = PACKAGE + '/com.supercubegame.pockettodo.MainActivity'
    for line in ('  mResumedActivity: ActivityRecord{1fa6c3e u0 %s t12}' % activity,
                 '  ResumedActivity: ActivityRecord{2b7d u0 %s t5}' % activity,
                 '  topResumedActivity=ActivityRecord{2b7d u0 %s t5}' % activity):
        assert find_resumed('header\n' + line + '\nfooter') is not None
        counts['positive'] += 1
    for line in ('  mResumedActivity: ActivityRecord{1 u0 com.google.android.apps.nexuslauncher/.NexusLauncherActivity t2}',
                 '  mResumedActivity: ActivityRecord{1 u0 %s.preview/com.supercubegame.pockettodo.MainActivity t2}' % PACKAGE,
                 '  mFocusedActivity: ActivityRecord{1 u0 %s t2}' % activity, ''):
        assert find_resumed(line) is None
        counts['negative'] += 1
    crash = ('12-07 10:00:00.000  1234  1234 E AndroidRuntime: FATAL EXCEPTION: main\n'
             '12-07 10:00:00.000  1234  1234 E AndroidRuntime: Process: %s, PID: 1234\n')
    ok(check_no_crash, crash % 'com.google.android.gms')
    ok(check_no_crash, crash % (PACKAGE + '.preview'))
    ok(check_no_crash, 'I ActivityManager: Start proc 1234:%s/u0a89 for activity\n' % PACKAGE)
    bad(check_no_crash, crash % PACKAGE)
    bad(check_no_crash, 'E ActivityManager: ANR in %s (%s)\n' % (PACKAGE, activity))
    ok(check_screenshot, b'\x89PNG\r\n\x1a\n' + b'x' * 20000)
    bad(check_screenshot, b'GIF89a' + b'x' * 20000)
    bad(check_screenshot, b'\x89PNG\r\n\x1a\n' + b'x' * 1600)

    # pasted secrets must not carry stray whitespace
    clean_env = {'RELEASE_STORE_PASSWORD': 'abc', 'RELEASE_KEY_ALIAS': 'k', 'RELEASE_KEY_PASSWORD': 'abc'}
    ok(check_secret_whitespace, clean_env)
    for name in ('RELEASE_STORE_PASSWORD', 'RELEASE_KEY_ALIAS', 'RELEASE_KEY_PASSWORD'):
        for stray in ('\n', ' ', '\r\n'):
            bad(check_secret_whitespace, dict(clean_env, **{name: clean_env[name] + stray}))
        bad(check_secret_whitespace, dict(clean_env, **{name: ' ' + clean_env[name]}))

    # secrets never reach uploaded text
    sentinel = 'SENT' + 'INEL-' + str(os.getpid()) + '-' + 'z' * 8
    with tempfile.TemporaryDirectory() as tmp:
        dirty, clean = Path(tmp) / 'dirty.log', Path(tmp) / 'clean.log'
        dirty.write_text('before ' + sentinel + ' after')
        clean.write_text('nothing to see')
        ok(assert_no_secrets, [clean], [sentinel])
        bad(assert_no_secrets, [dirty], [sentinel])
    values = secret_values({'RELEASE_KEYSTORE_BASE64': 'A' * 20, 'RELEASE_STORE_PASSWORD': 'short',
                            'RELEASE_KEY_ALIAS': 'release-alias-long', 'RELEASE_KEY_PASSWORD': 'long-enough-password'})
    assert values == ['A' * 20, 'long-enough-password']
    counts['positive'] += 1

    print('RELEASE_CHECK_SELFTEST positive=%d negative=%d HOST_ONLY_NOT_GRADLE_NOT_DEVICE'
          % (counts['positive'], counts['negative']), flush=True)


def zipfile_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        archive.writestr('a.txt', 'hello')
    return buf.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('selftest', 'keystore', 'build', 'apk'):
        commands.add_parser(name)
    device = commands.add_parser('device')
    device.add_argument('--api', type=int, required=True)
    device.add_argument('--apk', required=True)
    device.add_argument('--identity', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'selftest':
            selftest()
        elif args.command == 'keystore':
            cmd_keystore()
        elif args.command == 'build':
            cmd_build()
        elif args.command == 'apk':
            cmd_apk()
        else:
            cmd_device(args.api, args.apk, args.identity)
    except Gate as failure:
        summary('RELEASE_GATE_FAIL ' + str(failure))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
