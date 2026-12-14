import sys,zipfile,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'));from category_cold import receipt
for api,path in zip((26,34),sys.argv[1:]):
 raw=zipfile.ZipFile(path).read('linked-export.txt').decode();n='linked-export';pair=dict(zip(('pair_nonce','source_commit','source_tree'),re.search(r'pairNonce=(\w+) sourceCommit=(\w+) sourceTree=(\w+)',raw).groups()));ok='INSTRUMENTATION_RESULT: stream='+raw.strip()+'\n\nINSTRUMENTATION_CODE: -1';receipt(ok,n,api,pair)
 for bad in [raw,ok.replace(': -1',': 0'),ok.replace(': -1',': -10'),ok+'\nINSTRUMENTATION_CODE: -1',ok.replace(' PASS',' FAIL'),ok.replace('api='+str(api),'api=27'),ok.replace(pair['pair_nonce'],'0'*32),ok.replace('suite=linked-export','suite=linked-restore')]:
  try:receipt(bad,n,api,pair)
  except AssertionError:continue
  raise AssertionError('bad evidence accepted')
 print('API',api,'old actual receipt rejected; 1 synthetic raw positive; 8 negatives rejected')
