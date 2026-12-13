"""Explicit, pinned frontend-only dependency preparation. Never mutates current."""
from contextlib import contextmanager
import importlib.metadata
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile

WHEELS={
    'prompt_toolkit-3.0.53-py3-none-any.whl':
        ('prompt-toolkit==3.0.53','01c0891d7f9237d5e339f7d3e42cdae80b7534abb1c7c0e3352efba6231492f2'),
    'wcwidth-0.2.13-py2.py3-none-any.whl':
        ('wcwidth==0.2.13','3da69048e4540d84af32131829ff948f1e022c1c6bdb8d6102117aac784f6859'),
}


def validate(directory,before,after):
    """Allow only the reviewed additions, with all existing requirements intact."""
    from .update import digest
    expected=list(before)
    for requirement,_ in WHEELS.values():
        name=requirement.split('==')[0].replace('_','-').lower()
        matches=[item for item in before if item.split('==')[0].replace('_','-').lower()==name]
        if matches and matches!=[requirement]:raise RuntimeError('Existing frontend dependency differs from reviewed pin')
        if not matches:expected.append(requirement)
    if after!=expected:raise RuntimeError('Frontend bundle permits only the two pinned frontend additions')
    directory=Path(directory)
    if directory.is_symlink() or not directory.is_dir():raise RuntimeError('Frontend bundle must be a regular directory')
    for name,(_,checksum) in WHEELS.items():
        path=directory/name
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or digest(path)!=checksum:
            raise RuntimeError('Frontend wheel hash or regular-file check failed: '+name)
    return directory


@contextmanager
def seed(previous,directory,before,after):
    from .update import digest
    directory=validate(directory,before,after)
    old_site=next((previous/'runtime/python/lib').glob('python*/site-packages'))
    installed={d.metadata['Name'].lower().replace('_','-'):d.version
               for d in importlib.metadata.distributions(path=[str(old_site)])}
    wanted={requirement.split('==')[0]:requirement.split('==')[1] for requirement,_ in WHEELS.values()}
    if any(name in installed and installed[name]!=version for name,version in wanted.items()):
        raise RuntimeError('Installed frontend dependency differs from the reviewed pin; no automatic upgrade')
    if all(installed.get(name)==version for name,version in wanted.items()):
        yield previous
        return
    parent=Path.home()/'.cache/torque/frontend-bundle-seeds'
    parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    size=sum(p.stat().st_size for p in previous.rglob('*') if p.is_file() and not p.is_symlink())
    if shutil.disk_usage(parent).free<size+64*1024*1024:
        raise RuntimeError('Insufficient home storage for the isolated frontend dependency seed')
    with tempfile.TemporaryDirectory(prefix='reviewed-',dir=parent) as temporary:
        candidate=Path(temporary)/'release'
        shutil.copytree(previous,candidate,symlinks=True,ignore=shutil.ignore_patterns('__pycache__','.cache'))
        wheels=candidate/'runtime/frontend-wheels';wheels.mkdir(exist_ok=True)
        for name,(_,checksum) in WHEELS.items():
            shutil.copyfile(directory/name,wheels/name)
            if digest(wheels/name)!=checksum:raise RuntimeError('Frontend wheel changed during copying')
        lock=wheels/'requirements.lock'
        lock.write_text(''.join(requirement+' --hash=sha256:'+checksum+'\n'
                                for requirement,checksum in WHEELS.values()))
        python=candidate/'runtime/python/bin/python'
        env={'HOME':str(Path.home()),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8',
             'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1'}
        result=subprocess.run([str(python),'-I','-m','pip','--isolated','install','--no-index',
            '--no-deps','--require-hashes','--find-links',str(wheels),'-r',str(lock)],
            env=env,capture_output=True,text=True,timeout=120)
        if result.returncode:raise RuntimeError('Offline frontend dependency installation failed: '+result.stderr[-1500:])
        site=next((candidate/'runtime/python/lib').glob('python*/site-packages'))
        actual={d.metadata['Name'].lower().replace('_','-'):d.version
                for d in importlib.metadata.distributions(path=[str(site)])}
        if actual!={**installed,**wanted}:raise RuntimeError('Frontend bundle changed unrelated distribution versions')
        yield candidate
