"""Read-only XDG application inventory. Metadata does not authorize a launch."""
import configparser
import hashlib
import json
from pathlib import Path
import shutil
from launch_recipes import MAC_ID,MAC_VERSION,mac_recipe,mac_shortcut


class AppRegistry:
    def __init__(self,project=None,home=None,system_dirs=None):
        self.project=Path(project or Path(__file__).resolve().parent)
        self.home=Path(home or Path.home())
        self.system_dirs=[Path(p) for p in (system_dirs if system_dirs is not None else ('/usr/local/share/applications','/usr/share/applications'))]
        self.entries={};self.errors=[]

    def scan(self):
        self.entries={};self.errors=[];seen=set()
        roots=[self.home/'.local/share/applications',*self.system_dirs]
        sources=[]
        for root in roots:
            sources.extend((p,'desktop:'+p.relative_to(root).as_posix().replace('/','-')) for p in sorted(root.rglob('*.desktop')))
        sources.extend((p,'shortcut:'+p.name) for p in sorted((self.home/'Desktop').glob('*.desktop')))
        if len(sources)>1024:raise RuntimeError('App inventory exceeds the bounded scan limit')
        for path,identity in sources:
            if identity in seen:continue
            seen.add(identity)  # A user Hidden=true entry also shadows the system entry.
            try:
                if path.stat().st_size>65536:raise ValueError('oversized entry')
                raw=path.read_bytes();parser=configparser.ConfigParser(interpolation=None,strict=False)
                parser.read_string(raw.decode('utf-8'));entry=parser['Desktop Entry']
                if entry.get('Type')!='Application' or entry.getboolean('Hidden',fallback=False) or entry.getboolean('NoDisplay',fallback=False):continue
                only=entry.get('OnlyShowIn','').split(';');excluded=entry.get('NotShowIn','').split(';')
                if only!=[''] and 'XFCE' not in only:continue
                if 'XFCE' in excluded:continue
                name=entry.get('Name','').strip()
                if not name or any(ord(c)<32 for c in name):continue
                trial=entry.get('TryExec','')
                available=bool(shutil.which(trial)) if trial else True
                self.entries[identity]={'id':identity,'name':name,'source':'xdg-desktop-entry',
                    'launcher':str(path),'fingerprint':hashlib.sha256(raw).hexdigest(),
                    'categories':[c for c in entry.get('Categories','').split(';') if c],
                    'window_class':entry.get('StartupWMClass') or None,'available':available,
                    'launch_kind':'registered-app'}
                if mac_shortcut(self.project,entry.get('Exec','')):
                    try:
                        mac_recipe(self.project);self.entries[identity]['recipe_id']=MAC_ID
                    except (OSError,RuntimeError,KeyError,ValueError):self.entries[identity]['available']=False
            except (OSError,ValueError,KeyError,configparser.Error):self.errors.append(str(path))
        bundle=self.project/'vendor/inkscape/root/usr/bin/inkscape'
        self.entries['project:inkscape']={'id':'project:inkscape','name':'Inkscape (Torque experiment)',
            'source':'project-bundle','available':bundle.is_file(),'launch_kind':'owned-private-profile',
            'categories':['Graphics'],'window_class':'inkscape','version':'1.4-6'}
        self.entries['project:rgbpaint']={'id':'project:rgbpaint','name':'rgbPaint (Torque experiment)',
            'source':'project-bundle','available':(self.project/'vendor/rgbpaint/root/usr/bin/rgbpaint').is_file(),
            'launch_kind':'owned-private-profile','categories':['Graphics'],'window_class':'rgbpaint','version':'0.8.7-7'}
        try:mac_recipe(self.project);mac_available=True
        except (OSError,RuntimeError,KeyError,ValueError):mac_available=False
        self.entries[MAC_ID]={'id':MAC_ID,'name':'Little Macintosh','source':'reviewed-desktop-recipe',
            'available':mac_available,'recipe_id':MAC_ID,'launch_kind':'reviewed-private-browser',
            'categories':['Emulator'],'window_class':'chromium','version':MAC_VERSION}
        return list(self.entries.values())

    def resolve(self,query):
        if not self.entries:self.scan()
        if query in self.entries:matches=[self.entries[query]]
        else:
            query=query.casefold().strip()
            matches=[e for e in self.entries.values() if e['name'].casefold()==query]
            if query=='inkscape' and not matches:matches=[self.entries['project:inkscape']]
            if query=='rgbpaint' and not matches:matches=[self.entries['project:rgbpaint']]
        if len(matches)!=1:raise ValueError('App name is missing or ambiguous; use a registry ID')
        if not matches[0]['available']:raise RuntimeError('The registered application is unavailable')
        return dict(matches[0])

    def save(self,path):
        import os
        target=Path(path);target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        temporary=target.with_name(target.name+'.new')
        temporary.write_text(json.dumps({'schema':1,'apps':list(self.entries.values()),'unreadable_entries':self.errors},indent=2)+'\n')
        temporary.chmod(0o600);os.replace(temporary,target)

    def validate_launcher(self,identity):
        """Recheck source bytes before a future authorized OS launch adapter."""
        entry=self.resolve(identity)
        if entry['source']=='xdg-desktop-entry':
            raw=Path(entry['launcher']).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=entry['fingerprint']:raise RuntimeError('Launcher changed; refresh the app registry')
        if entry.get('recipe_id')==MAC_ID:mac_recipe(self.project)
        return entry
