from tube_read import *
import time
async def park():
 token=(pathlib.Path.home()/'.config/lite-mcp/robot.token').read_text().strip()
 async with streamablehttp_client('http://127.0.0.1:8765/mcp',headers={'Authorization':'Bearer '+token}) as (r,w,_):
  async with ClientSession(r,w) as s:
   await s.initialize()
   async def call(n,**args):
    x=await s.call_tool(n,args)
    v=x.structuredContent or json.loads(x.content[0].text)
    if isinstance(v.get('result'),list):v=json.loads(v['result'][0])
    print(time.time(),n,v,flush=True)
    assert not x.isError and v['ok'] is True
    return v
   await call('capabilities')
   st=(await call('get_status'))['status']
   ds=st['downstream']
   assert st['armed'] and not st['stopped'] and not st['plan'] and not st['planning'] and ds['state']=='DWELL' and ds['authorized'] and not ds['should_hold'] and not ds['saturated_joints']
   assert (await call('get_joint_state'))['age_s']<.12
   for a in (await call('get_ee_state'))['arms'].values():
    assert a['position'][2]<.29 and a['position'][1]>-.13
   try:
    v=await call('gentle_stop',confirm=True)
    st=(await call('get_status'))['status']
    j=await call('get_joint_state')
    await call('get_ee_state')
    assert all(len(v['motors'][b])==8 and set(v['motors'][b].values())=={'Reset'} for b in ('can0','can1'))
    assert all(i.get('success',i.get('settled')) and i['exit']==0 for i in v['steps'])
    assert v['move']['state_name']=='SUSPENDED' and v['move']['bridge_mode_name']=='HOLD' and not st['armed'] and not st['downstream']['authorized'] and not st['plan'] and j['age_s']<.12
   except BaseException:
    await call('stop')
    raise
asyncio.run(park())
