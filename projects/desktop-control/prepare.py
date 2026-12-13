"""Recreate pinned project-local tools; never install an OS package or service."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ROOT=Path(__file__).resolve().parent


def prepare_agent_desktop(root=ROOT):
    """Create an immutable, hash-checked private release; never overwrite one."""
    import stat
    root=Path(root);lock=json.loads((root/'agent-desktop-lock.json').read_text())
    parent=root/'vendor/agent-desktop';parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    if parent.is_symlink() or parent.stat().st_uid!=os.getuid() or parent.stat().st_mode&0o022:
        raise RuntimeError('Unsafe agent-desktop vendor directory')
    destination=parent/lock['version']
    def valid():
        if destination.is_symlink() or not destination.is_dir():return False
        for name,record in lock['members'].items():
            path=destination/name
            try:info=path.lstat()
            except OSError:return False
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o022 or
                    info.st_size!=record['bytes'] or hashlib.sha256(path.read_bytes()).hexdigest()!=record['sha256']):return False
        license_path=destination/'LICENSE'
        return (license_path.is_file() and not license_path.is_symlink() and
                hashlib.sha256(license_path.read_bytes()).hexdigest()==lock['license_sha256'])
    if destination.exists() or destination.is_symlink():
        if not valid():raise RuntimeError('Existing agent-desktop release differs from its lock; no files replaced')
        return {'agent_desktop_prepared':True,'version':lock['version'],'reused':True,'system_install':False}
    archive=parent/('agent-desktop-'+lock['version']+'.tar.gz')
    fetch(lock['source'],archive,lock['sha256'],lock['bytes'])
    with tempfile.TemporaryDirectory(prefix='.prepare-',dir=parent) as temporary:
        stage=Path(temporary)/'release';stage.mkdir(mode=0o700)
        with tarfile.open(archive,'r:gz') as source:
            members=source.getmembers()
            if len(members)!=len(lock['members']) or {m.name for m in members}!=set(lock['members']):
                raise RuntimeError('Unexpected agent-desktop archive members')
            for member in members:
                record=lock['members'][member.name]
                if not member.isfile() or member.size!=record['bytes']:raise RuntimeError('Unsafe agent-desktop archive member')
                data=source.extractfile(member).read(record['bytes']+1)
                if len(data)!=record['bytes'] or hashlib.sha256(data).hexdigest()!=record['sha256']:
                    raise RuntimeError('agent-desktop executable differs from its lock')
                path=stage/member.name;path.write_bytes(data);path.chmod(0o755)
        fetch(lock['license_source'],stage/'LICENSE',lock['license_sha256'],lock['license_bytes'])
        os.rename(stage,destination)
    return {'agent_desktop_prepared':True,'version':lock['version'],'reused':False,'system_install':False}


def fetch(url,path,digest,size):
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==digest:return
    if not 0<size<=40*1024*1024:raise ValueError('Download size is outside the project budget')
    request=urllib.request.Request(url,headers={'User-Agent':'Torque-Desktop-Phase0'})
    with urllib.request.urlopen(request,timeout=40) as response:data=response.read(size+1)
    if len(data)!=size or hashlib.sha256(data).hexdigest()!=digest:raise RuntimeError('Downloaded artifact differs from its pinned hash')
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.download');temporary.write_bytes(data);os.replace(temporary,path)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download',action='store_true',help='Download and privately extract the pinned dependencies')
    parser.add_argument('--inkscape',action='store_true',help='Also prepare the native Inkscape experiment')
    parser.add_argument('--rgbpaint',action='store_true',help='Also prepare the small native paint experiment')
    parser.add_argument('--agent-desktop',action='store_true',help='Prepare the pinned native accessibility backend privately; does not activate it')
    args=parser.parse_args();lock=json.loads((ROOT/'backend-lock.json').read_text())
    if not args.download:
        print(json.dumps({'backend_present':(ROOT/'vendor/v0.7.47/computer-use-linux').is_file(),
            'inkscape_present':(ROOT/'vendor/inkscape/root/usr/bin/inkscape').is_file(),
            'rgbpaint_present':(ROOT/'vendor/rgbpaint/root/usr/bin/rgbpaint').is_file(),
            'agent_desktop_present':(ROOT/'vendor/agent-desktop/1.3.1/agent-desktop').is_file(),
            'download_started':False,'system_install':False}));return 0
    if sys.platform!='linux' or os.uname().machine!='aarch64' or os.geteuid()==0:
        raise RuntimeError('Prepare this ARM64 bundle as the normal UNO Q user, without sudo')
    if args.agent_desktop:
        result=prepare_agent_desktop()
        if not args.inkscape and not args.rgbpaint:
            print(json.dumps({**result,'services_changed':False,'activated':False}));return 0
    ownership=ROOT/'evidence/inkscape-owned-process.json'
    if args.inkscape and ownership.exists():
        old=json.loads(ownership.read_text());stat=Path('/proc')/str(old['pid'])/'stat'
        if stat.exists():
            fields=stat.read_text().rsplit(')',1)[1].split()
            if fields[0]!='Z' and fields[19]==old['start_tick']:
                raise RuntimeError('Close the owned Inkscape experiment before preparing its bundle')
    binary=ROOT/'vendor/v0.7.47/computer-use-linux'
    fetch(lock['source'],binary,lock['sha256'],lock['bytes']);binary.chmod(0o755)
    fetch(lock['license_source'],binary.with_name('LICENSE'),lock['license_sha256'],lock['license_bytes'])
    dependencies=json.loads((ROOT/'dependency-lock.json').read_text());count=0
    ownership=ROOT/'evidence/rgbpaint-owned-process.json'
    if args.rgbpaint and ownership.exists():
        old=json.loads(ownership.read_text());stat=Path('/proc')/str(old['pid'])/'stat'
        if stat.exists():
            fields=stat.read_text().rsplit(')',1)[1].split()
            if fields[0]!='Z' and fields[19]==old['start_tick']:
                raise RuntimeError('Close the owned rgbPaint experiment before preparing its bundle')
    for group,folder in (('x11_tools','debian'),('inkscape','inkscape'),('rgbpaint','rgbpaint')):
        if group=='inkscape' and not args.inkscape:continue
        if group=='rgbpaint' and not args.rgbpaint:continue
        directory=ROOT/'vendor'/folder;directory.mkdir(parents=True,exist_ok=True)
        for record in dependencies[group]:
            relative=Path(record['Filename'])
            if relative.is_absolute() or '..' in relative.parts or relative.parts[0]!='pool':raise ValueError('Invalid Debian archive path')
            archive=directory/relative.name
            fetch('https://deb.debian.org/debian/'+relative.as_posix(),archive,record['SHA256'],int(record['Size']))
            subprocess.run(['/usr/bin/dpkg-deb','-x',str(archive),str(directory/'root')],check=True,timeout=15,
                env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'})
            count+=1
    print(json.dumps({'prepared':True,'private_archives':count,'system_install':False,'services_changed':False}));return 0


if __name__=='__main__':raise SystemExit(main())
