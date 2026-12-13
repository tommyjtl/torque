"""Open a private-profile Inkscape GUI from the project-local ARM64 bundle."""
import argparse
import json
from pathlib import Path
import resource
import re
import subprocess
import time
from backend import ROOT,environment


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--open',action='store_true',help='Explicitly open the experiment window')
    parser.add_argument('--profile-id',help='Use a fresh, task-specific profile inside the project')
    args=parser.parse_args()
    root=ROOT/'vendor/inkscape/root';runtime=ROOT/'runtime/inkscape'
    if args.profile_id:
        if not re.fullmatch('[a-z0-9-]{1,64}',args.profile_id):parser.error('Invalid task profile identifier')
        runtime=ROOT/'runtime/inkscape-tasks'/args.profile_id
    if not args.open:
        print(json.dumps({'available':(root/'usr/bin/inkscape').is_file(),'window_opened':False}));return 0
    ownership=ROOT/'evidence/inkscape-owned-process.json'
    if ownership.exists():
        old=json.loads(ownership.read_text());stat=Path('/proc')/str(old['pid'])/'stat'
        if stat.exists():
            fields=stat.read_text().rsplit(')',1)[1].split()
            if fields[0]!='Z' and fields[19]==old['start_tick']:raise RuntimeError('The experiment is already open; no second instance started')
    for name in ('profile','config','data','cache'):(runtime/name).mkdir(parents=True,exist_ok=True,mode=0o700)
    blank=ROOT/'evidence'/('inkscape-input-'+str(time.time_ns())+'.svg')
    blank.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480" viewBox="0 0 640 480" style="fill:none;stroke:#000000;stroke-width:2"/>\n')
    env=environment()
    env['LD_LIBRARY_PATH']=str(root/'usr/lib/inkscape')+':'+str(root/'usr/lib/aarch64-linux-gnu')+':'+env['LD_LIBRARY_PATH']
    # Inkscape appends /inkscape to this data prefix.
    env['INKSCAPE_DATADIR']=str(root/'usr/share')
    env['INKSCAPE_LOCALEDIR']=str(root/'usr/share/locale')
    env['INKSCAPE_PROFILE_DIR']=str(runtime/'profile')
    env['XDG_DATA_DIRS']=str(root/'usr/share')+':/usr/local/share:/usr/share'
    for field,name in (('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_CACHE_HOME','cache')):env[field]=str(runtime/name)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    with (ROOT/'evidence/inkscape.log').open('ab') as output:
        tag='TorqueTask'+args.profile_id.replace('-','') if args.profile_id else 'TorquePhase0'
        process=subprocess.Popen([str(root/'usr/bin/inkscape'),'--app-id-tag='+tag,'--with-gui',str(blank)],
            env=env,stdin=subprocess.DEVNULL,stdout=output,stderr=output,start_new_session=True)
    record={'pid':process.pid,'start_tick':Path(f'/proc/{process.pid}/stat').read_text().rsplit(')',1)[1].split()[19],'input_svg':str(blank)}
    ownership.write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps(record));return 0


if __name__=='__main__':raise SystemExit(main())
