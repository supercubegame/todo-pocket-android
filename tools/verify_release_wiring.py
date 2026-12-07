#!/usr/bin/env python3
"""Host-only wiring checks for the signed release build. Not Gradle, not a device, not GitHub.

Positive checks on the workflow, build.gradle, the release manifest overlay and tools/release_check.py,
then mutants of each: every mutant must be rejected by the same checker that accepts the real file.
"""
import ast
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OWNER = 'D6:F2:82:50:87:E9:0A:73:E4:46:A5:04:7E:F3:5E:19:19:4C:C2:9A:A0:1D:08:D3:04:EE:22:64:9D:04:67:49'
PINS = {'actions/checkout': '11bd71901bbe5b1630ceea73d27597364c9af683',
        'actions/upload-artifact': 'ea165f8d65b6e75b540449e92b4886f43607fa02',
        'actions/download-artifact': 'd3f86a106a0bac45b974a628896c90dbdf5c8093'}
SECRETS = {'RELEASE_KEYSTORE_BASE64', 'RELEASE_STORE_PASSWORD', 'RELEASE_KEY_ALIAS', 'RELEASE_KEY_PASSWORD'}
COMMANDS = ['selftest', 'keystore', 'build', 'apk']
DEVICE_COMMAND = ('python3 tools/release_check.py device --api "${{ matrix.api }}" '
                  '--apk release-in/PocketTodo-v1.2.apk --identity release-in/identity.json')


def strip_groovy(text):
    return '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('//'))


def check_workflow(text):
    doc = yaml.safe_load(text)
    on = doc.get(True, doc.get('on'))
    assert on == {'push': {'branches': ['release/**'], 'paths': ['.github/release-run.txt']},
                  'workflow_dispatch': None}, 'triggers: only the trigger file on release/** or manual dispatch'
    assert doc['permissions'] == {'contents': 'read'}, 'read-only token'
    assert list(doc['jobs']) == ['build', 'device']
    for job in doc['jobs'].values():
        assert 'permissions' not in job
        assert job['if'] == "github.repository == 'supercubegame/todo-pocket-android'", 'repository guard'
        assert 'runner' not in json.dumps(job.get('env', {})), 'runner context is not available in job-level env'
    build, device = doc['jobs']['build'], doc['jobs']['device']
    assert device['needs'] == 'build'
    assert device['strategy'] == {'fail-fast': False, 'matrix': {'api': [26, 34]}}
    for job in (build, device):
        for step in job['steps']:
            if 'uses' in step:
                action, _, pin = step['uses'].partition('@')
                assert PINS.get(action) == pin, 'unpinned or unknown action: ' + step['uses']
    assert set(re.findall(r'secrets\.([A-Z0-9_]+)', text)) == SECRETS, 'exactly the four release secrets'
    dev_text = yaml.safe_dump(device)
    assert 'secrets' not in dev_text and 'RELEASE_' not in dev_text, 'device job never sees key material'
    for needle in ('gh release', 'create-release', 'softprops', 'contents: write', '.jks"', 'pull_request'):
        assert needle not in text.replace('rm -f "$RUNNER_TEMP/pocket-release.jks"', ''), 'forbidden: ' + needle
    assert not re.search(r'\bset\s+-[a-zA-Z]*x|xtrace', text), 'shell tracing could print secrets'
    steps = build['steps']
    runs = [s.get('run', '') for s in steps]

    def index_of(command):
        hits = [i for i, run in enumerate(runs) if run.strip() == 'python3 tools/release_check.py ' + command]
        assert len(hits) == 1, 'step for ' + command
        return hits[0]
    order = [index_of(command) for command in COMMANDS]
    assert order == sorted(order), 'selftest, keystore, build, apk in that order'
    for step in steps:
        if 'secrets.' in yaml.safe_dump(step):
            assert step['name'] in ('Open the release key and compare its fingerprint', 'Build the signed release APK')
            assert 'echo' not in step['run'] and step['run'].startswith('python3 tools/release_check.py ')
    cleanup = [i for i, s in enumerate(steps) if s.get('run') == 'rm -f "$RUNNER_TEMP/pocket-release.jks"']
    assert len(cleanup) == 1 and steps[cleanup[0]].get('if') == 'always()' and cleanup[0] > order[2]
    uploads = [s for s in steps if str(s.get('uses', '')).startswith('actions/upload-artifact')]
    assert [u['with']['name'].rsplit('-', 1)[0] for u in uploads] == ['release-apk', 'release-build-logs', 'release-build-unverified']
    assert uploads[0]['with']['path'] == 'release-out/' and uploads[0]['with']['if-no-files-found'] == 'error'
    assert 'if' not in uploads[0], 'release files are uploaded only when every check before them passed'
    assert uploads[2]['with']['retention-days'] <= 3 and 'unverified' in uploads[2]['with']['name']
    assert [s.get('run') for s in device['steps'] if 'release_check.py' in s.get('run', '')] == [DEVICE_COMMAND]
    assert device['steps'][1]['uses'].startswith('actions/download-artifact')
    assert device['steps'][1]['with']['name'] == 'release-apk-${{ github.sha }}'


def check_gradle(text):
    code = strip_groovy(text)
    for needle in ("System.getenv('POCKET_RELEASE_KEYSTORE')", "System.getenv('RELEASE_STORE_PASSWORD')",
                   "System.getenv('RELEASE_KEY_ALIAS')", "System.getenv('RELEASE_KEY_PASSWORD')",
                   'if (releaseMode) { signingConfig signingConfigs.release }', 'no fallback key',
                   'Release signing and preview signing are mutually exclusive'):
        assert code.count(needle) == 1, 'missing or duplicated: ' + needle
    assert 'signingConfigs.debug' not in code, 'release must never fall back to the debug key'
    assert not re.search(r"(storePassword|keyPassword)\s+['\"]", code), 'literal password'
    release = re.search(r'release \{\s*minifyEnabled false(.*?)\n        \}', code, re.S)
    assert release and 'applicationIdSuffix' not in release.group(1)
    assert "applicationId 'com.supercubegame.pockettodo.v12'" in code and "versionCode 3" in code and "versionName '1.2'" in code


def check_overlay(text):
    root = ET.fromstring(text)
    assert root.tag == 'manifest' and 'package' not in root.attrib
    apps = list(root)
    assert len(apps) == 1 and apps[0].tag == 'application' and not list(apps[0])
    android = '{http://schemas.android.com/apk/res/android}'
    tools = '{http://schemas.android.com/tools}'
    assert apps[0].attrib == {android + 'label': '口袋待办', tools + 'replace': 'android:label'}


def load_tool(path):
    spec = importlib.util.spec_from_file_location('release_check_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_tool_selftest(path):
    done = subprocess.run([sys.executable, str(path), 'selftest'], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, 'selftest failed: ' + (done.stdout + done.stderr)[-400:]
    assert done.stdout.strip().splitlines()[-1].startswith('RELEASE_CHECK_SELFTEST positive='), 'selftest summary line'


def check_tool(path):
    text = Path(path).read_text(encoding='utf-8')
    module = load_tool(path)
    assert module.normalize_fingerprint(OWNER) == module.EXPECTED_CERT
    assert text.count(OWNER[:20]) == 1, 'owner fingerprint appears once (split across two literals)'
    assert module.PACKAGE == 'com.supercubegame.pockettodo.v12' and module.APK_NAME == 'PocketTodo-v1.2.apk'
    for number, line in enumerate(text.splitlines(), 1):
        if re.search(r'\b(print|summary)\(', line):
            assert not re.search(r'RELEASE_(KEYSTORE_BASE64|STORE_PASSWORD|KEY_ALIAS|KEY_PASSWORD)', line), 'secret name near output, line %d' % number
    assert 'set -x' not in text and 'xtrace' not in text
    run_tool_selftest(path)


REQUIRED_CALLS = {
    'cmd_keystore': {'check_secret_whitespace', 'decode_keystore', 'keytool_fingerprint', 'summary'},
    'cmd_build': {'execute_build', 'assert_no_secrets', 'secret_values', 'summary'},
    'cmd_apk': {'check_signature', 'check_badging', 'check_permissions', 'second_witness', 'assert_no_secrets',
                'tool_text', 'summary'},
    'cmd_device': {'check_install_output', 'parse_pm_path', 'check_package_dump', 'check_start_output', 'find_resumed',
                   'check_screenshot', 'check_no_crash', 'wait_for_package_service', 'sha256_hex'},
}
REQUIRED_CODES = {
    'cmd_keystore': {'RELEASE_SECRET_MISSING', 'KEYSTORE_PATH', 'KEYTOOL_NOT_FOUND', 'KEY_ENTRY_NOT_PRIVATE',
                     'KEYSTORE_FINGERPRINT_MISMATCH'},
    'cmd_build': {'KEYSTORE_FILE_MISSING', 'RELEASE_SECRET_MISSING', 'PREVIEW_SIGNING_MODE_SET', 'GRADLE_ASSEMBLE_RELEASE_FAILED'},
    'cmd_apk': {'RELEASE_APK_COUNT', 'COPY_CHANGED_BYTES'},
    'cmd_device': {'APK_NOT_THE_VERIFIED_BYTES', 'IDENTITY_FILE_MISMATCH', 'SHA256SUMS_MISMATCH', 'AVD_NOT_CREATED',
                   'AVD_NOT_DISCOVERED', 'NOT_THE_MATRIX_EMULATOR', 'INSTALLED_APK_NOT_EXACT', 'APP_NOT_RESUMED'},
}


def check_structure(text):
    """The self-test cannot run cmd_* (they need keys, Gradle, an SDK or an emulator), so check their wiring:
    every required checker is called, every required failure code exists, and no need() is a constant True."""
    tree = ast.parse(text)
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'need'):
        first = call.args[0]
        assert not (isinstance(first, ast.Constant) and first.value is True), 'constant-true need() at line %d' % call.lineno
    for name, required in REQUIRED_CALLS.items():
        assert name in functions, 'missing function ' + name
        called = {n.func.id for n in ast.walk(functions[name]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        assert not required - called, '%s no longer calls %s' % (name, sorted(required - called))
        codes = set()
        for n in ast.walk(functions[name]):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'need' and len(n.args) > 1 \
                    and isinstance(n.args[1], ast.Constant):
                codes.add(n.args[1].value)
        assert not REQUIRED_CODES[name] - codes, '%s lost failure codes %s' % (name, sorted(REQUIRED_CODES[name] - codes))


STRUCT_MUTANTS = [
    ("\n    check_secret_whitespace(os.environ)\n", "\n"),
    ("need(digest == identity['apk_sha256'] and len(raw) == identity['apk_bytes'], 'APK_NOT_THE_VERIFIED_BYTES')",
     "need(True, 'APK_NOT_THE_VERIFIED_BYTES')"),
    ("need(sums == [digest, apk.name], 'SHA256SUMS_MISMATCH')", "need(True, 'SHA256SUMS_MISMATCH')"),
    ("need(result['installed_sha256'] == digest, 'INSTALLED_APK_NOT_EXACT')", "need(True, 'INSTALLED_APK_NOT_EXACT')"),
    ("need(resumed, 'APP_NOT_RESUMED')", "need(True, 'APP_NOT_RESUMED')"),
    ("need(props['ro.kernel.qemu'] == '1' and props['ro.build.version.sdk'] == str(api), 'NOT_THE_MATRIX_EMULATOR', repr(props))",
     "need(True, 'NOT_THE_MATRIX_EMULATOR', repr(props))"),
    ("need(actual == EXPECTED_CERT, 'KEYSTORE_FINGERPRINT_MISMATCH',", "need(True, 'KEYSTORE_FINGERPRINT_MISMATCH',"),
    ("need('PrivateKeyEntry' in out, 'KEY_ENTRY_NOT_PRIVATE')", "need(True, 'KEY_ENTRY_NOT_PRIVATE')"),
    ("need(code == 0, 'GRADLE_ASSEMBLE_RELEASE_FAILED',", "need(True, 'GRADLE_ASSEMBLE_RELEASE_FAILED',"),
    ("need(len(apks) == 1, 'RELEASE_APK_COUNT', str(len(apks)))", "need(True, 'RELEASE_APK_COUNT', str(len(apks)))"),
    ("need(os.environ.get('POCKET_STABLE_SIGNING') is None, 'PREVIEW_SIGNING_MODE_SET')", "need(True, 'PREVIEW_SIGNING_MODE_SET')"),
    ("\n        check_no_crash(logcat)\n", "\n"),
    ("\n    check_permissions(permissions)\n", "\n"),
    ("\n    assert_no_secrets([log, Path('build-attempts.json')], secret_values(os.environ))\n", "\n"),
    ("\n        check_screenshot(shot)\n", "\n"),
    ("\n        result['flag_lines_seen'] = check_package_dump(dump)\n", "\n        result['flag_lines_seen'] = 0\n"),
    ("\n        check_start_output(started)\n", "\n"),
    ("\n        check_install_output(text_of(adb('install', '-r', str(apk), timeout=240, tries=2)))\n", "\n"),
]


def workflow_mutants(wf):
    yield 'pull-request-trigger', wf.replace("workflow_dispatch:", "pull_request:\n  workflow_dispatch:", 1)
    yield 'no-paths-filter', wf.replace("    paths: ['.github/release-run.txt']\n", '', 1)
    yield 'write-token', wf.replace('contents: read', 'contents: write', 1)
    yield 'extra-secret', wf.replace('secrets.RELEASE_KEY_ALIAS }}\n          RELEASE_KEY_PASSWORD', 'secrets.RELEASE_KEY_ALIAS }} ${{ secrets.OTHER }}\n          RELEASE_KEY_PASSWORD', 1)
    yield 'cleanup-not-always', wf.replace('        if: always()\n        run: rm -f', '        run: rm -f', 1)
    yield 'echo-in-secret-step', wf.replace('        run: python3 tools/release_check.py keystore', '        run: echo "$RELEASE_KEY_PASSWORD"; python3 tools/release_check.py keystore', 1)
    yield 'unpinned-checkout', wf.replace('actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683', 'actions/checkout@v4', 1)
    yield 'publish-release', wf.replace('rm -f "$RUNNER_TEMP/pocket-release.jks"', 'rm -f "$RUNNER_TEMP/pocket-release.jks"; gh release create x', 1)
    yield 'runner-in-job-env', wf.replace("    timeout-minutes: 40\n", "    timeout-minutes: 40\n    env:\n      KEYSTORE: ${{ runner.temp }}/k.jks\n", 1)
    yield 'secret-in-device-job', wf.replace('        run: python3 tools/release_check.py device', '        env:\n          LEAK: ${{ secrets.RELEASE_KEY_PASSWORD }}\n        run: python3 tools/release_check.py device', 1)
    yield 'device-drops-api26', wf.replace('api: [26, 34]', 'api: [34]', 1)
    yield 'device-fail-fast', wf.replace('      fail-fast: false\n', '', 1)
    yield 'device-not-after-build', wf.replace('    needs: build\n', '', 1)
    yield 'no-selftest-step', wf.replace('run: python3 tools/release_check.py selftest', 'run: echo skipped', 1)
    yield 'keystore-path-in-upload', wf.replace('path: release-out/', 'path: |\n            release-out/\n            ${{ runner.temp }}/pocket-release.jks', 1)
    yield 'no-repository-guard', wf.replace("    if: github.repository == 'supercubegame/todo-pocket-android'\n    runs-on: ubuntu-24.04\n    timeout-minutes: 40", "    runs-on: ubuntu-24.04\n    timeout-minutes: 40", 1)
    yield 'upload-always', wf.replace("      - name: Upload the verified release files\n        uses:", "      - name: Upload the verified release files\n        if: always()\n        uses:", 1)
    yield 'xtrace', wf.replace('set -euo pipefail\n          echo "JAVA_HOME', 'set -euxo pipefail\n          echo "JAVA_HOME', 1)


def gradle_mutants(gr):
    yield 'debug-fallback', gr.replace('if (releaseMode) { signingConfig signingConfigs.release }', 'signingConfig signingConfigs.debug', 1)
    yield 'literal-password', gr.replace('storePassword releaseEnv[0]', "storePassword 'hunter2'", 1)
    yield 'no-incomplete-guard', gr.replace('no fallback key', 'ok', 1)
    yield 'suffix-on-release', gr.replace('release {\n            minifyEnabled false', "release {\n            minifyEnabled false\n            applicationIdSuffix '.x'", 1)
    yield 'no-mutual-exclusion', gr.replace('Release signing and preview signing are mutually exclusive', 'fine', 1)
    yield 'package-changed', gr.replace("applicationId 'com.supercubegame.pockettodo.v12'", "applicationId 'com.supercubegame.pockettodo.v13'", 1)
    yield 'version-changed', gr.replace('versionCode 3', 'versionCode 4', 1)


def overlay_mutants(xml):
    yield 'no-replace-marker', xml.replace(' tools:replace="android:label"', '', 1)
    yield 'preview-label', xml.replace('口袋待办', '口袋待办·预览', 1)
    yield 'package-attribute', xml.replace('<manifest ', '<manifest package="com.x" ', 1)
    yield 'extra-child', xml.replace('/>\n</manifest>', '><activity android:name="x"/></application>\n</manifest>', 1)


TOOL_MUTANTS = [
    ("need(certs[0][1] == expected, 'APK_CERT_MISMATCH'", "need(True, 'APK_CERT_MISMATCH'"),
    ("need(len(certs) == 1 and re.search(r'^Number of signers: 1$', text, re.M), 'APK_SIGNER_COUNT'", "need(len(certs) >= 1, 'APK_SIGNER_COUNT'"),
    ("need(schemes.get('v2') == 'true' or schemes.get('v3') == 'true', 'APK_SCHEME_V2_V3_MISSING'", "need(True, 'APK_SCHEME_V2_V3_MISSING'"),
    ("need(len(package) == 1, 'APK_PACKAGE_LINE'", "need(len(package) >= 1, 'APK_PACKAGE_LINE'"),
    ("need(name == PACKAGE, 'APK_PACKAGE_NAME', name)", "need(True, 'APK_PACKAGE_NAME', name)"),
    ("need(int(code) == VERSION_CODE and version == VERSION_NAME,", "need(True,"),
    ("need(minimum == [str(MIN_SDK)] and target == [str(TARGET_SDK)],", "need(True,"),
    ("need(not re.search(r'^application-debuggable\\b', text, re.M), 'APK_DEBUGGABLE')", "need(True, 'APK_DEBUGGABLE')"),
    ("need(labels == [APP_LABEL], 'APK_LABEL', repr(labels))", "need(True, 'APK_LABEL', repr(labels))"),
    ("need(len(activities) == 1, 'APK_LAUNCHER_ACTIVITY'", "need(True, 'APK_LAUNCHER_ACTIVITY'"),
    ("need('uses-permission' not in text, 'APK_UNEXPECTED_PERMISSION')", "need('uses-permission:' not in text, 'APK_UNEXPECTED_PERMISSION')"),
    ("need(found, 'KEYTOOL_FINGERPRINT_MISSING')", "need(True, 'KEYTOOL_FINGERPRINT_MISSING')"),
    ("need(len(raw) >= 256, 'KEYSTORE_TOO_SMALL')", "need(True, 'KEYSTORE_TOO_SMALL')"),
    ("need(raw[:4] == b'\\xfe\\xed\\xfe\\xed' or raw[:1] == b'\\x30', 'KEYSTORE_UNKNOWN_FORMAT')", "need(True, 'KEYSTORE_UNKNOWN_FORMAT')"),
    ("need(re.fullmatch(r'[0-9a-f]{64}', value), 'FINGERPRINT_SHAPE')", "need(True, 'FINGERPRINT_SHAPE')"),
    ("need(first == size, 'SIGBLOCK_SIZE_FIELDS')", "need(True, 'SIGBLOCK_SIZE_FIELDS')"),
    ("need(24 <= cd_offset <= len(data) and data[cd_offset - 16:cd_offset] == SIG_BLOCK_MAGIC, 'SIGBLOCK_MISSING')", "need(True, 'SIGBLOCK_MISSING')"),
    # SIGBLOCK_PAIR_BOUNDS is defense in depth: an oversize pair is also stopped by SIGBLOCK_PAIR_END, so no input isolates it.
    ("need(found == [expected], 'WITNESS2_CERT_MISMATCH', repr(found))", "need(True, 'WITNESS2_CERT_MISMATCH', repr(found))"),
    ('if re.search(r"(?m)^> Task |^.*(?:error:|AssertionError|OutOfMemoryError)", text):\n        return False', 'if False:\n        return False'),
    ('wait = (60, 180)[number - 1]', 'wait = (0, 0)[number - 1]'),
    ("need('Success' in text and 'Failure' not in text, 'INSTALL_FAILED'", "need('Success' in text, 'INSTALL_FAILED'"),
    ("need(len(paths) == 1, 'PM_PATH_AMBIGUOUS', str(len(paths)))", "need(len(paths) >= 1, 'PM_PATH_AMBIGUOUS', str(len(paths)))"),
    ("need(all('DEBUGGABLE' not in line for line in flag_lines), 'DUMPSYS_DEBUGGABLE')", "need(True, 'DUMPSYS_DEBUGGABLE')"),
    ("need(re.search(r'(?m)^\\s*versionName=%s\\s*$' % re.escape(VERSION_NAME), text) is not None, 'DUMPSYS_VERSION_NAME')", "need(True, 'DUMPSYS_VERSION_NAME')"),
    ("need(re.search(r'(?m)^Status: ok\\s*$', text) is not None, 'LAUNCH_STATUS_NOT_OK'", "need(True, 'LAUNCH_STATUS_NOT_OK'"),
    ("(' ' + package + '/') in line", "package in line"),
    ("need(re.search(r'ANR in ' + escaped, logcat) is None, 'APP_ANR')", "need(True, 'APP_ANR')"),
    ("escaped = re.escape(package) + r'(?![\\w.])'", "escaped = re.escape(package) + r'\\b'"),
    ("need(len(data) >= MIN_SCREENSHOT_BYTES, 'SCREENSHOT_LOOKS_BLANK'", "need(True, 'SCREENSHOT_LOOKS_BLANK'"),
    ("need(data[:8] == b'\\x89PNG\\r\\n\\x1a\\n', 'SCREENSHOT_NOT_PNG')", "need(True, 'SCREENSHOT_NOT_PNG')"),
    ("need(value.encode('utf-8') not in data, 'SECRET_IN_OUTPUT', Path(path).name)", "need(True, 'SECRET_IN_OUTPUT', Path(path).name)"),
    ("need(value == value.strip(), 'SECRET_HAS_SURROUNDING_WHITESPACE'", "need(True, 'SECRET_HAS_SURROUNDING_WHITESPACE'"),
    ("if name != 'RELEASE_KEY_ALIAS' and len(value) >= 8:", "if len(value) >= 8:"),
    ("                if done.returncode == 0:\n                    return done.stdout", "                if True:\n                    return done.stdout"),
    ("for number in range(1, tries + 1):\n            try:\n                done = self.runner", "for number in range(1, 2):\n            try:\n                done = self.runner"),
    ("            if number < tries:\n                self.sleep(3)\n", ""),
]


def main():
    wf = (ROOT / '.github/workflows/release-apk.yml').read_text(encoding='utf-8')
    gr = (ROOT / 'build.gradle').read_text(encoding='utf-8')
    xml = (ROOT / 'src/release/AndroidManifest.xml').read_text(encoding='utf-8')
    tool_path = ROOT / 'tools/release_check.py'
    tool = tool_path.read_text(encoding='utf-8')
    trigger = ROOT / '.github/release-run.txt'
    assert trigger.read_text() == 'release run 1\n'
    check_workflow(wf)
    check_gradle(gr)
    check_overlay(xml)
    check_tool(tool_path)
    check_structure(tool)
    killed = 0
    for checker, source, mutants in ((check_workflow, wf, workflow_mutants(wf)), (check_gradle, gr, gradle_mutants(gr)),
                                     (check_overlay, xml, overlay_mutants(xml))):
        for name, text in mutants:
            assert text != source, 'mutation did not apply: ' + name
            try:
                checker(text)
            except (AssertionError, KeyError, TypeError, ET.ParseError):
                killed += 1
            else:
                raise SystemExit('MUTANT SURVIVED: ' + name)
    survivors = []
    with tempfile.TemporaryDirectory() as tmp:
        for old, new in TOOL_MUTANTS:
            assert tool.count(old) == 1, 'tool mutation did not apply once: ' + old[:70]
            candidate = Path(tmp) / 'release_check.py'
            candidate.write_text(tool.replace(old, new, 1), encoding='utf-8')
            done = subprocess.run([sys.executable, str(candidate), 'selftest'], capture_output=True, text=True, timeout=120)
            if done.returncode == 0:
                survivors.append(old[:90])
            else:
                killed += 1
    structural = []
    for old, new in STRUCT_MUTANTS:
        assert tool.count(old) == 1, 'structural mutation did not apply once: ' + old[:70]
        mutated = tool.replace(old, new, 1)
        assert mutated != tool
        try:
            check_structure(mutated)
        except AssertionError:
            killed += 1
        else:
            structural.append(old[:90])
    survivors += structural
    if survivors:
        raise SystemExit('TOOL MUTANTS SURVIVED: ' + json.dumps(survivors, ensure_ascii=False, indent=1))
    print('RELEASE_WIRING positive 4 files, %d mutants killed; HOST_ONLY_NOT_GRADLE_NOT_DEVICE_NOT_GITHUB' % killed)


if __name__ == '__main__':
    main()
