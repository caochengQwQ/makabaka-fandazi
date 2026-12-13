#!/usr/bin/env bash
# 真机栈冷启动（2026-12-12 21:46 Xorg 崩溃后整理）。按 12-12 最后一次运行时的配置拉起：
#   bringup(官方, MIT, 含官方 bridge) → wait_stack_ready → move_controller → RealSense 头相机
#   → frame_server(run-cfg) → motion_server.launch(moveit, run-cfg + mcp-overrides)
#   → 把 motion_server 子进程换成 mit-fix/ops-final 版（去掉多余守护的那版）
#   → 腕相机循环 → motor_watchdog（DRY-RUN）
# 只起进程，不 arm、不上劲、不发运动。已有任何栈进程在跑就拒绝执行（避免 duplicate publisher）。
#   ./restart_stack.sh              全部
#   ./restart_stack.sh --no-swap    motion_server 保持官方版
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
REPO="$ROOT/lite_hackthon_repo-main"
SWAP=1; [[ "${1:-}" == "--no-swap" ]] && SWAP=0
# shellcheck disable=SC1091
source "$HERE/rosenv.sh" || { echo "rosenv.sh 失败"; exit 1; }
if pgrep -f 'ros2 launch|motion_server|bridge_node|move_controller_node|frame_server|usb_cam_node|motor_watchdog' >/dev/null; then
  echo "已有栈进程在跑，拒绝重复启动："; pgrep -af 'ros2 launch|motion_server|bridge_node|move_controller_node|frame_server|usb_cam_node|motor_watchdog'
  exit 2
fi
L="$HERE/logs/restart-$(date +%m%d-%H%M)"; mkdir -p "$L"; echo "日志：$L"
cd "$REPO" || exit 1
bg() { local name=$1; shift; setsid env --default-signal=INT,QUIT nohup "$@" > "$L/$name.log" 2>&1 < /dev/null & echo "  $name pid $!"; }

echo "[1] bringup"
bg bringup ros2 launch lite_bringup lite_bringup.launch.py \
  use_fake_hardware:=false mode:=arms_grippers can_interface_left:=can0 can_interface_right:=can1 \
  controller:=modes control_mode:=mit source_names:=lite_move_controller \
  calibration_file:="$ROOT/calib/calibration.yaml"
sleep 5
./tools/wait_stack_ready.sh --timeout 90 || { echo "bringup 未就绪，停在这里（看 $L/bringup.log）"; exit 3; }

echo "[2] move_controller + 头相机"
bg move ros2 launch lite_move_controller move_controller.launch.py mode:=regular joint_mode:=arms_grippers task_target_format:=tf2
bg realsense ros2 launch lite_realsense realsense_head.launch.py
sleep 8

echo "[3] frame_server + motion_server(moveit)"
bg frame ros2 launch lite_frame_service frame_server.launch.py params_file:="$HERE/run-cfg/frame_service.yaml"
bg mcp ros2 launch lite_mcp_server motion_server.launch.py planner:=moveit \
  params_file:="$HERE/run-cfg/motion_server.yaml" mcp_host:=0.0.0.0 mcp_port:=8765
for _ in $(seq 120); do grep -q 'Uvicorn running' "$L/mcp.log" && break; sleep 1; done
grep -q 'Uvicorn running' "$L/mcp.log" || { echo "MCP 120 s 未就绪（看 $L/mcp.log）"; exit 4; }
echo "  MCP 官方版就绪"

if [[ $SWAP == 1 ]]; then
  echo "[4] motion_server 换成 ops-final 版"
  python3 - "$HERE" <<'PY' || { echo "换版失败：确认 8765 是否还在，必要时用 --no-swap 重跑"; exit 5; }
import sys, pathlib, subprocess as sp, time
here = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(here / 'mit-fix/deployment'))
import switch as sw
pid = int(sp.check_output(['pgrep', '-x', 'motion_server']).split()[0])
assert str(sw.old).encode() in pathlib.Path(f'/proc/{pid}/cmdline').read_bytes(), 'not official motion_server'
sw.stop(pid, 'motion_server')
sw.new = here / 'mit-fix/ops-final/install'
p = sw.start('motion_server', sw.new)
sw.wait(p, 'motion_server')
print('  ops-final motion_server pid', p.pid)
PY
fi

echo "[5] 腕相机 + watchdog(DRY-RUN)"
bg wrist_cams "$HERE/wrist_cams.sh"
bg watchdog python3 "$HERE/motor_watchdog.py"
echo "完成。只起了进程：未 arm、未上劲。"
