"""Per-user xfdesktop core-event startup for touchscreen double clicks."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

HOME_DIR=Path('/home/arduino')
BASE=HOME_DIR/'.local/lib/torque-desktop-touch'
AUTOSTART=HOME_DIR/'.config/autostart/torque-desktop-touch.desktop'
STATE=Path('/run/user/1000/torque-desktop-touch.json')
LOG=HOME_DIR/'.cache/torque-desktop-touch.log'


def entry():
    return f'''[Desktop Entry]
Type=Application
Name=Touchscreen desktop clicks
Comment=Enable double-tap launching for desktop icons
Exec=/usr/bin/python3 -B -I {BASE}/desktop_compat.py --start
OnlyShowIn=XFCE;
Terminal=false
StartupNotify=false
'''


def pids():
    r=subprocess.run(['/usr/bin/pgrep','-u','1000','-x','xfdesktop'],text=True,capture_output=True,timeout=3)
    values=[int(x) for x in r.stdout.split()] if r.returncode==0 else []
    return [p for p in values if (Path('/proc')/str(p)/'stat').exists()]


def start_tick(pid):
    fields=(Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()
    if fields[0]=='Z':raise RuntimeError('Desktop process is exiting')
    return int(fields[19])


def known(values,record):
    if len(values)!=1 or record.get('pid')!=values[0] or record.get('backend')!='core':return False
    try:return record.get('start_tick')==start_tick(values[0])
    except (OSError,RuntimeError):return False


def save(pid):
    record={'pid':pid,'start_tick':start_tick(pid),'backend':'core','uid':os.getuid()}
    temp=STATE.with_name(STATE.name+'.'+str(os.getpid())+'.tmp')
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f:json.dump(record,f);f.write('\n')
    os.replace(temp,STATE);return record


def environment(core):
    env=dict(os.environ,DISPLAY=':0',DBUS_SESSION_BUS_ADDRESS='unix:path=/run/user/1000/bus')
    env.pop('GDK_CORE_DEVICE_EVENTS',None)
    if core:env['GDK_CORE_DEVICE_EVENTS']='1'
    return env


def launch(core):
    LOG.parent.mkdir(parents=True,exist_ok=True)
    with LOG.open('ab') as out:
        return subprocess.Popen(['/usr/bin/xfdesktop'],env=environment(core),stdin=subprocess.DEVNULL,
                                stdout=out,stderr=subprocess.STDOUT,start_new_session=True)


def switch(core):
    old=pids()
    if len(old)>1:raise RuntimeError('Multiple desktop processes; no forced stop attempted')
    if old:
        subprocess.run(['/usr/bin/xfdesktop','--quit'],env=environment(False),check=True,timeout=5)
        deadline=time.monotonic()+5
        while pids() and time.monotonic()<deadline:time.sleep(.1)
        if pids():raise RuntimeError('Desktop did not quit cleanly; no forced kill attempted')
    child=launch(core)
    for _ in range(30):
        if child.poll() is not None:break
        time.sleep(.1)
    if child.poll() is not None:
        if core:launch(False)
        raise RuntimeError('Desktop exited; default backend relaunched' if core else 'Default desktop did not start')
    current=pids()
    if current!=[child.pid]:raise RuntimeError('Desktop ownership differs from the launched process')
    return child.pid


def main():
    if os.getuid()!=1000:raise PermissionError('Run as arduino, without sudo')
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group();mode.add_argument('--start',action='store_true');mode.add_argument('--rollback',action='store_true');mode.add_argument('--adopt-confirmed-pid',type=int)
    args=p.parse_args()
    values=pids();record={}
    if STATE.exists():
        if STATE.is_symlink():raise RuntimeError('Unexpected runtime marker symlink')
        record=json.loads(STATE.read_text())
    if args.adopt_confirmed_pid is not None:
        if values!=[args.adopt_confirmed_pid]:raise RuntimeError('Confirmed test desktop changed; no adoption performed')
        print(json.dumps({'adopted_confirmed_session':save(values[0]),'restarted':False}));return
    if args.start:
        if known(values,record):print(json.dumps({'running':True,'already_configured':True,'restarted':False}));return
        pid=switch(True);save(pid)
        print(json.dumps({'running':True,'backend':'core','pid':pid}));return
    if args.rollback:
        if AUTOSTART.exists():
            if AUTOSTART.is_symlink() or AUTOSTART.read_text()!=entry():raise RuntimeError('Autostart entry changed; leaving it for review')
            AUTOSTART.unlink()
        if known(values,record):switch(False)
        if STATE.exists():STATE.unlink()
        print(json.dumps({'compatibility_autostart_removed':True,'touch_driver_changed':False,'click_tolerance_preserved':True}));return
    print(json.dumps({'desktop_pids':values,'confirmed_core_session':known(values,record),
                      'autostart_installed':AUTOSTART.exists(),'changes_made':False}))


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print(json.dumps({'error':type(error).__name__+': '+str(error)}));raise SystemExit(1)
