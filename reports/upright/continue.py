import sys
from now import report,home
import sys,asyncio,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'mit-fix'/'deployment'))
from switch import can,os,ClientSession,streamablehttp_client
import numpy as np
async def main():
 async with streamablehttp_client('http://127.0.0.1:8765/mcp',headers={'Authorization':'Bearer '+os.environ['MCP_AUTH_TOKEN']}) as (r,w,_):
  async with ClientSession(r,w) as s:
   await s.initialize()
   async def call(name,**args):
    x=await s.call_tool(name,args)
    d=x.structuredContent or json.loads(x.content[0].text)
    if isinstance(d.get('result'),list):d=json.loads(d['result'][0])
    if not name.startswith('get_') and name!='capabilities':
     print(time.time(),name,d,flush=True)
    if x.isError or d.get('ok') is not True:raise RuntimeError(name,str(d)[:360])
    return d
   names=(await call('capabilities'))['joint_names'][:14]
   assert names[3]=='left_elbow_pitch' and names[7]=='right_shoulder_pitch'
   async def sample(park=False):
    st=(await call('get_status'))['status'];ds=st['downstream']
    j=await call('get_joint_state')
    v=np.array([j['joints'][n]['position'] for n in names])
    print('feedback',time.time(),ds['state'],j['age_s'],*v)
    assert j['age_s']<.12 and ds['available'] and not ds['saturated_joints'] and np.isfinite(v).all()
    if park:assert not st['armed'] and not st['runtime']['running'] and st['plan'] is None and ds['state']=='SUSPENDED' and not ds['authorized']
    else:assert st['armed'] and not st['stopped'] and ds['authorized'] and not ds['should_hold'] and ds['state'] in ('DWELL','RUNNING'),ds
    return v
   async def pose():
    ee=(await call('get_ee_state'))['arms']
    print('pose',time.time(),{a:e['position'] for a,e in ee.items()})
    assert all(e['position'][2]<.29 and e['position'][1]>-.13 for e in ee.values())
    return np.array(ee['left']['position'])
   saved=json.loads(next(l for l in open('reports/upright/stable.log') if l.startswith('get_joint_state')).split(' ',2)[2])['joints']
   origin=np.array([saved[n]['position'] for n in names])
   st=(await call('get_status'))['status']
   assert not st['armed'] and st['stopped'] and not st['plan'] and st['downstream']['state']=='DWELL' and st['downstream']['authorized']
   j=await call('get_joint_state')
   assert j['age_s']<.1 and max(abs(origin-[j['joints'][n]['position'] for n in names]))<.012
   try:
    await call('arm',confirm=True)
    base=await sample()
    assert max(abs(base-origin))<.015
    start=await pose()
    prev=base.copy()
    mid=np.array([.71,-.67,-.16,-1.45,.83,-.04,0])
    assert np.linalg.norm(report(base[:7])[:3]-start)<.006
    for frac in [.05,.18,.34,.50,.65,.8,1.]:
     goal=base.copy();goal[:7]=base[:7]+frac*(mid-base[:7])
     prev=await sample()
     dtar=float(max(1.8,np.max(abs(goal-prev))/.041))
     t=time.monotonic()
     out=await call('move_joints_linear',named=dict(zip(names,goal.tolist())),duration_s=dtar,speed_scale=.1)
     dtar=out['status']['plan']['duration_s']
     while True:
      v=await sample();dt=time.monotonic()-t
      expected=prev+(goal-prev)*min(1.,dt/dtar)
      error=max(abs(v-expected))
      if error>.12 or max(abs(v[7:]-base[7:]))>.15:raise RuntimeError('tracking',error,v-expected)
      if dt>dtar+.55:break
      await asyncio.sleep(.045)
     p=np.array((await call('get_ee_state'))['arms']['left']['position'])
     aim=report(goal[:7])[:3]
     print('stage',frac,'measured',p,'aim',aim,'error',np.linalg.norm(p-aim),flush=True)
     assert max(abs(v-goal))<.05 and np.linalg.norm(p-aim)<.028
     if frac==.05:assert p[0]>start[0]+.003
     prev=goal.copy()
   except BaseException:
    await call('stop')
    raise
asyncio.run(main())
