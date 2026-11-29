"""Same-run Gradle 8.9 module seed for the clean historical APK build. Never a build-output cache."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tempfile
import zipfile

FILES, META = 'files-2.1', 'metadata-2.106'
SEED, ZIP, RECEIPT = 'pocket-old-modules-v1', 'modules.zip', 'baseline-module-seed.json'
PUB_HOME, OLD_HOME = 'pocket-current-deps-home', 'pocket-old-deps-home'
OLD = 'f42e88e10052a4c71e21b83aa0d4475849b807a0'
CAP, ONE, COUNT = 2 * 1024**3, 256 * 1024**2, 30000
REQUIRED = {('com.android.tools.build','gradle','8.7.3','jar'), ('com.tom-roush','pdfbox-android','2.0.27.0','aar'), ('com.android.tools','desugar_jdk_libs','2.1.5','jar')}

def need(ok, why):
    if not ok: raise ValueError(why)

def regular(p):
    return stat.S_ISREG(p.lstat().st_mode)

def sha(p):
    need(regular(p), 'regular file required')
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()

def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',',':'))+'\n').encode('ascii')

def binding(env, repo):
    src,run,att = [env[k] for k in ('GITHUB_SHA','GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT')]
    need(env.get('GITHUB_ACTIONS')=='true' and env.get('GITHUB_REPOSITORY')=='supercubegame/todo-pocket-android' and env.get('GITHUB_EVENT_NAME') in ('push','workflow_dispatch') and re.fullmatch('[a-f0-9]{40}',src) and all(re.fullmatch('[1-9][0-9]*',s) for s in (run,att)), 'unbound CI run')
    return {'scope':'PUBLIC_GRADLE_MODULES_NOT_APK_OR_TASK_OUTPUT','source':src,'run':run,'attempt':att,'producer_api':26,'gradle':'8.9','metadata':META,'pinned_old':OLD,'settings_sha256':sha(repo/'settings.gradle'),'overlay_sha256':sha(repo/'build.gradle')}

def kind(name):
    """No workspace, init scripts, signing material, user properties or task outputs are inputs."""
    p=PurePosixPath(name);a=p.parts
    if not a or str(p)!=name or p.is_absolute() or any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+\-]*',x) or len(x)>240 for x in a): return None
    if len(a)==6 and a[0]==FILES and re.fullmatch('[0-9a-f]{1,40}',a[4]) and a[5].rsplit('.',1)[-1] in ('pom','module','jar','aar'):
        return 'module'
    if a[0]==META and ((len(a)==2 and re.fullmatch(r'[a-z][a-z0-9-]*\.bin',a[-1])) or (len(a)==7 and a[1]=='descriptors' and re.fullmatch('[0-9a-f]+',a[5]) and a[6]=='descriptor.bin')):
        return 'metadata'
    return None

def collect(base):
    need(base.resolve()==base and base.is_dir(), 'module root missing/linked'); rows=[]
    for key in (FILES,META):
        folder=base/key;need(folder.is_dir() and not folder.is_symlink(),'missing versioned module directory')
        for d,dirs,names in os.walk(folder, followlinks=False):
            for n in dirs:need(not (Path(d)/n).is_symlink(),'linked module directory')
            for n in names:
                p=Path(d)/n;name=p.relative_to(base).as_posix();k=kind(name)
                if p.is_symlink():raise ValueError('linked module file')
                if k:
                    need(regular(p) and p.stat().st_size<=ONE,'unsupported module file');rows.append((name,p))
    return sorted(rows)

def population(names):
    need(0<len(names)<=COUNT and len(names)==len(set(names)),'missing or duplicate module inputs')
    coords=set();meta=set()
    for name in names:
        k=kind(name);need(k is not None,'unexpected member');a=name.split('/')
        if k=='module':coords.add((a[1],a[2],a[3],a[-1].rsplit('.',1)[-1]))
        else:meta.add(len(a))
    need(REQUIRED<=coords and {2,7}<=meta,'incomplete declared modules/metadata')

def copy_bytes(src,dst,n,digest_dir=None):
    h=hashlib.sha1();count=0
    while True:
        b=src.read(1024*1024)
        if not b:break
        count+=len(b);need(count<=n and count<=ONE,'module length changed');dst.write(b)
        if digest_dir is not None:h.update(b)
    need(count==n and (digest_dir is None or h.hexdigest()==digest_dir.zfill(40)),'module content-address mismatch')

def pack(base, target, witness, identity):
    rows=collect(base);population([x for x,_ in rows]);total=sum(p.stat().st_size for _,p in rows);need(0<total<=CAP,'module seed exceeds limit');target.mkdir(mode=0o700,exist_ok=False)
    zf=target/ZIP
    with zipfile.ZipFile(zf,'x',compression=zipfile.ZIP_STORED) as z:
        for name,p in rows:
            info=zipfile.ZipInfo(name);info.create_system=3;info.external_attr=(stat.S_IFREG|0o600)<<16
            with p.open('rb') as src,z.open(info,'w') as dst:copy_bytes(src,dst,p.stat().st_size,name.split('/')[4] if kind(name)=='module' else None)
    proof={**identity,'files':len(rows),'payload_bytes':total,'zip_bytes':zf.stat().st_size,'zip_sha256':sha(zf)}
    with witness.open('xb') as f:f.write(canonical(proof))
    return proof

def mount(target,witness,destination,identity):
    need(target.is_dir() and target.resolve()==target and sorted(x.name for x in target.iterdir())==[ZIP],'unexpected relay contents');zf=target/ZIP
    need(witness.resolve()==witness and regular(witness) and witness.stat().st_size<=8192,'invalid independent producer proof');raw=witness.read_bytes();p=json.loads(raw)
    need(isinstance(p,dict) and raw==canonical(p) and set(p)==set(identity)|{'files','payload_bytes','zip_bytes','zip_sha256'} and all(p[k]==v and type(p[k])==type(v) for k,v in identity.items()),'wrong producer/run/build inputs')
    need(all(type(p[k])==int and p[k]>0 for k in ('files','payload_bytes','zip_bytes')) and p['files']<=COUNT and p['payload_bytes']<=CAP and p['zip_bytes']<=CAP+32*1024**2 and regular(zf) and zf.stat().st_size==p['zip_bytes'] and sha(zf)==p['zip_sha256'],'independent seed digest mismatch')
    # Destination is brand new. Only expose a Gradle home after every member passed.
    need(not destination.exists() and not destination.is_symlink(),'old Gradle home already exists')
    with tempfile.TemporaryDirectory(dir=destination.parent,prefix='old-module-verify-') as td, zipfile.ZipFile(zf) as z:
        home=Path(td)/'home';base=home/'caches/modules-2';base.mkdir(parents=True);ns=z.namelist();population(ns);infos=z.infolist();need(len(ns)==p['files'] and sum(x.file_size for x in infos)==p['payload_bytes'],'mismatched seed population')
        for i in infos:
            name=i.filename;need(0<=i.file_size<=ONE and i.compress_type==zipfile.ZIP_STORED and i.compress_size==i.file_size and not i.flag_bits&1 and stat.S_ISREG(i.external_attr>>16),'not a plain module entry');out=base/name;out.parent.mkdir(parents=True,exist_ok=True)
            with z.open(i) as src,out.open('xb') as dst:copy_bytes(src,dst,i.file_size,name.split('/')[4] if kind(name)=='module' else None)
        home.rename(destination)
    return p

def main(mode):
    e=os.environ;repo=Path.cwd();identity=binding(e,repo);root=Path(e['RUNNER_TEMP']);need(root.is_absolute() and root.resolve()==root and root.is_dir() and not any(s in str(root) for s in ('\r','\n')),'invalid runner temp')
    producer=(e.get('GITHUB_JOB'),e.get('TEST_API'))==('database','26');consumer=(e.get('GITHUB_JOB'),e.get('TEST_API'))==('upgrade_baseline','34');home=root/(PUB_HOME if producer else OLD_HOME)
    def export(key,value):
        with open(e['GITHUB_ENV'],'a',encoding='utf8') as f:f.write(key+'='+str(value)+'\n')
    need(not e.get('GRADLE_RO_DEP_CACHE'),'external module cache not allowed')
    if mode=='start' and producer:
        home.mkdir(mode=0o700,exist_ok=False);export('GRADLE_USER_HOME',home);return
    if mode=='pack' and producer:
        need(e.get('GRADLE_USER_HOME')==str(home),'unscoped Gradle home');proof=pack(home/'caches/modules-2',root/SEED,repo/RECEIPT,identity)
    elif mode=='use' and consumer:
        need(e.get('SEED_HIT')=='true','no exact same-run cache hit');proof=mount(root/SEED,repo/'baseline-source-proof'/RECEIPT,home,identity);export('GRADLE_USER_HOME',home);export('POCKET_MODULE_SEAL',proof['zip_sha256'])
    else:raise ValueError('wrong command/CI job/API')
    print('BASELINE_MODULE_'+mode.upper(),canonical(proof).decode().strip(),flush=True)

def build_input(env,repo):
    identity=binding(env,repo);root=Path(env['RUNNER_TEMP']);old=root/OLD_HOME;seal=repo/'baseline-source-proof'/RECEIPT
    need((env.get('GITHUB_JOB'),env.get('TEST_API'))==('upgrade_baseline','34') and not env.get('GRADLE_RO_DEP_CACHE') and root.is_absolute() and old.resolve()==old and env.get('GRADLE_USER_HOME')==str(old),'old build requires isolated restored module home')
    need(seal.resolve()==seal and regular(seal) and seal.stat().st_size<=8192,'missing independent build input');p=json.loads(seal.read_bytes());need(all(p.get(k)==v for k,v in identity.items()) and re.fullmatch('[a-f0-9]{64}',env.get('POCKET_MODULE_SEAL','')) and p.get('zip_sha256')==env['POCKET_MODULE_SEAL'],'unbound old build cache seal')
    need(sorted(x.name for x in old.iterdir())==['caches'] and sorted(x.name for x in (old/'caches').iterdir())==['modules-2'] and list(sorted(x.name for x in (old/'caches/modules-2').iterdir()))==sorted((FILES,META)), 'not a clean module-only input')

def selftest():
    # Real files and serialisation; synthetic module contents. This does not run Gradle.
    import contextlib
    from unittest.mock import patch
    errors=[]
    def reject(name,fn):
        try:fn()
        except (ValueError,FileNotFoundError,FileExistsError,zipfile.BadZipFile,OSError):errors.append(name);return
        raise AssertionError('accepted invalid module handoff: '+name)
    with tempfile.TemporaryDirectory() as temp:
        r=Path(temp);repo=r/'repo';repo.mkdir();(repo/'build.gradle').write_text('fixture overlay');(repo/'settings.gradle').write_text('fixture repositories');eid=r/'env';eid.touch()
        env=dict(GITHUB_ACTIONS='true',GITHUB_REPOSITORY='supercubegame/todo-pocket-android',GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_JOB='database',TEST_API='26',GITHUB_SHA='5'*40,GITHUB_RUN_ID='100',GITHUB_RUN_ATTEMPT='1',GITHUB_ENV=str(eid),RUNNER_TEMP=temp)
        with patch.dict(os.environ,env,clear=True),contextlib.chdir(repo):
            main('start');pub=r/PUB_HOME;assert eid.read_text()=='GRADLE_USER_HOME='+str(pub)+'\n';os.environ['GRADLE_USER_HOME']=str(pub);base=pub/'caches/modules-2';old=r/OLD_HOME;seed=r/SEED;cached=seed/ZIP;receipt=repo/RECEIPT
            expected={}
            for g,m,v,x in sorted(REQUIRED):
                data=(g+m+v+x).encode();expected[f'{FILES}/{g}/{m}/{v}/{hashlib.sha1(data).hexdigest()}/{m}-{v}.{x}']=data
            expected[META+'/module-metadata.bin']=b'local top metadata';expected[META+'/descriptors/example/fixture/1.0/'+('c'*32)+'/descriptor.bin']=b'local descriptor';
            for n,b in expected.items():p=base/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
            unused={base/'modules-2.lock',base/'gc.properties',base/'resources-2.1/unused',pub/'gradle.properties',pub/'init.d/init.gradle',base/META/'metadata.lock',repo/'build/outputs/apk/debug/app.apk',r/'pocket-signing-26/credentials.json',pub/'caches/build-cache-1/result'}
            for p in unused:p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'outside-module-witness')
            main('pack');m=receipt.read_bytes();z=cached.read_bytes();proof=json.loads(m);info=binding(os.environ,repo)
            with zipfile.ZipFile(cached) as q:assert set(q.namelist())==set(expected) and all(q.read(n)==b for n,b in expected.items()) and all(q.read(n)!=b'outside-module-witness' for n in q.namelist())
            reject('wrong job',lambda:main('use'));os.environ.update(GITHUB_JOB='upgrade_baseline',TEST_API='34');proofdir=repo/'baseline-source-proof';proofdir.mkdir();copy=proofdir/RECEIPT;copy.write_bytes(m);before=eid.read_bytes()
            for hit in ('','false','prefix'):
                os.environ['SEED_HIT']=hit;reject('not exact cache hit '+repr(hit),lambda:main('use'));assert not old.exists() and eid.read_bytes()==before
            os.environ['SEED_HIT']='true'
            for k,val in [('source','6'*40),('run','101'),('attempt','2'),('producer_api',34),('pinned_old','0'*40),('gradle','8.8'),('settings_sha256','0'*64),('zip_sha256','0'*64),('files',99),('payload_bytes',1),('zip_bytes',1)]:
                copy.write_bytes(canonical(dict(proof,**{k:val})));reject('producer proof:'+k,lambda:main('use'));assert not old.exists() and eid.read_bytes()==before
            copy.write_bytes(m);cached.write_bytes(z[:-1]+bytes([z[-1]^1]));reject('changed cached bytes',lambda:main('use'));cached.write_bytes(z);(seed/'extra').write_text('extra');reject('extra cache input',lambda:main('use'));(seed/'extra').unlink()
            # Deliberately recalculate the outer digest too: the internal shape and content address must still reject each mutation.
            cases={'JAR absent':{k:v for k,v in expected.items() if not '/gradle/' in k},'no descriptors':{k:v for k,v in expected.items() if not '/descriptors/' in k},'lost indices':{k:v for k,v in expected.items() if k!=META+'/module-metadata.bin'},'wrong content address':{k:(b'diff' if '/gradle/' in k else v) for k,v in expected.items()},'unexpected extra':dict(expected,**{'caller/unrelated.txt':b'x'})}
            for label,rows in cases.items():
                with zipfile.ZipFile(cached,'w') as q:
                    for n,b in rows.items():
                        i=zipfile.ZipInfo(n);i.external_attr=(stat.S_IFREG|0o600)<<16;q.writestr(i,b)
                copy.write_bytes(canonical(dict(proof,zip_sha256=sha(cached),zip_bytes=cached.stat().st_size,files=len(rows),payload_bytes=sum(map(len,rows.values())))));reject(label,lambda:main('use'));assert not old.exists() and eid.read_bytes()==before
            cached.write_bytes(z);copy.write_bytes(m);main('use');got=old/'caches/modules-2';assert {p.relative_to(got).as_posix():p.read_bytes() for p in got.rglob('*') if p.is_file()}==expected;assert eid.read_text().splitlines()[-2:]==['GRADLE_USER_HOME='+str(old),'POCKET_MODULE_SEAL='+proof['zip_sha256']];reject('consumer already populated',lambda:main('use'))
            os.environ.update(GRADLE_USER_HOME=str(old),POCKET_MODULE_SEAL=proof['zip_sha256']);build_input(os.environ,repo)
            for field,value in [('GITHUB_JOB','database'),('TEST_API','26'),('GRADLE_USER_HOME',str(pub)),('GITHUB_SHA','7'*40),('POCKET_MODULE_SEAL','8'*64),('GRADLE_RO_DEP_CACHE',str(pub))]:
                with patch.dict(os.environ,{field:value}):reject('build:'+field,lambda:build_input(os.environ,repo))
            (old/'init.d').mkdir();reject('extra old compile input',lambda:build_input(os.environ,repo))
    print('BASELINE_MODULE_SELFTEST two exact filesystem paths;',len(errors),'refusals; real files, synthetic dependency bytes, NOT_GRADLE')


if __name__=='__main__':
    if sys.argv[1:] == ['selftest']: selftest()
    elif len(sys.argv)==2: main(sys.argv[1])
    else: raise SystemExit('expected start, pack, use or selftest')
