"""Handoff diagnostics for disposable test data only. An entry is NOT a receipt."""
import re
import threading
import time
from xml.etree import ElementTree as ET
import r5_photo_contract as c

ENTRY='r5-entry.txt'
KNOWN=(ENTRY,'expected.json','receipt.json','receipt.complete','r5-received.zip')
ON_CREATE='@Override public void onCreate(Bundle saved){super.onCreate(saved);'
# Only compiled into the test APK. Exclusive create preserves the first marker.
HELPER='''
    private static void r5Enter(Path root, int uid) throws Exception {
        if (uid < 10000) return;
        Path p=root.resolve("expected.json");
        if (!Files.isRegularFile(p, LinkOption.NOFOLLOW_LINKS)) return;
        long n=Files.size(p); if (n<=0 || n>=65536) return;
        byte[] expected=new byte[(int)n];
        try(DataInputStream in=new DataInputStream(Files.newInputStream(p,LinkOption.NOFOLLOW_LINKS))) {
            in.readFully(expected); if(in.read()!=-1)return;
        }
        String m="R5_ENTRY_V1 "+uid+" "+sum(expected)+"\\n";
        Files.write(root.resolve("r5-entry.txt"),m.getBytes(StandardCharsets.US_ASCII),StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE);
    }
'''

def instrument(src):
    c.need(src.count(ON_CREATE)==1 and 'r5Enter(' not in src,'ambiguous test receiver entry')
    hook=('\n        try { if ("'+c.TEST+'".equals(getPackageName()) && "ranchu".equals(android.os.Build.HARDWARE) && (android.os.Build.VERSION.SDK_INT==26 || android.os.Build.VERSION.SDK_INT==34)) r5Enter(getFilesDir().toPath(),Process.myUid()); }\n'
          '        catch(Exception ignored) { android.util.Log.w("R5Entry","Entry witness unavailable"); }\n')
    return src.replace(ON_CREATE,HELPER+ON_CREATE+hook,1)

def entry_state(names,raw,uid,expectation):
    if ENTRY not in names:return 'not-observed'
    wanted=f'R5_ENTRY_V1 {uid} {expectation}\n'.encode('ascii')
    return 'entered-this-share' if type(uid) is int and uid>=10000 and re.fullmatch('[0-9a-f]{64}',expectation) and raw==wanted else 'unbound-marker'

class Trace:
    # Raw observation records are isolated from the ordered commands of the real test.
    def __init__(self,d,wire,uid,expectation):
        self.f=d.f/'handoff-diagnostic';self.wire=wire;self.t=d.t;self.api=d.api
        self.uid=uid;self.expectation=expectation;self.tap=d.seq;self.started=time.monotonic();self.thread=None

    def new_wire(self,name):
        folder=self.f/name;folder.mkdir(parents=True,exist_ok=False);q=self.wire(folder,self.t,self.api);q.stage='handoff-diagnostic-'+name;return q

    def sample(self):
        out={'scope':'one post-tap window sample, not launch history or receipt','start_s':round(time.monotonic()-self.started,4)}
        try:
            q=self.new_wire('window');c.need(re.fullmatch('[0-9a-f]{32}',self.t),'unknown fixture')
            name='/data/local/tmp/r5-post-choice-'+self.t+'.xml'
            raw=q.cmd('exec-out','uiautomator dump '+name+' >/dev/null && cat '+name,timeout=8)
            root=ET.fromstring(raw);tops=root.findall('node');c.need(root.tag=='hierarchy' and len(tops)==1 and tops[0].get('package'),'unreadable foreground')
            pkg=tops[0].get('package');out['window']=('sender' if pkg==c.APP else 'test-receiver' if pkg==c.TEST else 'system-resolver' if pkg in c.SYSTEM else 'other');out['xml_sha256']=c.digest(raw)
        except Exception as e:out.update(window='unavailable',error=repr(e))
        out['end_s']=round(time.monotonic()-self.started,4);c.put(self.f/'window.json',out)

    def start(self):
        if self.api==34:
            # No join before the existing 65-poll receiver wait.
            def observe():
                try:self.sample()
                except Exception as e:print('secondary window diagnostic: '+repr(e),flush=True)
            th=threading.Thread(target=observe,name='R5-post-choice-observer',daemon=True);th.start();self.thread=th

    def finish(self):
        out={'scope':'diagnostic only; no claim of receipt or non-launch','api':self.api,'nonce':self.t,'target_tap_command':self.tap,'expected_receiver_uid':self.uid,'expected_json_sha256':self.expectation,'entry':'unavailable'}
        try:
            q=self.new_wire('private');raw=q.cmd('shell','-n','-T','run-as',c.TEST,'ls','files',timeout=5);names=raw.decode().splitlines()
            out['known_files_listed']=[name for name in KNOWN if name in names]
            b=q.cmd('exec-out','run-as',c.TEST,'cat','files/'+ENTRY,timeout=5) if ENTRY in names else None
            out['entry']=entry_state(names,b,self.uid,self.expectation)
        except Exception as e:out['error']=repr(e)
        if self.thread is not None:
            self.thread.join(timeout=9);out['window_observer']='unfinished' if self.thread.is_alive() else ('see-window.json' if (self.f/'window.json').is_file() else 'unavailable')
        else:out['window_observer']='not-requested' if self.api==26 else 'unavailable'
        c.put(self.f/'summary.json',out)
