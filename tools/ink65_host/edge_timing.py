import json,time,os
from PIL import Image
from edge_probe import confirm

def exercise(d,g,button,observe,tap,*,path=None,clock=time.monotonic_ns):
    path=path or os.environ['EDGE_PATH'];assert path in ('immediate','observed');pt=tuple(g['original']);assert pt==(186,367) and tuple(g['pre'])==(16,307,304,517) and tuple(g['button'])==(73,211,130,259),'original geometry mismatch'
    for stage,want in [('under',(251,250,244)),('over',(224,191,182))]:
        with Image.open(d/f'edge-{stage}.png') as f:assert f.convert('RGB').getpixel(pt)==want,'different edge fixture'
    stamps={};record={'path':path,'geometry':g,'runner_monotonic_ns':stamps,'tap_requests':0,'mode_at_touch':'not_exposed_by_original_apk'}
    try:
        stamps['button_call']=clock();button();stamps['button_return']=clock()
        if path=='observed':
            g['post']=observe();assert confirm(d,g)==pt
        record['tap_requests']=1;stamps['edge_call']=clock();tap(pt);stamps['edge_return']=clock();record['gap_ms']=(stamps['edge_call']-stamps['button_return'])/1e6
    finally:(d/'tap-provenance.json').write_text(json.dumps(record,indent=2))
