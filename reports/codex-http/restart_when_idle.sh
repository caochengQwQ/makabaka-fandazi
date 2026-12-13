#!/bin/bash
# 等当前机器人任务结束（robot.busy 锁空出来）后重启 8788/8789 网关；重启期间持锁，新请求只会拿到 429。
cd "$(dirname "$0")"
exec 9>>"$HOME/.config/codex-http/robot.busy"
flock 9
echo "$(date '+%F %T') 网关空闲，重启"
for port in 8788 8789; do kill "$(cat robot-$port.pid)" 2>/dev/null; done
for i in $(seq 20); do ss -ltn | grep -qE ':878[89] ' || break; sleep 0.5; done
./robot_start.sh 9>&-   # 别让新网关继承锁 fd，否则永远 429
