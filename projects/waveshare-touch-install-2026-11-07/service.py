"""Root-owned touch service start/stop/status. No desktop or MCU connection."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
KERNEL = '7.0.0-g122c2c22d838'
BUS_NODE = 'soc@0/cci@5c1b000/i2c-bus@0'
CCI_SHA = '287ac01694f5c56b1a5bc7ac167495fe288922cb8230386cddf89e5b6eabee93'
MODULE, CLIENT, DRIVER = 'torque_gt911', 'torque_gt911', 'torque-gt911'
INPUT = 'Waveshare UNO Q Touch'
RUNTIME = Path('/run/torque-touch')
PREFIX = Path('/usr/local/lib/torque-touch')
PAYLOAD = {'service.py','manage.py','baseline.py','torque_gt911.ko','LICENSE-GPL-2.0',
           'verify.py','ui_common.py','input_common.py'}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def trusted(path):
    p = Path(path)
    s = p.lstat()
    if p.is_symlink() or s.st_uid != 0 or s.st_mode & 0o022:
        raise RuntimeError('Unsafe ownership or permissions: ' + str(p))


def load_manifest(root=ROOT, require_root=True):
    if require_root:
        if root.parent != PREFIX or not re.fullmatch(r'[0-9a-f]{20}',root.name):
            raise RuntimeError('Service must run from its installed versioned directory')
        for p in (PREFIX,root,root/'manifest.json'):
            trusted(p)
    m = json.loads((root/'manifest.json').read_text())
    base = {k:v for k,v in m.items() if k!='id'}
    ident = hashlib.sha256(json.dumps(base,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:20]
    if m.get('schema')!=1 or m.get('id')!=ident or set(m.get('files',{}))!=PAYLOAD or m.get('kernel')!=KERNEL:
        raise RuntimeError('Unexpected package manifest')
    if require_root and root.name!=ident:raise RuntimeError('Installed directory and package ID differ')
    if m.get('calibration') != {'invert_x':True,'invert_y':True}:
        raise RuntimeError('Package does not specify the validated landscape calibration')
    module=m.get('module',{})
    if (module.get('version')!='2026.11.07' or not re.fullmatch(r'[A-F0-9]{1,24}',module.get('srcversion',''))
        or not module.get('vermagic','').startswith(KERNEL+' ') or module.get('alias')!='i2c:torque_gt911'
        or module.get('depends')!=''):
        raise RuntimeError('Unexpected module metadata')
    for name,sha in m['files'].items():
        if require_root:trusted(root/name)
        if (root/name).is_symlink() or digest(root/name)!=sha:
            raise RuntimeError('Package file changed: ' + name)
    return m


def command(*args):
    r = subprocess.run(args,text=True,capture_output=True,timeout=10)
    if r.returncode:
        raise RuntimeError(Path(args[0]).name + ': ' + r.stderr.strip()[:700])
    return r.stdout.strip()


def bus_number(devices=Path('/sys/bus/i2c/devices'),tree=Path('/sys/firmware/devicetree/base')):
    target=(tree/BUS_NODE).resolve()
    ids=[int(p.name[4:]) for p in devices.glob('i2c-*') if re.fullmatch(r'i2c-\d{1,3}',p.name)
         and (p/'of_node').is_dir() and (p/'of_node').resolve()==target]
    if len(ids)!=1:raise RuntimeError('Expected exactly one reviewed CCI adapter')
    return ids[0]


def stats(client):
    values=dict(part.split('=',1) for part in (client/'stats').read_text().split())
    return {k:int(v) for k,v in values.items()}


def loaded_matches(m):
    p=Path('/sys/module')/MODULE
    if not p.exists():return False
    for key in ('version','srcversion'):
        if not m['module'].get(key) or (p/key).read_text().strip()!=m['module'][key]:
            raise RuntimeError('Loaded touch module differs from this package')
    for key in ('invert_x','invert_y'):
        if (p/'parameters'/key).read_text().strip()!='Y':
            raise RuntimeError('Loaded module calibration differs from the package')
    return True


def write_state(state):
    temporary=RUNTIME/('state.'+str(os.getpid())+'.tmp')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
    with os.fdopen(fd,'w') as f:
        json.dump(state,f,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
    os.replace(temporary,RUNTIME/'state.json')


def read_state(m):
    p=RUNTIME/'state.json'
    if not p.exists():return None
    trusted(p)
    s=json.loads(p.read_text())
    if s.get('package')!=m['id'] or s.get('boot_id')!=Path('/proc/sys/kernel/random/boot_id').read_text().strip():
        raise RuntimeError('Runtime ownership belongs to another package or boot')
    if type(s.get('bus')) is not int or not 0<=s['bus']<=999:
        raise RuntimeError('Invalid owned adapter identity')
    return s


def client_for(s):
    return Path('/sys/bus/i2c/devices')/f"{s['bus']}-0014"


def owned_client(s):
    p=client_for(s)
    if not p.exists():return False
    if not s.get('client_claim') or (p/'name').read_text().strip()!=CLIENT:
        raise RuntimeError('Touch client is not owned by this service')
    if s.get('client_inode') is not None and p.stat().st_ino!=s['client_inode']:
        raise RuntimeError('Touch client has been replaced; refusing removal')
    driver=p/'driver'
    if driver.exists() and driver.resolve().name!=DRIVER:
        raise RuntimeError('Touch client driver changed; refusing removal')
    if bus_number()!=s['bus']:
        raise RuntimeError('Adapter identity changed; refusing removal')
    return True


def stop(m):
    s=read_state(m)
    if s is None:return {'stopped':True,'already_stopped':True}
    p=client_for(s)
    had_module=(Path('/sys/module')/MODULE).exists()
    if s.get('module_claim') and had_module:loaded_matches(m)
    if p.exists():
        if not owned_client(s):raise RuntimeError('Refusing to delete an unowned client')
        (p.parent/f"i2c-{s['bus']}"/'delete_device').write_text('0x14\n')
    if s.get('module_claim') and had_module:
        command('/usr/sbin/rmmod',MODULE)
    (RUNTIME/'state.json').unlink()
    return {'stopped':True,'client_removed':not p.exists(),'module_removed':not (Path('/sys/module')/MODULE).exists()}


def start(m):
    if os.uname().release!=KERNEL or os.uname().machine!='aarch64':
        raise RuntimeError('Unsupported kernel/architecture; no touch activated')
    cci=Path('/lib/modules')/KERNEL/'kernel/drivers/i2c/busses/i2c-qcom-cci.ko'
    if digest(cci)!=CCI_SHA:raise RuntimeError('CCI module differs from the reviewed baseline')
    if read_state(m) is not None:
        stop(m)  # Finish only this package's interrupted/previous activation.
    deadline=time.monotonic()+10
    while True:
        try:
            bus=bus_number()
            p=Path('/sys/bus/i2c/devices')/f'{bus}-0045/driver'
            if p.exists() and p.resolve().name=='ws_touchscreen':break
        except RuntimeError:pass
        if time.monotonic()>=deadline:raise RuntimeError('Working panel is unavailable; display service was not changed')
        time.sleep(.25)
    touch=Path('/sys/firmware/devicetree/base')/BUS_NODE/'goodix@14'
    if (touch/'status').read_bytes().rstrip(b'\0')!=b'disabled':
        raise RuntimeError('Device-tree touch ownership changed')
    for name in ('goodix_ts','torque_goodix_trial',MODULE):
        if (Path('/sys/module')/name).exists():raise RuntimeError('A touch module is already loaded; leaving it alone')
    for address in ('0014','005d'):
        if (Path('/sys/bus/i2c/devices')/f'{bus}-{address}').exists():raise RuntimeError('Touch address is already reserved')
    s={'package':m['id'],'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
       'bus':bus,'module_claim':True,'client_claim':False,'client_inode':None,'phase':'loading'}
    write_state(s)
    try:
        command('/usr/sbin/insmod',str(ROOT/'torque_gt911.ko'),'invert_x=1','invert_y=1')
    except RuntimeError:
        s['module_claim']=False;write_state(s);raise
    if not loaded_matches(m):raise RuntimeError('Touch module disappeared during activation')
    for attempt in range(5):
        s.update(client_claim=True,client_inode=None,phase='creating');write_state(s)
        (Path('/sys/bus/i2c/devices')/f'i2c-{bus}'/'new_device').write_text(CLIENT+' 0x14\n')
        p=client_for(s);s['client_inode']=p.stat().st_ino;write_state(s)
        if not owned_client(s):raise RuntimeError('Touch client ownership did not verify')
        if (p/'driver').exists():break
        if attempt==4:raise RuntimeError('GT911 did not bind after five bounded startup attempts')
        (p.parent/f'i2c-{bus}'/'delete_device').write_text('0x14\n')
        s.update(client_claim=False,client_inode=None,phase='waiting');write_state(s)
        time.sleep(1)
    names=[n.read_text().strip() for n in (p/'input').glob('input*/name')]
    if names!=[INPUT]:raise RuntimeError('Expected exactly one calibrated touchscreen input')
    observed=stats(p)
    if any(observed[k] for k in ('errors','ack_errors','degraded','wait_release','suspended')):
        raise RuntimeError('Touch input did not initialize cleanly')
    s['phase']='ready';write_state(s)
    return {'ready':True,'bus':bus,'client':p.name,'calibration':'kernel inverted X/Y','stats':observed}


def status(m):
    s=read_state(m)
    result={'package':m['id'],'kernel':os.uname().release,'owned':s is not None,
            'module_loaded':(Path('/sys/module')/MODULE).exists()}
    if result['module_loaded']:loaded_matches(m)
    if s is not None:
        result.update(bus=s['bus'],phase=s['phase'],client_present=client_for(s).exists())
        if client_for(s).exists():result['stats']=stats(client_for(s))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('start','stop','status'))
    args=p.parse_args();m=load_manifest()
    if args.action=='status':print(json.dumps(status(m),indent=2));return
    if os.geteuid()!=0:raise PermissionError('Service changes require administrator authentication')
    RUNTIME.mkdir(mode=0o755,exist_ok=True);trusted(RUNTIME)
    fd=os.open(RUNTIME/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def interrupted(signum,frame):raise InterruptedError('Touch service interrupted')
    for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,interrupted)
    try:
        print(json.dumps(start(m) if args.action=='start' else stop(m),indent=2))
    except BaseException:
        for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,signal.SIG_IGN)
        if args.action=='start':
            try:stop(m)
            except Exception as cleanup:print('Touch cleanup requires review: '+str(cleanup),file=sys.stderr)
        raise
    finally:os.close(fd)


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print(json.dumps({'error':type(error).__name__+': '+str(error)},indent=2));raise SystemExit(1)
