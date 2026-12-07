"""One disposable workflow only. Separate build provenance, local cache, and Android evidence."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

import verify_baseline_modules as modules

ROOT = Path(__file__).resolve().parents[1]
BASE = 'cf0e9c83b5cd2416ec65e7322e38225edab674f4'
TREE = '38b7a7972656fe74ae73793e1630fac1a61ba666'
REPO = 'supercubegame/todo-pocket-android'
BRANCH = 'refs/heads/test/cold-gradle-cf0e9c8'
WF = '.github/workflows/emulator-baseline.yml'
SELF = 'tools/ci_public_closure.py'
GZIP_SHA = 'd725d707bfabd4dfdc958c624003b3c80accc03f7037b5122c4b1d0ef15cecab'
ARGS = ['--no-build-cache', '--no-daemon', '--console=plain', 'assembleDebug', 'assembleDebugAndroidTest', 'lintDebug']
PKG = 'com.supercubegame.pockettodo.v12.preview'
BUNDLE = ('app.apk', 'test.apk')
SCOPE = 'PUBLIC_MODULES_ONLY_DISPOSABLE_APKS_NOT_RELEASE_OR_UPGRADE'
# Independent historical POM witnesses, not a lockfile. Passing these is not proof of closure.
HIST = '''com.google.auto.value:auto-value-annotations:1.6.2
com.google.code.findbugs:jsr305:3.0.2
com.google.code.gson:gson:2.10.1
com.google.crypto.tink:tink:1.7.0
com.google.dagger:dagger:2.28.3
com.google.errorprone:error_prone_annotations:2.3.1
com.google.flatbuffers:flatbuffers-java:1.12.0
com.google.guava:guava:32.0.1-jre
com.google.jimfs:jimfs:1.1
com.google.protobuf:protobuf-java-util:3.22.3
com.google.protobuf:protobuf-java:3.22.3
com.googlecode.juniversalchardet:juniversalchardet:1.0.3
com.squareup:javapoet:1.10.0
com.squareup:javawriter:2.5.0
com.sun.activation:javax.activation:1.2.0
commons-codec:commons-codec:1.10
commons-io:commons-io:2.13.0
io.grpc:grpc-core:1.57.0
io.grpc:grpc-netty:1.57.0
io.grpc:grpc-protobuf:1.57.0
io.grpc:grpc-stub:1.57.0
javax.annotation:javax.annotation-api:1.3.2
javax.inject:javax.inject:1
net.java.dev.jna:jna-platform:5.6.0
net.sf.jopt-simple:jopt-simple:4.9
net.sf.kxml:kxml2:2.3.0
org.apache.commons:commons-compress:1.21
org.apache.httpcomponents:httpclient:4.5.14
org.apache.httpcomponents:httpcore:4.4.16
org.apache.httpcomponents:httpmime:4.5.6
org.bitbucket.b_c:jose4j:0.9.5
org.bouncycastle:bcpkix-jdk18on:1.77
org.bouncycastle:bcprov-jdk18on:1.77
org.glassfish.jaxb:jaxb-runtime:2.3.2
org.jdom:jdom2:2.0.6
org.jetbrains.intellij.deps:trove4j:1.0.20200330
org.jetbrains.kotlin:kotlin-reflect:1.9.20
org.jetbrains.kotlin:kotlin-stdlib-jdk8:1.9.20
org.jetbrains.kotlin:kotlin-stdlib:1.3.71
org.jetbrains:annotations:23.0.0
org.ow2.asm:asm-analysis:9.6
org.ow2.asm:asm-commons:9.6
org.ow2.asm:asm-util:9.6
org.ow2.asm:asm:9.6
org.slf4j:slf4j-api:1.7.30
org.tensorflow:tensorflow-lite-metadata:0.1.0-rc2'''.splitlines()
MAVEN = {'jar': 'b48b04ddba40e8ac33bf036f06fc43995fc5084bd94bdaace807ce27d3bea3fb',
         'pom': '1c76cd462fc96e7aa96dc70ce82f0d54063d6df16db35c9c7d9cc0d1a99d3fff'}


def require(ok, reason):
    if not ok: raise ValueError(reason)


def emit(path, values):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(values, stream, ensure_ascii=False, sort_keys=True, indent=2); stream.write('\n')


def digest(path):
    return modules.sha(path)


def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args], text=True, timeout=15).strip()


def facts(role):
    require(role in ('producer','cold_build','font'),'unknown CI job')
    e = os.environ
    require(e.get('GITHUB_ACTIONS')=='true' and e.get('GITHUB_REPOSITORY')==REPO and
            e.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and e.get('GITHUB_REF')==BRANCH and
            e.get('GITHUB_WORKFLOW_REF')==REPO+'/'+WF+'@'+BRANCH and e.get('GITHUB_JOB')==role,
            'outside the explicitly selected disposable workflow/ref/job')
    sha, run, attempt = [e[k] for k in ('GITHUB_SHA','GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT')]
    require(re.fullmatch('[0-9a-f]{40}',sha) and re.fullmatch('[1-9][0-9]*',run) and attempt=='1',
            'first attempt, real run and exact SHA required')
    require(git('rev-parse','HEAD')==sha and git('rev-list','--parents','-n','1','HEAD').split()==[sha,BASE]
            and git('rev-parse',BASE+'^{tree}')==TREE,'wrong checkout, parent count, parent SHA or tree')
    require(git('diff','--name-only',BASE,sha).splitlines()==sorted([WF,SELF]),'unexpected changed paths')
    require(all(git('ls-tree','HEAD',p).startswith('100644 blob ') for p in (WF,SELF)), 'unexpected git mode')
    require(not git('status','--porcelain','--untracked-files=no'), 'tracked checkout changed')
    require('POCKET_STABLE_SIGNING' not in e and not e.get('POCKET_SIGNING_DIR'),'no stable-signing mode here')
    return dict(scope=SCOPE, source=sha, base=BASE, base_tree=TREE, tree=git('rev-parse','HEAD^{tree}'),
                app_and_tests_tree=git('rev-parse','HEAD:src'), repository=REPO, run_id=run,
                run_attempt=attempt, gradle='8.9', gradle_zip_sha256=GZIP_SHA, metadata=modules.META,
                settings_sha256=digest(ROOT/'settings.gradle'), build_sha256=digest(ROOT/'build.gradle'),
                release_ready=False)


def paths():
    temp=Path(os.environ['RUNNER_TEMP']);require(temp.is_dir() and temp.is_absolute() and temp.resolve()==temp,'runner temp required')
    return temp, ROOT/'closure-evidence'


def sight(base):
    found={}; observed={}
    for name,path in modules.collect(base):
        if modules.kind(name)!='module':continue
        _,g,m,v,_,filename=name.split('/')
        if filename==f'{m}-{v}.pom':found[g+':'+m+':'+v]=True
        if (g,m,v)==('com.google.auto.value','auto-value-annotations','1.6.2') and filename in ('auto-value-annotations-1.6.2.pom','auto-value-annotations-1.6.2.jar'):
            ext=filename.rsplit('.',1)[-1]; h=digest(path);require(h==MAVEN[ext],'published Maven control bytes differ: '+ext);observed[ext]=h
    missing=sorted(set(HIST)-found.keys())
    return dict(historical_count=len(HIST),historical_poms_seen=len(HIST)-len(missing),historical_poms_missing=missing,
                historical_set_complete=not missing,published_control_found=observed,dependency_closure_proved_by_this_scan=False)


def job_output(key,value):
    require(re.fullmatch('[0-9a-f]{64}',value),'invalid output digest')
    with open(os.environ['GITHUB_OUTPUT'],'a', encoding='ascii') as f:f.write(key+'='+value+'\n')


def start(role):
    f=facts(role); t,d=paths();d.mkdir();emit(d/'identity.json',f)
    require(not (ROOT/'build').exists() and not (ROOT/'.gradle').exists(),'checkout is not a clean build input')
    if role in ('producer','cold_build'):
        h=Path(os.environ['GRADLE_USER_HOME']);require(h==t/('gradle-'+role) and not h.exists() and not h.is_symlink(), 'require fresh writable Gradle user home');h.mkdir(mode=0o700)
        require(not os.environ.get('GRADLE_RO_DEP_CACHE'),'unexpected preinstalled shared cache')


def pack():
    f=facts('producer');t,d=paths();home=t/'gradle-producer';base=home/'caches/modules-2'
    out=ROOT/'public-transfer';out.mkdir();proof=out/'receipt.json'
    emit(d/'historical-poms.json',sight(base))
    data=modules.pack(base,out/'seed',proof,f)
    shutil.copyfile(proof,d/'seed-identity.json'); job_output('zip_sha256',data['zip_sha256']);job_output('receipt_sha256',digest(proof))
    print('sealed public modules:',data['files'],'members,',data['payload_bytes'],'bytes; not an offline build',flush=True)


def exact_digest(path,expected,what):
    require(isinstance(expected,str) and re.fullmatch('[0-9a-f]{64}',expected) and digest(path)==expected,what+' digest differs from producer job output')


def unpack():
    f=facts('cold_build');t,d=paths();src=ROOT/'public-transfer';proof=src/'receipt.json'
    require(set(p.name for p in src.iterdir())=={'receipt.json','seed'},'unexpected transfer files')
    exact_digest(proof,os.environ.get('UP_RECEIPT'),'receipt');exact_digest(src/'seed'/modules.ZIP,os.environ.get('UP_ZIP'),'module ZIP')
    record=modules.mount(src/'seed',proof,t/'unpacked-public',f)
    emit(d/'verified-transfer.json',record)
    shared=t/'public-ro';shared.mkdir();source=t/'unpacked-public/caches'
    subprocess.run(['sudo','mount','--bind',str(source),str(shared)],check=True)
    subprocess.run(['sudo','mount','-o','remount,bind,ro',str(shared)],check=True)
    require((os.statvfs(shared).f_flag & os.ST_RDONLY)!=0 and (shared/'modules-2').is_dir(), 'shared cache is not a read-only mount containing modules-2')
    home=t/'gradle-cold_build';require(Path(os.environ['GRADLE_USER_HOME'])==home and not any(home.iterdir()),'consumer writable home is not empty before Gradle')
    with open(os.environ['GITHUB_ENV'],'a',encoding='utf-8') as env:env.write('GRADLE_RO_DEP_CACHE='+str(shared)+'\n')


def sole(sub):
    files=list((ROOT/'build/outputs/apk'/sub).glob('*.apk'));require(len(files)==1 and files[0].stat().st_size>0,'one built APK required for '+sub);return files[0]


def seal_pair():
    ident=facts('cold_build');t,d=paths();ro=Path(os.environ['GRADLE_RO_DEP_CACHE'])
    require(ro==t/'public-ro' and os.statvfs(ro).f_flag & os.ST_RDONLY,'lost read-only input')
    require(Path(os.environ['GRADLE_USER_HOME'])==t/'gradle-cold_build','wrong writable cache')
    report=ROOT/'build/reports/lint-results-debug.xml'; require(report.is_file(),'missing lint XML from offline build')
    from xml.etree import ElementTree as ET
    issues=ET.parse(report).getroot();require(issues.tag=='issues' and not any(v.get('severity') in ('Fatal','Error') for v in issues.findall('issue')),'lint did not pass')
    pair=ROOT/'disposable-pair';pair.mkdir();tools=Path(os.environ['ANDROID_HOME'])/'build-tools/35.0.0';entries={};certs=[]
    for name,sub,package in zip(BUNDLE,('debug','androidTest/debug'),(PKG,PKG+'.test'),strict=True):
        apk=sole(sub);badging=subprocess.check_output([tools/'aapt','dump','badging',apk],text=True,timeout=30)
        require(badging.startswith("package: name='"+package+"'"),'unexpected APK package')
        sign=subprocess.check_output([tools/'apksigner','verify','--verbose','--print-certs',apk],text=True,timeout=30)
        cert=re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$',sign,re.M);require(len(cert)==1,'single verified signer required');certs+=cert
        dest=pair/name;shutil.copyfile(apk,dest);entries[name]={'sha256':digest(dest),'bytes':dest.stat().st_size,'package':package}
    require(certs[0]==certs[1],'test / product signature differs');data=dict(**ident, input_seed_sha256=os.environ['UP_ZIP'],files=entries,debug_certificate=certs[0], lint_xml_sha256=digest(report),
                      producer_build='online',this_build='offline_empty_writable_home_readonly_modules_no_build_cache',scope_device='font_only_not_full_or_upgrade')
    emit(pair/'pair.json',data);shutil.copyfile(pair/'pair.json',d/'pair.json');job_output('pair_sha256',digest(pair/'pair.json'))


def read_pair(pair,ident,expected,upzip):
    require(set(p.name for p in pair.iterdir())=={*BUNDLE,'pair.json'},'ambiguous APK pair')
    exact_digest(pair/'pair.json',expected,'APK manifest');m=json.loads((pair/'pair.json').read_bytes());
    require(all(m.get(k)==v and type(m.get(k))==type(v) for k,v in ident.items()),'APK pair identity mismatch');require(re.fullmatch('[0-9a-f]{64}',upzip or '') and m['input_seed_sha256']==upzip,'pair does not use current producer seed')
    require(set(m['files'])==set(BUNDLE),'APK manifest names');out={}
    for name,pkg in zip(BUNDLE,(PKG,PKG+'.test'),strict=True):
        row=m['files'][name];path=pair/name;exact_digest(path,row['sha256'],name);require(type(row['bytes'])==int and row['bytes']==path.stat().st_size>0 and row['package']==pkg,'APK byte length or package');out[pkg]=path.read_bytes()
    return m,out


def font():
    f=facts('font');t,d=paths();pair=ROOT/'disposable-pair'; m,apks=read_pair(pair,f,os.environ.get('UP_PAIR'),os.environ.get('UP_ZIP'))
    from verify_schema3 import certificate,registration
    from verify_todo_management import installed_readback
    import verify_draft_font as original
    import emulator_gate as gate
    require(gate.API in (26,34) and gate.SERIAL=='emulator-5554' and gate.PKG==PKG,'wrong emulator target')
    rec=dict(**f, api=gate.API,device_scope='ISOLATED_ORIGINAL_DRAFT_FONT_NOT_FULL_REGRESSION',status='NOT_STARTED',
             pair_sha256=os.environ['UP_PAIR'],file_sha256={p:hashlib.sha256(b).hexdigest() for p,b in apks.items()},installed={},scales_checked=[])
    both=[pair/x for x in BUNDLE];once=[]
    def read(argv,timeout=30):return subprocess.check_output(argv,stdin=subprocess.DEVNULL,timeout=timeout,text=True)
    def install(adb):
        require(not once,'duplicate installation');once.append('install');prefix=[str(adb),'-s',gate.SERIAL];rec['status']='VERIFYING_DEVICE'
        for prop,val in [('ro.kernel.qemu','1'),('ro.hardware','ranchu'),('ro.build.version.sdk',str(gate.API))]:require(read(prefix+['shell','getprop',prop]).strip()==val,'wrong Android environment: '+prop)
        for apk in both:require(certificate(apk,gate)==m['debug_certificate'],'unexpected APK signer')
        for apk in both:subprocess.run(prefix+['install','-t',str(apk)],stdin=subprocess.DEVNULL,check=True,timeout=120)
        require(registration(read(prefix+['shell','pm','list','instrumentation']),'V12DeviceTest')['status']=='PASS','default instrumentation not registered')
        for pkg,b in apks.items():
            receipts=[];rec['installed'][pkg]=receipts
            require(installed_readback(read,prefix,pkg,b,receipts)==b,'installed APK differs from same-run pair')
        once.append('both_pulled')
    def native(adb):
        require(once==['install','both_pulled'],'two APK pullbacks required before first font action');once.append('font');rec['status']='STARTED'
        original.device(adb,gate.SERIAL,gate.PKG,gate.API,d)
        rec['scales_checked']=original.check_font_files(d,apks,gate.API,f['source'],f['run_id'],f['run_attempt'])
        require(rec['scales_checked']==[100,130,200],'raw three-scale matrix incomplete')
    old_db,old_native=gate.verify_database,gate.verify_native_ui
    try:
        gate.verify_database,gate.verify_native_ui=install,native
        gate.main()  # actual AVD boot/shutdown; callbacks run only this named diagnostic.
        require(once==['install','both_pulled','font'] and rec['scales_checked']==[100,130,200],'font path did not run')
        rec['status']='PASS'
    except BaseException as exc:
        rec['failure_stage']=rec['status'];rec['status']='FAIL';rec['error']=str(exc)[:2000];raise
    finally:
        gate.verify_database,gate.verify_native_ui=old_db,old_native;emit(d/'device-binding.json',rec)


def build(mode):
    role={'online':'producer','offline':'cold_build'}[mode];identity=facts(role);t,d=paths()
    home=Path(os.environ['GRADLE_USER_HOME']); require(home==t/('gradle-'+role) and not any(home.iterdir()),'Gradle home must still be empty immediately before build')
    require(not (ROOT/'.gradle').exists() and not (ROOT/'build').exists(),'project outputs may not be reused')
    binary=t/'closure-dist/gradle-8.9/bin/gradle';require(binary.is_file() and os.access(binary,os.X_OK),'pinned Gradle executable missing')
    args=[str(binary)] + (['--offline'] if mode=='offline' else []) + ARGS
    if mode=='offline':
        ro=Path(os.environ['GRADLE_RO_DEP_CACHE']);require(ro==t/'public-ro' and (ro/'modules-2').is_dir() and os.statvfs(ro).f_flag & os.ST_RDONLY,'offline build requires this run\'s read-only modules')
    else:require(not os.environ.get('GRADLE_RO_DEP_CACHE'),'unexpected producer input')
    emit(d/'gradle-command.json',dict(**identity,mode=mode,original_command=args,writable_home_initially_empty=True))
    # A single subprocess, no retry. The separate raw log preserves stdout and stderr on any normal exit.
    with (d/'gradle-first.log').open('xb') as log:
        ret=subprocess.run(args,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT).returncode
    raw=d/'gradle-first.log';emit(d/'gradle-exit.json',dict(mode=mode,child_exit=ret,attempts=1,log_sha256=digest(raw)))
    with raw.open('rb') as log:
        log.seek(max(0,raw.stat().st_size-9000));print(log.read().decode(errors='replace'),flush=True)
    if ret: raise SystemExit(ret if ret>0 else 128-ret)


def main(argv):
    if argv in (['gradle','online'],['gradle','offline']):return build(argv[1])
    if argv==['start',os.environ.get('GITHUB_JOB')]:return start(argv[1])
    if argv==['pack']:return pack()
    if argv==['unpack']:return unpack()
    if argv==['pair']:return seal_pair()
    if argv==['font']:return font()
    raise SystemExit('expected start <job> | pack | unpack | pair | font')


if __name__=='__main__':main(sys.argv[1:])
