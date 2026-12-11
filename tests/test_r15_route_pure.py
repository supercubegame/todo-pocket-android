#!/usr/bin/env python3
"""Host-only R15 route/admission test. No GitHub, Android, ADB, or workflow run.

Usage: python3 test_r15_route_pure.py [path/to/r5_control_gate.py]
The default module is the sibling proposed candidate when this file is reviewed
standalone; CI should pass tools/r5_control_gate.py after applying r15_route.patch.
"""
import contextlib, copy, importlib.util, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'r5_control_gate_r15_candidate.py'
spec = importlib.util.spec_from_file_location('r15_gate_under_test', SOURCE)
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)

def event(head='a'*40, before=None):
    before = g.R15_HEAD if before is None else before
    repo={'full_name':g.REPO}
    return {'action':'synchronize','before':before,'after':head,'number':8,
      'pull_request':{'number':8,'base':{'ref':'main','repo':repo.copy()},
      'head':{'ref':g.BRANCH,'repo':repo.copy(),'sha':head}}}

def rejects(fn, text):
    try: fn()
    except Exception as e:
        assert text in str(e), (text, e); return
    raise AssertionError('accepted mutation: '+text)

def statuses(mode):
    x={'HOST':'success','BUILD':'success','DEVICE':'success','CONTROL':'skipped','COMPARISON':'skipped'}
    return x

# Pure routing: direct child of #16 is NEXT; fixed R14 itself is not.
assert g.scope('pull_request',g.REPO,event()) == g.NEXT
assert g.scope('pull_request',g.REPO,event(before=g.PAIR_PARENT)) == g.PAIR
assert g.scope('pull_request',g.REPO,event(before=g.R14_HEAD)) == g.OUTSIDE
assert g.scope('pull_request',g.REPO,event(before=g.PARENT)) == g.REQUIRED
assert g.scope('push',g.REPO,{}) == g.OUTSIDE
# NEXT cannot claim old A/B success, or omit a real device lane.
g.check_jobs(g.NEXT,g.NEXT,statuses(g.NEXT))
rejects(lambda:g.check_jobs(g.NEXT,g.NEXT,{**statuses(g.NEXT),'CONTROL':'success'}),'CONTROL: success')
rejects(lambda:g.check_jobs(g.NEXT,g.NEXT,{**statuses(g.NEXT),'COMPARISON':'success'}),'COMPARISON: success')
rejects(lambda:g.check_jobs(g.NEXT,g.NEXT,{**statuses(g.NEXT),'DEVICE':'skipped'}),'DEVICE: skipped')
rejects(lambda:g.check_jobs(g.NEXT,g.PAIR,statuses(g.NEXT)),'disagrees with event')
# Real Git object check: exact one-parent child of pinned R14, even shallow-like parent absence.
with tempfile.TemporaryDirectory(prefix='r15-route-') as td:
    repo=Path(td); env={**os.environ,'GIT_AUTHOR_NAME':'fixture','GIT_AUTHOR_EMAIL':'fixture@invalid','GIT_COMMITTER_NAME':'fixture','GIT_COMMITTER_EMAIL':'fixture@invalid'}
    def git(*args, input=None): return subprocess.check_output(['git',*args],cwd=repo,env=env,input=input)
    git('init','-q'); tree=git('mktree',input=b'').decode().strip()
    # The parent is intentionally not materialized: admit() only needs the real
    # commit header. This shim models cat-file's header while rev-parse remains
    # a real checked-out Git object.
    head=git('commit-tree',tree,'-m','R15 fixture').decode().strip(); git('update-ref','refs/heads/test',head); git('symbolic-ref','HEAD','refs/heads/test')
    def with_parents(parents, fn):
        real=g.git
        def shim(*args):
            if args == ('cat-file','commit','HEAD'):
                return ('tree '+tree+'\n' + ''.join('parent '+x+'\n' for x in parents) + '\nbody').encode()
            return real(*args)
        g.git=shim
        try: return fn()
        finally: g.git=real
    e=event(head)
    with contextlib.chdir(repo): with_parents([g.R15_HEAD], lambda: g.admit(e,head,'1',approved_parent=g.R15_HEAD))
    with contextlib.chdir(repo): rejects(lambda: with_parents([g.R15_HEAD], lambda: g.admit(e,head,'2',approved_parent=g.R15_HEAD)),'first-attempt')
    with contextlib.chdir(repo): rejects(lambda: with_parents([g.R15_HEAD], lambda: g.admit(e,'b'*40,'1',approved_parent=g.R15_HEAD)),'checked-out PR head')
    with contextlib.chdir(repo): rejects(lambda: with_parents([g.R15_HEAD], lambda: g.admit(dict(e,after='c'*40),head,'1',approved_parent=g.R15_HEAD)),'sync after')
    with contextlib.chdir(repo): rejects(lambda: with_parents([g.PAIR_PARENT], lambda: g.admit(dict(e,before=g.PAIR_PARENT),head,'1',approved_parent=g.R15_HEAD)),'direct-parent')
    with contextlib.chdir(repo): rejects(lambda: with_parents([g.PAIR_PARENT], lambda: g.admit(e,head,'1',approved_parent=g.R15_HEAD)),'direct-parent')
    with contextlib.chdir(repo): rejects(lambda: with_parents([g.R14_HEAD,g.PAIR_PARENT], lambda: g.admit(e,head,'1',approved_parent=g.R15_HEAD)),'direct-parent')
# No route can use an R14 result as an R15 candidate: old head is not an R14_HEAD child.
assert g.scope('pull_request',g.REPO,event(head=g.R14_HEAD,before=g.PAIR_PARENT)) == g.PAIR
print('PASS: R15 route pure/admission cases; old A/B skipped; attempt 1 and exact checked-out child enforced')
