import sys,json,subprocess,math
uv=[(600,573),(535,530),(649,613),(615,535),(558,599),(430,550),(750,550),(697,695),(468,685),(750,375),(490,355),(800,300),(430,320),(410,190),(615,160),(600,100),(900,150)]
if sys.argv[1:]: uv=[tuple(map(int,a.split(","))) for a in sys.argv[1:]]
args=['get_point_at_pixel:'+json.dumps(dict(u=u,v=v,window_px=5,inline_preview=False)) for u,v in uv]
for line in subprocess.check_output([sys.executable,'reports/beaker/leftonly/tube_read.py','get_camera_image']+args,text=True).splitlines():
    if line.startswith('get_point_at_pixel True'):
        p=json.loads(line.split(' ',2)[2])['point']
        x,y,z=-p['x'],-.108275+(p['y']-p['z'])/math.sqrt(2),1.01-(p['y']+p['z'])/math.sqrt(2)
        print(p['u'],p['v'],'xyz, horizontal distance, spread mm',*(round(1000*i) for i in (x,y,z,math.hypot(x,y),p['spread_m'])))
    elif 'False' in line:print(line[:180])
