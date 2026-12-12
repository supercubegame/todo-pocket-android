"""Controlled host checks only. No Android SDK install or emulator launch."""
import os, subprocess, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[1];script=ROOT/'tools/task0951_prepare_emulator.sh'
def put(p,s):p.parent.mkdir(parents=True,exist_ok=True);p.write_text('#!/bin/sh\n'+s+'\n');p.chmod(0o755)
def check(mode):
 with tempfile.TemporaryDirectory(prefix='SDK prep ') as td:
  t=Path(td);sdk=t/'android home';e=sdk/'emulator/emulator';m=sdk/'cmdline-tools/latest/bin/sdkmanager';mark=t/'calls';bin=t/'bin';bin.mkdir();env=dict(os.environ,ANDROID_HOME=str(sdk),TRACE=str(mark),PATH=str(bin)+':/usr/bin:/bin');
  if mode=='present':put(e,'test "$1" = -version && echo version-ok')
  if mode not in ('no-manager','present'):
   put(bin/'sdkmanager' if mode=='path-manager' else m, '''test "$1" = "--sdk_root=$ANDROID_HOME" && test "$2" = --install && test "$3" = emulator || exit 51
echo install >> "$TRACE"\n'''+{'missing-after':'exit 0','install-fails':'exit 42','bad-binary':'''mkdir -p "$ANDROID_HOME/emulator"; printf '#!/bin/sh\\nexit 19\\n' > "$ANDROID_HOME/emulator/emulator"; chmod +x "$ANDROID_HOME/emulator/emulator"'''}.get(mode,'''mkdir -p "$ANDROID_HOME/emulator"; printf '#!/bin/sh\\ntest "$1" = -version && echo version-ok\\n' > "$ANDROID_HOME/emulator/emulator"; chmod +x "$ANDROID_HOME/emulator/emulator"'''))
  r=subprocess.run(['bash',str(script)],env=env,capture_output=True,text=True);assert r.returncode=={'missing-after':1,'install-fails':42,'no-manager':1,'bad-binary':19}.get(mode,0),(mode,r.stderr);assert (mark.read_text() if mark.exists() else '')==('' if mode in ('no-manager','present') else 'install\n');return mode+' PASS'
if __name__=='__main__':
 with ThreadPoolExecutor(4) as ex:print('\n'.join(ex.map(check,['present','install','path-manager','missing-after','install-fails','no-manager','bad-binary'])))
