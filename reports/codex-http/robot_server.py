"""Prime Lite robot gateway: OpenAI-compatible /v1/chat/completions that runs a full
Codex agent loop with the lite_robot MCP enabled (ARCHITECTURE.md §2.2).

Port 8789 (HTTPS, same cert/key/api.key as the text API on 8788, which stays untouched).
- one task at a time (429 when busy), 600 s limit
- Codex gets MCP tools only: shell/apps off, read-only sandbox, circle_square_test disabled
- no time limit by default (CODEX_TIMEOUT>0 to set one); client disconnect / Codex failure -> kill agent, then MCP `stop`
- per-request audit log in robot-logs/ (events JSONL, long strings truncated; no key)
"""
import asyncio, fcntl, ipaddress, json, os, secrets, signal, sys, tempfile, time
from datetime import datetime
from pathlib import Path

import httpx, uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[1]
CFG = Path.home() / '.config/codex-http'
KEY = (CFG / 'api.key').read_text().strip()
TOKEN_FILE = Path.home() / '.config/lite-mcp/robot.token'
MCP_URL = 'http://127.0.0.1:8765/mcp'
LOGS = BASE / 'robot-logs'
IP, PORT = '192.168.101.212', int(os.environ.get('ROBOT_GATEWAY_PORT', '8789'))
TIMEOUT = int(os.environ.get('CODEX_TIMEOUT', '0'))  # 0 = 不限时（12-13 用户要求关掉 10 分钟超时）
DISABLED_TOOLS = ['circle_square_test']
EFFORTS = {'minimal', 'low', 'medium', 'high', 'xhigh'}
READONLY_TOOLS = {'capabilities', 'get_status', 'get_joint_state', 'get_ee_state', 'get_gripper_state',
                  'get_camera_image', 'get_depth_image', 'get_point_at_pixel', 'grasp_flow_status', 'grasp_preflight'}
assert len(KEY) > 32
LOGS.mkdir(mode=0o700, exist_ok=True)

# No gateway prompt: Codex runs in the project root and picks up AGENTS.md and .agents/skills itself.


def error(code, msg):
    return JSONResponse({'error': {'message': msg, 'type': 'api_error', 'code': code}}, status_code=code)


def shorten(x, n=4000):
    if isinstance(x, str):
        return x if len(x) <= n else x[:200] + f'…<{len(x)} chars omitted>'
    if isinstance(x, list):
        return [shorten(i, n) for i in x]
    if isinstance(x, dict):
        return {k: shorten(v, n) for k, v in x.items()}
    return x


async def mcp_stop():
    """Emergency stop through MCP (stream stop + cancel planning + disarm)."""
    token = TOKEN_FILE.read_text().strip()
    factory = lambda headers=None, timeout=None, auth=None: httpx.AsyncClient(
        headers=headers, timeout=timeout, auth=auth, trust_env=False)
    try:
        async with streamablehttp_client(MCP_URL, headers={'Authorization': 'Bearer ' + token},
                                         httpx_client_factory=factory) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                res = await asyncio.wait_for(s.call_tool('stop', {}), 30)
                txt = ''.join(getattr(c, 'text', '') for c in res.content)
                return f'stop isError={res.isError} {txt[:300]}'
    except Exception as e:  # report, never raise from the safety path
        return f'stop failed: {type(e).__name__}: {e}'


async def run_agent(prompt, effort, request, log):
    env = {k: v for k, v in os.environ.items()
           if k in ('HOME', 'USER', 'LOGNAME', 'LANG', 'PATH', 'TMPDIR', 'XDG_RUNTIME_DIR',
                    'SSL_CERT_FILE', 'SSL_CERT_DIR') or k.lower().endswith('_proxy')}
    with tempfile.TemporaryDirectory(dir=CFG) as tmp:
        answer = Path(tmp) / 'response'
        cmd = [str(ROOT / 'codex-agent.sh'), '--disable', 'apps',
               '-c', 'mcp_servers.lite_robot.disabled_tools=' + json.dumps(DISABLED_TOOLS)]
        if effort:
            cmd += ['-c', f'model_reasoning_effort="{effort}"']
        cmd += ['exec', '--dangerously-bypass-approvals-and-sandbox', '--skip-git-repo-check', '--ephemeral',
                '--color', 'never', '--json', '-o', str(answer), '-']
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=ROOT, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, start_new_session=True, limit=64 << 20)
        proc.stdin.write(prompt.encode()); await proc.stdin.drain(); proc.stdin.close()
        stats = {'tool_calls': [], 'aborted': None, 'touched_robot': False}

        async def pump_events():
            with log.open('a') as f:
                async for line in proc.stdout:
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    it = ev.get('item') or {}
                    if it.get('type') == 'mcp_tool_call' and it.get('tool') not in READONLY_TOOLS:
                        stats['touched_robot'] = True
                    if ev.get('type') == 'item.completed' and it.get('type') == 'mcp_tool_call':
                        stats['tool_calls'].append(f"{it.get('tool')}:{it.get('status')}")
                    f.write(json.dumps(shorten(ev), ensure_ascii=False) + '\n'); f.flush()

        pump = asyncio.create_task(pump_events())
        errs = asyncio.create_task(proc.stderr.read())
        deadline = time.monotonic() + TIMEOUT if TIMEOUT > 0 else float('inf')
        try:
            while proc.returncode is None:
                try:
                    await asyncio.wait_for(proc.wait(), 1)
                except asyncio.TimeoutError:
                    pass
                if proc.returncode is not None:
                    break
                if time.monotonic() > deadline:
                    stats['aborted'] = 'timeout'; break
                if await request.is_disconnected():
                    stats['aborted'] = 'client disconnected'; break
        finally:
            if proc.returncode is None:
                try: os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                await proc.wait()
        await asyncio.gather(pump, return_exceptions=True)
        diagnostic = (await errs).decode(errors='replace')
        if not stats['aborted'] and (proc.returncode or not answer.exists()):
            stats['aborted'] = f'codex exit {proc.returncode}'
            with log.open('a') as f:
                f.write(json.dumps({'gateway_stderr_tail': diagnostic[-2000:]}, ensure_ascii=False) + '\n')
        text = answer.read_text().strip() if answer.exists() else ''
        return text, stats


async def api(r):
    ip = ipaddress.ip_address(r.client.host)
    if not (ip.is_loopback or ip in ipaddress.ip_network('192.168.100.0/23')):
        return error(403, 'Local clients only')
    if not secrets.compare_digest(r.headers.get('authorization', '').encode(), ('Bearer ' + KEY).encode()):
        return error(401, 'Invalid API key')
    if r.method == 'GET':
        return JSONResponse({'object': 'list', 'gateway': 'prime-lite-robot', 'robot_tools': True,
                             'data': [{'id': 'codex', 'object': 'model', 'created': 0, 'owned_by': 'local-robot'}]})
    body = bytearray()
    async for part in r.stream():
        if len(body) + len(part) > 131072: return error(413, 'Max 128 KiB')
        body.extend(part)
    try:
        req = json.loads(body)
        if not isinstance(req, dict) or req.get('model', 'codex') != 'codex': return error(400, 'Use model codex')
        if req.get('tools') or req.get('n', 1) != 1: return error(400, 'One completion per request, no client tools')
        msgs = req['messages']
        if not isinstance(msgs, list) or not msgs or len(msgs) > 100: raise ValueError
        clean = []
        for m in msgs:
            role = m['role']; v = m['content']
            if isinstance(v, list): v = '\n'.join(i['text'] if i['type'] == 'text' else None for i in v)
            if role not in ('user', 'assistant', 'system', 'developer') or not isinstance(v, str): raise ValueError
            clean.append(dict(role=role, content=v))
        if clean[-1]['role'] != 'user' or not clean[-1]['content'].strip(): raise ValueError
        effort = req.get('reasoning_effort')
        if effort is not None and effort not in EFFORTS: return error(400, 'Bad reasoning_effort')
    except (ValueError, TypeError, KeyError, RecursionError):
        return error(400, 'Expected text messages ending with a user message')
    prompt = '\n\n'.join(
        f"【{ {'system': '工作台系统提示', 'developer': '工作台系统提示', 'user': '操作者指令', 'assistant': '之前的回复'}[m['role']] }】\n{m['content']}" for m in clean)
    with (CFG / 'robot.busy').open('a') as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: return error(429, 'Robot task running, retry later')
        rid = secrets.token_hex(6)
        log = LOGS / f"{datetime.now():%Y%m%d-%H%M%S}-{rid}.jsonl"
        os.close(os.open(log, os.O_CREAT | os.O_WRONLY, 0o600))
        with log.open('a') as f:
            f.write(json.dumps({'gateway_request': {'client': r.client.host, 'effort': effort, 'messages': clean}}, ensure_ascii=False) + '\n')
        print(time.strftime('%F %T'), rid, f'start :{PORT} from', r.client.host, flush=True)
        try:
            text, stats = await run_agent(prompt, effort, r, log)
        except OSError:
            text, stats = '', {'tool_calls': [], 'aborted': 'gateway could not start codex', 'touched_robot': False}
        stop_result = None
        if stats['aborted'] and stats.get('touched_robot'):
            stop_result = await mcp_stop()
        summary = {'id': rid, 'aborted': stats['aborted'], 'tool_calls': stats['tool_calls'], 'mcp_stop': stop_result, 'log': log.name}
        with log.open('a') as f:
            f.write(json.dumps({'gateway_result': summary}, ensure_ascii=False) + '\n')
        print(time.strftime('%F %T'), rid, 'end', json.dumps({k: summary[k] for k in ('aborted', 'mcp_stop')}, ensure_ascii=False), len(stats['tool_calls']), 'tool calls', flush=True)
    if stats['aborted'] and stats['aborted'] != 'client disconnected':
        note = f"[网关] 任务中止：{stats['aborted']}；" + (f"已自动调用 MCP stop（{stop_result}）。" if stop_result else "本次未调用运动类工具，未发 stop。")
        text = (text + '\n\n' + note).strip()
        if 'timeout' == stats['aborted']:
            return JSONResponse({'error': {'message': note, 'type': 'api_error', 'code': 504}, 'x_robot': summary}, status_code=504)
    common = {'id': 'chatcmpl-' + rid, 'created': int(time.time()), 'model': 'codex'}
    msg = {'role': 'assistant', 'content': text}
    if req.get('stream'):
        def chunk(delta, finish):
            return 'data: ' + json.dumps(dict(common, object='chat.completion.chunk', choices=[dict(index=0, delta=delta, finish_reason=finish)]), ensure_ascii=False) + '\n\n'
        return Response(chunk(msg, None) + chunk({}, 'stop') + 'data: [DONE]\n\n', media_type='text/event-stream')
    return JSONResponse(dict(common, object='chat.completion', choices=[dict(index=0, message=msg, finish_reason='stop')], x_robot=summary))


FACE_URL = 'http://127.0.0.1:8767'
FACE_GET = {'state', 'audio'}
FACE_POST = {'say', 'mood', 'poke', 'audio', 'showcase'}


async def face(r):
    """人脸屏控制接口转发（同一把 API key）：GET /face/state|audio，POST /face/say|mood|poke|audio|showcase。
    不经过 Codex、不占机器人锁，任务进行中也能用。"""
    ip = ipaddress.ip_address(r.client.host)
    if not (ip.is_loopback or ip in ipaddress.ip_network('192.168.100.0/23')):
        return error(403, 'Local clients only')
    if not secrets.compare_digest(r.headers.get('authorization', '').encode(), ('Bearer ' + KEY).encode()):
        return error(401, 'Invalid API key')
    name = r.path_params['name']
    if name not in (FACE_GET if r.method == 'GET' else FACE_POST):
        return error(404, 'Face endpoints: GET state|audio, POST say|mood|poke|audio|showcase')
    body = b''
    if r.method == 'POST':
        body = await r.body()
        if len(body) > 8192: return error(413, 'Max 8 KiB')
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=5) as c:
            resp = await c.request(r.method, f'{FACE_URL}/{name}', content=body or None,
                                   headers={'Content-Type': 'application/json'} if body else None)
    except httpx.HTTPError as e:
        return error(502, f'Face not reachable: {type(e).__name__}')
    return Response(resp.content, status_code=resp.status_code, media_type='application/json')


async def logged(r):
    t0 = time.monotonic()
    try:
        resp = await (face(r) if r.url.path.startswith('/face/') else api(r))
    except Exception as e:
        print(time.strftime('%F %T'), 'req', r.client.host, r.method, r.url.path, 'EXC', type(e).__name__, flush=True)
        raise
    resp.headers['X-Gateway'] = 'prime-lite-robot'
    print(time.strftime('%F %T'), f'req :{PORT}', r.client.host, r.method, r.url.path, resp.status_code,
          f'{time.monotonic() - t0:.1f}s', flush=True)
    return resp


app = Starlette(routes=[Route('/v1/models', logged), Route('/v1/chat/completions', logged, methods=['POST']),
                        Route('/face/{name}', logged, methods=['GET', 'POST'])])

if __name__ == '__main__':
    host = '127.0.0.1' if sys.argv[1:] == ['local'] else IP
    tls = {} if host == '127.0.0.1' else dict(ssl_keyfile=str(CFG / 'server.key'), ssl_certfile=str(BASE / 'server.crt'))
    uvicorn.run(app, host=host, port=PORT, proxy_headers=False, access_log=False, log_level='debug' if os.environ.get('GW_DEBUG') else 'info', ws='none', timeout_keep_alive=5, **tls)
