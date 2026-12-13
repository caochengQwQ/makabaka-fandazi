#!/usr/bin/env bash
# 表情巡演一次：把表情连台词轮一遍，放完自动交还给机器人状态。
#   face/demo.sh        # 每种停 4.5 秒
#   face/demo.sh 3      # 每种停 3 秒
# 循环播放用：curl -X POST localhost:8766/showcase -d '{"on":true,"gap":4.5}'
PORT="${FACE_PORT:-8766}"
curl -s -X POST "localhost:$PORT/showcase" -d "{\"on\":true,\"gap\":${1:-4.5},\"once\":true}"
echo
