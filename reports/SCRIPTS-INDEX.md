# reports/ 脚本索引（2026-12-13 整理）

**新任务请用 [lib/](lib/README.md)**。下面的老脚本全部**原地保留、不再修改**。快照见 `archive/scripts-frozen-20261212.tar.gz`（382 个文件，sha256 在同名 `.sha256` 文件里）。

## 1. 通用工具（直接保留，继续使用）

| 文件 | 用途 |
|---|---|
| `motor_watchdog.py` | 电机模式与 Move 状态监控，日志写到 `logs/` |
| `joint_step_recorder.py`、`tube_trace.py`、`tube_trace_stats.py` | 用 ROS 话题录制关节、命令轨迹并统计 |
| `gentle_stop.sh` | 命令行版缓停失能 |
| `restart_stack.sh`、`wrist_cams.sh` | 栈和腕相机启动。**按 AGENTS 第 6 条，Agent 不要自行运行** |
| `export_eggplant_session.py`、`export_tube_session.py` | 把 Codex 会话导出成复盘包（index.html、timeline、record/） |
| `probe_ro.py` | 只读 MCP 探针 |
| `rosenv.sh` | ROS 环境、域 13、MCP token |
| `face/`、`codex-http/`、`pico_desktop/` | 机器人表情、局域网 HTTP 网关、VR 桌面，各有 README |

## 2. 各任务的一次性脚本（冻结，只作复盘参考）

这些脚本里混着当时现场的坐标、障碍物和姿态数组，不能直接用于新场景。

| 目录或文件 | 任务 / 时间 | 入口 | 现在还能跑吗 |
|---|---|---|---|
| `eggplant_*.py` | 茄子抓放 12-12 15:29（纯 MCP） | `eggplant_step.py` 执行器，`eggplant_ik.py` 运动学 | 运动学可以；执行器里写死了茄子场景的起始姿态 |
| `tube_*.py`（顶层） | 试管第一轮 16:0x–16:5x | `tube_read.py` 读数，`tube_single.py`、`tube_lift.py` | 只读部分可以 |
| `beaker/`、`upright/` | 试管第二轮 17:2x–18:5x | `tube_read.py`、`raise_arm.py` | 只读部分可以 |
| `codex-tube/` | 18:38 只读评估 | `check.py` | 可以（离线） |
| `place19/` | 试管入烧杯 19:04（成功） | `run.py` 执行器，`look.py` 位姿，`carry.py`/`dual.py` 双臂 | **`straw/` 依赖它，不能移动或改名**。必须在 Hackson 根目录、用 `PYTHONPATH=reports:reports/place19` 运行；`now.py` 在 import 时会读 `place19/start.log` |
| `straw/` | 吸管 21:21（成功） | `run.py`（复用了 place19 的 `look`/`carry`） | 同上；`tipcheck.py` 读的是 `straw/run.log` |
| `codex-uncap/` | 拧瓶盖 22:04（未完成） | 离线凸包检查；运动在 Codex 的 JS 里，没有落成脚本 | 只能离线 |

## 3. 老脚本里被提炼进 lib 的部分

| 老写法（每次重写） | lib 里对应的函数 |
|---|---|
| `tube_read.py`、`eggplant_read.py`、`grip.py`、各 `run.py` 里的 MCP 连接和返回值解包，约 8 份 | `lite_mcp.connect / Robot.call` |
| `depth.py`、`eggplant_depth.py` 的像素→世界换算；`codex-tube/check.py` 的射线与桌面求交 | `lite_vision.pixel_world / ray_plane / cam_to_world` |
| Codex JS 里的 `crop`、`see`、`snap` | `lite_vision.snap / crop` |
| `eggplant_ik.py` + `tube_check.py` 的模型、IK、凸包；`route.py`/`verify.py` 的扫掠检查 | `lite_kin.Kin.ik / offset / clearance / sweep` |
| `place19/run.py`、`straw/run.py`、JS 的 `go`/`step`/`lift`/`carry` | `lite_exec.move_arm`（guard=None/held/effort） |
| JS 的 `offset`/`lo`/`lik` | `lite_exec.offset_move` |
| JS 和 `grip.py` 的 `grip`/`close`、试管的 firm/ease | `lite_exec.grip_*` |
| `route.py`/`pre.py`/`look.py` 的 home、mid、high、look，拧盖会话里右臂的抬臂序列 | `lib/poses.json` + `lite_exec.route` |
| `eggplant_step.py` 的 start/recover/parkoff | `lite_exec.power_on / power_off` |
