"""Admission and final audit for the two extra API26 private-import controls. No device I/O."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = 'supercubegame/todo-pocket-android'
BRANCH = 'feat/v13-r5-gate'
# One approved transition, not the definition of "required". Later syncs fail closed.
PARENT = '590f6557237322237e57aa8491f75efdc1c32eba'
PAIR_PARENT = 'bd9e0c7b13587157a43789218fe807bb0702dd29'
REQUIRED, OUTSIDE, PAIR = 'required', 'outside', 'daily-pair'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def scope(event_name, repository, event):
    if event_name in ('push', 'workflow_dispatch', 'schedule'):
        return OUTSIDE
    require(event_name == 'pull_request', 'unknown Actions event')
    if repository != REPO or event['action'] != 'synchronize':
        return OUTSIDE
    p = event['pull_request']
    require(type(event['number']) is int and event['number'] == p['number'], 'ambiguous PR number')
    if p['number'] != 8 or p['base']['repo']['full_name'] != REPO or p['base']['ref'] != 'main':
        return OUTSIDE
    if (p['head']['repo']['full_name'], p['head']['ref']) != (REPO, BRANCH):
        return OUTSIDE
    # The completed A/B stays mandatory on its old transition. This next child may use only the main pair.
    return PAIR if event.get('before') == PAIR_PARENT else REQUIRED


def git(*args):
    return subprocess.check_output(['git', *args])


def admit(event, candidate, attempt, *, approved_parent=PARENT):
    require(attempt == '1', 'controls are first-attempt only')
    require(re.fullmatch('[0-9a-f]{40}', candidate) and candidate == event['pull_request']['head']['sha']
            and candidate == git('rev-parse', 'HEAD').decode().strip(), 'candidate != checked-out PR head')
    # cat-file reads real parent headers even with actions/checkout's default fetch-depth: 1.
    headers = git('cat-file', 'commit', 'HEAD').split(b'\n\n', 1)[0].splitlines()
    parents = [line[7:].decode() for line in headers if line.startswith(b'parent ')]
    require(parents == [approved_parent] and event.get('before') == approved_parent,
            'not the one approved direct-parent transition')
    require('after' not in event or event['after'] == candidate, 'sync after != candidate')


def check_jobs(mode, elected, results):
    require(mode in (REQUIRED, PAIR, OUTSIDE) and elected == mode, 'host election missing or disagrees with event')
    for k in ('HOST', 'BUILD', 'DEVICE'):
        require(results[k] == 'success', f'{k}: {results[k]}')
    expected = 'success' if mode == REQUIRED else 'skipped'
    for k in ('CONTROL', 'COMPARISON'):
        require(results[k] == expected, f'{k}: {results[k]}, expected {expected}')


def check_evidence(root, manifest, digest):
    import r5_import_control as controls
    arm_root = root / 'control-results'
    require({p.name for p in arm_root.iterdir()} == set(controls.ARMS), 'not exactly the two arm folders')
    published = json.loads((root / 'results/import-comparison/control-comparison.json').read_bytes())
    rows = [controls.lane(arm_root / arm / 'control', arm, manifest, digest) for arm in controls.ARMS]
    rebuilt = controls.compare(rows)
    require(rebuilt['comparable_pairs'] == 1 and rebuilt['private_imports_verified'] == 2
            and all(row['stored_private_import'] is True for row in rows), 'both stored imports required')
    # JSON comparison preserves integer vs boolean distinctions. No trusting a self-reported count.
    require(json.dumps(rebuilt, sort_keys=True) == json.dumps(published, sort_keys=True),
            'published comparison differs from both raw replays')
    return 'API26 A/B: 2/2 private imports, separate boots. No crash causation or new share receipts inferred.'


def main(command):
    env = os.environ
    event = json.loads(Path(env['GITHUB_EVENT_PATH']).read_bytes())
    mode = scope(env['GITHUB_EVENT_NAME'], env['GITHUB_REPOSITORY'], event)
    if command == 'plan':
        if mode in (REQUIRED, PAIR):
            admit(event, env['CANDIDATE'], env['GITHUB_RUN_ATTEMPT'], approved_parent=PAIR_PARENT if mode == PAIR else PARENT)
        with open(env['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            print('control_mode=' + mode, file=f)
        print('API26 A/B election:', mode)
        return
    require(command in ('jobs', 'evidence'), 'unknown gate command')
    check_jobs(mode, env['ELECTED'], env)
    if mode in (REQUIRED, PAIR):
        admit(event, env['CANDIDATE'], env['GITHUB_RUN_ATTEMPT'], approved_parent=PAIR_PARENT if mode == PAIR else PARENT)
    if command == 'jobs':
        msg = ' '.join(k + '=' + env[k] for k in ('HOST', 'BUILD', 'DEVICE', 'CONTROL', 'COMPARISON'))
    elif mode == REQUIRED:
        import r5_ci as ci
        msg = check_evidence(Path.cwd(), ci.pair(), env['MANIFEST'])
    else:
        msg = ('Ordinary draft/expense/explicit share, API26+34 only; old A/B arms excluded.' if mode == PAIR else 'Outside this one-shot A/B scope; no control arms counted.')
    with open(env['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
        print(msg, file=f)
    print(msg)


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, IndexError, AssertionError, subprocess.CalledProcessError) as err:
        sys.exit('R5 control gate refused: ' + str(err))
