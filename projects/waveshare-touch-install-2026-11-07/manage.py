"""Install/rollback only the new touch component. Default is read-only check."""
import argparse
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
PREFIX=Path('/usr/local/lib/torque-touch')
UNIT=Path('/etc/systemd/system/torque-touch.service')
RECORD=Path('/var/lib/torque-touch/install.json')


def load(name,root=ROOT):
    spec=importlib.util.spec_from_file_location('touch_package_'+name,root/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def run(*args):
    r=subprocess.run(args,text=True,capture_output=True,timeout=30)
    if r.returncode:raise RuntimeError(Path(args[0]).name+': '+r.stderr.strip()[:900])
    return r.stdout.strip()


def parse_display(text):
    connected=re.findall(r'^(\S+) connected ',text,re.M)
    if connected!=['DSI-1'] or not re.search(r'current 640 x 480,',text) or not re.search(r'^DSI-1 connected (?:primary )?640x480\+0\+0 left ',text,re.M):
        raise RuntimeError('Expected the validated single 640x480 DSI-1 landscape-left desktop; no display change performed')
    return {'output':'DSI-1','width':640,'height':480,'rotation':'left'}


def check_display():
    cmd=['/usr/bin/env','DISPLAY=:0','/usr/bin/xrandr','--current']
    if os.geteuid()==0:cmd=['/usr/sbin/runuser','-u','arduino','--',*cmd]
    return parse_display(run(*cmd))


def unit_text(directory):
    return f'''[Unit]
Description=UNO Q Waveshare GT911 touch input
After=systemd-udev-trigger.service torque-display.service
Before=display-manager.service
ConditionPathExists=/sys/firmware/devicetree/base/chosen/torque,dsi-trial

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/python3 -B -I {directory}/service.py start
ExecStop=/usr/bin/python3 -B -I {directory}/service.py stop
ExecStopPost=/usr/bin/python3 -B -I {directory}/service.py stop
RuntimeDirectory=torque-touch
RuntimeDirectoryMode=0755
RuntimeDirectoryPreserve=restart
TimeoutStartSec=25
TimeoutStopSec=15
NoNewPrivileges=yes
ProtectSystem=full
ProtectHome=yes
PrivateTmp=yes
CapabilityBoundingSet=CAP_SYS_MODULE
RestrictAddressFamilies=AF_UNIX
UMask=0022

[Install]
WantedBy=multi-user.target
'''


def save_record(record):
    RECORD.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
    load('service').trusted(RECORD.parent)
    temp=RECORD.with_suffix('.'+str(os.getpid())+'.tmp')
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
    with os.fdopen(fd,'w') as f:
        json.dump(record,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
    os.replace(temp,RECORD)


def record():
    if not RECORD.exists():return None
    load('service').trusted(RECORD)
    return json.loads(RECORD.read_text())


def safe_directory(path,service):
    path.mkdir(mode=0o755,parents=True,exist_ok=True)
    service.trusted(path)


def verify_owned_install(m,rec,service,partial=False):
    if rec.get('package')!=m['id']:raise RuntimeError('Another touch package owns this installation')
    directory=PREFIX/m['id']
    service.load_manifest(directory)
    if UNIT.exists():
        service.trusted(UNIT)
        if UNIT.read_text()!=unit_text(directory):raise RuntimeError('Touch unit was changed; leaving it for review')
    elif not partial:raise RuntimeError('Owned touch unit is missing')
    current=PREFIX/'current'
    if current.is_symlink() and current.resolve()==directory.resolve():pass
    elif partial and not current.exists() and not current.is_symlink():pass
    else:
        raise RuntimeError('Touch package selector was changed; leaving it alone')
    return directory


def baseline_equal(before,after):
    keys=('kernel','linux_boot_id','bus','touch_status','panel_driver','goodix_module_sha256','protected_hashes')
    return all(before[k]==after[k] for k in keys) and all(
        before['torque'][k]==after['torque'][k] for k in ('release','daemon_epoch','mcu_boot_id','ready'))


def continuous_check(read,seconds=120,clock=time.monotonic,pause=time.sleep,progress=lambda value:None):
    first=read();started=clock();last=first;previous=first['polls'];last_progress=started
    while True:
        last=read()
        if any(last[k] for k in ('errors','ack_errors','degraded','wait_release','suspended')):
            raise RuntimeError('Touch driver reported errors or incomplete recovery during validation')
        elapsed=clock()-started
        if last['polls']>previous:last_progress=clock();previous=last['polls']
        elif clock()-last_progress>5:raise RuntimeError('Desktop polling stopped during continuous validation')
        if elapsed>=seconds:break
        if int(elapsed)%15==0:progress(int(elapsed))
        pause(min(1,seconds-elapsed))
    if last['polls']<=first['polls'] or last['uptime_ms']<110000:
        raise RuntimeError('No continuous desktop polling beyond the diagnostic lifetime')
    if last['active']:
        raise RuntimeError('Lift fingers before accepting the installation')
    return {'seconds':elapsed,'first':first,'last':last,'passed':True}


def rollback(m,service):
    rec=record()
    if rec is None:return {'rolled_back':True,'already_absent':True}
    if rec.get('phase')=='rolled-back':return {'rolled_back':True,'already_absent':True}
    directory=verify_owned_install(m,rec,service,partial=rec.get('phase')=='preparing')
    # Disable only this new unit. ExecStop/Post own and remove only its client/module.
    if UNIT.exists():run('/usr/bin/systemctl','disable','--now','torque-touch.service')
    state=load('service',directory).status(m)
    if state['module_loaded'] or state['owned']:
        raise RuntimeError('Touch resources remain; leaving unit/artifacts for review')
    if UNIT.exists():UNIT.unlink()
    if (PREFIX/'current').is_symlink():(PREFIX/'current').unlink()
    run('/usr/bin/systemctl','daemon-reload')
    rec.update(phase='rolled-back');save_record(rec)
    return {'rolled_back':True,'artifacts_preserved':str(directory),'reboot_required':False}


def install(m,service,baseline):
    before=baseline.preflight();rec=record();directory=PREFIX/m['id']
    display=check_display()
    if rec is not None and rec.get('phase')=='preparing':
        rollback(m,service);rec=record();before=baseline.preflight()
    if rec is not None and rec.get('phase')!='rolled-back':
        directory=verify_owned_install(m,rec,service)
        installed=load('service',directory);state=installed.status(m)
        if rec.get('phase')=='complete':
            if run('/usr/bin/systemctl','is-active','torque-touch.service')!='active' or not state['owned'] or not state['module_loaded']:
                raise RuntimeError('Installed touch service is inactive/changed; no implicit repair performed')
            if run('/usr/bin/systemctl','is-enabled','torque-touch.service')!='enabled':
                raise RuntimeError('Touch startup was disabled; no implicit re-enable performed')
            installed.loaded_matches(m);installed.owned_client(installed.read_state(m))
            return {'installed':True,'already_installed':True,'status':state,'restarted':False,'reboot_validation_pending':True}
        if state['owned'] and state['module_loaded']:
            installed.loaded_matches(m)
            if not installed.owned_client(installed.read_state(m)):
                raise RuntimeError('Interrupted activation ownership does not verify')
            resume=dict(before,touch_clients_present=[])
            baseline.guard(resume)
        else:
            baseline.guard(before)
    else:
        baseline.guard(before)
        if UNIT.exists() or UNIT.is_symlink() or (PREFIX/'current').exists() or (PREFIX/'current').is_symlink():
            raise RuntimeError('Touch service/selector already exists without an owned installation')
        if run('/usr/bin/systemctl','show','torque-touch.service','--property=LoadState','--value')!='not-found':
            raise RuntimeError('Another installed touch unit already exists; no override performed')
        if (Path('/sys/module')/'torque_gt911').exists():raise RuntimeError('Touch module already loaded outside installer ownership')
        for unit in ('torque.service','torque-display.service','display-manager.service'):
            if run('/usr/bin/systemctl','is-active',unit)!='active':raise RuntimeError('Required existing service is inactive: '+unit)
        for parent in (PREFIX,RECORD.parent):safe_directory(parent,service)
        if shutil.disk_usage(PREFIX).free < 16*1024*1024:raise RuntimeError('Insufficient space on the destination root filesystem')
        if directory.exists():
            service.load_manifest(directory)
        else:
            staging=PREFIX/('.staging-'+m['id']+'-'+str(os.getpid()))
            staging.mkdir(mode=0o755)
            try:
                for name in [*m['files'],'manifest.json']:
                    data=(ROOT/name).read_bytes()
                    fd=os.open(staging/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o444)
                    with os.fdopen(fd,'wb') as f:f.write(data)
                service.load_manifest(staging,require_root=False)
                staging.rename(directory)
            finally:
                if staging.exists():shutil.rmtree(staging)
            service.load_manifest(directory)
        rec={'package':m['id'],'phase':'preparing','before':before,'display':display,'directory':str(directory)}
        save_record(rec)
        temporary=UNIT.parent/('.torque-touch.'+str(os.getpid())+'.tmp')
        fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
        try:
            with os.fdopen(fd,'w') as f:f.write(unit_text(directory));f.flush();os.fsync(f.fileno())
            os.link(temporary,UNIT,follow_symlinks=False)
        finally:temporary.unlink()
        (PREFIX/'current').symlink_to(directory)
        run('/usr/bin/systemctl','daemon-reload')
    try:
        rec['phase']='activating';save_record(rec)
        run('/usr/bin/systemctl','start','torque-touch.service')
        installed=load('service',directory)
        state=installed.status(m)
        if not state['owned'] or not state['module_loaded'] or not state.get('client_present'):
            raise RuntimeError('Installed touch input did not become owned/ready')
        client=installed.client_for(installed.read_state(m))
        print('Touch loaded. Checking continuous operation for 120 seconds; keep fingers lifted.',file=sys.stderr,flush=True)
        soak=continuous_check(lambda:installed.stats(client),progress=lambda n:print(f'Touch validation: {n}/120 seconds',file=sys.stderr,flush=True))
        after=baseline.preflight()
        if not baseline_equal(before,after):raise RuntimeError('Protected baseline changed during activation; review concurrent activity')
        if check_display()!=display:raise RuntimeError('Desktop layout changed during validation; no display settings were restored or overwritten')
        run('/usr/bin/systemctl','enable','torque-touch.service')
        if run('/usr/bin/systemctl','is-enabled','torque-touch.service')!='enabled':raise RuntimeError('Touch startup enablement did not verify')
        rec.update(phase='complete',soak=soak,after=after);save_record(rec)
        return {'installed':True,'package':m['id'],'service':'active','startup':'enabled',
                'continuous_check':soak,'protected_baseline_preserved':True,'reboot_required':False,
                'reboot_validation_pending':True,'physical_calibration_retest_pending':True,
                'status':installed.status(m)}
    except BaseException as error:
        import signal
        for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,signal.SIG_IGN)
        rec['failure']=type(error).__name__+': '+str(error);save_record(rec)
        try:cleanup=rollback(m,service)
        except Exception as problem:cleanup={'rollback_error':str(problem)}
        print(json.dumps({'activation_failed':str(error),'cleanup':cleanup}),file=sys.stderr,flush=True)
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group();g.add_argument('--install',action='store_true');g.add_argument('--rollback',action='store_true');g.add_argument('--status',action='store_true')
    args=p.parse_args();service=load('service');m=service.load_manifest(ROOT,require_root=False)
    if not(args.install or args.rollback or args.status):
        b=load('baseline').preflight()
        print(json.dumps({'checked':True,'package':m['id'],'kernel':m['kernel'],'before':b,
                          'display':check_display(),
                          'activation_requires_sudo':True,'no_module_loaded_by_check':True},indent=2));return
    if args.status:
        target=PREFIX/'current'
        if not target.exists():print(json.dumps({'installed':False}));return
        installed=load('service',target);manifest=installed.load_manifest()
        result=installed.status(manifest)
        props=run('/usr/bin/systemctl','show','torque-touch.service','--property=ActiveState,SubState,UnitFileState','--no-pager')
        result['systemd']=dict(line.split('=',1) for line in props.splitlines() if '=' in line)
        print(json.dumps(result,indent=2));return
    if os.geteuid()!=0:raise PermissionError('Kernel/service installation needs sudo authentication in your SSH terminal')
    os.umask(0o022)
    import signal
    def interrupted(signum,frame):raise InterruptedError('Touch installation interrupted')
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,interrupted)
    import fcntl
    fd=os.open('/run/lock/torque-touch-install.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    try:
        try:result=rollback(m,service) if args.rollback else install(m,service,load('baseline'))
        except BaseException:
            for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,signal.SIG_IGN)
            rec=record()
            if args.install and rec is not None and rec.get('package')==m['id'] and rec.get('phase')=='preparing':
                try:rollback(m,service)
                except Exception as cleanup:print('Partial touch installation requires review: '+str(cleanup),file=sys.stderr)
            raise
        print(json.dumps(result,indent=2))
    finally:os.close(fd)


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print(json.dumps({'error':type(error).__name__+': '+str(error)},indent=2));raise SystemExit(1)
