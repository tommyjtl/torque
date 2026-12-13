"""Reviewed desktop launcher recipes. No generic shell or command execution."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import socket
import stat
from desktop_runtime import process_identity
from paint_documents import DesktopPreconditionError

MAC_ID='project:little-macintosh'
MAC_VERSION='0.1.11'
MAC_MANIFEST='7c3da0b3fe9ec96068842a85db7042d9258969d13cc06ff608a3a0082fba9072'
MAC_CODE={
    'serve.py':'8cf557d141dbfa4505a6048ddb76c17a5b833085d295fdb39ac4567aed103955',
    'choose.py':'bd5ab109b889fe077c75c7d37d5997a727642949cb4f6a294cf44edfc994a800',
}


class LaunchPrecondition(DesktopPreconditionError):
    code='desktop_app_already_running'
    reason='Little Macintosh already owns its port or browser profile. Select the existing window instead.'


def mac_recipe(project):
    base=Path(project).parent/'retro-mac-uno';release=base/'releases'/MAC_VERSION
    if release.is_symlink() or not release.is_dir() or (base/'latest').resolve()!=release.resolve():
        raise RuntimeError('The reviewed Little Macintosh release is unavailable or latest changed')
    manifest=release/'manifest.json'
    def checked(path,sha,limit):
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o022 or info.st_size>limit:
            raise RuntimeError('Unsafe reviewed launcher file')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise RuntimeError('Reviewed Little Macintosh launcher changed')
    checked(manifest,MAC_MANIFEST,1024*1024)
    data=json.loads(manifest.read_text())
    for name,sha in MAC_CODE.items():checked(release/name,sha,65536)
    # The BeOS branch delegates to this additional Python entrypoint.
    checked(release/'infinite_proxy.py',data['files_sha256']['infinite_proxy.py'],65536)
    return {'argv':['/usr/bin/python3',str(release/'serve.py'),'--launch'],'cwd':str(release),
            'release':MAC_VERSION,'port':18791}


def mac_shortcut(project,exec_line):
    try:parts=shlex.split(exec_line)
    except ValueError:return False
    return parts==['/bin/bash',str(Path(project).parent/'retro-mac-uno/latest/launch.sh')]


def require_unused_port(port):
    with socket.socket() as connection:
        connection.settimeout(.2)
        if connection.connect_ex(('127.0.0.1',port))==0:
            raise LaunchPrecondition()
    profile=('--user-data-dir='+str(Path.home()/'.local/share/torque-retro-mac/chromium')).encode()
    for process in Path('/proc').iterdir():
        if not process.name.isdigit():continue
        try:
            if profile in (process/'cmdline').read_bytes().split(b'\0'):raise LaunchPrecondition()
        except OSError:pass


def descendants(owner,proc=Path('/proc'),identity_reader=process_identity):
    try:
        if identity_reader(owner['pid'])!=(owner['start_tick'],owner['boot_id']):return set()
    except (OSError,RuntimeError):return set()
    parents={}
    for path in proc.iterdir():
        if not path.name.isdigit():continue
        try:
            fields=(path/'stat').read_text().rsplit(')',1)[1].split()
            if fields[0]!='Z':parents[int(path.name)]=int(fields[1])
        except (OSError,ValueError,IndexError):pass
    owned={owner['pid']}
    for _ in range(32):
        more={pid for pid,parent in parents.items() if parent in owned}
        if more<=owned:break
        owned|=more
    return owned
