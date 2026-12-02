#!/usr/bin/env python3
"""Local-only replay of the existing report with the same manifest builder.
No adb, Gradle, APK, Intent, chooser, network, or device operation."""
from pathlib import Path
import argparse, copy, hashlib, importlib.util, json, io
from PIL import Image
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('paged',HERE/'verify_paged_exports.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)

def png_meta(raw,i): return dict(name=f'page-{i:03d}.png',bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),**mod._decoded_png_feature(raw))
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',default='external-receiver-replay.json');a=ap.parse_args()
 sender,receiver=10001,10002; source='a'*40; run='9001'; attempt='1'; api=34
 raws=[mod._deterministic_paged_png(i) for i in (1,2,3)]
 # Actual re-encoded one-pixel mutation on page 2.
 im=Image.open(io.BytesIO(raws[1])).convert('RGBA');r,g,b,al=im.getpixel((123,456));im.putpixel((123,456),((r+1)%256,g,b,al));o=io.BytesIO();im.save(o,'PNG');raws[1]=o.getvalue()
 pages=[png_meta(x,i) for i,x in enumerate(raws,1)]
 fixtures=[('pdf',b'%PDF-1.7 fixture'),('single',raws[0]),('three',raws),('markdown',b'PK\x03\x04notes.md fixture')]
 manifests=[];nonces=[]
 for i,(kind,data) in enumerate(fixtures,1):
  nonce=f'{i:032x}';nonces.append(nonce); files=([{'name':'PocketTodo-notes.pdf','bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}] if kind=='pdf' else [pages[0]] if kind=='single' else pages if kind=='three' else [{'name':'PocketTodo-notes.zip','bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}])
  manifests.append(mod.build_receiver_manifest(source=source,run=run,run_attempt=attempt,api=api,nonce=nonce,sender='com.sender',sender_uid=sender,receiver_uid=receiver,mime='application/pdf' if kind=='pdf' else 'image/png' if kind in ('single','three') else 'application/zip',files=files))
 if len(set(nonces))!=4: raise AssertionError('nonces not distinct')
 receipts=[dict(manifests[i],status='PASS',scope='SYNTHETIC_DISTINCT_UID_RECEIVER_NOT_REAL_APP_UX',observed=copy.deepcopy(manifests[i]['files'])) for i in (0,1,2)]
 ctx=dict(source=source,run=run,run_attempt=attempt,api=api); shape=mod.external_receiver_report(receipts,manifests[:3],ctx); reds=mod.external_receiver_report_selftest()
 wrong=copy.deepcopy(receipts);wrong[2]['run']='other-run'
 try:mod.external_receiver_report(wrong,manifests[:3],ctx)
 except AssertionError: wrong_identity='REJECTED'
 else: raise AssertionError('wrong run accepted')
 out={'status':'PASS','scope':'LOCAL_HOST_REPORT_REPLAY_ONLY_NO_ANDROID','manifest_builder_cases':[x[0] for x in fixtures],'nonce_count':len(set(nonces)),'positive':shape,'red_controls':reds,'wrong_run_identity':wrong_identity,'expected_source':'independent fixture bytes before receipt'}
 Path(a.out).write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
