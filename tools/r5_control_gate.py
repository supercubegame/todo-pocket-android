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
# R14 is the only approved parent for the next candidate. Pin the full SHA.
R14_HEAD = '1983c1796a2facc5142ee0194fb63c01d2e425f4'
R15_HEAD = '2374be193ab597c9ad50c02314a2ac260711eb24'
R23_HEAD = '5eb648d1d5c63ece2f27080404c79ed3594579f5'
R26_HEAD = '2b02334d8203f38986722915ddc68ecdcd04b681'
R26_TREE = 'ee3fce69f9fd55e1b03d30b69aea753e18d8ad66'
# R18 is a one-shot #8 synchronize child of the exact published #28 parent.
# Both values are immutable review scope: the event must name this parent and
# the checked-out parent object must resolve to this tree before any job runs.
R18_PARENT = 'fa0a01c39fd2aacca8d82adc60efae7a3ec30af1'
R18_TREE = 'ac1ab6879675e80f1cc82494c03dc05ef4a0c796'
REQUIRED, OUTSIDE, PAIR, NEXT, R16, R17, R18 = 'required', 'outside', 'daily-pair', 'r15-counterexamples', 'r16-text-cancel', 'r17-discard-confirm', 'r18-cross-business-day'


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
    # R14's completed A/B is not a parent approval for R15. The next child
    # gets the API26/API34 pair only; the old API26 A/B remains skipped.
    before = event.get('before')
    if before == R18_PARENT:
        return R18
    if before == R23_HEAD:
        return R16
    if before == R26_HEAD:
        return R17
    if before == R15_HEAD:
        return NEXT
    if before == R14_HEAD:
        return OUTSIDE
    # Preserve only already-approved transitions. An unknown qualifying parent
    # stays on the established REQUIRED admission path so `plan` calls admit()
    # and fails before build/device allocation. Explicit R14 remains OUTSIDE.
    if before == PAIR_PARENT:
        return PAIR
    return REQUIRED


def git(*args):
    return subprocess.check_output(['git', *args])


def admit(event, candidate, attempt, *, approved_parent=PARENT, approved_tree=None):
    require(attempt == '1', 'controls are first-attempt only')
    require(re.fullmatch('[0-9a-f]{40}', candidate) and candidate == event['pull_request']['head']['sha']
            and candidate == git('rev-parse', 'HEAD').decode().strip(), 'candidate != checked-out PR head')
    # cat-file reads the checked-out commit header; the workflow fetches the
    # approved parent at depth 2 so its exact tree can also be checked.
    headers = git('cat-file', 'commit', 'HEAD').split(b'\n\n', 1)[0].splitlines()
    parents = [line[7:].decode() for line in headers if line.startswith(b'parent ')]
    require(parents == [approved_parent] and event.get('before') == approved_parent,
            'not the one approved direct-parent transition')
    if approved_tree is not None:
        require(git('rev-parse', approved_parent + '^{tree}').decode().strip() == approved_tree,
                'approved parent tree mismatch')
    require('after' not in event or event['after'] == candidate, 'sync after != candidate')


def check_jobs(mode, elected, results):
    require(mode in (REQUIRED, PAIR, NEXT, R16, R17, R18, OUTSIDE) and elected == mode, 'host election missing or disagrees with event')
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
        if mode in (REQUIRED, PAIR, NEXT, R16, R17, R18):
            approved = {REQUIRED: PARENT, PAIR: PAIR_PARENT, NEXT: R15_HEAD, R16: R23_HEAD, R17: R26_HEAD, R18: R18_PARENT}[mode]
            admit(event, env['CANDIDATE'], env['GITHUB_RUN_ATTEMPT'], approved_parent=approved,
                  approved_tree=R18_TREE if mode == R18 else None)
        with open(env['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            print('control_mode=' + mode, file=f)
        print('API26 A/B election:', mode)
        return
    require(command in ('jobs', 'evidence'), 'unknown gate command')
    # Re-admit the exact transition before checking any required-job result;
    # report/evidence cannot bind statuses from another head or tree.
    if mode in (REQUIRED, PAIR, NEXT, R16, R17, R18):
        approved = {REQUIRED: PARENT, PAIR: PAIR_PARENT, NEXT: R15_HEAD, R16: R23_HEAD, R17: R26_HEAD, R18: R18_PARENT}[mode]
        admit(event, env['CANDIDATE'], env['GITHUB_RUN_ATTEMPT'], approved_parent=approved,
                  approved_tree=R18_TREE if mode == R18 else None)
    check_jobs(mode, env['ELECTED'], env)
    if command == 'jobs':
        msg = ' '.join(k + '=' + env[k] for k in ('HOST', 'BUILD', 'DEVICE', 'CONTROL', 'COMPARISON'))
    elif mode == REQUIRED:
        import r5_ci as ci
        msg = check_evidence(Path.cwd(), ci.pair(), env['MANIFEST'])
    elif mode == R16:
        import r16_replay
        ci = __import__('r5_ci'); pair = ci.pair(); msg = json.dumps(r16_replay.report(Path('results'), pair['identity'], env['MANIFEST'], pair), sort_keys=True)
    elif mode == R17:
        import r17_replay
        ci = __import__('r5_ci'); pair = ci.pair(); msg = json.dumps(r17_replay.report(Path('results'), pair['identity'], env['MANIFEST'], pair), sort_keys=True)
    elif mode == NEXT:
        import r5_ci as ci
        from r15_evidence_contract import validate_report
        msg = json.dumps(validate_report(Path.cwd() / 'results', ci.pair()['identity'], env['MANIFEST']), sort_keys=True)
    else:
        msg = 'Outside this one-shot A/B scope; no control arms counted.'
    with open(env['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
        print(msg, file=f)
    print(msg)


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, IndexError, AssertionError, subprocess.CalledProcessError) as err:
        sys.exit('R5 control gate refused: ' + str(err))
