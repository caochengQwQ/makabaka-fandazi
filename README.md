# 饭搭子 · 项目代码（玛卡巴卡队，TEAM 03）

基于 Prime Lite 双臂机器人的高校食堂配菜与食安检测辅助机器人。操作员用一句中文下达任务，大模型 Agent 通过 MCP 调用真机完成抓取、搬运、放置、持工具滴加等动作。

- 公开仓库：<https://github.com/caochengQwQ/makabaka-fandazi>
- 许可：本目录中由本队编写的代码与文档采用 [Apache License 2.0](LICENSE)，与官方主控仓库 `lite_hackthon_repo` 的许可一致。`patches/` 下是对官方代码的修改，遵循官方仓库原许可。

## 1. 系统链路

```
操作员（中文指令 / 局域网网页指令台）
   │  HTTPS + API Key
   ▼
reports/codex-http/robot_server.py   局域网网关（:8788/:8789），一次只跑一个任务，断开即 MCP stop
   │  codex exec（cwd = 项目根，自动加载 AGENTS.md + .agents/skills）
   ▼
Codex CLI 0.177 + GPT（gpt-6.3-astra）  任务理解、规划、看图、闭环决策
   │  调用 reports/lib/lite 命令行 或 直接调用 MCP 工具
   ▼
lite_robot MCP（官方 lite_mcp_server，127.0.0.1:8765，Bearer 鉴权，含本队新增工具）
   │  ROS 2 Jazzy，ROS_DOMAIN_ID=13（group-3）
   ▼
官方运控栈：bringup → move_controller（MIT 跟踪）→ 16 台 RobStride 电机；头部 RealSense + 两路腕相机
   │
   └─ 人脸屏 reports/face（:8767）：跟随机器人状态换表情，关键节点语音播报
```

设计取舍（详见《开发记录》）：

- **头相机只做粗定位，最后几厘米靠腕相机闭环**：实测头相机横向误差约 5 cm，深度相机测不到玻璃；因此由 Agent 每一小步重新看腕图，对准后再接触、试提确认。
- **执行器沉淀成库**：12-12 的四次真机任务里，每个会话都重写约 25 个 helper；12-13 把它们提炼为 `reports/lib`，Agent 直接调用。
- **规则写进 AGENTS.md 和技能，不在网关里叠加防护**：自设判据过紧会让任务反复自停，判据按官方误差预算放宽（关节 ≤0.08 rad，末端 ≤0.04 m）。

## 2. 目录

| 路径 | 内容 |
|---|---|
| `AGENTS.md` | Agent 的角色、工具表、安全规则、误差预算、技能加载顺序、人脸接口 |
| `.agents/skills/` | 6 个项目技能：就绪检查、受控抓放、现场事实（相机映射、已验证位姿）、玻璃试管操作、双臂协同、双臂拧盖 |
| `.codex/config.toml`、`codex-agent.sh` | Codex 的 MCP 配置与启动脚本（token 从本机文件读取，不在仓库内） |
| `reports/lib/` | 通用工具库与 `lite` 命令行：MCP 客户端、像素→世界坐标、Pinocchio 运动学与净空检查、分段执行器、夹爪原语（close / firm / ease）、双臂同步（`move both`、`lite dual`）、已验证位姿 `poses.json`；`tests/run.sh` 离线回归 |
| `reports/codex-http/` | 局域网 HTTP 网关：前端自然语言指令 → Codex Agent → 真机；审计日志、空闲重启 |
| `reports/face/`、`reports/tts/` | 机器人人脸屏（表情、触摸、状态跟随）与 edge-tts 中文语音 |
| `reports/*.sh`、`motor_watchdog.py` 等 | 运维：冷启动整栈、缓停失能、电机模式与温度监控、关节轨迹录制、只读探针、会话导出复盘 |
| `reports/eggplant_*.py`、`tube_*.py`、`place19/`、`straw/`、`beaker/`、`upright/`、`codex-*/` | 12-12 各次真机任务的现场脚本，冻结保留用于复盘，索引见 `reports/SCRIPTS-INDEX.md` |
| `patches/` | 对官方代码的修改：`lite_mcp_server.diff`（新增 `gentle_stop`、`resume_motors`、`circle_square_test`、13 个 `grasp_*` 工具）、`lite-grasp.diff`（抓取技能接入共享栈与 MCP）、`mit-fix/`（MIT 失鲜下沉问题的诊断补丁与放宽说明） |

## 3. 运行

前提：已按官方文档完成主控仓库 v1.0.0 的安装与构建，真机栈在本机运行，MCP token 放在 `~/.config/lite-mcp/robot.token`。

```bash
# 1. 应用对官方代码的修改（在官方仓库根目录）
patch -p1 < <本目录>/patches/lite_mcp_server.diff
patch -p1 < <本目录>/patches/lite-grasp.diff
colcon build --packages-select lite_mcp_server

# 2. 冷启动整栈（会检查已有进程，已在跑就拒绝）
reports/restart_stack.sh

# 3. 工具库自检与上电
reports/lib/tests/run.sh          # 离线回归
reports/lib/lite status
reports/lib/lite power on

# 4. 启动 Agent（本机交互）或局域网网关
./codex-agent.sh
reports/codex-http/robot_start.sh

# 5. 收工
reports/lib/lite power off        # = MCP gentle_stop：阻尼放下后断使能
```

## 4. 使用的模型与 API

| 用途 | 模型 / API |
|---|---|
| 真机任务 Agent（理解、规划、看图、闭环） | OpenAI Codex CLI 0.177，GPT 模型 `gpt-6.3-astra`，经 MCP 调用机器人 |
| 视觉定位评测 | PhysBrain 1.5（`physbrain1.5:8b-f16`，赛方本地 MCP 服务），36 个用例：不透明物体命中误差 1.7–7 px，透明瓶、小目标多次未命中，故主流程改用腕相机闭环 |
| 开发辅助 | Anthropic Claude（Claude Code）：环境部署审计、工具库与技能编写、故障诊断、复盘 |
| 语音 | edge-tts（微软晓晓中文语音） |

## 5. 不含的内容

MCP token、网关 API Key 与 TLS 私钥、运行日志与相机图片、Python 虚拟环境、官方仓库本体。真机运行的完整记录见《开发记录》及其附件。
