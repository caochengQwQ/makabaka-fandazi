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
   assert names[6]=='left_wrist_pitch' and names[7]=='right_shoulder_pitch'
   async def sample(park=False):
    st=(await call('get_status'))['status'];ds=st['downstream']
    j=await call('get_joint_state')
    v=np.array([j['joints'][n]['position'] for n in names])
    print('feedback',time.time(),ds['state'],j['age_s'],*v)
    assert j['age_s']<.12 and ds['available'] and not ds['saturated_joints'] and np.isfinite(v).all()
    if park:assert not st['armed'] and not st['runtime']['running'] and st['plan'] is None and ds['state']=='FAULT' and not ds['authorized']
    else:assert st['armed'] and not st['stopped'] and ds['authorized'] and not ds['should_hold'] and ds['state'] in ('DWELL','RUNNING'),ds
    return v
   async def pose():
    ee=(await call('get_ee_state'))['arms']
    print('pose',time.time(),{a:e['position'] for a,e in ee.items()})
    assert all(e['position'][2]<.29 and e['position'][1]>-.13 for e in ee.values())
    return np.array(ee['left']['position'])
   can()
   q=await sample(True)

   await pose()
   assert abs(q[10]-.118)<.01
   try:
    result=await call('resume_motors',confirm=True,arm_session=True)
    assert result['armed'] and all(x.get('success',False) for x in result['steps'])
    assert all(len(result['motors'][bus])==8 and all(x=='Run' for x in result['motors'][bus].values()) for bus in ('can0','can1'))
    assert max(abs(await sample()-q))<.05
    await pose()
   except BaseException:
    await call('stop')
    can()
    raise
asyncio.run(main())
