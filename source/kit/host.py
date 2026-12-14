"""One-use private Ubuntu runner. Requires a fresh working directory."""
import sys,os,signal,hashlib,subprocess,json,time,secrets,shutil,platform,tarfile,fcntl,re,threading
from pathlib import Path
os.umask(0o077)
kit=Path(__file__).resolve().parent
work=kit.parent
dest=work/'evidence'
vm='sg5-'+secrets.token_hex(7)
marker=secrets.token_hex(32)
boot=None
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def stamp():return time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
def require(cond,msg):
    if not cond:raise RuntimeError(msg)
def save(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,sort_keys=True,indent=2)+'\n')
    tmp.replace(path)
def stage(msg):
    print(stamp(),msg,flush=True)
    state.update(phase=msg,updated=stamp())
    save(work/'status.json',state)
def mp(*args,data=b'',timeout=90):
    p=subprocess.run(['multipass',*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    with (dest/'multipass.log').open('ab') as f:
        f.write((' '.join(args)+'\n').encode()+p.stderr)
    require(p.returncode==0,'multipass '+args[0]+': '+p.stderr.decode(errors='replace')[-700:])
    return p.stdout.decode()
def inventory():
    doc=json.loads(mp('list','--format','json'))
    require(not doc.get('errors'),'inventory incomplete')
    rows=doc['list']
    inv={x['name']:x['state'] for x in rows}
    require(len(inv)==len(rows) and all(inv) and all(inv.values()),'invalid inventory')
    return inv
def guest(*args,**opts):return mp('exec',vm,'--',*args,**opts)
def owned():
    global boot
    seen=guest('cat','/etc/sg5-owner','/proc/sys/kernel/random/boot_id').split()
    require(len(seen)==2 and seen[0]==marker and (not boot or seen[1]==boot),'owner or boot changed; VM retained')
    boot=seen[1]
    state.update(boot_id=boot,owner_sha256=hashlib.sha256(marker.encode()).hexdigest())
def preflight():
    stage('preflight')
    pkg=work/'SubNetGenesisV-rc1.zip'
    require(sha(pkg)==sys.argv[1],'package hash')
    subprocess.run(['sha256sum','--strict','--quiet','-c','SHA256SUMS'],cwd=kit,check=True)
    state.update(source=json.loads((kit/'SOURCE.json').read_bytes()),package_sha256=sha(pkg),manifest_sha256=sha(kit/'SHA256SUMS'),os=platform.freedesktop_os_release()['PRETTY_NAME'],kernel=platform.release(),python=sys.version)
    require(platform.freedesktop_os_release()['ID']=='ubuntu','use the Ubuntu operator')
    require(shutil.which('multipass'),'Multipass required')
    state['multipass']=mp('version')
    mem=int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])*1024
    disk=shutil.disk_usage('/var/snap/multipass' if Path('/var/snap/multipass').is_dir() else '/').free
    state.update(cpu=len(os.sched_getaffinity(0)),available_bytes=mem,free_disk=disk,kvm=Path('/dev/kvm').exists())
    require(state['kvm'] and state['cpu']>=4 and mem>=6*1024**3 and disk>=10*1024**3,'need /dev/kvm, 4 CPUs, 6 GiB available RAM and 10 GiB free disk')
    require('--purge' in mp('help','delete'),'need instance-scoped multipass delete --purge')
    state['before']=inventory()
    require(vm not in state['before'],'name collision')
def experiment():
    stage('designing probes in eight simulated worlds')
    cmd=['multipass','exec',vm,'--','sudo','-n','unshare','--net','--','bash','inside.sh',vm]
    with (dest/'guest.log').open('wb') as log, (dest/'guest.stderr').open('wb') as err:
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=err,stdin=subprocess.DEVNULL) as p:
            timer=threading.Timer(1200,p.kill)
            timer.start()
            try:
                for line in p.stdout:
                    log.write(line);log.flush()
                    line=line.rstrip(b'\r\n')
                    if re.fullmatch(b'PREDICTIONS_SHA256 [a-f0-9]{64}',line):
                        with (dest/'checkpoint.txt').open('xb') as f:
                            f.write(line+b'\n');f.flush();os.fsync(f.fileno())
                        state['checkpoint_utc']=stamp()
                        stage('prediction digest retained, validating 5000 simulated queues')
                require(p.wait()==0,'guest failed; inspect guest.stderr')
            finally:
                timer.cancel()
                if p.poll() is None:p.kill()
    require((dest/'checkpoint.txt').exists(),'missing prediction checkpoint')
def transfer():
    owned()
    for file in ['interfaces.json','routes.json','routes6.json','post-interfaces.json','post-routes.json','post-routes6.json','guest-os','kernel','python','worker-id','namespace-owner','guest-hashes','raw/predictions.json','raw/run.json','raw/holdout.json']:
        target=dest/file
        target.parent.mkdir(exist_ok=True)
        try:mp('transfer',vm+':'+file,str(target))
        except Exception as e:state['errors'].append(file+' '+str(e))
    shutil.copyfile(dest/'multipass.log',dest/'acquisition.log')
    state['retrieved']={str(x.relative_to(dest)):sha(x) for x in dest.rglob('*') if x.is_file() and x.name!='multipass.log'}
    save(dest/'before-removal.json',state)
def execute():
    preflight()
    stage('generating private schedule')
    committed=subprocess.check_output([sys.executable,'-IB',kit/'schedule.py',kit/'problem.json',vm,dest/'schedule.json']).decode().strip()
    require(committed==sha(dest/'schedule.json'),'schedule digest mismatch')
    state.update(schedule_sha256=committed,committed_utc=stamp())
    save(dest/'commitment.json',{k:state[k] for k in ('vm','package_sha256','manifest_sha256','schedule_sha256','committed_utc')})
    stage('launching '+vm+' with schedule SHA-256 '+committed)
    cloud=f"#cloud-config\nwrite_files:\n  - path: /etc/sg5-owner\n    permissions: '0444'\n    content: |\n      {marker}\n"
    state.update(launch_attempted=True,requested={'cpus':4,'memory':'4G','disk':'8G'})
    mp('launch','24.04','--name',vm,'--cpus','4','--memory','4G','--disk','8G','--cloud-init','-','--timeout','600',data=cloud.encode(),timeout=670)
    state['launch_complete']=True
    owned()
    info=json.loads(mp('info',vm,'--format','json'))['info'][vm]
    require(not info.get('mounts'),'unexpected shared mounts')
    state['image']={k:info.get(k) for k in ('image_hash','image_release','release','cpu_count','memory')}
    require(int(info['cpu_count'])==4 and info.get('image_hash'),'unexpected CPU count or missing image')
    for file in ('guest.py','run.py','policy.py','schedule.py','problem.json','inside.sh','schedule.json'):
        mp('transfer',str((dest if file=='schedule.json' else kit)/file),vm+':'+file)
    h=guest('sha256sum','guest.py','run.py','policy.py','schedule.py','problem.json','inside.sh','schedule.json')
    require(h.splitlines()==[sha((dest if f=='schedule.json' else kit)/f)+'  '+f for f in ['guest.py','run.py','policy.py','schedule.py','problem.json','inside.sh','schedule.json']],'guest kit changed')
    (dest/'deployed.txt').write_text(h)
    try:experiment()
    finally:
        stage('retrieving guest evidence')
        guest('bash','-ec','sha256sum guest.py run.py policy.py schedule.py problem.json inside.sh schedule.json > guest-hashes')
        transfer()
        require((dest/'deployed.txt').read_bytes().splitlines()==(dest/'guest-hashes').read_bytes().splitlines(),'deployed input changed')
        subprocess.run(['sha256sum','--strict','--quiet','-c','SHA256SUMS'],cwd=kit,check=True)
        require(sha(work/'SubNetGenesisV-rc1.zip')==state['package_sha256'] and sha(kit/'SHA256SUMS')==state['manifest_sha256'] and sha(dest/'schedule.json')==state['schedule_sha256'],'input changed')
def cleanup():
    if not state.get('launch_attempted'):return
    stage('checking ownership and cleanup')
    if not state.get('launch_complete') and vm not in inventory():
        time.sleep(5)
        if vm not in inventory():
            raise RuntimeError('launch unconfirmed; verify inventory later for '+vm)
    if vm not in inventory(): raise RuntimeError("owned instance disappeared before scoped teardown")
    if vm in inventory():
        owned()
        final_info=json.loads(mp('info',vm,'--format','json'))['info'][vm]
        state['final_image_hash']=final_info.get('image_hash')
        require(state.get('image',{}).get('image_hash',state['final_image_hash'])==state['final_image_hash'],'image changed')
        state['verified_before_stop']=True
        mp('stop',vm,timeout=150)
        require(inventory().get(vm)=='Stopped','stop not confirmed')
        mp('delete','--purge',vm,timeout=150)
    state['after']=inventory()
    state['removed']=vm not in state['after']
    require(state['removed'],'owned instance still present')
    require(state['after']==state['before'],'unrelated inventory changed; review')
def finish():
    state.update(finished=stamp(),state='FINISHED',result='STOPPED' if state['errors'] else 'AWAITING_FORMAL')
    save(dest/'host.json',state)
    paths=sorted((x for x in dest.rglob('*') if x.is_file()),key=lambda x:str(x.relative_to(dest)))
    (dest/'SHA256SUMS').write_text(''.join(sha(x)+'  '+str(x.relative_to(dest))+'\n' for x in paths))
    package=work/'SubNetGenesisV-Return.tar.gz'
    with tarfile.open(work/'partial','w:gz') as t:
        for f in paths+[dest/'SHA256SUMS']:t.add(f,arcname=str(f.relative_to(dest)))
    (work/'partial').rename(package)
    (work/(package.name+'.sha256')).write_text(sha(package)+'  '+package.name+'\n')
    save(work/'status.json',state)
    delivery=work/'attach'
    delivery.mkdir(mode=0o700)
    named=delivery/('SubNetGenesisV-Return-'+sha(package)+'.tar.gz')
    shutil.copyfile(package,named)
    require(sha(named)==sha(package),'delivery checksum')
    print(state['result'],state['errors'],str(named),flush=True)
if __name__=='__main__':
    dest.mkdir()
    state=dict(vm=vm,started=stamp(),state='RUNNING',errors=[],removed=False)
    def stop(*args):raise InterruptedError('interrupted')
    signal.signal(signal.SIGTERM,stop)
    try:
        lock=os.open(Path.home(),os.O_RDONLY)
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        execute()
    except BaseException as exc:state['errors'].append(repr(exc))
    finally:
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
        try:cleanup()
        except BaseException as exc:state['errors'].append('cleanup: '+repr(exc))
        finish()
    sys.exit(int(bool(state['errors'])))
