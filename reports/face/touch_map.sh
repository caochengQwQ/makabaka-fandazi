#!/usr/bin/env bash
# [TX-Air] 把脸屏触摸 "HID 413d:2107" 映射到 HDMI-1-0 左上可见的 800x800。不碰人脸进程。
#   ./touch_map.sh           映射一次
#   ./touch_map.sh --watch   常驻：触摸屏 USB 重连后 mutter 会把它映射回笔记本屏，这里每 2 秒检查并改回
#   ./touch_map.sh --stop    停掉常驻
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIDF="$HERE/touch_map.pid"
PANEL="${FACE_PANEL:-800x800}"
OUTPUT="${FACE_OUTPUT:-HDMI-1-0}"
TOUCH="${FACE_TOUCH:-HID 413d:2107}"

if [[ -z "${DISPLAY:-}" ]] || ! xset q >/dev/null 2>&1; then
  sock=$(ls -t /tmp/.X11-unix/ | head -1); export DISPLAY=":${sock#X}"
fi
[[ -z "${XAUTHORITY:-}" && -f /run/user/$UID/gdm/Xauthority ]] && export XAUTHORITY=/run/user/$UID/gdm/Xauthority

want_matrix() {
  local geo scr SW SH ox oy pw ph
  geo=$(xrandr | awk -v o="$OUTPUT" '$1==o && $2=="connected" {for(i=3;i<=NF;i++) if ($i ~ /^[0-9]+x[0-9]+\+/) {print $i; exit}}')
  scr=$(xrandr | awk '/^Screen 0/ {for(i=1;i<=NF;i++) if ($i=="current") {print $(i+1), $(i+3); exit}}' | tr -d ,)
  [[ -n "$geo" && -n "$scr" ]] || return 1
  read -r SW SH <<<"$scr"
  ox=${geo#*+}; oy=${ox#*+}; ox=${ox%%+*}
  pw=${PANEL%x*}; ph=${PANEL#*x}
  awk -v pw="$pw" -v ph="$ph" -v ox="$ox" -v oy="$oy" -v sw="$SW" -v sh="$SH" \
      'BEGIN{printf "%.6f 0 %.6f 0 %.6f %.6f 0 0 1", pw/sw, ox/sw, ph/sh, oy/sh}'
}

apply() {   # 有偏差才改；返回 0 表示现在是对的
  local m cur want
  xinput list --name-only 2>/dev/null | grep -qx "$TOUCH" || return 1
  m=$(want_matrix) || return 1
  cur=$(xinput list-props "pointer:$TOUCH" 2>/dev/null | awk -F: '/Coordinate Transformation Matrix/ {gsub(/,/,"",$2); print $2}')
  want=$(awk '{for(i=1;i<=NF;i++) printf "%.4f ", $i}' <<<"$m")
  cur=$(awk '{for(i=1;i<=NF;i++) printf "%.4f ", $i}' <<<"$cur")
  [[ "$cur" == "$want" ]] && return 0
  # shellcheck disable=SC2086
  xinput set-prop "pointer:$TOUCH" "Coordinate Transformation Matrix" $m &&
    echo "$(date '+%F %T') 触摸映射 $TOUCH → $OUTPUT 左上 $PANEL：$m"
}

case "${1:-}" in
  --stop)
    [[ -f "$PIDF" ]] && kill "$(cat "$PIDF")" 2>/dev/null; rm -f "$PIDF"; exit 0 ;;
  --watch)
    if [[ -f "$PIDF" ]] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "已在常驻：$(cat "$PIDF")"; exit 0; fi
    echo $$ > "$PIDF"
    trap 'rm -f "$PIDF"' EXIT
    while true; do apply; sleep 2; done ;;
  *)
    apply || { echo "（没找到 $TOUCH 或 $OUTPUT）"; exit 1; } ;;
esac
