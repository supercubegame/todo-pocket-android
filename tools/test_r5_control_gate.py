"""Host-only tests: real Git objects, workflow structure and replayed synthetic arm archives."""
import contextlib
import copy
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import r5_control_gate as g
import r5_import_control as arms
import test_r5_import_control as fixture

ROOT = Path(__file__).resolve().parents[1]
YES, NO, MUT = [], [], []
KEYS = ('HOST', 'BUILD', 'DEVICE', 'CONTROL', 'COMPARISON')
OK = dict.fromkeys(KEYS, 'success')
OFF = dict(OK, CONTROL='skipped', COMPARISON='skipped')
WF = ROOT / '.github/workflows/r5-ci.yml'
PAIR = 'candidate-pair-${{ github.run_id }}-${{ github.run_attempt }}'
SUFFIX = '-${{ github.run_id }}-${{ github.run_attempt }}'
ELECT = "${{ needs.host.outputs.control_mode == 'required' }}"


def yes(label, ok):
    if not ok:
        raise AssertionError(label)
    YES.append(label)


def no(label, call, reason, group=NO):
    try:
        call()
    except (ValueError, KeyError, AssertionError, FileNotFoundError) as err:
        if reason not in str(err):
            raise AssertionError((label, reason, str(err))) from err
        group.append(label)
        return
    raise AssertionError('unexpectedly accepted: ' + label)


def event(head, parent):
    repo = {'full_name': g.REPO}
    return {'action': 'synchronize', 'before': parent, 'after': head, 'number': 8, 'pull_request': {
        'number': 8, 'base': {'ref': 'main', 'repo': repo.copy()},
        'head': {'ref': 'feat/v13-r5-gate', 'repo': repo.copy(), 'sha': head}}}


def jobs_cases(e):
    # This fixture exercises the legacy REQUIRED route with its explicit
    # approved parent; unknown parents now fail closed instead of inheriting it.
    required = copy.deepcopy(e)
    required['before'] = g.PARENT
    yes('exact target required', g.scope('pull_request', g.REPO, required) == g.REQUIRED)
    for key, mutate in [
        ('fork', lambda x: x['pull_request']['head']['repo'].update(full_name='elsewhere/demo')),
        ('other PR', lambda x: (x.update(number=9), x['pull_request'].update(number=9))),
        ('other branch', lambda x: x['pull_request']['head'].update(ref='not-this-branch')),
        ('other base', lambda x: x['pull_request']['base'].update(ref='other')),
        ('not synchronize', lambda x: x.update(action='opened'))]:
        z = copy.deepcopy(required); mutate(z)
        yes(key + ' outside', z != e and g.scope('pull_request', g.REPO, z) == g.OUTSIDE)
    for name in ('push', 'workflow_dispatch', 'schedule'):
        yes(name + ' outside', g.scope(name, g.REPO, {}) == g.OUTSIDE)
    yes('another repository outside', g.scope('pull_request', 'elsewhere/demo', e) == g.OUTSIDE)
    no('missing PR detail is not outside', lambda: g.scope('pull_request', g.REPO, {'action':'synchronize'}), 'pull_request')
    no('unknown event is not outside', lambda: g.scope('unrecognized', g.REPO, {}), 'unknown Actions event')
    no('R12 skipped matrix, main jobs green', lambda: g.check_jobs(g.REQUIRED, g.REQUIRED, OFF), 'CONTROL: skipped')
    no('R12 controls mislabeled optional', lambda: g.check_jobs(g.REQUIRED, g.OUTSIDE, OFF), 'disagrees with event')
    no('absent host election', lambda: g.check_jobs(g.REQUIRED, '', OK), 'election missing')
    for role in KEYS:
        for bad in ('skipped', 'failure', 'cancelled', ''):
            no(role + '/' + (bad or 'missing'), lambda: g.check_jobs(g.REQUIRED, g.REQUIRED, {**OK, role: bad}), role + ':')
    g.check_jobs(g.REQUIRED, g.REQUIRED, OK); g.check_jobs(g.OUTSIDE, g.OUTSIDE, OFF)
    yes('two explicitly skipped controls only outside scope', True)
    pair=copy.deepcopy(required);pair['before']=g.PAIR_PARENT
    yes('new daily child requires the 2-device-only route',g.scope('pull_request',g.REPO,pair)==g.PAIR)
    g.check_jobs(g.PAIR,g.PAIR,OFF)
    no('pair cannot claim original control success',lambda:g.check_jobs(g.PAIR,g.PAIR,OK),'expected skipped')
    no('missing ordinary device is never an optional control',lambda:g.check_jobs(g.PAIR,g.PAIR,dict(OFF,DEVICE='skipped')),'DEVICE: skipped')
    no('unknown future sync cannot silently inherit daily allowance',lambda:g.check_jobs(g.scope('pull_request',g.REPO,dict(pair,before='0'*40)),g.PAIR,OFF),'disagrees with event')
    no('unapproved arm ran', lambda: g.check_jobs(g.OUTSIDE, g.OUTSIDE, dict(OFF, CONTROL='success')), 'expected skipped')


def ancestry_case(tmp):
    repo = tmp / 'git'; repo.mkdir()
    with contextlib.chdir(repo):
        g.git('init', '-q'); g.git('config', 'user.name', 'Fixture'); g.git('config', 'user.email', 'test@localhost.invalid')
        g.git('commit', '--allow-empty', '-qm', 'base'); parent = g.git('rev-parse', 'HEAD').decode().strip()
        g.git('commit', '--allow-empty', '-qm', 'candidate\n\nparent ' + '0'*40)
        head = g.git('rev-parse', 'HEAD').decode().strip(); e = event(head, parent)
        shallow = tmp / 'shallow'; g.git('clone', '-q', '--depth=1', repo.as_uri(), str(shallow))
        with contextlib.chdir(shallow):
            yes('real depth-one checkout', g.git('rev-parse','--is-shallow-repository').strip() == b'true')
            g.admit(e, head, '1', approved_parent=parent); yes('one real parent even in a shallow checkout', True)
            for label, ev, cand, attempt, pin, reason in [
                ('stale approval', e, head, '1', '0'*40, 'direct-parent'),
                ('stale before', dict(e, before='0'*40), head, '1', parent, 'direct-parent'),
                ('missing before', {k:v for k,v in e.items() if k!='before'}, head, '1', parent, 'direct-parent'),
                ('rerun', e, head, '2', parent, 'first-attempt'),
                ('wrong checkout', e, parent, '1', parent, 'checked-out PR head'),
                ('after differs', dict(e, after=parent), head, '1', parent, 'sync after')]:
                no(label, lambda: g.admit(ev, cand, attempt, approved_parent=pin), reason)
        g.git('commit', '--allow-empty', '-qm', 'later'); later = g.git('rev-parse','HEAD').decode().strip()
        no('next push cannot spend another pair', lambda: g.admit(event(later,head),later,'1',approved_parent=parent), 'direct-parent')
        tree = g.git('rev-parse','HEAD^{tree}').decode().strip()
        merge = g.git('commit-tree',tree,'-p',parent,'-p',head,'-m','two parents').decode().strip()
        g.git('checkout','-q','--detach',merge)
        no('merge is not the approved child', lambda: g.admit(event(merge,parent),merge,'1',approved_parent=parent), 'direct-parent')
    return e


def read_workflow():
    # Both paths parse actual YAML and resolve aliases; no grep and no network installation.
    try:
        import yaml
    except ImportError:
        return json.loads(subprocess.check_output(['ruby', '-rjson', '-ryaml', '-e',
            'puts JSON.generate(YAML.safe_load(File.read(ARGV[0]), aliases: true))', str(WF)]))
    return yaml.safe_load(WF.read_text())


def wiring(j):
    ck = g.require
    ck(set(j) == {'host','build','device','import-control','import-comparison','report'}, 'job set')
    h,b,d,a,c,r = [j[k] for k in ('host','build','device','import-control','import-comparison','report')]
    ck(h['outputs'] == {'control_mode':'${{ steps.plan.outputs.control_mode }}'} and
       [(s['id'],s['run'],s.get('if')) for s in h['steps'] if s.get('id')=='plan'] ==
       [('plan','python3 tools/r5_control_gate.py plan',None)], 'unconditional host plan')
    ck(sum(l.strip().split(' >')[0]=='python3 tools/test_r5_control_gate.py' for s in h['steps']
           for l in s.get('run','').splitlines())==1, 'host gate selftest not executed')
    ck(b['needs']=='host' and d['needs']==['host','build'] and d['env']['R5_MODE']==h['outputs']['control_mode'].replace('steps.plan','needs.host') and d['strategy']=={'fail-fast':False,'matrix':{'api':[26,34]}}
       and a['strategy']=={'fail-fast':False,'matrix':{'arm':['normal','after_app_exit']}}, 'matrix mismatch')
    ck(a['needs']==['host','build'] and a['if']==ELECT, 'control election')
    ck(c['needs']==['host','build','import-control'] and c['if']==
       "${{ always() && needs.host.result == 'success' && needs.build.result == 'success' && needs.host.outputs.control_mode == 'required' }}", 'compare election')
    for role in (d,a):
        ck([s['with']['name'] for s in role['steps'] if 'actions/download-artifact@' in s.get('uses','')]==[PAIR]
            and not any('gradle' in s.get('run','').lower() for s in role['steps']), 'shared build only')
    ck(sum('assembleDebug assembleDebugAndroidTest lintDebug' in s.get('run','') for s in b['steps'])==1, 'build pair once')
    ck(r['if']=='always()' and set(r['needs'])==set(j)-{'report'}, 'report must observe every role')
    for k,job in zip(KEYS,('host','build','device','import-control','import-comparison')):
        ck(r['env'][k]=='${{ needs.'+job+'.result }}', 'report status binding')
    ck(r['env']['ELECTED']=='${{ needs.host.outputs.control_mode }}', 'report election binding')
    ss=r['steps']; anchors=[]
    for call in ('python3 tools/r5_control_gate.py jobs','python3 tools/r5_ci.py report','python3 tools/r5_control_gate.py evidence'):
        pos=[i for i,s in enumerate(ss) if s.get('run')==call and 'if' not in s and not s.get('continue-on-error')]
        ck(len(pos)==1,'unconditional report replay'); anchors.append(pos[0])
    ck(0<anchors[0]<anchors[1]<anchors[2]<len(ss)-1 and 'actions/upload-artifact@' in ss[-1].get('uses','')
       and ss[-1]['with']['name']=='checked-preview-not-release'+SUFFIX and 'if' not in ss[-1], 'report ordering')
    expected={('import-control-'+k+SUFFIX,'control-results/'+k+'/') for k in arms.ARMS}
    expected.add(('private-import-comparison'+SUFFIX,'results/import-comparison/'))
    got=[(s['with']['name'],s['with']['path']) for s in ss[anchors[1]+1:anchors[2]]
         if 'actions/download-artifact@' in s.get('uses','') and s.get('if')=="${{ env.ELECTED == 'required' }}"]
    ck(len(got)==3 and set(got)==expected,'raw arm and published report downloads')


def evidence_cases(tmp):
    root=tmp/'replay'; dst=root/'control-results'; dst.mkdir(parents=True)
    for arm in arms.ARMS:
        raw=fixture.synth(tmp/arm,arm,'list')
        shutil.copytree(raw,dst/arm/'control')
    m,dig=fixture.M,fixture.DIG
    rows=[arms.lane(dst/k/'control',k,m,dig) for k in arms.ARMS]
    good=arms.compare(rows); receipt=root/'results/import-comparison/control-comparison.json'
    def save(obj):fixture.c.put(receipt,obj)
    def audit():return g.check_evidence(root,m,dig)
    save(good); yes('two synthetic raw imports strictly match comparison', '2/2' in audit())
    for label,change in [
        ('borrowed comparison',lambda o:o['arms'][0]['identity'].update(run='stale')),
        ('wrong manifest',lambda o:o['arms'][1].update(manifest='x'*64)),
        ('false promotion',lambda o:o.update(release_ready=True)),
        ('same boot in summary',lambda o:o['arms'][1].update(boot=o['arms'][0]['boot'])),
        ('private row claimed as integer',lambda o:o['arms'][0].update(stored_private_import=1)),
        ('incomplete report',lambda o:o.pop('arms'))]:
        v=copy.deepcopy(good); change(v)
        assert json.dumps(v,sort_keys=True)!=json.dumps(good,sort_keys=True); save(v)
        no(label,audit,'differs from both raw replays')
    save(good); receipt.unlink(); no('missing comparison',audit,'control-comparison.json'); save(good)
    arm='after_app_exit'; folder=dst/arm; folder.rename(root/'held')
    no('missing raw arm, green comparison exists',audit,'two arm folders')
    (root/'held').rename(folder)
    db=folder/'control/imports'/fixture.c.DB; keep=db.read_bytes(); db.unlink()
    no('missing raw database, green comparison exists',audit,fixture.c.DB); db.write_bytes(keep)
    assert audit()


def run():
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td); e=ancestry_case(tmp); jobs_cases(e); evidence_cases(tmp)
    j=read_workflow()['jobs']; wiring(j); yes('live YAML graph, budget and uploads',True)
    for label,mutate,why in [
        ('old before suppresses arms',lambda x:x['import-control'].update({'if':"github.event.before == 'old'"}),'control election'),
        ('one arm removed',lambda x:x['import-control']['strategy']['matrix']['arm'].pop(),'matrix mismatch'),
        ('report forgets raw arms',lambda x:x['report']['needs'].remove('import-control'),'every role'),
        ('status substituted',lambda x:x['report']['env'].update(CONTROL='success'),'status binding'),
        ('evidence only when convenient',lambda x:next(s for s in x['report']['steps'] if s.get('run','').endswith('gate.py evidence')).update({'if':'false'}),'unconditional report replay'),
        ('read other comparison',lambda x:next(s for s in x['report']['steps'] if s.get('with',{}).get('path')=='results/import-comparison/')['with'].update(name='old-run'),'downloads')]:
        z=copy.deepcopy(j); mutate(z); assert z!=j
        no(label,lambda:wiring(z),why,MUT)
    print(json.dumps({'scope':'host only; fake Android I/O, real SQLite and Git; no device or release',
                      'positive':YES,'negative':NO,'workflow_mutants':MUT},indent=2))


if __name__=='__main__':
    run()
