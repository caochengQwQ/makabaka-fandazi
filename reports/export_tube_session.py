"""Offline record of the successful GPT (Codex) tube-into-beaker run, 2026-12-12 19:04-19:56.
Modelled on export_eggplant_session.py. Read-only on the robot: never executes recorded commands.
Run from the project root: python3 reports/export_tube_session.py"""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape as h
from collections import Counter
import json, re, base64, hashlib, zipfile, csv, shutil, io, os, bisect
from PIL import Image
os.umask(0o077)
tid = '01a269ec-73ea-7890-9b5e-283efbd4351a'
src, = (Path.home()/'.codex/sessions/2026/12/12').glob('*'+tid+'.jsonl')
root = Path('reports/PrimeLite-20261212-tube')
if root.exists(): shutil.rmtree(root)
root.mkdir()
TZ = ZoneInfo('Asia/Shanghai')
def dump(o): return json.dumps(o, ensure_ascii=False)
def file(s):
    p = root/s; p.parent.mkdir(exist_ok=True, parents=True); return p
def txt(s, t): file(s).write_text(t, encoding='utf-8')
def copy(p, dst=None): shutil.copyfile(p, file(dst or p))
def sha(b): return hashlib.sha256(b).hexdigest()
def csvout(s, rows):
    with file(s).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
def jsonl(s, rows): txt(s, ''.join(dump(r)+'\n' for r in rows))
def tm(x): return x['time'][11:23]
roles = {'user': '用户', 'commentary': '过程更新', 'final_answer': '助手答复', 'notice': '现场确认请求',
         'interrupt': '会话中断', 'context': '用户提供的项目与环境信息'}
ev = []; messages = []; calls = []; cmd = []; views = []; active = None; images = []; last = None
for line in src.open():
    v = json.loads(line); x = v['payload']; t = x.get('type')
    ts = datetime.fromisoformat(v['timestamp'].replace('Z', '+00:00')).astimezone(TZ).isoformat(timespec='milliseconds')
    def add(kind, **kw):
        r = dict(seq=len(ev)+1, time=ts, kind=kind, **kw); ev.append(r); return r
    if v['type'] == 'response_item':
        if t == 'message' and x['role'] in ('user', 'assistant'):
            if x['role'] == 'assistant' and x.get('phase') not in ('commentary', 'final_answer'): continue
            value = '\n'.join(c['text'] for c in x['content'] if c['type'] in ('input_text', 'output_text'))
            role = x.get('phase') or 'user'
            if value.startswith(('# AGENTS.md instructions', '<environment_context>')): role = 'context'
            r = add(role, text=value)
            if role != 'context': messages.append(r)
            if role == 'user' and value.startswith('你参考之前那次打包的zip'): last = ts; break
        elif t in ('custom_tool_call', 'function_call'):
            assert active is None
            arg = x['input'] if 'input' in x else x['arguments']
            active = add('call', tool=x['name'], call_id=x['call_id'], input=arg)
            calls.append(active)
            if x['name'] == 'request_user_input_async':
                q = json.loads(arg)['questions'][0]
                messages.append(add('notice', text=q['title']+'\n选项：'+' / '.join(q['options']), call_id=x['call_id']))
        elif t in ('custom_tool_call_output', 'function_call_output'):
            assert active and active['call_id'] == x['call_id']
            out = x['output']; parts = []
            for elem in (out if isinstance(out, list) else [dict(type='input_text', text=out)]):
                if elem['type'] == 'input_text': parts.append(dict(type='text', text=elem['text']))
                elif elem['type'] == 'input_image':
                    vw = views[len(images)]
                    assert vw['call_id'] == active['call_id']
                    enc = elem['image_url'].split(',', 1)[1]
                    b = base64.b64decode(enc, validate=True)
                    im = Image.open(io.BytesIO(b)); im.verify()
                    name = f"frames/{len(images)+1:03d}_{tm(vw).replace(':', '').replace('.', '-')}_{Path(vw['source']).stem}." + ('jpg' if im.format == 'JPEG' else 'png')
                    file(name).write_bytes(b)
                    vw.update(file=name, width=im.width, height=im.height, sha256=sha(b))
                    parts.append(dict(type='image', file=name)); images.append(vw)
                else: raise ValueError(elem['type'])
            add('result', call_id=active['call_id'], parts=parts)
            active = None
    elif v['type'] == 'event_msg':
        if t == 'turn_aborted': messages.append(add('interrupt', text='用户中断了本轮对话。'))
        if t != 'item_completed': continue
        it = x.get('item', {})
        if it.get('type') == 'CommandExecution':
            assert active
            cmd.append(add('shell', call_id=active['call_id'], **{k: it[k] for k in ['command', 'cwd', 'status', 'exit_code', 'duration', 'aggregated_output']}))
        if it.get('type') == 'ImageView':
            assert active
            views.append(add('image_view', call_id=active['call_id'], source=it['path'].removeprefix('file://')))
assert last and not active and len(views) == len(images) == 130 and len(cmd) == 322, (len(views), len(images), len(cmd))
assert len(calls) == sum(e['kind'] == 'result' for e in ev) == 167
print(len(ev), Counter(e['kind'] for e in ev))
parents = {e['call_id']: e['seq'] for e in calls}
for e in ev:
    if 'call_id' in e: e['call_seq'] = parents[e['call_id']]
bycall = {e['seq']: [] for e in calls}
for e in ev:
    if 'call_seq' in e and e['kind'] != 'call': bycall[e['call_seq']].append(e)
for e in ev:
    if e['kind'] == 'context': txt(f"context/context-{e['seq']:03d}.txt", e['text'])
for c in cmd:
    d = c['duration']; c['duration_s'] = round(d['secs']+d['nanos']/1e9, 3) if isinstance(d, dict) else d
jsonl('record/events.jsonl', ev)
jsonl('record/commands.jsonl', cmd)
jsonl('record/dialogue.jsonl', messages)
csvout('record/frames.csv', [{k: r[k] for k in ('seq', 'time', 'call_seq', 'source', 'file', 'width', 'height', 'sha256')} for r in images])
dialog = ['# Prime Lite · 试管竖放入烧杯 · 会话实录', '2026 年 12 月 12 日，上海时间。执行者为 Codex（GPT）。编号对应完整时间线。']
for e in messages: dialog.extend([f"## {tm(e)}　{roles[e['kind']]}　#{e['seq']:03d}", e['text']])
txt('dialogue.md', '\n\n'.join(dialog)+'\n')

# --- scripts and camera files produced in this run (reports/place19), plus local modules they import
p19 = Path('reports/place19')
p19_files = sorted(p for p in p19.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
for p in p19_files: copy(p)
for p in ['reports/tube_check.py', 'reports/eggplant_ik.py']: copy(p)  # imported via PYTHONPATH=reports:reports/place19
# --- reference material the run read before starting (snapshot now; created before 19:04)
refs = ['AGENTS.md', '.agents/skills/prime-lite-mcp-readiness/SKILL.md', '.agents/skills/prime-lite-guarded-pick-place/SKILL.md',
        'reports/rosenv.sh', 'reports/codex-task-tube-into-beaker.md', 'reports/codex-tube/assessment.md',
        'incoming/prime-lite-handoff-20261212/main-control/MCP-GUIDE.md',
        'lite_hackthon_repo-main/lite_ws/src/lite_mcp_server/docs/mcp_usage.md']
for p in refs:
    if Path(p).is_file(): copy(p, 'context/'+p.replace('/', '__')+'.txt')
ws = Path('lite_hackthon_repo-main/lite_ws/src')
copy(ws/'lite_move_controller/lite_ik_node/config/model/lite_000_asm.urdf')
mdir = ws/'lite_motor_controller/lite_description/meshes'
# exactly the meshes tube_check.surfs loads (collision if present, else visual), as eggplant_ik.mesh() resolves them
for arm in ('left', 'right'):
    for s in ('wrist_pitch', 'wrist_roll' if arm == 'left' else 'wrist_roll_motor', 'wrist_yaw_motor', 'gripper_finger_left', 'gripper_finger_right'):
        p = mdir/f'{arm}_{s}_link_collision.stl'
        copy(p if p.exists() else mdir/f'{arm}_{s}_link_visual.stl')

# --- depth cache files written during the run, paired with the nearest earlier call
t0, t1 = ev[0]['time'][11:19].replace(':', ''), ev[-1]['time'][11:19].replace(':', '')
call_times = [(c['time'][11:19].replace(':', ''), c['seq']) for c in calls]
depth = []
for p in sorted((Path.home()/'.cache/lite_vision/depth').glob('20261212_*')):
    m = re.fullmatch(r'20261212_(\d{6})_(pixel_(\d+)_(\d+)\.png|depth(?:_preview)?\.png|points\.pcd)', p.name)
    if not m or not t0 <= m[1] <= t1: continue
    i = bisect.bisect_right([a for a, _ in call_times], m[1]) - 1
    name = 'depth/'+p.name; copy(p, name)
    depth.append(dict(file=name, local_time=m[1], call_seq=call_times[max(i, 0)][1], u=m[3] or '', v=m[4] or '', sha256=sha(p.read_bytes())))
if depth: csvout('record/depth.csv', depth)
print('depth', len(depth))

# --- one row per shell command that ran a script of this run
scripts = []
for c in cmd:
    found = re.findall(r'python3\s+(?:-[uB]\s+)*(\S+\.py)([^\n;|&]*)', c['command'][-1])
    if not found: continue
    o = c['aggregated_output']; lines = [l for l in o.strip().splitlines() if l.strip()]
    for s, args in found:
        scripts.append(dict(call_seq=c['call_seq'], shell_seq=c['seq'], end_time=c['time'], script=Path(s).name, args=args.strip()[:120],
                            exit_code=c['exit_code'], duration_s=c['duration_s'], ok_false=o.count('"ok": false')+o.count("'ok': False"),
                            traceback='Traceback' in o, last_line=(lines[-1][:200] if lines else '')))
csvout('record/scripts.csv', scripts)
print('script runs', len(scripts), Counter(r['script'] for r in scripts).most_common(6))

kinds = {**roles, 'shell': '终端执行', 'image_view': '图像查看', 'call': '工具调用', 'result': '工具返回'}
def body(e):
    k = e['kind']
    if k == 'call': return e['tool']+'\n'+e['input']
    if k == 'shell':
        return f"工作目录  {e['cwd']}\n退出码  {e['exit_code']}　耗时  {e['duration_s']} s\n"+' '.join(e['command'][:2])+'\n'+e['command'][-1]+'\n\n── 终端记录 ──\n'+(e['aggregated_output'] or '')
    if k == 'result': return ''.join(p.get('text') if p['type'] == 'text' else '\n[图像 '+p['file']+']\n' for p in e['parts'])
    if k == 'image_view': return e['source']+'\n'+e['file']
    return e['text']
def heading(e):
    return f"#{e['seq']:03d}  {tm(e)}  {kinds[e['kind']]}"+(f"  ↳ #{e['call_seq']:03d}" if e.get('call_seq') and e['kind'] != 'call' else '')
txt('timeline.txt', '\n\n'.join('─'*64+'\n'+heading(e)+'\n'+body(e) for e in ev)+'\n')

def first_view(stem_pred, default=None):
    for vw in images:
        if stem_pred(Path(vw['source']).stem): return vw
    return default
users = [e for e in messages if e['kind'] == 'user']
finals = [e for e in messages if e['kind'] == 'final_answer']
mcount = Counter(e['kind'] for e in messages)
gallery = [(images[0], '最初桌面'),
           (first_view(lambda s: s.startswith('slip')) or first_view(lambda s: 'verifydrop' in s), '第一次滑脱'),
           (first_view(lambda s: s.startswith('fault')) or first_view(lambda s: s.startswith('cause')), '右臂故障后'),
           (first_view(lambda s: s.startswith('grasp3')), '第二次夹取'),
           (first_view(lambda s: s.startswith('in33')), '下放入杯'),
           (first_view(lambda s: s == 'result'), '放置结果')]
gallery = [(vw, l) for vw, l in gallery if vw]
txt('README.md', f"""# Prime Lite · 试管竖放入烧杯

2026 年 12 月 12 日 · 上海时间 · {tm(ev[0])} 至 {tm(ev[-1])} · 执行者 Codex（GPT），通过 MCP `lite_robot` 控制真机

解压后用浏览器打开 [index.html](index.html)。所有内容都可以在本机查看。若只想看发言，请读 [dialogue.md](dialogue.md)。[timeline.txt](timeline.txt) 按顺序列出文字、命令、结果和图像文件名。最终照片见 [reports/place19/result.jpg](reports/place19/result.jpg)。

## 任务经过

- 用户要求把桌面上横放的试管竖着放进烧杯。头部相机定位试管（红盖朝近端）和右侧的烧杯，选用左臂，按红盖朝上规划。左臂先分段抬到桌沿外侧。
- 左腕画面中桌子近端有人坐着，腿部靠近左臂。Codex 暂停并发出确认请求，用户确认后继续。
- 第一次：左夹爪夹住红盖，接触间距约 4.4 厘米。抬升转直过程中试管滑脱，滚到左侧桌沿。夹爪仍报持物，但画面显示已空，双臂停止。用户把试管放回桌面中间。
- 第二次：改夹红盖后方的管身，转腕和减小夹持力都没能让管底转下。用户提议用另一只手帮忙或把烧杯拿过来，右臂外移抬过桌沿。
- 右臂接近观察位时，右肩偏航和右肘俯仰（CAN ID 23、24）同时报 `0x02` 栅极驱动故障，右臂 ID 23–28 通信中断约 1.4 秒。控制器转为纯阻尼，双臂下沉，试管回落桌面。记录的温度为 26–29 °C，不支持过热的判断，更可能是供电或接线问题。用户检修后重连，故障码清零。
- 按用户指示执行 `gentle_stop`、`resume_motors`，16 台电机恢复 Run，右臂低位小幅验证通过。
- 第三次：左臂夹管身近端，接触宽度约 4 厘米，在空旷桌面上方减小夹持力让管底下转、红盖卡在两指外侧，再竖直抬到杯沿上方，用头图对准杯口后分段下放。试管放入烧杯，红盖朝上，管身略靠杯壁，双臂退回低位，故障未复发。
- 完成时机器人仍保持使能。用户随后提醒，Codex 补做 `gentle_stop`：16 台电机 Reset，Move SUSPENDED，MCP 解除授权。没有关闭 ROS 或 MCP 服务。

## 档案范围

从本线程首条用户提供的项目说明起，至用户提出打包请求止（含请求本身）。之后的打包过程、中断以及本导出操作都不计入。事件按本地 Codex 会话文件顺序编号，时间为记录写入的时间，可能晚于物理动作或拍照时刻。没有导出隐藏的系统或开发者指令、内部推理、认证令牌或其他线程。用户提供的项目说明及环境单列在 context 目录和时间线里。

| 文件 | 内容 |
| --- | --- |
| record/events.jsonl | {len(ev)} 条事件。用 seq 定位，用 call_seq 或 call_id 关联。保留工具输入和返回文本，内嵌图片转成相对路径 |
| record/dialogue.jsonl | {mcount['user']} 条用户消息（含打包请求）、{mcount['commentary']} 条过程更新、{mcount['notice']} 次现场确认请求、{mcount['final_answer']} 条答复、{mcount['interrupt']} 次中断 |
| record/commands.jsonl | {len(cmd)} 条终端执行记录。包含展开后的命令、工作目录、耗时、退出码和记录到的输出 |
| record/scripts.csv | {len(scripts)} 次脚本运行。列出脚本名、参数、退出码、耗时、输出中的 `ok: false` 次数、是否有 Traceback 和最后一行输出 |
| frames/ 和 record/frames.csv | {len(images)} 次查看的图像及索引。按查看事件保留，可能重复。查看时间与拍摄时间不同 |
| depth/ 和 record/depth.csv | {len(depth)} 份会话时段内的深度缓存文件，按时间配到最近的前一次调用 |
| reports/place19/ | 本次运行目录的完整快照：{sum(p.suffix == '.py' for p in p19_files)} 份脚本、各步日志、腕图、头图和裁剪图，共 {len(p19_files)} 个文件（不含 __pycache__） |
| reports/tube_check.py、reports/eggplant_ik.py | 脚本通过 `PYTHONPATH=reports:reports/place19` 导入的本地模块 |
| context/ 和 lite_hackthon_repo-main/ | 项目说明、技能、任务说明、参考文档快照，以及 IK 用到的 URDF 与网格。未打包整个软件仓库或运行环境 |
| SHA256SUMS | 包内除校验表自身以外的每个文件的 SHA-256，可在解压目录运行 `sha256sum -c SHA256SUMS` 核验 |

## 阅读注意

共 {len(calls)} 次外层工具调用：{', '.join(f'{k} {n} 次' for k, n in Counter(c['tool'] for c in calls).most_common())}。Codex 的 `exec` 一次可以触发多条终端命令或只查看图片。脚本内部轮询没有逐包日志，脚本截断、管道过滤或未输出的内容无法恢复。终端退出码只反映整段 shell 命令的结果，须结合输出中的 ok、异常和实测反馈判断。context 里的文件是打包时的快照，可能与运行时略有差别；运行时 Codex 实际看到的项目说明以 context-NNN.txt 为准。

本包用于复盘。脚本含真机控制逻辑，动作依赖当时的现场和起始姿态，请勿直接回放。画面可能拍到旁人，记录包含本机路径、项目资料和现场布置，请在对外分享前检查。
""")

page = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Prime Lite · 试管竖放入烧杯</title>
<style>
:root{color-scheme:light;--ink:#1f2936;--teal:#096858;--line:#dadfdc}*{box-sizing:border-box}body{margin:0;background:#f4f5f0;color:var(--ink);font:15px/1.65 system-ui,sans-serif}main{max-width:1050px;margin:auto;padding:24px 18px 75px}h1{font-size:clamp(25px,4vw,36px);margin:8px 0;line-height:1.35}h2{font-size:19px}h3{font-size:14px}a{color:var(--teal);text-underline-offset:3px}small,time{font:13px/1.6 ui-monospace,monospace;color:#50625f}header{padding:10px 0 16px}header b{color:var(--teal);letter-spacing:2px}nav,.gallery,.tools{display:flex;gap:10px;flex-wrap:wrap;align-items:center}nav{gap:8px 18px;margin:12px 0}.gallery a{flex:1;min-width:115px;font-size:14px;text-decoration:none}.gallery img{width:100%;display:block;border-radius:9px;margin-bottom:5px}.tools{position:sticky;top:0;background:#f4f5f0;z-index:1;padding:10px 0;border-bottom:1px solid var(--line)}input,select,button{background:white;border:1px solid #b7c4c0;padding:9px 12px;border-radius:7px;font:inherit;color:var(--ink)}input{flex:1;min-width:135px}button{cursor:pointer}article{margin:9px 0;background:white;border:1px solid var(--line);border-radius:9px;padding:12px 16px;scroll-margin-top:125px;overflow-wrap:anywhere}article:target{outline:3px solid #ca8e48}.user{background:#e0f0ea;border-color:#c3ddd4}.notice,.issue{border-left:4px solid #b87221}.final_answer{border-left:4px solid var(--teal)}summary{cursor:pointer;font-weight:550}article time{display:inline-block;margin-right:14px}article p{margin:.35em 0;white-space:pre-wrap}pre{padding:14px;background:#f2f5f5;white-space:pre-wrap;word-break:break-word;font:13px/1.55 ui-monospace,monospace;max-height:540px;overflow:auto}figure{margin:0;flex:1;min-width:200px;max-width:330px}figure img{max-width:100%;border-radius:6px;display:block}figcaption{font-size:12px;color:#526360}.photos{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}details details{margin:12px 0}footer{margin-top:24px}#total{min-width:68px}@media(max-width:560px){main{padding:12px}.tools{gap:5px}input,select,button{padding:6px;font-size:14px}article time{display:block}}
</style>
<main><header><b>PRIME LITE　 /　 现场操作记录　 /　 CODEX · GPT</b><h1>把横放的试管竖着放进烧杯</h1>''' + f'<small>2026-12-12　{tm(ev[0])[:5]} – {tm(ev[-1])[:5]}　UTC+08:00　·　TX-Air</small>' + '''
<p>沿时间线查看对话、调用参数、终端输出和相机画面。编号与 JSONL、CSV 一致。点击下面的照片定位到对应步骤。</p>
<nav><a href="README.md">归档说明</a><a href="dialogue.md">纯对话</a><a href="timeline.txt">全部文字</a><a href="record/scripts.csv">脚本运行</a><a href="record/events.jsonl">全部事件</a><a href="record/frames.csv">图片索引</a>''' + ('<a href="record/depth.csv">深度索引</a>' if depth else '') + '''<a href="reports/place19/result.jpg">最终照片</a><a href="SHA256SUMS">文件校验</a></nav><div class="gallery">''']
for vw, label in gallery:
    page.append(f'<a href="#e{vw["call_seq"]}"><img src="{vw["file"]}" alt="{label}">#{vw["call_seq"]:03d}　{label}</a>')
page.append('</div><nav>' + ''.join(f'<a href="#e{e["seq"]}">{h(e["text"][:14])}</a>' for e in users) + '</nav></header>')
page.append('''<div class="tools"><input type="search" id="q" placeholder="搜索对话、命令或返回值" aria-label="全文搜索"><select id="cat" aria-label="筛选"><option value="">全部记录</option><option value="msg">只看对话</option><option value="photo">含相机画面</option><option value="issue">异常、确认和中断</option><option value="tool">所有工具调用</option></select><button id="clear">清空</button><small id="total"></small></div>''')
for e in ev:
    k = e['kind']; i = e['seq']
    if k not in roles and k != 'call': continue
    if k == 'notice': continue  # shown inside its call
    stamp = f'<time>#{i:03d}　{tm(e)}</time>'
    if k in roles:
        tags = 'ctx' if k == 'context' else 'msg'
        if k == 'interrupt': tags += ' issue'
        msg = h(body(e))
        block = f'<details><summary>{stamp}{roles[k]}</summary><pre>{msg}</pre></details>' if k == 'context' else f'{stamp}<strong>{roles[k]}</strong><p>{msg}</p>'
    else:
        group = bycall[i]; cc = [r for r in group if r['kind'] == 'shell']; pics = [r for r in group if r['kind'] == 'image_view']
        tags = 'tool' + (' photo' if pics else '')
        if e['tool'] == 'request_user_input_async': tags += ' issue msg'
        if any(c['exit_code'] or re.search(r'Traceback|"ok": false|FAULT', c['aggregated_output'] or '') for c in cc): tags += ' issue'
        if e['tool'] == 'request_user_input_async': title = '现场确认请求：' + json.loads(e['input'])['questions'][0]['title']
        elif cc: title = ' ; '.join(dict.fromkeys(Path(s).name for c in cc for s in re.findall(r'python3\s+(?:-[uB]\s+)*(\S+\.py)', c['command'][-1]))) or cc[0]['command'][-1].splitlines()[0][:84]
        elif pics: title = '查看图像 ' + ', '.join(Path(p['source']).stem for p in pics)
        else: title = e['tool']
        block = f'<details><summary>{stamp}{h(title[:160])}</summary><h3>{h(e["tool"])} · 输入</h3><pre>{h(e["input"])}</pre>'
        for r in group:
            if r['kind'] == 'shell': block += f'<h3>{h(heading(r))}</h3><pre>{h(body(r))}</pre>'
            if r['kind'] == 'result': block += f'<details><summary>{h(heading(r))}</summary><pre>{h(body(r))}</pre></details>'
        block += '</details>'
        if pics:
            block += '<div class="photos">' + ''.join(f'<figure><a href="{v["file"]}"><img loading="lazy" src="{v["file"]}" alt="{h(v["file"])}"></a><figcaption>#{v["seq"]:03d}　{tm(v)}　{h(Path(v["source"]).stem)}</figcaption></figure>' for v in pics) + '</div>'
    page.append(f'<article id="e{i}" class="{k} {tags}">{block}</article>')
page.append('''<footer><a href="#">回到顶部</a>　·　现场记录含旁人影像与真机操作，请勿直接回放。</footer></main>
<script>
const el=id=>document.getElementById(id),q=el('q'),cat=el('cat'),items=[...document.querySelectorAll('article')];
function filter(){let n=0;const term=q.value.trim().toLowerCase();for(const a of items){a.hidden=!!((cat.value&&!a.classList.contains(cat.value))||(term&&!a.textContent.toLowerCase().includes(term)));if(!a.hidden)n++}el('total').textContent=n+' / '+items.length}
function reset(){q.value='';cat.value='';filter()}
q.oninput=cat.onchange=filter;el('clear').onclick=reset;
function locate(){let a=el(location.hash.slice(1));if(!a)return;reset();let d=a.querySelector('details');if(d)d.open=true;a.scrollIntoView()}
window.onhashchange=locate;filter();locate()
</script></html>''')
txt('index.html', '\n'.join(page))

# --- verification
from bs4 import BeautifulSoup
from subprocess import run
from itertools import chain
assert all(sum(x['kind'] == 'result' for x in g) == 1 for g in bycall.values())
assert all(sha((root/r['file']).read_bytes()) == r['sha256'] for r in chain(images, depth))
sensitive = r'(?i)(bearer\s+[a-z0-9_-]{14,}|-----BEGIN [A-Z ]*PRIVATE KEY|(?:sk-|gh[pousr]_)[a-zA-Z0-9_-]{20,}|eyJ[a-zA-Z0-9_-]{18,}\.|(?:MCP_AUTH_TOKEN|api_key|password|client_secret)\s*=\s*["\x27]?[a-z0-9._-]{16,}|encrypted_content|internal_chat_message_metadata_passthrough)'
token = (Path.home()/'.config/lite-mcp/robot.token').read_text().strip()
for p in root.rglob('*'):
    if not p.is_file(): continue
    assert not p.is_symlink()
    b = p.read_bytes()
    assert token.encode() not in b, p
    if p.suffix in ('.jpg', '.png'): Image.open(p).verify()
    elif p.suffix in ('.py', '.md', '.txt', '.csv', '.jsonl', '.html', '.log', '.json', '.sh', '.yaml'):
        assert not re.search(sensitive, b.decode('utf-8', 'replace')), p
entries = sorted(p for p in root.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
txt('SHA256SUMS', ''.join(sha(p.read_bytes())+'  '+p.relative_to(root).as_posix()+'\n' for p in entries))
soup = BeautifulSoup((root/'index.html').read_text(), 'html.parser')
assert len(soup.select('article img')) == 130
for ref in [a['href'] for a in soup.find_all('a')] + [im['src'] for im in soup.find_all('img')]:
    if ref.startswith('#'): assert ref == '#' or soup.find(id=ref[1:]), ref
    else: assert (root/ref).is_file(), ref
run(['node', '--check'], input=soup.find('script').string, text=True, check=True)
run(['sha256sum', '-c', '--quiet', 'SHA256SUMS'], cwd=root, check=True)
out = root.with_suffix('.zip')
with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    for p in entries+[root/'SHA256SUMS']: z.write(p, arcname=p.relative_to(root.parent))
with zipfile.ZipFile(out) as z:
    assert not z.testzip()
    listing = z.read(root.name+'/SHA256SUMS').decode().splitlines()
    assert len(listing) == len(z.namelist())-1
    for line in listing:
        digest, name = line.split('  ', 1)
        assert sha(z.read(root.name+'/'+name)) == digest
out.with_suffix('.zip.sha256').write_text(sha(out.read_bytes())+'  '+out.name+'\n')
print('VERIFIED', out, len(listing)+1, 'files', out.stat().st_size, 'bytes')
print('gallery', [(vw['call_seq'], l) for vw, l in gallery])
