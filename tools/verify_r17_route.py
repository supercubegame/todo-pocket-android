"""Static route gate for R17; host-only, not Android acceptance."""
import ast,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def need(x,m):
    if not x: raise AssertionError(m)
def selftest():
    d=(ROOT/'tools/r17_device.py').read_text();r=(ROOT/'tools/r17_replay.py').read_text();ci=(ROOT/'tools/r5_ci.py').read_text();gate=(ROOT/'tools/r5_control_gate.py').read_text();wf=(ROOT/'.github/workflows/r5-ci.yml').read_text()
    ast.parse(d);ast.parse(r);ast.parse(ci);need('R17_DISCARD_DRAFT_CONFIRM_CANCEL_OR_CONFIRM' in d+r,'R17 scope');need('discard-cancel' in d and 'discard-confirm' in d,'two cases');need('parse_record' in r and 'post[\'present\'] is False' in r,'same-leaf tombstone replay');need("r17_run(E/'r17',x" in ci.replace(' ','') or "r17_run(E/'r17',x" in ci.replace(' ',''),'flat R17 call');need("R24_HEAD = '55bf25b1a4058ab2c8e1a89755f6adb8e80134cd'" in gate and "R24_TREE = 'd8e92d4bc4a06ddb66402b97e6251372bcd99aed'" in gate,'exact parent/tree');need('assembleDebug assembleDebugAndroidTest lintDebug' in wf and 'api: [26, 34]' in wf,'one build/two APIs');need('r17-discard-confirm' in wf+ci+gate,'route wiring');need('r16_device.run' not in d and 'r16_run' not in d,'no R16 production route');print('R17_ROUTE_HOST one_build=1 dual_api=1 same_leaf_tombstone=1 flat_identity=1 no_r16_device=1 PASS')
if __name__=='__main__': selftest()
