"""Install only this normal-user desktop launcher; no services or OS packages."""
import json
import os
from pathlib import Path
import subprocess
import sys
import shutil

ROOT=Path(__file__).resolve().parent


def main():
    if sys.platform!='linux' or os.geteuid()==0:raise RuntimeError('Install as the normal UNO Q user, without sudo')
    voice=ROOT.parent.parent/'live-voice-orb-2026-11-06'
    python=voice/'venv/bin/python'
    if not python.is_file() or not (ROOT/'main.py').is_file():raise RuntimeError('Existing voice runtime or overlay source unavailable')
    def quote(value):return '"'+str(value).replace('\\','\\\\').replace('"','\\"').replace('$','\\$').replace('`','\\`')+'"'
    command=['/usr/local/bin/torque','run',ROOT/'main.py','--live','--seconds','300','--audio-output','line-out',
             '--python',python,'--display',':0','--xauthority',Path.home()/'.Xauthority','--desktop-backend','hybrid']
    text='\n'.join(['[Desktop Entry]','Version=1.0','Type=Application','Name=Torque Voice',
        'Comment=Floating voice card with the Media Carrier wired Line Out speaker',
        'Exec='+' '.join(quote(part) for part in command),'Path='+str(ROOT),
        'Icon='+str(Path.home()/'.local/share/icons/live-voice-orb.png'),'Terminal=false',
        'StartupNotify=false','StartupWMClass=torque-voice-overlay','Categories=AudioVideo;Audio;',''])
    targets=[Path.home()/'Desktop/Torque-Voice.desktop',Path.home()/'.local/share/applications/torque-voice-overlay.desktop']
    for path in targets:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text);path.chmod(0o755)
        subprocess.run(['desktop-file-validate',str(path)],check=True,timeout=5)
    env=os.environ.copy();env.setdefault('DBUS_SESSION_BUS_ADDRESS',f'unix:path=/run/user/{os.getuid()}/bus')
    gio=shutil.which('gio');trusted=False
    if gio:
        result=subprocess.run([gio,'set',str(targets[0]),'metadata::trusted','true'],env=env,capture_output=True,text=True,timeout=5)
        trusted=result.returncode==0
    record={'installed':[str(p) for p in targets],'trusted_metadata_set':trusted,'optional_gio_available':bool(gio),
            'old_orb_launcher_preserved':(Path.home()/'Desktop/Live-Voice-Orb.desktop').is_file(),
            'services_changed':False,'boot_defaults_changed':False}
    folder=ROOT/'evidence';folder.mkdir(exist_ok=True,mode=0o700)
    (folder/'launcher.summary.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record))


if __name__=='__main__':main()
