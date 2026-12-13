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
   can()
   q=await sample(True)
   assert max(abs(q-[.0564,-1.5568,.246,-.1729,-.055,-.2435,-.1358,-.026,1.496,-.4038,.1196,.4081,.0746,.0337]))<.012
   await pose()
   await asyncio.sleep(.3)
   assert max(abs(await sample(True)-q))<.01
   try:
    result=await call('resume_motors',confirm=True,arm_session=True)
    assert result['armed'] and all(x.get('success',False) for x in result['steps'])
    assert all(len(result['motors'][bus])==8 and all(x=='Run' for x in result['motors'][bus].values()) for bus in ('can0','can1'))
    base=await sample()
    assert max(abs(base-q))<.05
    for _ in range(10):
     await asyncio.sleep(.08)
     assert max(abs(await sample()-base))<.02
    start=await pose()
    prev=base.copy()
    for offset in [-.060,0.]:
     goal=base.copy();goal[3]+=offset
     t=time.monotonic()
     await call('move_joints_linear',named=dict(zip(names,goal.tolist())),duration_s=1.6,speed_scale=.1)
     while True:
      v=await sample();dt=time.monotonic()-t
      expected=prev+(goal-prev)*min(1.,dt/1.6)
      assert max(abs(v-expected))<.05 and max(abs(v[7:]-base[7:]))<.03
      if dt>=2.25:break
      await asyncio.sleep(.055)
     p=await pose()
     print('end',offset,'delta',v[3]-base[3],'ee_mm',(p-start)*1000)
     assert max(abs(v-goal))<.05
     if offset:assert v[3]-base[3]<-.009 and p[1]<start[1]-.003
     else:assert abs(v[3]-base[3])<.02 and np.linalg.norm(p-start)<.015
     prev=goal
   except BaseException:
    await call('stop')
    raise
   finally:
    try:await call('gentle_stop',confirm=True)
    except BaseException:
     await call('stop');can();raise
    can()
asyncio.run(main())
