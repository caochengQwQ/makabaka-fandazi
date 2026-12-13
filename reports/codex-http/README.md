# Codex 文本 API

同一局域网的授权电脑可用 HTTPS，服务绑定 192.168.101.212:8788，允许 192.168.100.0/23。以下命令在另一台电脑的私有目录执行，要求本人的 SSH 登录权限。不要在共享目录或代码仓库保存 api.key。只复制本服务的独立密钥和公开证书，不复制 TLS 私钥或机器人凭据。

```sh
scp caochengqwq@192.168.101.212:.config/codex-http/api.key .
scp caochengqwq@192.168.101.212:Projects/Hackson/reports/codex-http/server.crt .
scp caochengqwq@192.168.101.212:Projects/Hackson/reports/codex-http/client.py .
python3 client.py "你好"
```

本机证书有效至 2027-03-12 09:56 UTC。两台电脑的系统时间需要准确。证书只用于此客户端。

## HTTP 隧道

不支持自签证书的客户端可以在另一台电脑执行以下命令并保持连接。此方式只需要拷贝 API 密钥。

```sh
ssh -N -L 127.0.0.1:8787:127.0.0.1:8787 caochengqwq@192.168.101.212
```

将客户端的 Base URL 设为 http://127.0.0.1:8787/v1，模型设为 codex。鉴权头采用 Authorization: Bearer 加空格和 api.key 文件内的值。

## 接口

- GET /v1/models
- POST /v1/chat/completions

```json
{"model":"codex","messages":[{"role":"user","content":"你好"}],"stream":false}
```

这是本地封装的 OpenAI 兼容子集。每次请求调用一次本机 Codex CLI，使用当前账号额度。独立临时会话，按需传入完整文本历史。未接入当前机器人会话，禁用 lite_robot、apps 和 shell_tool，使用只读沙箱。没有图片和工具调用接口。stream=true 返回收齐后的 SSE 帧。一个并发，忙时返回 429，单次最长 180 秒，正文最多 128 KiB。不记录请求正文。未配置开机自启。在本机项目目录下执行 reports/codex-http/start.sh 可启动。IP 改动时需要更新绑定、客户端及证书。

## 机器人网关（8789，ARCHITECTURE.md §2.2）

`robot_server.py`，HTTPS 绑定 192.168.101.212:8789，与上面 8788 文字接口共用 `server.crt`、TLS 私钥和 `api.key`，接口格式相同（`GET /v1/models`、`POST /v1/chat/completions`，model=codex）。8788 保持只读文字问答不变。

区别：每次请求在本机跑一次完整 Codex Agent 循环，**启用 lite_robot MCP，可直接驱动真机**。提交指令即视为操作者对该指令范围内动作的现场同意（网关提示词替代 AGENTS.md 逐步确认）。

- 工作台配置：`CODEX_BASE_URL=https://192.168.101.212:8789/v1`，`CODEX_TIMEOUT=600`（客户端超时需略大于 600 s）。可选 `reasoning_effort`：minimal/low/medium/high/xhigh。
- 只有 MCP 工具；shell、apps 关闭，只读沙箱；`circle_square_test` 被禁用（`disabled_tools`）。网关提示词固定：speed_scale ≤ 0.2、异常即 stop、不碰 ROS 栈/服务、腕部相机不判断人员距离，并内嵌两个 Prime Lite 技能。
- 一次一个任务（忙时 429），单次最长 600 s。超时、客户端断开、Codex 异常退出时杀掉 Agent；若本次调用过非只读工具，再自动调用 MCP `stop`（停流+取消规划+disarm）。超时返回 504。
- 成功响应额外带 `x_robot`：`tool_calls`、`aborted`、`mcp_stop`、`log`。
- 审计日志：`robot-logs/<时间>-<id>.jsonl`（请求消息、Codex 事件、结果；长字符串/图片截断；不含 key）。运行日志 `robot.log`。
- 启动：`reports/codex-http/robot_start.sh`（不开机自启）。停止：`kill $(cat reports/codex-http/robot.pid)`。
- 注意：`codex exec -a never` 下 MCP 工具不会逐个审批（`.codex/config.toml` 的 approval_mode 只在交互界面生效），无头调用 lite_robot 等于全部放行。

> 2026-12-12 20:40 更新：原 8788 文字接口已停用，**8788 与 8789 现在都是机器人网关**（同一份 `robot_server.py`，共用一个任务锁；pid 在 `robot-8788.pid` / `robot-8789.pid`）。`robot_start.sh` 同时拉起两个端口。不要再运行 `start.sh` 的 lan 模式。127.0.0.1:8787（SSH 隧道用）仍是旧的文字接口。
