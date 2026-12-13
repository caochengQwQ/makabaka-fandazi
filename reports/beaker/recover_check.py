from tube_read import ClientSession,streamablehttp_client,asyncio,json,pathlib
import time
async def main():
 token=(pathlib.Path.home()/'.config/lite-mcp/robot.token').read_text().strip()
 async with streamablehttp_client('http://127.0.0.1:8765/mcp',headers={'Authorization':'Bearer '+token}) as (r,w,_):
  async with ClientSession(r,w) as s:
   await s.initialize()
   async def call(name,**args):
    res=await s.call_tool(name,args)
    d=res.structuredContent or json.loads(res.content[0].text)
    if isinstance(d.get('result'),list):d=json.loads(d['result'][0])
    if res.isError or d.get('ok') is not True:raise RuntimeError(name,str(d)[:1400])
    return d
   names=(await call('capabilities'))['joint_names'][:14]
   async def read():
    st=(await call('get_status'))['status']
    j=await call('get_joint_state')
    assert j['age_s']<.12 and not st['armed'] and st['plan'] is None
    return st['downstream'],[j['joints'][n]['position'] for n in names]
   ds,q=await read()
   assert ds['state']=='FAULT' and not ds['authorized']
   assert all(p['position'][2]<.29 and p['position'][1]>-.13 for p in (await call('get_ee_state'))['arms'].values())
   await asyncio.sleep(.35)
   ds2,q2=await read()
   assert ds2['state']=='FAULT' and not ds2['authorized'] and max(abs(a-b) for a,b in zip(q,q2))<.01
   assert max(abs(a-b) for a,b in zip(q,[.0572,-1.5583,.2364,-.1725,-.055,-.2443,-.1358,-.0525,1.51,-.4042,.0682,.4226,.0715,.0341]))<.02
   print('start',time.time(),ds['state'],flush=True)
   try:
    d=await call('resume_motors',confirm=True,arm_session=False)
    print(time.time(),d,flush=True)
    assert d['armed']==False
    for i in range(40):
     ds,v=await read()
     assert ds['authorized'] and ds['state']=='DWELL' and not ds['should_hold'] and not ds['saturated_joints'],ds
     delta=max(abs(a-b) for a,b in zip(q,v))
     if i%10==0:print(i,ds['state'],delta,v[7:9],flush=True)
     assert delta<.05,delta
     await asyncio.sleep(.1)
   except BaseException:
    print('stop', (await call('stop'))['ok'],flush=True);raise
   finally:
    print('gentle_stop',await call('gentle_stop',confirm=True),flush=True)
asyncio.run(main())
