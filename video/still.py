"""python3 still.py out.jpg scene[:fraction] ...  -> one sheet of stills, for checking."""
import sys, json, subprocess, pathlib, tempfile
from PIL import Image
R=pathlib.Path(__file__).resolve().parent; T=json.loads((R/'build/timing.js').read_text()[len('const TIMING='):])
ids=list(dict.fromkeys(l['scene'] for l in T['lines'])); st={i:next(l['start'] for l in T['lines'] if l['scene']==i)-.25 for i in ids}; st[ids[0]]=0
def at(a):
    n,f=(a.split(':')+['.9'])[:2]; i=ids.index(n); e=st[ids[i+1]] if i+1<len(ids) else T['duration']; return round(st[n]+(e-st[n])*float(f),2)
ts=[at(a) for a in sys.argv[2:]]
with tempfile.TemporaryDirectory() as d:
    subprocess.run(['node','--experimental-websocket','--no-warnings',str(pathlib.Path.home()/'.claude/skills/bangla-motion-video/scripts/render.mjs'),str(R/'index.html'),d+'/f.jpg','--at',','.join(f'{t:g}' for t in ts)],check=True,env={**__import__('os').environ,'SIZE':'1920x1080'})
    im=[Image.open(f'{d}/f-{f"{t:g}".rjust(5,"0")}.jpg').resize((960,540)) for t in ts]
sh=Image.new('RGB',(1930,550*-(-len(im)//2)))
for i,x in enumerate(im): sh.paste(x,(i%2*970,i//2*550))
sh.save(sys.argv[1],quality=85)
