from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
import asyncio, json, base64, sys, pathlib
root=pathlib.Path(__file__).resolve().parent
async def main():
    token=(pathlib.Path.home()/'.config/lite-mcp/robot.token').read_text().strip()
    async with streamablehttp_client('http://127.0.0.1:8765/mcp',headers={'Authorization':'Bearer '+token}) as (r,w,_):
        async with ClientSession(r,w) as s:
            await s.initialize()
            async def read(name,args):
                assert name in ('capabilities','get_status','get_joint_state','get_gripper_state','get_ee_state','get_camera_image','get_point_at_pixel','get_depth_image','arm','close_gripper','open_gripper','set_gripper','grasp_flow_status','grasp_preflight')
                res=await s.call_tool(name,args)
                data=res.structuredContent
                for c in res.content:
                    if c.type=='image':
                        f=root/('tube_'+name+'_'+args.get('camera','head')+'.jpg')
                        f.write_bytes(base64.b64decode(c.data))
                        print(f)
                if data is None:
                    raw=''.join(getattr(c,'text','') for c in res.content)
                    try: data=json.loads(raw)
                    except ValueError: data=raw
                if isinstance(data,dict) and isinstance(data.get("result"),list) and data["result"]:
                    try: data=json.loads(data["result"][0])
                    except (TypeError,ValueError):pass
                ok=not res.isError and (not isinstance(data,dict) or data.get('ok',True))
                print(name,ok,json.dumps(data,ensure_ascii=False)[:(650 if name=='capabilities' else 3500)],flush=True)
                return ok
            if not await read('capabilities',{}):return
            for x in sys.argv[1:]:
                if x=='tools':
                    for t in (await s.list_tools()).tools:
                        print(t.name,t.description[:300],json.dumps(t.inputSchema,ensure_ascii=False)[:1400]) if t.name in ['close_gripper','set_gripper','open_gripper'] else print(t.name)
                else:
                    name,_,args=x.partition(':')
                    if not await read(name,json.loads(args or '{}')):print('read failed',name)
if __name__=='__main__':asyncio.run(main())
