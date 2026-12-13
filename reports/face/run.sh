#!/usr/bin/env bash
# 启动机器人脸（宿主原生，不进 Docker）。参数原样透传，退出后自动重启：
#   face/run.sh                       自动挑屏 + 跟随机器人状态
#   face/run.sh --mood love --say "你好呀"
#   face/run.sh --no-mcp              不连机器人，纯表情
#   face/run.sh --showcase            循环巡演
# 两种布局都认：交付包（脚本和 robot_face.py 同目录）与开发目录（<root>/face/）。
DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$DIR/robot_face.py" ]; then
  APP="$DIR/robot_face.py"
else
  APP="$DIR/../face/robot_face.py"
fi
cd "$(dirname "$APP")" || exit 1
while true; do
  python3 "$APP" "$@"
  code=$?
  # 退出码 0 = 主动退出（Esc / --help），别重启；其他情况 2 秒后重来
  if [ "$code" = 0 ]; then
    exit 0
  fi
  echo "脸退出了（退出码 $code），2 秒后重启" >&2
  sleep 2
done
