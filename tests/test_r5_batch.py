#!/usr/bin/env python3
"""Host-only run_batch orchestration fault injection; no ADB/device."""
import json, tempfile
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parents[1]/'tools'))
import r5_ci

N=('old_picker','same_title_foreign_note','changed_body_stale_draft')

def run(fail=None):
    calls=[]
    def reset(root,api,*args): root.mkdir(parents=True,exist_ok=True); calls.append(('reset',root.name))
    def runner(root,m,manifest,api):
        cid='old_picker' if root.name=='photo' else ('same_title_foreign_note' if root.name=='same_title' else 'changed_body_stale_draft')
        calls.append(('run',cid)); root.mkdir(parents=True,exist_ok=True)
        if cid==fail: raise RuntimeError('injected '+cid)
        if cid != 'old_picker': (root/'record.json').write_text('{"nonce":"n"}')
        return {'device':cid}
    replays={c:(lambda *a,c=c:{'replay':c}) for c in N[1:]}
    with tempfile.TemporaryDirectory() as td:
        try:
            rows=r5_ci.run_batch(Path(td),{'identity':{'run':'1','attempt':'1'}},26,'m',runners={c:runner for c in N},replays=replays,reset=reset,cells_fn=lambda *a:[])
        except r5_ci.BatchFailure:
            rows=json.loads((Path(td)/'r15'/'batch-status.json').read_text())['cases']
        assert [x[1] for x in calls if x[0]=='run']==list(N)
        statuses=[x['status'] for x in rows]
        if fail is None: assert statuses==['PASS']*3
        else: assert statuses[N.index(fail)]=='FAILED' and all(statuses[i]=='PASS' for i in range(3) if i!=N.index(fail))
for case in [None,*N]: run(case)
with tempfile.TemporaryDirectory() as td:
    calls=[]
    def never(*a): calls.append(a)
    rows=r5_ci.run_batch(Path(td),{'identity':{'run':'1','attempt':'1'}},26,'m',preflight_ok=False,runners={c:never for c in N},reset=never)
    assert [r['status'] for r in rows]==['NOT_EXECUTED']*3 and calls==[]
print('PASS: run_batch positive; each singleton failure continues remaining cases; shared preflight blocks all three')
