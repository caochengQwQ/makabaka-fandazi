#!/usr/bin/env bash
# 腕相机采集（usb_cam，720p MJPEG 直通，params_agent.yaml 10 Hz）→ lite_frame_server → MCP get_camera_image
#
#   ./wrist_cams.sh            # 前台跑两路（Ctrl-C 停）
#   setsid nohup ./wrist_cams.sh > logs/wrist_cams.log 2>&1 &   # 后台跑
#
# 设备用 by-path（按 USB 物理口），不写 /dev/videoN：扩展坞重插后 videoN 会变，by-path 不变。
# 12-12 12:26 扩展坞掉线一次，usb_cam 报 "No such device" 后直接退出、没人拉起 → 这里每路包一个重启循环。
# 左右归属：WRIST_LEFT_PORT / WRIST_RIGHT_PORT 覆盖。12-12 20:30 按夹爪开度核对：1.3 口 = 物理左腕 → 发布为 wrist_right（交叉命名，与 ARCHITECTURE.md 一致）。
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$HERE/rosenv.sh" >/dev/null 2>&1 || { echo "加载 rosenv.sh 失败" >&2; exit 1; }

BP=/dev/v4l/by-path/pci-0000:68:00.3-usb-0   # 12-12 20:27 重插后换到此扩展坞（旧：68:00.0 口 2.2/2.1）
LEFT_DEV="${WRIST_LEFT_DEV:-$BP:${WRIST_LEFT_PORT:-1.2}:1.0-video-index0}"
RIGHT_DEV="${WRIST_RIGHT_DEV:-$BP:${WRIST_RIGHT_PORT:-1.3}:1.0-video-index0}"
PARAMS="${WRIST_CAM_PARAMS:-$(ros2 pkg prefix usb_cam)/share/usb_cam/config/params_agent.yaml}"
LOGDIR="$HERE/logs/wrist_cams"; mkdir -p "$LOGDIR"

run_role() {  # $1=wrist_left|wrist_right  $2=device
  local role=$1 dev=$2
  while true; do
    if [[ -e "$dev" ]]; then
      echo "$(date +%T) $role 启动：$dev（domain $ROS_DOMAIN_ID）"
      ros2 run usb_cam usb_cam_node_exe --ros-args --params-file "$PARAMS" \
        -r __ns:=/deepcybo/lite/camera/$role -r __node:=usb_cam_$role \
        -p video_device:="$dev" >> "$LOGDIR/$role.log" 2>&1
      echo "$(date +%T) $role 退出（rc=$?），3 s 后重启"
    else
      echo "$(date +%T) $role 设备不在：$dev，3 s 后重试"
    fi
    sleep 3
  done
}

trap 'kill 0' INT TERM EXIT
echo "domain=$ROS_DOMAIN_ID params=$PARAMS"
run_role wrist_left  "$LEFT_DEV" &
run_role wrist_right "$RIGHT_DEV" &
wait
