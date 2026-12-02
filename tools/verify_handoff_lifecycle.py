#!/usr/bin/env python3
from pathlib import Path
import shutil,subprocess,tempfile
from verify_provider_owner_clock import STUBS,JAVAC,JAVA
ROOT=Path(__file__).resolve().parents[1]
def main():
 if not JAVAC or not JAVA: raise SystemExit('A JDK (java and javac) is required')
 with tempfile.TemporaryDirectory(prefix='provider-handoff-lifecycle-') as td:
  root=Path(td);out=root/'classes';out.mkdir();inputs=[]
  for n,b in STUBS.items():
   f=root/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(b);inputs.append(str(f))
  inputs += [str(ROOT/'src/main/java/com/supercubegame/pockettodo/FinalShareAttachments.java'),str(ROOT/'src/main/java/com/supercubegame/pockettodo/PagedShareProvider.java'),str(ROOT/'tools/ProviderHandoffLifecycleHarness.java')]
  subprocess.run([JAVAC,'-encoding','UTF-8','-d',str(out),*inputs],check=True,timeout=60)
  p=subprocess.run([JAVA,'-cp',str(out),'com.supercubegame.pockettodo.ProviderHandoffLifecycleHarness'],text=True,capture_output=True,timeout=30)
  print(p.stdout,end='');print(p.stderr,end='')
  if p.returncode: raise SystemExit(p.returncode)
  for label in ('FAILED_LAUNCH_CLOSE_ERASE PASS','CANCEL_BEFORE_PUBLISH_CLOSE_ERASE PASS','CANCEL_AFTER_PREPARE_CLOSE_ERASE PASS','CONCURRENT_PRUNE_DURING_PUBLISH_RETAIN PASS','FOUR_SUCCESSFUL_HANDOFFS_THEN_FIFTH_RECLAIM PASS','PROVIDER_HANDOFF_LIFECYCLE PASS'):
   if p.stdout.splitlines().count(label)!=1: raise SystemExit('missing '+label)
if __name__=='__main__':main()
