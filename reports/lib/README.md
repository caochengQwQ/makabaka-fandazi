# reports/lib：Prime Lite 通用工具库

从 12-12 四次真机任务的老脚本和 Codex 现场写的 helper 里提炼而来（对照表见 [../SCRIPTS-INDEX.md](../SCRIPTS-INDEX.md)）。**新任务直接调用它，不要再在 JS 或临时脚本里重写连接、IK、执行、夹爪这些代码。**

- 通用逻辑固定在库里：连接与解包、像素→坐标、IK、扫掠检查、分段执行与停机、夹爪原语、上电与收工。
- 每次都会变的东西作为参数，由 Agent 根据当时的头图、腕图和实时读数填入：目标坐标、障碍物、位移量、夹爪开度。
- 已在真机跑通的位姿放在 `poses.json`，每条都注明是在哪次运行里跑通的。

## 命令行（Agent 首选）

```bash
export LITE_TASK=uncap2            # 输出到 reports/runs/<日期>-uncap2/：图片、calls.jsonl、exec_state.json
reports/lib/lite status
reports/lib/lite power on
reports/lib/lite snap head arm:right                 # arm:right = 右臂自己的腕相机（MCP 名 wrist_left）
reports/lib/lite px 707,515 662,628 --plane 0.50     # 像素 → world_root；玻璃测不到深度时按 z=0.50 平面求交
reports/lib/lite route right raise --after arm:right # out → high → near_look，从 home 出发会先走一段试探；上电后下垂离 home ≤0.35 rad 会先慢速回 home
reports/lib/lite ik right -0.03 -0.36 0.60 --approach 0,-1,0 --live   # 离线求解 + 净空（--live 用实时关节）
reports/lib/lite move right '[...7 个关节...]' --speed 0.12 --after arm:right   # 对准/接触用 0.1–0.15；空中移动默认 0.3（route 默认 0.35）
reports/lib/lite offset right 0 0.02 0 --after arm:right             # 保持姿态，指尖平移（m），超过 5 cm 自动分段
reports/lib/lite grip right set 0.035
reports/lib/lite grip right close --min 0.012        # min = 物体半宽 − 3 mm
reports/lib/lite grip right firm                     # 收紧 0.5 mm/指，夹玻璃必做
reports/lib/lite offset right 0 0 0.015 --guard held # 试提，持物丢失会自动 stop
reports/lib/lite grip right ease                     # 放松到接触开度，让物体在重力下转正
reports/lib/lite route right lower
reports/lib/lite power off                           # 臂还在桌面上方时会拒绝
```

每条命令最后输出一行 JSON。退出码：0 成功；2 动作没完成（读 `reason`）；1 用法或连接错误。服务没开时报 `127.0.0.1:8765 没有监听`：告诉用户，不要自己启动。

## 判据（与 AGENTS.md §3–§4 一致，不更严）

| 项 | 值 | 触发后的动作 |
|---|---|---|
| 到位 | 关节 ≤ 0.08 rad，或末端 ≤ 0.04 m | 没到位只报告（机器人已静止），不 stop，不走下一段 |
| 运动臂跟踪 | 相对“实测起点→目标”插值 ≤ 0.12 + 0.23×speed rad（0.1 倍速 0.143，0.35 倍速 0.20） | stop |
| 保持臂漂移 | 相对本段实测起点 ≤ 0.15 rad | stop |
| 关节反馈年龄 | ≤ 0.2 s，偶发过期自动重读一次 | 连续两次过期才停 |
| 持物（`--guard held`） | held=true 且没有 aborted | stop |
| 收工 | 两臂都不在桌面上方 | 否则拒绝，先 `route <arm> lower` |

保持臂的目标沿用第一次的实测值（存在 `exec_state.json` 里），不会每段都用下垂后的读数作目标、越垂越低。

## 模块

| 文件 | 内容 |
|---|---|
| `lite_mcp.py` | `connect()`、`Robot.call/joints/status/ee/gripper/snapshot`；`WRIST_CAM` 实测映射；自动存图和记录调用 |
| `lite_vision.py` | `cam_to_world`、`depth_to_world`、`ray_plane`、`pixel_world`、`snap`、`crop`；头相机名义外参（误差 ±5 cm），可用 `LITE_HEAD_OFFSET` 修正 |
| `lite_kin.py` | `Kin`：`set_state`、`tip/report`、`ik`（位置 / 完整姿态 / 接近方向 / 指向轴）、`offset`、`clearance`、`sweep`；`Scene`（桌面、圆柱障碍）。凸包净空只作参考 |
| `lite_exec.py` | `move_arm`、`offset_move`、`route`、`grip_open/set/close/firm/ease`、`power_on/off` |
| `poses.json` | 左：home、mid、high、look、low_out、out、side_high；右：home、out、high、near_look、back_high；路径 raise、lower 等 |
| `tests/run.sh` | 离线回归（27 项，不连机器人） |

Python 里直接用：

```python
import asyncio, sys; sys.path.insert(0, "reports/lib")
from lite_mcp import connect
from lite_kin import Kin
import lite_exec as X
async def main():
    async with connect(task="demo") as rb:
        k = Kin()
        print(await X.route(rb, "left", "raise", kin=k))
asyncio.run(main())
```

需要 ROS 环境里的 pinocchio：用 `reports/lib/lite` 包装脚本，或者先 `source reports/rosenv.sh`。

## 验证状态

- **离线**：27/27 通过。
  - 像素换算与老公式、老日志一致；
  - URDF 正解与老 `eggplant_ik` 完全一致，与 MCP `get_ee_state` 在 81 组日志读数上中位差 0.1 mm、最大 2.7 mm；
  - IK 往返误差 0；
  - 执行器在模拟机器人上通过正常、跟踪超限、反馈过期、未 arm、未到位、被拒、持物丢失、路径试探、远位拒绝、firm/ease、收工拒绝等场景。
- **真机（12-13 09:35–09:41，`reports/runs/20261213-accept-1213*`）**：空载验收通过。
  - 左臂 `route mid,high` → `offset 0 0 0.02` → `grip set/open` → `route lower`；
  - 右臂 `route raise`（out → high → near_look）→ offset → grip → `route lower`；
  - 关节误差 ≤0.056 rad，末端 3–38 mm，跟踪最大 0.069 rad，保持臂漂移 ≤0.056 rad，和老脚本同一量级；
  - 发现的问题和处理见 [ISSUES.md](ISSUES.md)。
  - 还没在真机上测：左臂 `look`、`grip close/firm/ease` 夹真实物体、`guard held`、`px` 的精度。

## 双臂同步（12-13 新增，11:21 真机空载验证）

```
reports/lib/lite move both '[左 7 个关节, 右 7 个关节]' ['[...]'] [--speed 0.3] [--guard held]
reports/lib/lite offset both dx dy dz [--guard held]      # 两指尖平移同一个量，两手间距不变
reports/lib/lite grip both open|close|set|firm|ease [值]   # 两只夹爪同时动作
```

- 一条 `move_joints_linear` 同时下 14 个关节；两臂都按运动臂做跟踪检查，`--guard held` 两只手都检查。
- 每段报告 `span_change_mm`（两指尖间距变化，只报告）。
- 同时修了一个老问题：单臂运动结束后，把这只臂的保持参考更新为目标（未到位时为实测），之前另一臂再动时会把它拉回上一次的保持参考（差 <0.15 rad 时）。
- 之后又加了通用双臂工具：`offset2`（两手各自位移）、`turn both`（两手绕中点刚体转动）、离线 `ik2`（两臂一起解 IK + 净空）、`mirror`（镜像关节角）。离线 37/37。
- 用法见 `.agents/skills/prime-lite-bimanual/SKILL.md`。

- 相对运动（`offset`、`offset2`、`offset both`、`turn both`）以上一次的指令目标为起点（和实测差 ≤0.15 rad 时），不再用实测：用实测会把下垂和跟踪误差一段段叠上去（12-13 真机右手连走三次 2 cm，没下指令的 y 方向漂了 5 cm）。
- 负号开头的向量参数（`offset2 -0.02,0,0 ...`、`ik --approach -0.53,-0.85,0`）可以直接写，不用加等号。
- `lite dual plan.json [--dry] [--force]`：左右两份独立的单臂步骤表（move/pose/offset/grip/hold/sync），自动合成同步段同时执行；夹爪和另一只手的运动并发；预演会检查两臂距离。实现在 `lite_dual.py`，格式见文件头。12-13 真机空手验证，离线 41/41。
