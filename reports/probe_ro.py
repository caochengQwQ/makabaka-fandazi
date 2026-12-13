import asyncio, json, os, sys
from urllib.parse import urlsplit
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765/mcp"
READONLY = ["capabilities", "get_status", "get_joint_state", "get_ee_state", "get_gripper_state"]
def short(x, n=600):
    s = json.dumps(x, ensure_ascii=False, default=str); return s if len(s) <= n else s[:n] + "…"
async def main():
    local = urlsplit(URL).hostname in {"127.0.0.1", "localhost", "::1"}
    token = os.environ.get("MCP_AUTH_TOKEN") if local else None
    headers = {"Authorization": f"Bearer {token}"} if token else None
    async with streamablehttp_client(URL, headers=headers) as (r, w, _):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            print("server:", init.serverInfo.name, init.serverInfo.version, "protocol", init.protocolVersion)
            tools = (await s.list_tools()).tools
            names = [t.name for t in tools]
            print(f"tools ({len(names)}):", ", ".join(names))
            for name in READONLY:
                if name not in names: print(f"\n## {name}: NOT PRESENT"); continue
                res = await s.call_tool(name, {})
                data = res.structuredContent
                if data is None:
                    txt = "".join(getattr(c, "text", "") for c in res.content)
                    try: data = json.loads(txt)
                    except Exception: data = txt
                print(f"\n## {name} isError={res.isError}")
                if name == "capabilities" and isinstance(data, dict):
                    cams = data.get("cameras") or {}
                    print("cameras:", {k: (v.get("available") if isinstance(v, dict) else v) for k, v in cams.items()})
                    print("armed:", data.get("armed"), "modes:", data.get("available_modes"), "interfaces:", data.get("interfaces"))
                print(short(data))
asyncio.run(main())
