# 机器人脸（robot-face）

给机器人接一块屏当「脸」。原版 GTK 脸会眨眼，眼睛会跟着手指和鼠标移动，也会用气泡和嘴型做回应。支持触屏互动、巡演，以及机器人状态和指令联动。纯宿主原生程序，**不需要 Docker**。

| 文件 | 作用 |
|---|---|
| `robot_face.py` | 主体：GTK3 + pycairo + Pango 画脸；内置控制接口和 MCP 状态轮询 |
| `audio_feedback.py` | 短提示音、离线语音和音量控制 |
| `motion_feedback.py` | 从关节读数识别动作方向、夹爪变化和停稳 |
| `run.sh` | 启动并循环重启（退出后 2 秒再起） |
| `install.sh` | 检查依赖 + 生成 systemd 用户服务 |
| `demo.sh` | 表情巡演放一遍 |
| `screenshot.py` | 调试用：抓 X 窗口存 PNG（ctypes + libX11 + PIL） |

## 1. 依赖

Ubuntu 22.04/24.04/26.04 桌面自带的库基本够用，缺什么 `install.sh` 会告诉你：

```bash
sudo apt-get install -y python3-gi python3-gi-cairo python3-cairo \
                        gir1.2-gtk-3.0 gir1.2-pango-1.0 curl fonts-noto-cjk
# 可选（只有 screenshot.py 需要）：python3-pil
```

- **`python3-gi-cairo` 最容易漏**：不装的话 GTK 的 `draw` 信号拿不到 cairo 上下文，
  报 `Couldn't find foreign struct converter for 'cairo.Context'`，窗口一片空白。
- 需要 **X11 或带 XWayland 的 Wayland 会话**（脚本里强制 `GDK_BACKEND=x11`，因为 Wayland 客户端不能自己定位窗口）。
- 中文字体没有的话台词会变方块。

## 2. 安装与运行

```bash
./install.sh --check          # 只查依赖
./install.sh --start          # 查依赖 + 生成 systemd 用户服务并启动
./install.sh --showcase --enable   # 循环巡演 + 开机自启
./install.sh --mcp http://<机器人PC>:8765/mcp --token-file ~/prime_token.txt
```

不想用 systemd 就直接跑：`./run.sh`（参数和 `robot_face.py` 一样，例如 `--no-mcp`、`--showcase`）。

在桌面先试触屏反馈可运行 `python3 robot_face.py --no-mcp --windowed`。鼠标左键也支持同样的手势。

要试听可以加 `--say "您好，欢迎光临！"`。默认用普通话播报对白，包含 `/say` 和巡演台词。播放器支持 `paplay`、`pw-play` 和 `aplay`。Ubuntu 桌面缺少声音依赖时，可以安装 `espeak-ng` 和 `pipewire-bin`，或为 ALSA 输出安装 `alsa-utils`。

```bash
sudo apt install espeak-ng pipewire-bin
python3 robot_face.py --no-mcp --windowed --volume 50 --say '您好，欢迎光临！'
```

点屏幕右下角喇叭或按 `M` 切换静音。`--mute` 以静音启动，`--no-voice` 保留提示音，`--volume` 接受 0–100，也可以用 `--voice` 指定已安装的 eSpeak 声音。

餐厅台词沿用原有气泡和普通话播报。实际服务时，主控可以在对应节点调用原来的 /say 接口。以下是三条独立示例，按实际菜品和上菜进度选用。巡演中的热汤和上菜完成台词只用于演示。

~~~bash
curl -X POST localhost:8766/say -d '{"text":"久等啦，给您上菜！"}'
curl -X POST localhost:8766/say -d '{"text":"热汤上桌，小心烫哦！"}'
curl -X POST localhost:8766/say -d '{"text":"菜上好啦，请慢用！"}'
~~~

## 3. 屏幕

默认按顺序挑：**方形屏 → 名字带 HDMI 的屏 → 非主屏 → 主屏**，然后全屏。
挑错了用 `--monitor N`（`xrandr` 里的序号）。物理 1280×1280 的屏在缩放 2 的桌面上逻辑是 640×640，
绘制按逻辑坐标写，会自动放大。**运行中拔插显示器会自动重新挑屏并全屏。**

| 手势 | 屏幕反馈 |
| --- | --- |
| 点一只眼 | 那只眼眨一下，播放一声轻快的提示音 |
| 点脸颊 | 害羞、弹跳，边框泛起一点粉色 |
| 点面板其他位置 | 惊讶一下，触点泛起青色涟漪，配一声弹音 |
| 按住约半秒 | 触点进度环转满后出现爱心，配上行音和「蹭蹭」 |
| 按住拖动 | 视线跟着手指，开始移动和松手时各有一声短提示音 |

触屏反馈结束后回到当前的机器人表情、手动表情或巡演。自动联动时，停止指令和运控故障的表情优先显示。

## 4. 控制接口（默认 `127.0.0.1:8766`）

```bash
curl -X POST localhost:8766/say  -d '{"text":"久等啦，给您上菜！"}'      # 说话
curl -X POST localhost:8766/mood -d '{"mood":"love"}'          # 锁定表情
curl -X POST localhost:8766/mood -d '{"mood":"auto"}'          # 交还自动
curl -X POST localhost:8766/poke                               # 戳一下：吓一跳 + 弹一下
curl -X POST localhost:8766/showcase -d '{"on":true,"gap":4.5}'  # 循环巡演
curl -X POST localhost:8766/showcase -d '{"on":false}'         # 停巡演，回到状态驱动
curl -X POST localhost:8766/audio -d '{"volume":50,"speech":true,"muted":false}'
curl localhost:8766/audio                                      # 音量、静音、播放器和语音状态
curl localhost:8766/state                                      # mood / showcase / robot / screen
```

表情包括 `happy curious thinking surprised sleepy love focused dizzy angry shy wink moving grip proud paused`。
键盘（窗口有焦点时）：数字键 0-9 切表情、空格单眼眨、`t` 随机说一句、`p` 戳、`Esc` 退出。

## 5. 巡演模式（机器人还没好时）

15 种表情连台词循环播放，每张默认 4.5 秒：

```bash
./demo.sh                                   # 放一遍就收尾
python3 robot_face.py --showcase            # 循环（等价于 POST /showcase {"on":true}）
python3 robot_face.py --showcase 3          # 3 秒一张
```

巡演期间机器人状态只显示在底部状态条里，不打断表情。

## 6. 机器人联动

`robot_face.py` 周期读取 MCP 的 `get_status` 和 `get_joint_state`，使用原有的 Python 标准库客户端。

| 机器人状态 | 表情 | 台词 |
|---|---|---|
| 待机 | happy | "祝您用餐愉快！" |
| 已解锁（armed） | focused | "好嘞，马上来！" |
| 规划中（planning） | thinking | "请稍等一下。" |
| 左侧或右侧动作 | moving | 视线朝实测动作的一侧看 |
| 夹爪变化 | grip | 视线朝对应夹爪看 |
| 从动作恢复静止 | proud | 笑一下，眉毛旁冒出星星 |
| 运控报告故障 | angry | "设备故障，请联系店员。" |
| 连不上 | sleepy | "暂时连不上，请稍候。" |

Token 依次取：`--token` → 环境变量 `MCP_AUTH_TOKEN` → `--token-file` → 环境变量 `MCP_TOKEN_FILE`
→ 脚本上级目录的 `mcp_auth_token.txt`。**交付包里不含 token**，记得自己放。
不连机器人加 `--no-mcp`，此时会随机换表情和台词。

要在发出、接受或拒绝指令时立即显示反馈，启动交接包里的 `LiteMCP` 主控程序前设置 `LITE_FACE_URL`。

```bash
export LITE_FACE_URL=http://127.0.0.1:8766
```

若主控机与表情屏分开运行，可以用 `ssh -N -L 18766:127.0.0.1:8766 <用户>@<机器人侧宿主>` 转发表情服务，然后在主控机设置 `LITE_FACE_URL=http://127.0.0.1:18766`。`LiteMCP` 会向 `POST /event` 发指令通知，格式如下。

```json
{"id":"step-1","tool":"close_gripper","phase":"received","side":"left"}
```

同一条指令的结果沿用 `id` 和 `tool`，`phase` 改为 `accepted`、`rejected` 或 `interrupted`。动作是否停稳由关节读数判断。触屏和通知都只驱动屏幕表情。

收到指令、开始规划、实际移动、夹爪变化、停稳和被拒都有不同的提示音。提示音在状态切换时播放，持续动作期间只更新眼神和状态。停止或故障提示可以打断正在播放的普通提示音。

## 7. 排错（都是踩过的）

| 现象 | 原因 | 处理 |
|---|---|---|
| 窗口空白/报 `foreign struct converter for 'cairo.Context'` | 缺 `python3-gi-cairo` | `sudo apt-get install -y python3-gi-cairo` |
| 起不来，报连不上 X | Wayland 会话没有 XWayland，或认证文件不对 | 确认 `DISPLAY=:0`；systemd unit 里动态取 `/run/user/$UID/.mutter-Xwaylandauth.*` |
| 脸跑到笔记本屏上 | 挑屏规则没命中 | `--monitor N` 指定 |
| 台词是方块 | 没有中文字体 | `sudo apt-get install -y fonts-noto-cjk` |
| 进程偶尔"干净退出"（退出码 0） | GTK 主循环被会话/合成器事件弄返回 | 已内置兜底：自动重建窗口并重进循环；systemd 也有 `Restart=always` |
| 截图工具没有（`xwd`/`scrot`/`import` 都缺） | — | 用 `screenshot.py --drawable <窗口id>`（`xwininfo -root -tree` 查 id） |
