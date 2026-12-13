import sys
from look import report,home,mid,high,look,ik,grab
import sys,asyncio,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'mit-fix'/'deployment'))
import os
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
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
   mode=sys.argv[1]
   home=np.array([.0035,-1.474,.2545,-.1192,.2686,.0943,-.0518])
   if mode in ('raise','resume'):
    st=(await call('get_status'))['status']
    assert st['downstream']['state']=='DWELL' and not st['armed'] and st['plan'] is None
    if mode=='raise':await pose()
    await call('arm',confirm=True)
   try:
    base=await sample()
    if mode=='raise':
     assert max(abs(base[:7]-home))<.12
     targets=[base[:7]+f*(mid-base[:7]) for f in [.045]]
    elif mode=='mid':
     targets=[home+f*(mid-home) for f in [.48,1]]
    elif mode=='look':
     assert max(abs(base[:7]-mid))<.08
     targets=[high,(high+look)/2,look]
    else:
     targets=[np.array(json.loads(v)) for v in sys.argv[2:]]
    fixed=np.array([.0284,1.4828,.0928,.25,.2439,.078,-.0184])
    assert max(abs(base[7:]-fixed))<.15
    weak=0
    for target in targets:
     prev=await sample()
     goal=base.copy();goal[:7]=target
     if max(abs(base[7:]-fixed))<.1:goal[7:]=fixed
     if mode=="loaded":weak=0
     speed=.1 if mode=='raise' and np.max(abs(target-home))<.1 else .17
     if mode=="carry":speed=.1
     if mode=="loaded":speed=.13
     dur=max(1.5,np.max(abs(goal-prev))/(speed*.46))
     t=time.monotonic()
     out=await call('move_joints_linear',named=dict(zip(names,goal.tolist())),duration_s=float(dur),speed_scale=speed)
     dur=out['status']['plan']['duration_s']
     while True:
      v=await sample();dt=time.monotonic()-t
      if mode=="carry":
       g=(await call("get_gripper_state"))["command"]["left"]
       if not g["held"] or g["aborted"]:raise RuntimeError("grip",g)
      if mode=="loaded":
       grip=(await call("get_joint_state"))["joints"]["left_gripper"]
       print("guard",grip["position"],grip["effort"])
       weak=weak+1 if abs(grip["effort"])<.085 else 0
       if weak>=4:raise RuntimeError("check grasp",grip)
      expected=prev+(goal-prev)*min(1.,dt/dur)
      if max(abs(v[:7]-expected[:7]))>.12 or max(abs(v[7:]-base[7:]))>.15:raise RuntimeError('tracking',v-expected)
      if dt>dur+.55:break
      await asyncio.sleep(.08)
     p=np.array((await call('get_ee_state'))['arms']['left']['position'])
     aim=report(target)[:3]
     print('stage measured',p,'aim',aim,'error',np.linalg.norm(p-aim),'actual',v[:7],flush=True)
     assert max(abs(v[:7]-target))<=.08 or np.linalg.norm(p-aim)<=.04
   except BaseException:
    await call('stop')
    raise
asyncio.run(main())
