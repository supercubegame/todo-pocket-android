"""Real native loader, synthetic QEMU-shaped ELF; no SDK/device/network or sudo."""
import os,sys,tempfile,subprocess as sp
from pathlib import Path
root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='elf test ') as td:
 t=Path(td);em=t/'emulator';q=em/'qemu/linux-x86_64/qemu-system-x86_64';q.parent.mkdir(parents=True);libs=em/'lib64';libs.mkdir();e=em/'emulator';e.write_text('#!/bin/sh\nexec "$ANDROID_HOME/emulator/qemu/linux-x86_64/qemu-system-x86_64" "$@"\n');e.chmod(0o755)
 for n in ('probea','probeb'):
  c=t/(n+'.c');c.write_text('int '+n+'(void){return 0;}');sp.run(['cc','-shared','-fPIC',str(c),'-o',str(libs/('lib'+n+'.so'))],check=True)
 c=t/'main.c';c.write_text('int probea(void);int probeb(void);int main(void){return probea()+probeb();}');sp.run(['cc',str(c),'-L'+str(libs),'-lprobea','-lprobeb','-Wl,-rpath,'+str(libs),'-o',str(q)],check=True)
 def check():return sp.run(['bash',str(root/'tools/task0951_prepare_emulator.sh')],capture_output=True,text=True,env=dict(os.environ,ANDROID_HOME=str(t)))
 good=check();assert good.returncode==0 and 'QEMU loader diagnostic' in good.stdout
 for lib in libs.glob('*.so'):lib.rename(lib.with_suffix('.off'))
 bad=check();assert bad.returncode==127 and all('lib'+n+'.so => not found' in bad.stdout for n in ('probea','probeb')) and 'error while loading shared libraries' in bad.stderr,(bad.stdout,bad.stderr)
 print('Real ELF control: all libraries present -> PASS; two missing -> both listed, original rc=127 retained. Not Android.')
