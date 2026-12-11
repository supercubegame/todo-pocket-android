"""Host-only R17 production scheduler fault isolation; no Android/ADB."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import r17_device as r17
CASES=(r17.CASES)
def cases(called): return tuple((c,lambda _,c=c:called.append(c)) for c in CASES)
def test_both_once():
    called=[];g=r17.schedule_cases(lambda:{'ready':True},cases(called));assert g['attempts']=={c:1 for c in CASES};assert [x['status'] for x in g['cases']]==['PASS','PASS'];assert called==list(CASES)
def test_first_failure_continues_and_first_error_retained():
    called=[];g=r17.schedule_cases(lambda:{'ready':True},cases(called),fault_case=CASES[0]);assert [x['status'] for x in g['cases']]==['FAIL','PASS'];assert called==[CASES[1]];assert g['cases'][0]['first_failure']['message']=='injected R17 case failure: discard-cancel'
def test_second_failure_keeps_first_case():
    called=[];g=r17.schedule_cases(lambda:{'ready':True},cases(called),fault_case=CASES[1]);assert [x['status'] for x in g['cases']]==['PASS','FAIL'];assert called==[CASES[0]]
def test_shared_failure_runs_no_case():
    called=[];g=r17.schedule_cases(lambda:(_ for _ in ()).throw(RuntimeError('preflight')),cases(called));assert g['cases']==[] and g['attempts']=={} and called==[]
def test_injected_shared_failure_runs_no_case():
    called=[];g=r17.schedule_cases(lambda:{'ready':True},cases(called),fault_shared=True);assert g['cases']==[] and g['attempts']=={} and called==[]


def main():
    funcs=[(n,v) for n,v in globals().items() if n.startswith('test_') and callable(v)];count=0
    try:
        for n,v in funcs:v();count+=1;print('PASS '+n)
        print(f'R17_SPLIT_DISPATCH_TESTS passed={count} failed=0')
    except Exception:
        print(f'R17_SPLIT_DISPATCH_TESTS passed={count} failed=1',file=sys.stderr);raise

if __name__=='__main__':main()
