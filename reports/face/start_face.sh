#!/usr/bin/env bash
# [TX-Air] 启动新版机器人脸（2026-12-12 v2 交付包 + 本机补丁）。
#   ./start_face.sh          后台起（日志 reports/logs/face.log），已在跑就先停掉旧的
#   ./start_face.sh --stop   只停
# 本机特殊点：
#   - 脸屏 HDMI-1-0（NVIDIA 反向 PRIME），X 区 1600x1600 但面板只显示左上角 800x800 → --panel 800x800
#   - 8766 被 VR vr_launcher 占用 → 控制接口用 8767
#   - 触摸屏 "HID 413d:2107" 是绝对坐标鼠标，mutter 把它映射到了笔记本屏 → 这里重映射到脸屏可见的 800x800
#   - 不要尝试 RandR lease / non-desktop 直出 HDMI：12-12 21:46 实测会让 Xorg 段错误、整个机器人栈陪葬
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG="$HERE/../logs/face.log"
PORT="${FACE_PORT:-8767}"
PANEL="${FACE_PANEL:-800x800}"
OUTPUT="${FACE_OUTPUT:-HDMI-1-0}"
TOUCH="${FACE_TOUCH:-HID 413d:2107}"

# 当前图形会话的 X 显示（崩溃重登后会从 :0 变成 :1 之类）
if [[ -z "${DISPLAY:-}" ]] || ! xset q >/dev/null 2>&1; then
  sock=$(ls -t /tmp/.X11-unix/ | head -1); export DISPLAY=":${sock#X}"
fi
[[ -z "${XAUTHORITY:-}" && -f /run/user/$UID/gdm/Xauthority ]] && export XAUTHORITY=/run/user/$UID/gdm/Xauthority

pids=$(pgrep -f "$HERE/run.sh|$HERE/robot_face.py")
if [[ -n "$pids" ]]; then
  echo "停掉旧的脸：$pids"; kill $(pgrep -f "$HERE/run.sh") 2>/dev/null; sleep 0.3; kill $(pgrep -f "$HERE/robot_face.py") 2>/dev/null; sleep 1
fi
[[ "${1:-}" == "--stop" ]] && exit 0

# 触摸映射：把触摸屏整块映射到 OUTPUT 左上角 PANEL 个 X 像素
geo=$(xrandr | awk -v o="$OUTPUT" '$1==o && $2=="connected" {for(i=3;i<=NF;i++) if ($i ~ /^[0-9]+x[0-9]+\+/) {print $i; exit}}')
scr=$(xrandr | awk '/^Screen 0/ {for(i=1;i<=NF;i++) if ($i=="current") {print $(i+1), $(i+3); exit}}' | tr -d ,)
if [[ -n "$geo" && -n "$scr" ]] && xinput list --name-only | grep -qx "$TOUCH"; then
  read -r SW SH <<<"$scr"
  ox=${geo#*+}; oy=${ox#*+}; ox=${ox%%+*}
  pw=${PANEL%x*}; ph=${PANEL#*x}
  m=$(awk -v pw="$pw" -v ph="$ph" -v ox="$ox" -v oy="$oy" -v sw="$SW" -v sh="$SH" \
      'BEGIN{printf "%.6f 0 %.6f 0 %.6f %.6f 0 0 1", pw/sw, ox/sw, ph/sh, oy/sh}')
  # shellcheck disable=SC2086
  xinput set-prop "pointer:$TOUCH" "Coordinate Transformation Matrix" $m && echo "触摸映射 $TOUCH → $OUTPUT $geo 左上 $PANEL：$m"
else
  echo "（跳过触摸映射：output=$geo screen=$scr）"
fi

mkdir -p "$(dirname "$LOG")"
# 触摸屏 USB 重连后 mutter 会把它映射回笔记本屏 → 常驻检查并改回（已在跑就不重复起）
setsid nohup "$HERE/touch_map.sh" --watch >> "$(dirname "$LOG")/touch_map.log" 2>&1 < /dev/null &
cd "$HERE" || exit 1
# 语音默认关（edge 语音还没试听过）；要开：FACE_VOICE=1 ./start_face.sh，或运行中 POST /audio {"speech": true}
# 语音引擎：微软 Edge 朗读（reports/tts，免 key、要联网，台词有本地缓存）
VOICE_ARGS=(--tts edge); [[ "${FACE_VOICE:-0}" == 1 ]] || VOICE_ARGS+=(--no-voice)
setsid nohup "$HERE/run.sh" --port "$PORT" --panel "$PANEL" --token-file "$HOME/.config/lite-mcp/robot.token" "${VOICE_ARGS[@]}" "$@" \
  >> "$LOG" 2>&1 < /dev/null &
echo "脸已启动 pid $!  DISPLAY=$DISPLAY  控制接口 http://127.0.0.1:$PORT  日志 $LOG"
