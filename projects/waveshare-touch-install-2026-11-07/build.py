"""Build and freeze the reviewed always-on candidate; never load or install it."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT=Path(__file__).resolve().parent
KERNEL='7.0.0-g122c2c22d838'
FILES=('service.py','manage.py','baseline.py','verify.py','ui_common.py','input_common.py','LICENSE-GPL-2.0')


def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    if os.geteuid()==0 or os.uname().release!=KERNEL or os.uname().machine!='aarch64':
        raise RuntimeError('Build as ordinary arduino on the reviewed kernel')
    names=[*FILES,'build.py',*[str(p.relative_to(ROOT)) for p in (ROOT/'driver').iterdir() if p.is_file()]]
    sources={n:digest(ROOT/n) for n in names}
    tools=ROOT.parent/'waveshare-2-8-dsi/.tools';build=ROOT/'build';build.mkdir(exist_ok=True)
    for p in (ROOT/'driver').iterdir():
        if p.is_file():shutil.copy2(p,build/p.name)
    env=os.environ.copy();env.update(PATH=str(tools/'usr/bin')+':/usr/sbin:/usr/bin:/bin',LD_LIBRARY_PATH=str(tools/'runtime-libs'),LC_ALL='C')
    prefix=str(tools/'usr/bin/aarch64-linux-gnu-')
    cmd=[str(tools/'usr/bin/make'),'-C',str(tools/'usr/src'/('linux-headers-'+KERNEL)),
         'M='+str(build),'ARCH=arm64','CROSS_COMPILE='+prefix,'CC='+prefix+'gcc','HOSTCC='+prefix+'gcc','-j1','modules']
    with (ROOT/'build.log').open('w') as log:
        subprocess.run(cmd,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=180)
    module=build/'torque_gt911.ko'
    meta={key:subprocess.check_output(['/usr/sbin/modinfo','-F',key,str(module)],text=True,timeout=5).strip()
          for key in ('version','srcversion','vermagic','alias','depends')}
    bundle=ROOT/'bundle';bundle.mkdir(exist_ok=True)
    for name in FILES:shutil.copy2(ROOT/name,bundle/name)
    shutil.copy2(module,bundle/module.name)
    m={'schema':1,'kernel':KERNEL,'calibration':{'invert_x':True,'invert_y':True},'module':meta,
       'files':{n:digest(bundle/n) for n in (*FILES,module.name)}}
    m['id']=hashlib.sha256(json.dumps(m,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:20]
    (bundle/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
    spec=importlib.util.spec_from_file_location('package_service',ROOT/'service.py')
    s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s);s.load_manifest(bundle,require_root=False)
    spec=importlib.util.spec_from_file_location('package_manage',ROOT/'manage.py')
    manager=importlib.util.module_from_spec(spec);spec.loader.exec_module(manager)
    unit=ROOT/'evidence/torque-touch.service'
    unit.write_text(manager.unit_text(Path('/usr/local/lib/torque-touch')/m['id']))
    subprocess.run(['/usr/bin/systemd-analyze','verify',str(unit)],text=True,capture_output=True,check=True,timeout=20)
    if sources!={n:digest(ROOT/n) for n in names}:raise RuntimeError('Source changed while building')
    receipt={'manifest':m,'sources':sources,'module_bytes':module.stat().st_size,'command':cmd,
             'systemd_unit_verified':True,'module_loaded':False,'installed':False}
    (ROOT/'evidence/package-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps({'package':m['id'],'module':meta,'bytes':module.stat().st_size,'installed':False},indent=2))


if __name__=='__main__':main()
