#!/usr/bin/env bash
# 机器人脸安装脚本：检查依赖 + 生成 systemd 用户服务（默认只生成，不启动）
#
#   ./install.sh                      检查依赖，生成 unit（不启动）
#   ./install.sh --start              生成并启动
#   ./install.sh --showcase --enable  循环巡演 + 开机自启
#   ./install.sh --mcp http://192.168.1.10:8765/mcp --token-file ~/prime_token.txt
#   ./install.sh --apt                缺依赖时自动 sudo apt-get install
#   ./install.sh --check              只检查依赖，什么都不写
set -eo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$APP_DIR/robot_face.py" ]; then
  APP="$APP_DIR/robot_face.py"
else
  APP="$APP_DIR/face/robot_face.py"
fi
RUN="$(dirname "$APP")/run.sh"
PY="$(command -v python3 || echo /usr/bin/python3)"

EXTRA=""
ENV_LINES=""
ENABLE=0
START=0
APT=0
CHECK=0
while [ $# -gt 0 ]; do
  case "$1" in
    --showcase)   EXTRA="$EXTRA --showcase" ;;
    --mcp)        EXTRA="$EXTRA --mcp $2"; shift ;;
    --token-file) ENV_LINES="$ENV_LINES
Environment=MCP_TOKEN_FILE=$2"; shift ;;
    --enable)     ENABLE=1 ;;
    --start)      START=1 ;;
    --apt)        APT=1 ;;
    --check)      CHECK=1 ;;
    -h|--help)    sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "未知参数：$1（--help 看用法）"; exit 2 ;;
  esac
  shift
done

echo "== 依赖检查 =="
MISSING=""
python3 - >/dev/null 2>&1 <<'PY' || MISSING="python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 gir1.2-pango-1.0"
import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Pango, PangoCairo  # noqa: F401
import gi._gi_cairo  # 没有 python3-gi-cairo 会在这里失败
PY
if ! command -v curl >/dev/null 2>&1; then
  MISSING="$MISSING curl"
fi
if [ -n "$MISSING" ]; then
  echo "  缺：$MISSING"
  if [ "$APT" = 1 ]; then
    sudo apt-get install -y $MISSING
  else
    echo "  安装：sudo apt-get install -y $MISSING    （或重跑本脚本加 --apt）"
    exit 1
  fi
else
  echo "  OK：PyGObject + GTK3 + cairo + Pango + gi-cairo 桥 + curl"
fi
if ! python3 -c "import PIL" >/dev/null 2>&1; then
  echo "  （可选）缺 python3-pil：只有 screenshot.py 调试截图需要"
fi
if ! fc-list :lang=zh family 2>/dev/null | head -1 | grep -q .; then
  echo "  ! 没有中文字体，台词会显示成方块：sudo apt-get install -y fonts-noto-cjk"
fi
if ! command -v paplay >/dev/null && ! command -v pw-play >/dev/null && ! command -v aplay >/dev/null; then
  echo "  （声音）需要 pw-play、paplay 或 aplay，可安装 pipewire-bin 或 alsa-utils"
fi
if ! command -v espeak-ng >/dev/null && ! command -v espeak >/dev/null; then
  echo "  （普通话播报）可安装 espeak-ng"
fi
if [ "$CHECK" = 1 ]; then
  exit 0
fi

echo "== systemd 用户服务 =="
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/robot-face.service" <<EOF
[Unit]
Description=Robot face on the external display
After=graphical-session.target

[Service]
Type=simple
Environment=DISPLAY=${DISPLAY:-:0}$ENV_LINES
# Wayland 会话下 XWayland 的认证文件是会话相关的，动态取最新的那个
ExecStart=/bin/sh -c 'XAUTHORITY=\$(ls -t /run/user/%U/.mutter-Xwaylandauth.* 2>/dev/null | head -1); [ -n "\$XAUTHORITY" ] || XAUTHORITY=\$HOME/.Xauthority; export XAUTHORITY; exec $PY $APP$EXTRA'
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
if [ "$ENABLE" = 1 ]; then
  systemctl --user enable robot-face
fi
if [ "$START" = 1 ]; then
  systemctl --user start robot-face
fi
echo "  已写 $UNIT_DIR/robot-face.service"
echo "  启动：systemctl --user start robot-face     开机自启：systemctl --user enable robot-face"
echo "  不用 systemd：$RUN"
