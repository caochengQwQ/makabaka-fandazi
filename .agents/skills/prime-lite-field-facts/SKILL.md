---
name: prime-lite-field-facts
description: Prime Lite（TX-Air，12-12 现场）已经实测确认的硬事实与默认做法：相机左右映射、关节限位与转动预算、已验收的抬臂路径和位姿、可复用的执行器、夹爪参数、人员判断、收工策略。任何 Prime Lite 真机任务开始动臂前读一次，避免每个会话重新发现。
---

# Prime Lite 现场硬事实

下面每一条都在 12-12 的真机运行里确认过（出处写在括号里）。直接照用，不要再花一段运动去“验证”。只有当某条和现场实测冲突时才重新核实，并在报告里写明。

## 1. 相机映射（茄子 #174、拧盖 22:12 两次独立确认）

| MCP 名 | 实际拍的是 |
|---|---|
| `wrist_left` | **右臂**腕相机 |
| `wrist_right` | **左臂**腕相机 |
| `head` | 头部 RGB-D，1280×720；看全桌面，判断人员位置只用它 |

腕相机是鱼眼：画面里的鞋、裤腿、蹲着的人通常在桌子远端以外几米处（拧盖 operator-continue-2）。**判断有没有人只看头图里的桌面区域**，腕图里的人不作为停机依据。

## 2. 关节与转动预算（URDF `lite_000_asm.urdf`，pinocchio 核算）

关节顺序（每臂 7 个）：shoulder_pitch, shoulder_roll, shoulder_yaw, elbow_pitch, wrist_yaw, wrist_roll, wrist_pitch。

| 关节 | 限位 rad | 作用 |
|---|---|---|
| wrist_yaw | ±1.57 | **与夹爪轴线平行**（\|轴·tool_z\| 为 0.97–0.99）。拧盖、绕物体轴转动都用它，每抓一次最多约 2.5–3 rad |
| wrist_roll | ±0.70 | 与夹爪轴线几乎垂直，转它会让夹爪**倾斜**，不是拧 |
| wrist_pitch | ±0.79 | 俯仰 |
| elbow_pitch | 左 [-2.36, 0]，右 [0, 2.36] | 左右符号相反 |
| shoulder_roll | 左 [-1.57, 1.92]，右 [-1.92, 1.57] | 右肩外展容易贴近限位（拧盖 22:20） |

## 3. 已验收的位姿与路径（`reports/lib/poses.json`）

- 左臂：`raise` = home → mid → high → look（试管 19:0x、吸管 21:2x 跑通）；`lower` = high → mid → low_out → home。
- 右臂：`raise` = home → out → high → near_look（拧盖 22:12 跑通）；`lower` = back_high → high → out → home（拧盖 22:55）。
- 左右镜像：q_left = q_right × [1,-1,-1,-1,-1,1,-1]。新跑通的位姿补进 poses.json，并写明是哪次运行。

## 4. 执行：只用 `reports/lib/lite`，不要重写

```bash
export LITE_TASK=<任务名>
reports/lib/lite status | power on | snap head arm:right | px u,v --plane z
reports/lib/lite route <arm> raise|lower        # 已验证路径
reports/lib/lite ik <arm> x y z [--approach ..] --live   # 离线求解 + 净空
reports/lib/lite move <arm> '[7 个关节]' [--guard held]
reports/lib/lite offset <arm> dx dy dz [--guard held]
reports/lib/lite grip <arm> open|set|close|firm|ease
reports/lib/lite move both | offset both | offset2 | turn both | grip both | dual | ik2 | mirror   # 双臂，见 prime-lite-bimanual
reports/lib/lite power off
```

- 每条命令输出一行 JSON：`ok`、`reason`、每段的实测关节、末端和误差；加 `--after arm:right,head` 会在动作后顺手取图。
- 判据已经按 AGENTS 设好，Agent 不要再在外面叠一层更严的检查。
- 不要在 JS 里重新定义 `r/go/ik/offset/carry/grip` 这类 helper。库里缺功能时，在 lib 里加，并补到 `tests/test_offline.py`。
- 老脚本（place19、straw 等）是冻结的复盘资料，见 `reports/SCRIPTS-INDEX.md`。
- lib 本身报错（Traceback、连接异常、结果明显不对）时，改为直接调用 MCP 工具（`move_joints_linear`、夹爪工具）完成当前任务，并把问题记到 `reports/lib/ISSUES.md`，不要在任务中途修改 lib。

## 5. 夹爪（源码 `lite_mcp_server/service_as_policy/tools.py` 与试管 place19 实测）

- 单位是**每指**米：0 为全闭，0.047 为全开。腕图里看到的“两指间距”约等于 2×opening。
- `close_gripper` 接触后**只保留亚毫米预紧**，夹光滑玻璃会打滑（拧盖两次下滑）。`min_opening_m` 设为“物体半宽 − 3 mm”，不要设成接近半宽，否则会在下限处误报接触（拧盖 22:24）。命令：`lite grip <arm> close --min <半宽−0.003>`；接触点贴近下限时，结果里会带 warning。
- **firm**：接触后 `set_gripper(contact_m − 0.0003…0.001)` 增加夹紧力。试管 grasp3 的 contact≈0.0204，firm 用 0.02015。命令：`lite grip <arm> firm [收紧量，默认 0.0005]`，库会记住上次 close 的 contact_m。
- **ease**：`set_gripper(≈contact_m)`，两指仍贴着物体但允许它在重力下绕指尖转动。试管第 3 次就是用它让管底转下来的。命令：`lite grip <arm> ease [放松量，默认 0.0002]`。
- 夹没夹住看 `held` 加一次 1–2 cm 试提：被夹物体的图像高度要随夹爪一起变。夹爪往上走而物体不动，就是打滑。命令：`lite offset <arm> 0 0 0.015 --guard held --after head,arm:<arm>`。
- 其他：`lite grip <arm> open`（全开）、`lite grip <arm> set <每指米>`（指定开度）。

## 6. 离线检查只用来排序，不作门禁

凸包、采样间距这类检查比真实网格保守。报“交叠”时，换个候选方案或拉开间距，**3 分钟内上真机**：以 0.3 倍速一次走到候选姿态，到位后用腕图看实际间距，<2 cm 时再调整。步长按 §10，不要因为离线报过交叠就把整段拆成碎步。不允许因离线检查拒绝执行（拧盖 22:07 的教训）。

## 7. 接近物体的硬规则

- 横向修正（平移、转腕）只在指尖离目标物 ≥3 cm 时做。
- 指间已经有物体（骑在管身、瓶身两侧）时，只允许沿夹爪接近轴进退和闭爪。要修正就**先退出 3 cm**，修正后再进入。拧盖会话两次推歪试管架都是因为违反了这一条。

## 8. 收工与使能

- 默认：任务完成或被叫停后，双臂分段归位，夹爪张开，然后 `gentle_stop(confirm=true)`，确认 16 台电机为 Reset。命令：`lite route <arm> lower`（两臂各一次）→ `lite grip <arm> open` → `lite power off`。臂还在桌面上方时 power off 会拒绝，这是预期行为。
- 只有操作员明确说“保持使能”或“先别收工”时才保留上劲。
- 最终答复第一行写清使能状态：“已失能（16×Reset）”或“仍使能（armed/DWELL）”。用户多次追问过“失能了吗”。
- 失能瞬间的“实测关节越界”FAULT 是已知假读数，`resume_motors` 会清除。

## 9. 误差与时间

- 头图坐标开环误差按 ±5 cm 估计，只用来选臂、定大致目标；最后 2 cm 用腕图闭环。
- 电机上劲会发热，离线分析一次不超过 3 分钟。
- 每段运动返回“实测误差 + 一张裁剪腕图”即可，普通路段不取头图。

## 10. 步长：只有最后几厘米才走小步

拧盖会话平均每 10 秒一步、全程 218 次调用，大部分时间花在离目标还很远时的 1–2 cm 挪动上。按下面的距离选步长：

| 情况 | 怎么走 |
|---|---|
| 抬臂、越过桌沿、归位、空中转移、空手回撤 | `lite route` 或一次 `lite move` 走完整段，**禁止拆段**。速度 **0.3–0.4**（已验证路径 0.35，第一次走的新姿态 0.3） |
| 离目标物 / 另一只手 >5 cm | 一步直接到预备位（目标前方 3–5 cm）。`lite offset` 超过 5 cm 会自动分段，不要手动再拆；空手时加 `--speed 0.3` |
| 最后 5 cm：对准、进入、接触、插孔 | 每步 1–2 cm，每步看一张腕图 |
| 持物竖直提拉或下放 | 每段 2–4 cm；第一次试提 1–2 cm |
| 到位误差已在 AGENTS §4 范围内（关节 ≤0.08 rad、末端 ≤4 cm） | 不再为几毫米补步，直接进入下一阶段 |
| 对准、接触、夹取、持物移动、放下 | 速度 0.1–0.15 |

**硬性要求（12-13 番茄端盘 889 s 里机械臂只动了 237 s，其余全在逐步看图、想下一步）：**
- 离目标 >5 cm 的移动一次走完：一条 `lite move` / `lite route` 带多个目标点也算一次，中途不停下来看图、不拆成 1–2 cm 的小步。
- `--after` 取图只在**下一步要靠这张图做决定**时加：最后 5 cm 每步加；空中转移、回撤、归位不加，到位后需要时再取一张。
- 被 30 s 上限拒绝，先把速度提到 0.3–0.4，不要先拆段。

