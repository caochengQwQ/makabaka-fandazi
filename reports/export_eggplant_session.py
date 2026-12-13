"""Create an offline record of the one Prime Lite job. Never execute recorded commands."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape as h
from collections import Counter
import json,re,base64,hashlib,zipfile,csv,shutil,io,os
from PIL import Image
os.umask(0o077)
tid='01a26927-91ec-7262-85f2-d3208a0f2d4c'
src,=(Path.home()/'.codex/sessions/2026/12/12').glob('*'+tid+'.jsonl')
root=Path('reports/PrimeLite-20261212-eggplant')
root.mkdir(exist_ok=True)
def dump(obj):return json.dumps(obj,ensure_ascii=False)
def file(s):
 p=root/s
 p.parent.mkdir(exist_ok=True,parents=True)
 return p
def txt(s,t):file(s).write_text(t,encoding='utf-8')
def copy(p,dst=None):shutil.copyfile(p,file(dst or p))
def sha(b):return hashlib.sha256(b).hexdigest()
def csvout(s,rows):
 with file(s).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=rows[0].keys()); w.writeheader();w.writerows(rows)
def jsonl(s,rows):txt(s,''.join(dump(r)+'\n' for r in rows))
def tm(x):return x['time'][11:23]
roles={'user':'用户','commentary':'过程更新','final_answer':'助手答复','notice':'现场提醒','interrupt':'会话中断','context':'用户提供的项目与环境信息'}
ev=[];messages=[];calls=[];cmd=[];views=[];active=None;images=[];last=None
for i,line in enumerate(src.open()):
 v=json.loads(line)
 x=v['payload'];t=x.get('type')
 ts=datetime.fromisoformat(v['timestamp'].replace('Z','+00:00')).astimezone(ZoneInfo('Asia/Shanghai')).isoformat(timespec='milliseconds')
 def add(kind,**kw):
  r=dict(seq=len(ev)+1,time=ts,kind=kind,**kw);ev.append(r);return r
 if v['type']=='response_item':
  if t=='message' and x['role'] in ('user','assistant'):
   if x['role']=='assistant' and x.get('phase') not in ('commentary','final_answer'):continue
   value='\n'.join(c['text'] for c in x['content'] if c['type'] in ('input_text','output_text'))
   role=x.get('phase') or 'user'
   if value.startswith(('# AGENTS.md instructions','<environment_context>')):role='context'
   r=add(role,text=value)
   if role!='context':messages.append(r)
   if role=='user' and value.startswith('打包刚才你的'):last=ts;break
  elif t in ('custom_tool_call','function_call') and x.get('name') in ('exec','send_message_to_user_async'):
   assert active is None
   arg=x['input'] if 'input' in x else x['arguments']
   active=add('call',tool=x['name'],call_id=x['call_id'],input=arg)
   calls.append(active)
   if x['name']=='send_message_to_user_async':
    messages.append(add('notice',text=json.loads(arg)['message'],call_id=x['call_id']))
  elif t in ('custom_tool_call_output','function_call_output'):
   assert active and active['call_id']==x['call_id']
   out=x['output'];parts=[]
   for elem in (out if isinstance(out,list) else [dict(type='input_text',text=out)]):
    if elem['type']=='input_text':parts.append(dict(type='text',text=elem['text']))
    elif elem['type']=='input_image':
     vw=views[len(images)]
     assert vw['call_id']==active['call_id']
     prefix,enc=elem['image_url'].split(',',1)
     b=base64.b64decode(enc,validate=True)
     im=Image.open(io.BytesIO(b));im.verify()
     name=f"frames/{len(images)+1:03d}_{tm(vw).replace(':','').replace('.','-')}_{Path(vw['source']).stem.removeprefix('eggplant_')}."+('jpg' if im.format=='JPEG' else 'png')
     file(name).write_bytes(b)
     vw.update(file=name,width=im.width,height=im.height,sha256=sha(b))
     parts.append(dict(type='image',file=name));images.append(vw)
    else:raise ValueError(elem['type'])
   add('result',call_id=active['call_id'],parts=parts)
   active=None
 elif v['type']=='event_msg':
  if t=='turn_aborted':messages.append(add('interrupt',text='用户中断了本轮对话。'))
  if t!='item_completed':continue
  it=x.get('item',{})
  if it.get('type')=='CommandExecution':
   parent=active or next(z for z in reversed(calls) if 'parkoff' in z['input'])
   r=add('shell',call_id=parent['call_id'],**{k:it[k] for k in ['command','cwd','status','exit_code','duration','aggregated_output']})
   cmd.append(r)
  if it.get('type')=='ImageView':
   views.append(add('image_view',call_id=active['call_id'],source=it['path']))
assert last and not active and len(views)==len(images)==132 and len(cmd)==120
assert len(calls)==sum(e['kind']=='result' for e in ev)
print(len(ev),Counter(e['kind'] for e in ev))
parents={e['call_id']:e['seq'] for e in calls}
for e in ev:
 if 'call_id' in e:e['call_seq']=parents[e['call_id']]
bycall={e['seq']:[] for e in calls}
for e in ev:
 if 'call_seq' in e and e['kind']!='call':bycall[e['call_seq']].append(e)
for e in ev:
 if e['kind']=='context':txt(f"context/context-{e['seq']:03d}.txt",e['text'])
jsonl('record/events.jsonl',ev)
jsonl('record/commands.jsonl',cmd)
jsonl('record/dialogue.jsonl',messages)
csvout('record/frames.csv',images)
dialog=['# Prime Lite · 会话实录','2026 年 12 月 12 日，上海时间。编号对应完整时间线。']
for e in messages:
 dialog.extend([f"## {tm(e)}　{roles[e['kind']]}　#{e['seq']:03d}",e['text']])
txt('dialogue.md','\n\n'.join(dialog)+'\n')
for p in sorted(Path('reports').glob('eggplant_*')):
 if p.suffix in ('.py','.jpg'):copy(p)
for p in ['AGENTS.md','reports/rosenv.sh','reports/REAL_ROBOT_CHECKLIST.md','reports/probe_ro.py','incoming/prime-lite-handoff-20261212/main-control/MCP-GUIDE.md','lite_hackthon_repo-main/lite_ws/src/lite_mcp_server/docs/mcp_usage.md']:
 copy(p,'context/'+Path(p).name+'.txt')
ws=Path('lite_hackthon_repo-main/lite_ws/src')
copy(ws/'lite_move_controller/lite_ik_node/config/model/lite_000_asm.urdf')
mdir=ws/'lite_motor_controller/lite_description/meshes'
for name in ['elbow_pitch','wrist_yaw_motor','wrist_roll_motor','wrist_pitch','gripper_finger_left','gripper_finger_right']:
 copy(mdir/('right_'+name+'_link_visual.stl'))
for arm in ('left','right'):
 for side in ('left','right'):copy(mdir/f'{arm}_gripper_finger_{side}_link_collision.stl')
depth=[]
for p in sorted((Path.home()/'.cache/lite_vision/depth').glob('20261212_*')):
 m=re.fullmatch(r'20261212_(\d{6})_(pixel_(\d+)_(\d+)\.png|depth(?:_preview)?\.png|points\.pcd)',p.name)
 if not m or not '153048'<=m[1]<='154433':continue
 candidates=[c for c in cmd if ('eggplant_depth.py' in c['command'][-1] or 'get_point_at_pixel' in c['command'][-1] or 'get_depth_image' in c['command'][-1]) and tm(c)[:8].replace(':','')>=m[1]]
 if not candidates:continue
 c=candidates[0]
 if m[3]:
  valid=(f'{m[3]} {m[4]} xyz' in c['aggregated_output'] or f'pixel_{m[3]}_{m[4]}.png' in c['aggregated_output'])
 else:valid=(m[1] in ['154027','154120','154121','154211','154212'])
 if not valid and c['call_seq']==81 and m[3]:
  valid=f"({m[3]},{m[4]})" in Path("reports/eggplant_depth.py").read_text()
 assert valid,p.name
 name='depth/'+p.name
 copy(p,name);depth.append(dict(file=name,local_time=m[1],call_seq=c['call_seq'],u=m[3] or '',v=m[4] or '',sha256=sha(p.read_bytes())))
csvout('record/depth.csv',depth)
print('depth',len(depth))
import ast
def numbers(s):
 return [float(k) for k in s.split()]
def vals(s,pat):
 m=re.search(pat,s,re.S)
 return numbers(m[1]) if m else []
steps=[]
for c in cmd:
 matches=re.findall(r'python3 reports/eggplant_step\.py (start|joint|open|close|neutral|recover|stop|parkoff|read)\b',c['command'][-1])
 if not matches:continue
 mode=matches[-1];o=c['aggregated_output']
 if mode=='read':continue
 pre=vals(o,r'(?:True|False) [A-Z_]+ \[([^\]]+)\]')
 target=vals(o,r'target \[([^\]]+)\]')
 actual=vals(o,r'actual \[([^\]]+)\] err')
 xyz=vals(o.replace(',',' '),r"\{'position': \[([^\]]+)\]")
 act={'start':'resume_motors → move_joints_linear','joint':'move_joints_linear','open':'set_gripper','close':'close_gripper','neutral':'set_gripper','stop':'stop','recover':'arm','parkoff':'gentle_stop'}[mode]
 result='完成'
 if 'RuntimeError: stale' in o:act+=' → stop';result='关节反馈超时，停止'
 if mode=='parkoff':result='落稳，16 个电机 Reset，失能时的越界告警自动清除'
 if mode=='stop':result='停止运动流'
 if mode=='recover':result='连续采样后重新 arm'
 if mode in ('open','close','neutral'):
  grip=ast.literal_eval(next(line for line in o.splitlines() if line.startswith("{'mode':")).split(" {'left':")[0])
  result=grip['phase']+' / held='+str(grip['held'])
  if 'griprows' not in globals():griprows=[]
  griprows.append(dict(seq=c['call_seq'],time=c['time'],**grip))
 if mode in ('joint','start'):
  assert len(target)==7 and len(pre)==16
  assert len(actual)==16 and len(xyz)==3 or 'stale' in o
 row=dict(call_seq=c['call_seq'],shell_seq=c['seq'],call_time=ev[c['call_seq']-1]['time'],shell_end=c['time'],mode=mode,mcp=act,result=result)
 for label,arr in [('before',pre[7:14]),('target',target),('after',actual[7:14])]:
  for k,n in enumerate(['shoulder_pitch','shoulder_roll','shoulder_yaw','elbow_pitch','wrist_yaw','wrist_roll','wrist_pitch']):
   row[f'{label}_right_{n}_rad']=arr[k] if arr else ''
 for k,n in enumerate('xyz'):row['ee_'+n+'_m']=xyz[k] if xyz else ''
 row['gap_m']=round(2*actual[-1],7) if actual else (ast.literal_eval(o.split("} {'left':")[-1].split('}')[0].split("'right':")[-1]) if mode in ('open','close','neutral') else '')
 steps.append(row)
csvout('record/right_arm.csv',steps)
jsonl('record/gripper.jsonl',griprows)
by_step={r['call_seq']:r for r in steps}
print('steps',Counter(r['mode'] for r in steps))
print('ids',[(r['call_seq'],r['mode']) for r in steps])
print('messages',[(r['seq'],r['kind']) for r in messages])
print('exceptions',[(e['seq'],e['call_seq']) for e in ev if e['kind']=='shell' and e['exit_code']!=0])
print('photos',[(v['seq'],v['call_seq'],v['file']) for v in views if v['call_seq'] in (315,422,486,517)])
kinds={**roles,'shell':'终端执行','image_view':'图像查看','call':'工具调用','result':'工具返回'}
def body(e):
 k=e['kind']
 if k=='call':return e['tool']+'\n'+e['input']
 if k=='shell':
  return f"工作目录  {e['cwd']}\n退出码  {e['exit_code']}\n"+' '.join(e['command'][:2])+'\n'+e['command'][-1]+'\n\n── 终端记录 ──\n'+e['aggregated_output']
 if k=='result':return ''.join(p.get('text') if p['type']=='text' else '\n[图像 '+p['file']+']\n' for p in e['parts'])
 if k=='image_view':return e['source']+'\n'+e['file']
 return e['text']
def heading(e):
 return f"#{e['seq']:03d}  {tm(e)}  {kinds[e['kind']]}"+(f"  ↳ #{e['call_seq']:03d}" if e.get('call_seq') and e['kind']!='call' else '')
txt('timeline.txt','\n\n'.join('─'*64+'\n'+heading(e)+'\n'+body(e) for e in ev)+'\n')
txt('README.md',f"""# Prime Lite · 茄子抓取与放置

2026 年 12 月 12 日 · 上海时间 · {tm(ev[0])} 至 {tm(ev[-1])}

解压后用浏览器打开 [index.html](index.html)。所有内容都可以在本机查看。若只想看发言，请读 [dialogue.md](dialogue.md)。[timeline.txt](timeline.txt) 按顺序列出文字、命令、结果和图像文件名。

## 任务经过

- 头部相机识别茄子。抓取预检返回 5，未找到腕部手眼标定。用户随后要求直接调用 MCP。现场人员移动茄子，右臂按实测关节状态分段接近。
- 实测右臂移动时，标签为 wrist_left 的相机画面随之移动。归档保留原标签。头部深度估计与夹爪模型存在位置差，现场结合点云和腕部画面调整。
- #162 的关节反馈超过脚本设置的 120 毫秒，触发 stop。#175 复查后重新 arm。#307 下探时再次 stop，#310 复查后重新 arm。
- #315 右夹爪接触间距 52.35 毫米。#331 试提后末端 z 约 0.506 米。用户把放置目标改为青椒右边。#422 右夹爪张开，实测间距约 81.6 毫米。见 [现场照片](reports/eggplant_table.jpg)。
- #427 至 #503 分段退臂。#517 调用 gentle_stop，终端完成记录为 #521，续取返回见 #522–523。失能时左肩出现一次瞬时越界告警，gentle_stop 内置流程清除。16 个电机回读 Reset。#524 复查时未 arm，控制器 STANDBY，左肩俯仰角约 0.026 弧度。没有关闭 ROS 或 MCP 服务。

## 档案范围

从本线程首条用户提供的项目说明起，至本次打包请求止，包含收工方式问答。导出操作自身不计入历史。事件以本地会话文件中的顺序编号，时间为记录写入的时间，可能晚于物理动作或拍照时刻。两次会话中断用单独事件标出。没有导出隐藏系统或开发者指令、内部推理、认证令牌或其他线程。用户提供的项目说明及环境单列在 context 目录和时间线里。

| 文件 | 内容 |
| --- | --- |
| record/events.jsonl | {len(ev)} 条事件。用 seq 定位，用 call_seq 或 call_id 关联。保留工具输入和返回文本，内嵌图片转成相对路径 |
| record/dialogue.jsonl | 9 条用户消息（含打包请求）、17 条过程更新、3 条现场提醒、4 条答复、2 次中断 |
| record/commands.jsonl | {len(cmd)} 条终端执行记录。包含展开后的命令、工作目录、耗时、退出码和记录到的输出 |
| record/right_arm.csv | {len(steps)} 条操作脚本调用，含启动、关节运动、停止、恢复、夹爪、卸力。关节为弧度，位置与夹爪总间距为米。空白表示该步没有相应读数 |
| record/gripper.jsonl | 4 次单独控制夹爪的反馈。这里 measured_m 是单指值 |
| frames/ 和 record/frames.csv | {len(images)} 次查看的图像及索引，按查看事件保留，可能重复。查看时间与拍摄时间不同 |
| depth/ 和 record/depth.csv | {len(depth)} 份本机会话相关深度文件。按时间、采样像素或点云名配对，包括 91 张像素标注、3 张原始深度、3 张预览和 3 份 PCD |
| reports/ | 本次产生的 8 份 Python 脚本最终版本和 7 份保留的相机文件。脚本创建与修改过程见调用记录 |
| context/ 和 lite_hackthon_repo-main/ | 当时的项目说明、部分参考文件和脚本直接使用的 URDF 与网格快照。未打包整个软件仓库或运行环境 |
| SHA256SUMS | 包内除校验表自身以外的每个文件的 SHA-256，可在解压目录运行 `sha256sum -c SHA256SUMS` 核验 |

## 阅读注意

121 次外层工具调用含 118 次 exec 和 3 次现场提醒。一次调用可以触发多条终端命令或仅查看图片。两次沙箱启动失败保留在工具返回中。提醒兼具发言和调用记录。脚本内部轮询没有逐包日志，脚本截断、管道过滤或未输出的内容无法恢复。终端退出码只反映整段 shell 命令的结果，须结合输出中的 ok、异常和实测反馈判断。#26 的预检结果带有嵌套结构，#29 解析后明确显示失败。

本包用于复盘。脚本含真机控制逻辑，动作依赖当时的现场和起始姿态，请勿直接回放。画面可能拍到旁人，记录包含本机路径、项目资料和现场布置，请在对外分享前检查。
""")
page=['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Prime Lite · 现场操作记录</title>
<style>
:root{color-scheme:light;--ink:#1f2936;--teal:#096858;--line:#dadfdc}*{box-sizing:border-box}body{margin:0;background:#f4f5f0;color:var(--ink);font:15px/1.65 system-ui,sans-serif}main{max-width:1050px;margin:auto;padding:24px 18px 75px}h1{font-size:clamp(25px,4vw,36px);margin:8px 0;line-height:1.35}h2{font-size:19px}a{color:var(--teal);text-underline-offset:3px}small,time{font:13px/1.6 ui-monospace,monospace;color:#50625f}header{padding:10px 0 16px}header b{color:var(--teal);letter-spacing:2px}nav,.gallery,.tools{display:flex;gap:10px;flex-wrap:wrap;align-items:center}nav{gap:8px 18px;margin:12px 0}.gallery a{flex:1;min-width:115px;font-size:14px;text-decoration:none}.gallery img{width:100%;display:block;border-radius:9px;margin-bottom:5px}.tools{position:sticky;top:0;background:#f4f5f0;z-index:1;padding:10px 0;border-bottom:1px solid var(--line)}input,select,button{background:white;border:1px solid #b7c4c0;padding:9px 12px;border-radius:7px;font:inherit;color:var(--ink)}input{flex:1;min-width:135px}button{cursor:pointer}article{margin:9px 0;background:white;border:1px solid var(--line);border-radius:9px;padding:12px 16px;scroll-margin-top:125px;overflow-wrap:anywhere}article:target{outline:3px solid #ca8e48}.user{background:#e0f0ea;border-color:#c3ddd4}.notice,.issue{border-left:4px solid #b87221}.final_answer{border-left:4px solid var(--teal)}summary{cursor:pointer;font-weight:550}article time{display:inline-block;margin-right:14px}article p{margin:.35em 0;white-space:pre-wrap}pre{padding:14px;background:#f2f5f5;white-space:pre-wrap;word-break:break-word;font:13px/1.55 ui-monospace,monospace;max-height:540px;overflow:auto}figure{margin:0;flex:1;min-width:200px}figure img{max-width:100%;border-radius:6px;display:block}figcaption{font-size:12px;color:#526360}.photos{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}details details{margin:12px 0}footer{margin-top:24px}#total{min-width:68px}@media(max-width:560px){main{padding:12px}.tools{gap:5px}input,select,button{padding:6px;font-size:14px}article time{display:block}}
</style>
<main><header><b>PRIME LITE　 /　 现场操作记录</b><h1>把茄子放到青椒右边</h1><small>2026-12-12　15:29 – 15:54　UTC+08:00　·　TX-Air</small>
<p>沿时间线查看对话、调用参数、终端输出和相机画面。编号与 JSONL、CSV 一致。点击下面的照片定位到对应步骤。</p>
<nav><a href="README.md">归档说明</a><a href="dialogue.md">纯对话</a><a href="timeline.txt">全部文字</a><a href="record/right_arm.csv">右臂数据</a><a href="record/events.jsonl">全部事件</a><a href="record/frames.csv">图片索引</a><a href="record/depth.csv">深度索引</a><a href="SHA256SUMS">文件校验</a></nav><div class="gallery">''']
marks=[(32,'最初桌面'),(315,'夹爪接触'),(331,'提起核验'),(422,'松开夹爪'),(486,'放置结果')]
for n,label in marks:
 f=next(it['file'] for it in bycall[n] if it['kind']=='image_view')
 if n==486:f='reports/eggplant_table.jpg'
 page.append(f'<a href="#e{n}"><img src="{f}" alt="{label}">#{n:03d}　{label}</a>')
page.append('''</div><nav><a href="#e29">预检失败</a><a href="#e146">使能</a><a href="#e162">反馈超时</a><a href="#e307">下探停止</a><a href="#e354">改放置点</a><a href="#e517">阻尼停机</a><a href="#e524">最终复查</a></nav></header>
<div class="tools"><input type="search" id="q" placeholder="搜索对话、命令或返回值" aria-label="全文搜索"><select id="cat" aria-label="筛选"><option value="">全部记录</option><option value="msg">只看对话</option><option value="op">右臂操作</option><option value="photo">含相机画面</option><option value="issue">异常和中断</option><option value="tool">所有工具调用</option></select><button id="clear">清空</button><small id="total"></small></div>''')
for e in ev:
 k=e['kind'];i=e['seq']
 if k not in roles and k!='call':continue
 stamp=f'<time>#{i:03d}　{tm(e)}</time>'
 if k in roles:
  tags='ctx' if k=='context' else 'msg'
  if k=='interrupt':tags+=' issue'
  msg=h(body(e))
  if k=='context': block=f'<details><summary>{stamp}{roles[k]}</summary><pre>{msg}</pre></details>'
  else:block=f'{stamp}<strong>{roles[k]}</strong><p>{msg}</p>'
 else:
  group=bycall[i];cc=[r for r in group if r['kind']=='shell'];pics=[r for r in group if r['kind']=='image_view']
  tags='tool'+(' op' if i in by_step else '')+(' photo' if pics else '')
  if i in (6,11,26,29,162,307,517) or any(c['exit_code'] or re.search('Traceback|Error:|False .*"ok": false',c['aggregated_output']) for c in cc):tags+=' issue'
  title=cc[0]['command'][-1].splitlines()[0][:84] if cc else e['tool']
  if i in by_step:
   r=by_step[i];title=r['mcp']+'　·　'+r['result']
   if r['ee_z_m']!='':title+=f"　·　末端高度 {1000*r['ee_z_m']:.1f} mm"
  else:title={4:'查询机器人工具',6:'检查 MCP 端口 · 沙箱启动失败',11:'读取目录 · 沙箱启动失败',26:'创建只读客户端并查询预检',29:'解析嵌套状态 · 标定缺失',32:'查看头部相机画面',157:'核对腕部相机左右标签',336:'检查夹爪与末端状态',522:'读取 gentle_stop 返回',524:'复查关节、末端和控制器'}.get(i,title)
  block=f'<details><summary>{stamp}{h(title)}</summary><h3>{h(e["tool"])} · 输入</h3><pre>{h(e["input"])}</pre>'
  for r in group:
   if r['kind']=='shell':block+=f'<h3>{h(heading(r))}</h3><pre>{h(body(r))}</pre>'
   if r['kind']=='result':block+=f'<details><summary>{h(heading(r))}</summary><pre>{h(body(r))}</pre></details>'
  block+='</details>'
  if pics:
   block+='<div class="photos">'+''.join(f'<figure><a href="{v["file"]}"><img loading="lazy" src="{v["file"]}" alt="{h(v["file"])}"></a><figcaption>#{v["seq"]:03d}　{tm(v)}　{h(Path(v["source"]).stem)}</figcaption></figure>' for v in pics)+'</div>'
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
txt('index.html','\n'.join(page))
from bs4 import BeautifulSoup
from subprocess import run
from itertools import chain
assert len(messages)==35 and len(steps)==52 and len(depth)==100
assert len(set(x['call_id'] for x in calls))==121
assert len(ev)==531 and sum(x['kind']=='notice' for x in ev)==3
assert all(sum(e['kind']=='result' for e in group)==1 for group in bycall.values())
assert all(e['file']==images[i]['file'] for i,e in enumerate(p for e in ev if e['kind']=='result' for p in e['parts'] if p['type']=='image'))
assert len([p for p in (root/'reports').glob('*.py')])==8
assert all(sha((root/r['file']).read_bytes())==r['sha256'] for r in chain(images,depth))
for p in root.rglob('*'):
 if not p.is_file() or p.name=='SHA256SUMS':continue
 assert p.suffix in {'.stl','.urdf','.py','.md','.txt','.csv','.jsonl','.png','.jpg','.pcd','.html'}
 assert not p.is_symlink()
 if p.suffix in ('.jpg','.png'):
  Image.open(p).verify()
 elif p.suffix not in ('.stl','.pcd'):
  content=p.read_text()
  sensitive=r'(?i)(bearer\s+[a-z0-9_-]{14,}|-----BEGIN [A-Z ]*PRIVATE KEY|(?:sk-|gh[pousr]_)[a-zA-Z0-9_-]{20,}|eyJ[a-zA-Z0-9_-]{18,}\.|(?:MCP_AUTH_TOKEN|api_key|password|client_secret)\s*=\s*["\x27]?[a-z0-9._-]{16,}|encrypted_content|internal_chat_message_metadata_passthrough)'
  assert not re.search(sensitive,content),p
entries=sorted(p for p in root.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
txt('SHA256SUMS',''.join(sha(p.read_bytes())+'  '+p.relative_to(root).as_posix()+'\n' for p in entries))
soup=BeautifulSoup((root/'index.html').read_text(),'html.parser')
assert len(soup.find_all('article'))==158
assert len(soup.select('article.op'))==52
assert len(soup.select('article img'))==132
for ref in [a['href'] for a in soup.find_all('a')]+[im['src'] for im in soup.find_all('img')]:
 if ref.startswith('#'):assert ref=='#' or soup.find(id=ref[1:])
 else:assert (root/ref).is_file(),ref
run(['node','--check'],input=soup.find('script').string,text=True,check=True)
run(['sha256sum','-c','--quiet','SHA256SUMS'],cwd=root,check=True)
out=root.with_suffix('.zip')
with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
 for p in entries+[root/'SHA256SUMS']:z.write(p,arcname=p.relative_to(root.parent))
with zipfile.ZipFile(out) as z:
 assert not z.testzip()
 listing=z.read(root.name+'/SHA256SUMS').decode().splitlines()
 assert len(listing)==len(z.namelist())-1
 for line in listing:
  digest,name=line.split('  ',1)
  assert sha(z.read(root.name+'/'+name))==digest
out.with_suffix('.zip.sha256').write_text(sha(out.read_bytes())+'  '+out.name+'\n')
print('VERIFIED',out,len(listing)+1,'files',out.stat().st_size,'bytes',sha(out.read_bytes()))
