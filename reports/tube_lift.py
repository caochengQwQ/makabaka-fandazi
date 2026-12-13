from tube_read import ClientSession,streamablehttp_client,asyncio,json,sys,pathlib
import time,numpy as np
async def run():
 token=(pathlib.Path.home()/'.config/lite-mcp/robot.token').read_text().strip()
 async with streamablehttp_client('http://127.0.0.1:8765/mcp',headers={'Authorization':'Bearer '+token}) as (r,w,_):
  async with ClientSession(r,w) as s:
   await s.initialize()
   async def call(name,**args):
    res=await s.call_tool(name,args)
    data=res.structuredContent or json.loads(res.content[0].text)
    if isinstance(data.get('result'),list):data=json.loads(data['result'][0])
    if res.isError or data.get('ok') is not True:raise RuntimeError(name,str(data)[:450])
    return data
   cap=await call('capabilities')
   names=cap['joint_names']
   async def status():
    st=(await call('get_status'))['status']
    ds=st['downstream']

    if not ds['available'] or not ds['authorized'] or ds['state']=='FAULT' or ds['saturated_joints'] or ds['should_hold']:raise RuntimeError(ds)
    return st
   async def joints():
    v=await call('get_joint_state')
    if v['age_s']>.12:raise RuntimeError('stale')
    return np.array([v['joints'][n]['position'] for n in names])
   mode=sys.argv[1]
   if mode=='stop':
    print(str(await call('stop'))[:180]);return
   if mode=='parkoff':
    ee=(await call('get_ee_state'))['arms']
    assert all(p['position'][2]<.29 and p['position'][1]>-.13 for p in ee.values())
    print(await call('gentle_stop',confirm=True));return
   if mode=='start':
    st=(await call('get_status'))['status']
    ds=st['downstream']
    assert ds['state']=='SUSPENDED' and ds['available'] and not ds['authorized'] and not ds['active_source'] and st['plan'] is None
    assert all(p['position'][2]<.29 and p['position'][1]>-.13 for p in (await call('get_ee_state'))['arms'].values())
   else:st=await status()
   j0=await joints()
   print(st['armed'],st['downstream']['state'],np.round(j0,4),flush=True)
   if mode=='read':return
   r0=j0[:7]
   if mode=='start':
    assert not st['armed'] and st['stopped']
    assert max(abs(j0[:14]-np.array([.076,-1.487,-.251,-.179,.836,-.013,.028,.0242,1.48,.086,.248,-.77,.117,.031])))<.025
   else:assert st['armed'] and not st['stopped']
   try:
    if mode in ('open','close','neutral'):
     if mode in ('open','neutral'):await call('set_gripper',arm='left',opening_m=.032 if mode=='open' else .024)
     else:await call('close_gripper',arm='left',min_opening_m=.006)
     for k in range(100):
      await asyncio.sleep(.155)
      assert (await status())['armed']
      g=await call('get_gripper_state')
      c=g['command']['left']
      if c['phase'] in ('done','contact'):break
      assert c['phase']=='moving',c
     print(c,g['gap_m'])
     assert c['phase'] in ('done','contact')
     return
    if mode=='start':
     out=await call('resume_motors',confirm=True,arm_session=True)
     print(str(out)[:1250],flush=True)
     await asyncio.sleep(.55)
     st=await status()
     assert st['armed'] and not st['stopped']
     j=await joints()
     assert max(abs(j[:14]-j0[:14]))<.05
     r0=j[:7].copy()
     hold=j[7:14].copy()
     np.save(pathlib.Path(__file__).with_name('tube_single_hold.npy'),hold)
     goal=r0+np.array([.015,.018,0,-.035,0,0,0])
    elif mode=='joint':
     goal=np.array([float(i) for i in sys.argv[2:]])
    else:raise ValueError(mode)
    delta=max(abs(goal-r0))
    assert len(goal)==7 and delta<=.52
    speed=.1 if mode=='start' else .16
    duration=max(1.1,delta/(speed*.5)+.1)
    before=time.monotonic()
    if mode=='joint':
     hold=np.load(pathlib.Path(__file__).with_name('tube_single_hold.npy'))
     assert max(abs(j0[7:14]-hold))<.05
    before=time.monotonic()
    out=await call('move_joints_linear',named=dict(zip(names[:14],np.r_[goal,hold].tolist())),speed_scale=speed,duration_s=duration)
    print('target',goal,'seconds',duration,flush=True)
    while True:
     st=await status()
     j=await joints()
     dt=time.monotonic()-before
     expected=r0+(goal-r0)*min(1,dt/duration)
     if not st['armed'] or st['stopped'] or max(abs(j[:7]-expected))>.066 or max(abs(j[7:14]-hold))>.05 or max(abs(j[7:14]-j0[7:14]))>.03:raise RuntimeError('tracking',dt,j,expected,st['downstream'])
     if dt>=duration+.55:break
     await asyncio.sleep(.064)
    print('actual',np.round(j,5),'err',np.round(goal-j[:7],4))
    if max(abs(j[:7]-goal))>.05 or (delta>.025 and max(abs(j[:7]-r0))<.009):raise RuntimeError('miss')
    ee=(await call('get_ee_state'))['arms']
    print('ee', {a:np.round(p['position'],4) for a,p in ee.items()})
    assert ee['right']['position'][2]<.29 and ee['right']['position'][1]>-.13
   except BaseException:
    print('STOP',str(await call('stop'))[:180],flush=True)
    raise
if __name__=='__main__':asyncio.run(run())
