#!/usr/bin/env bash
# =============================================================================
# gentle_stop.sh —— 真机温和收工：先让手臂落稳、电机失能，再关栈
# =============================================================================
# 直接 safe_stop 的问题：电机还上着劲时，手臂在纯阻尼下一边下沉一边被关栈，
# 最后可能突然失力下坠。这个脚本把顺序拆开：
#
#   1) /lite_move_controller/disable      停止运动
#   2) /lite_bridge/standby               降到 HOLD 纯阻尼（Kp=0，手臂缓慢下沉）
#   3) 盯 /joint_states，等手臂落稳        臂关节 1 s 内变化 < 阈值
#   4) /LiteLeftArm、/LiteRightArm set_enabled false   电机失能
#   5) 被动监听 CAN，确认 16 个电机都是 Reset（有 candump 时）
#   6) tools/safe_stop.sh -y              优雅关闭整套栈（--keep-stack 时跳过）
#
# 用法：
#   ./gentle_stop.sh                 # 交互确认后执行全部步骤
#   ./gentle_stop.sh -y              # 跳过确认
#   ./gentle_stop.sh --keep-stack    # 只做 1–5，栈保持运行（之后可再 set_enabled true 继续跑）
#   ./gentle_stop.sh --settle-timeout 60 --settle-eps 0.01
#   ./gentle_stop.sh --force         # 超时没落稳也继续失能（手臂可能下坠，要有人扶）
#
# 域号：source 同目录的 rosenv.sh（组域 13 + LOCALHOST），与真机栈一致。
# 不修改仓库文件；只调用公开服务。断电仍是唯一急停手段。
# =============================================================================
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$HOME/Projects/Hackson/lite_hackthon_repo-main"
ARMS=(LiteLeftArm LiteRightArm)
CAN_IFACES=(can0 can1)

YES=0 KEEP_STACK=0 FORCE=0
SETTLE_TIMEOUT=45     # 秒
SETTLE_EPS=0.01       # rad，1 s 窗口内臂关节最大变化

usage() { sed -n '2,/^# ====.*$/{/^# ====/d;s/^# \{0,1\}//;p}' "$0" | sed -n '1,30p'; }

while (($#)); do
  case "$1" in
    -y|--yes) YES=1 ;;
    --keep-stack) KEEP_STACK=1 ;;
    --force) FORCE=1 ;;
    --settle-timeout) SETTLE_TIMEOUT="${2:?}"; shift ;;
    --settle-eps) SETTLE_EPS="${2:?}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数：$1（--help 看用法）" >&2; exit 2 ;;
  esac
  shift
done

info() { printf '\033[1;34m==\033[0m %s\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '\033[31m✗ %s\033[0m\n' "$*" >&2; exit 1; }

# shellcheck disable=SC1091
source "$HERE/rosenv.sh" >/dev/null 2>&1 || die "加载 $HERE/rosenv.sh 失败"
echo "ROS_DOMAIN_ID=$ROS_DOMAIN_ID  RANGE=${ROS_AUTOMATIC_DISCOVERY_RANGE:-}"

if ((!YES)); then
  echo
  echo "将要：停止运动 → 纯阻尼（手臂会缓慢下沉）→ 等落稳 → 电机失能$( ((KEEP_STACK)) || echo ' → safe_stop 关栈')。"
  echo "确认机器人周围无人、手放在电源开关上。"
  read -r -p "继续？[y/N] " a
  [[ "$a" == [yY]* ]] || { echo "已取消"; exit 0; }
fi

svc_exists() { timeout 10 ros2 service list 2>/dev/null | grep -qx "$1"; }
call() {  # $1=服务 $2=类型 $3=请求 → 打印 success/message，返回 0=成功
  local out
  out=$(timeout 25 ros2 service call "$1" "$2" "$3" 2>&1) || { warn "$1 调用失败/超时"; return 1; }
  local msg; msg=$(grep -o "message=.*" <<<"$out" | head -1 | cut -c1-160)
  if grep -q "success=True" <<<"$out"; then ok "$1  $msg"; return 0; fi
  warn "$1  $msg"; return 1
}

# ---------------------------------------------------------------------------
STACK_UP=1
svc_exists /lite_bridge/standby || STACK_UP=0

# 主动停机标记：motor_watchdog.py 看到它就不会把电机自动使能回来
mkdir -p "$HOME/.cache/lite-robot" && touch "$HOME/.cache/lite-robot/motors_disabled_intent"

if ((STACK_UP)); then
  info "1/6 停止运动"
  if svc_exists /lite_move_controller/disable; then
    call /lite_move_controller/disable std_srvs/srv/Trigger "{}"
  else
    warn "Move 没在跑，跳过"
  fi

  info "2/6 桥降到 HOLD 纯阻尼"
  call /lite_bridge/standby std_srvs/srv/Trigger "{}" || warn "standby 未成功，仍继续观察手臂"

  info "3/6 等手臂落稳（1 s 内臂关节变化 < ${SETTLE_EPS} rad，最长 ${SETTLE_TIMEOUT} s）"
  SETTLE_TIMEOUT="$SETTLE_TIMEOUT" SETTLE_EPS="$SETTLE_EPS" python3 - <<'EOF'
import os, sys, time, collections
import rclpy
from sensor_msgs.msg import JointState
timeout = float(os.environ["SETTLE_TIMEOUT"]); eps = float(os.environ["SETTLE_EPS"])
rclpy.init(); node = rclpy.create_node("gentle_stop_settle")
hist = collections.deque()          # (t, {joint: pos})
def cb(m):
    hist.append((time.monotonic(), {n: p for n, p in zip(m.name, m.position) if "gripper" not in n}))
node.create_subscription(JointState, "/joint_states", cb, 50)
t0 = time.monotonic(); last_print = -1
while True:
    rclpy.spin_once(node, timeout_sec=0.05)
    now = time.monotonic(); el = now - t0
    while hist and now - hist[0][0] > 1.0:
        hist.popleft()
    if el > timeout:
        print(f"  ! {timeout:.0f} s 内没有落稳", flush=True); sys.exit(3)
    if len(hist) < 20 or now - hist[0][0] < 0.9:
        if el > 5 and not hist:
            print("  ! 收不到 /joint_states", flush=True); sys.exit(4)
        continue
    first, cur = hist[0][1], hist[-1][1]
    delta = max(abs(cur[k] - first.get(k, cur[k])) for k in cur)
    if int(el) != last_print:
        last_print = int(el); print(f"  t={el:4.1f}s  1s内最大变化={delta:.3f} rad", flush=True)
    if el > 2.0 and delta < eps:
        print(f"  ✓ 已落稳（{el:.1f} s，变化 {delta:.4f} rad）", flush=True); sys.exit(0)
EOF
  rc=$?
  if ((rc != 0)); then
    if ((FORCE)); then
      warn "未确认落稳，--force：继续失能（手臂可能下坠）"
    else
      die "未确认落稳（rc=$rc）。扶住手臂后用 --force 重跑，或断电。电机仍处于纯阻尼、未失能。"
    fi
  fi

  info "4/6 电机失能"
  for a in "${ARMS[@]}"; do
    if svc_exists "/$a/set_enabled"; then
      call "/$a/set_enabled" std_srvs/srv/SetBool "{data: false}"
    else
      warn "/$a/set_enabled 不存在，跳过"
    fi
  done
  sleep 2
else
  warn "桥没在跑（/lite_bridge/standby 不存在）：跳过 1–4"
fi

info "5/6 CAN 确认电机模式"
if command -v candump >/dev/null; then
  bad=0
  for i in "${CAN_IFACES[@]}"; do
    ip link show "$i" >/dev/null 2>&1 || { warn "$i 不存在"; continue; }
    line=$(timeout 3 candump -n 160 -L "$i" 2>/dev/null | python3 -c '
import sys
s = set()
for line in sys.stdin:
    f = line.split()
    if len(f) < 3 or "#" not in f[2]: continue
    i = int(f[2].split("#")[0], 16)
    if (i >> 24) & 0x1f == 2:                      # RobStride 反馈帧
        s.add(((i >> 8) & 0xff, (i >> 22) & 3, (i >> 16) & 0x3f))
n = {0: "Reset", 1: "Cali", 2: "Run"}
print(" ".join(f"{m}:{n.get(mo, mo)}" + ("" if fa == 0 else f"/F{fa:02x}") for m, mo, fa in sorted(s)) or "无反馈帧")
')
    echo "  $i  $line"
    grep -qE ":Run|/F" <<<"$line" && bad=1
  done
  ((bad)) && warn "仍有电机在 Run 或报故障位，请核对" || ok "未见 Run / 故障位"
else
  warn "没有 candump，跳过（apt install can-utils）"
fi

if ((KEEP_STACK)); then
  # 真机实测：左臂失能那一帧反馈被解成 left_elbow_pitch≈11.25 rad，Move 进「实测关节越界」FAULT。
  # 栈继续跑时顺手清掉（与 MCP gentle_stop 一致），免得下一个 resume 先撞上它。
  if ((STACK_UP)); then
    st=$(timeout 10 ros2 topic echo --once /lite_move_controller/status 2>/dev/null | grep -E "^state_(name|detail):")
    if grep -q "^state_name: FAULT" <<<"$st" && grep -q "实测关节越界" <<<"$st"; then
      warn "Move 因失能瞬间的坏读数进了越界 FAULT：清除"
      call /lite_move_controller/clear_fault std_srvs/srv/Trigger "{}"
    fi
  fi
  info "6/6 --keep-stack：栈保持运行"
  echo "  继续跑：MCP resume_motors(confirm=true)，或手动对两臂 set_enabled true 再 /lite_move_controller/enable"
  exit 0
fi

info "6/6 safe_stop 关栈"
cd "$REPO" || die "找不到仓库 $REPO"
./tools/safe_stop.sh -y
echo
ok "完成。现在可以断 48V 电源。"
