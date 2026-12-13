#!/usr/bin/env python3
"""motor_watchdog.py —— Prime Lite 电机自动恢复看门狗

两种情况自动恢复：
  (a) Move 进 FAULT，state_detail 含「实测关节越界」，且之后 /joint_states 连续 N 帧都回到 URDF 范围内
      → clear_fault →（之前电机在上劲的话）两臂 set_enabled true →（FAULT 前 Move 在运行的话）Move enable
  (b) 电机在没人主动失能的情况下掉回 Reset（CAN 反馈帧模式=Reset 且故障位=0）
      → 两臂 set_enabled true

怎么区分「主动停机」和「意外掉电」：
  * 只有看门狗**亲眼看到 16 个电机全是 Run** 之后，才认为「电机应当上劲」(expected_on)；
    启动时电机就是 Reset → 不会去使能。
  * 主动停机标记文件 ~/.cache/lite-robot/motors_disabled_intent：gentle_stop.sh、MCP 的 gentle_stop
    会 touch 它；手动失能前也请 `motor_watchdog.py --mark-stop`。标记比「最近一次全 Run」新 → 视为主动停机。
  * 桥不在 TRACKING（standby/HOLD、safe_stop 后）→ 视为主动停机。
  * 故障位非 0 → 真故障，不自动恢复，只记日志。

安全：
  * 默认 dry-run：只检测、只记日志，**不动电机**。加 --arm 才真的执行恢复。
  * 次数上限：--max-recoveries 次 / --window-s 秒内（默认 3 次 / 10 分钟），两次之间至少 --min-interval-s 秒；
    超限进入 LOCKOUT，之后只记日志，直到重启看门狗。
  * 每次自动使能都会让电机立刻上劲：人要在现场，手放在电源开关上。

用法：
  source ~/Projects/Hackson/reports/rosenv.sh
  ./motor_watchdog.py                # dry-run，看它会做什么
  ./motor_watchdog.py --arm          # 真的自动恢复
  ./motor_watchdog.py --mark-stop    # 记一次「主动停机」（手动 set_enabled false 之前用）
日志：~/Projects/Hackson/reports/logs/motor_watchdog.log
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

INTENT_FILE = pathlib.Path.home() / ".cache/lite-robot/motors_disabled_intent"
# MCP resume_motors / circle_square_test(start) 主动上劲时写这个；看门狗据此重新守护
ENABLE_INTENT_FILE = pathlib.Path.home() / ".cache/lite-robot/motors_enabled_intent"
RESUME_GRACE_S = 30.0   # 上劲后这段时间内桥还没切 TRACKING 不算主动停机
LOG_FILE = pathlib.Path.home() / "Projects/Hackson/reports/logs/motor_watchdog.log"
ARMS = ("LiteLeftArm", "LiteRightArm")
CAN_IFACES = ("can0", "can1")
EXPECTED_MOTORS = tuple(range(11, 19)) + tuple(range(21, 29))
MODE = {0: "Reset", 1: "Cali", 2: "Run"}
OOR_MARK = "实测关节越界"
MOVE_ACTIVE_STATES = {"ARMING", "SWITCHING", "RUNNING", "SUSPENDED", "DWELL"}


# ---------------------------------------------------------------------------
def mark_stop() -> None:
    INTENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    INTENT_FILE.touch()


def enable_mtime() -> float:
    try:
        return ENABLE_INTENT_FILE.stat().st_mtime
    except OSError:
        return 0.0


def intent_mtime() -> float:
    try:
        return INTENT_FILE.stat().st_mtime
    except OSError:
        return 0.0


class Log:
    def __init__(self, path: pathlib.Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(path, "a", encoding="utf-8")
        self.lock = threading.Lock()

    def __call__(self, level: str, msg: str) -> None:
        line = f"{dt.datetime.now().isoformat(timespec='milliseconds')} [{level}] {msg}"
        with self.lock:
            print(line, flush=True)
            self.fh.write(line + "\n")
            self.fh.flush()


def service_call(name: str, srv: str, req: str, timeout: float = 20.0) -> tuple[bool, str]:
    try:
        cp = subprocess.run(["ros2", "service", "call", name, srv, req],
                            capture_output=True, text=True, timeout=timeout, check=False)
        out = cp.stdout + cp.stderr
    except subprocess.TimeoutExpired:
        return False, "timeout"
    msg = out.split("message=", 1)[1].strip().rstrip(")").strip("'\"")[:200] if "message=" in out else out.strip()[-200:]
    return "success=True" in out, msg


# ---------------------------------------------------------------------------
class CanMonitor(threading.Thread):
    """被动 candump，记录每个电机最近一次的 (mode, fault, t)。只读，不发任何帧。"""

    def __init__(self, log: Log) -> None:
        super().__init__(daemon=True)
        self.log = log
        self.lock = threading.Lock()
        self.motors: dict[int, tuple[str, int, float]] = {}
        self.proc: subprocess.Popen | None = None

    def run(self) -> None:
        ifaces = [i for i in CAN_IFACES if os.path.exists(f"/sys/class/net/{i}")]
        if not ifaces:
            self.log("ERROR", "没有 can0/can1，CAN 监视不可用")
            return
        while True:
            self.proc = subprocess.Popen(["candump", "-L", *ifaces], stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, bufsize=1)
            assert self.proc.stdout is not None
            for line in self.proc.stdout:
                parts = line.split()
                if len(parts) < 3 or "#" not in parts[2]:
                    continue
                try:
                    cid = int(parts[2].split("#", 1)[0], 16)
                except ValueError:
                    continue
                if (cid >> 24) & 0x1F != 2:
                    continue
                with self.lock:
                    self.motors[(cid >> 8) & 0xFF] = (MODE.get((cid >> 22) & 3, "?"), (cid >> 16) & 0x3F, time.monotonic())
            self.log("WARN", "candump 退出，2 s 后重启")
            time.sleep(2.0)

    def snapshot(self, max_age: float = 2.0) -> dict[int, tuple[str, int] | None]:
        now = time.monotonic()
        with self.lock:
            return {m: ((v[0], v[1]) if (v := self.motors.get(m)) and now - v[2] <= max_age else None)
                    for m in EXPECTED_MOTORS}


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Prime Lite 电机自动恢复看门狗（默认 dry-run）")
    ap.add_argument("--arm", action="store_true", help="真的执行恢复（默认只记日志）")
    ap.add_argument("--mark-stop", action="store_true", help="记一次主动停机后退出")
    ap.add_argument("--max-recoveries", type=int, default=3)
    ap.add_argument("--window-s", type=float, default=600.0)
    ap.add_argument("--min-interval-s", type=float, default=10.0)
    ap.add_argument("--reset-debounce-s", type=float, default=0.5, help="电机掉 Reset 持续多久才算数")
    ap.add_argument("--good-frames", type=int, default=100, help="越界后需要连续多少帧正常读数（100 Hz）")
    ap.add_argument("--limit-margin", type=float, default=0.05, help="判定回到范围时放宽的余量 rad")
    args = ap.parse_args()

    if args.mark_stop:
        mark_stop()
        print(f"已记录主动停机：{INTENT_FILE}")
        return 0
    if shutil.which("candump") is None:
        print("需要 candump（sudo apt install can-utils）", file=sys.stderr)
        return 2

    import rclpy
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import JointState
    from std_msgs.msg import String
    from move_msgs.msg import MoveStatus

    log = Log(LOG_FILE)
    log("INFO", f"启动：{'ARMED（会自动恢复）' if args.arm else 'DRY-RUN（只记日志）'}，"
                f"上限 {args.max_recoveries} 次/{args.window_s:.0f}s，间隔 ≥{args.min_interval_s:.0f}s，"
                f"ROS_DOMAIN_ID={os.environ.get('ROS_DOMAIN_ID')}")
    can = CanMonitor(log)
    can.start()

    rclpy.init()
    node = rclpy.create_node("motor_watchdog")
    st = {
        "status": None, "status_t": 0.0, "prev_state": None, "state_before_fault": None,
        "limits": {}, "good_run": 0, "last_all_run": 0.0, "expected_on": False,
        "reset_since": None, "busy": False, "lockout": False, "fault_logged": None,
        "guard_since": time.time(),
        # 启动前 60 s 内刚有人主动停机（比如 gentle_stop 还在跑）→ 先当作已停机
        "stopped_by_user": time.time() - intent_mtime() < 60.0,
        "enable_seen": enable_mtime(), "resume_until": 0.0,
    }
    history: collections.deque[float] = collections.deque()
    lock = threading.Lock()

    def on_status(m: MoveStatus) -> None:
        with lock:
            if st["status"] is not None:
                prev = st["status"].state_name
                if m.state_name != prev:
                    log("INFO", f"Move 状态 {prev} → {m.state_name}（{m.state_detail}）")
                    if m.state_name == "FAULT":
                        st["state_before_fault"] = prev
                        st["good_run"] = 0
            st["status"], st["status_t"] = m, time.monotonic()

    def on_js(m: JointState) -> None:
        lim = st["limits"]
        if not lim:
            return
        ok = True
        for n, p in zip(m.name, m.position):
            if n in lim:
                lo, hi = lim[n]
                if not (lo - args.limit_margin <= p <= hi + args.limit_margin):
                    ok = False
                    break
        with lock:
            st["good_run"] = st["good_run"] + 1 if ok else 0

    def on_desc(m: String) -> None:
        lim = {}
        try:
            for j in ET.fromstring(m.data).iter("joint"):
                el = j.find("limit")
                if j.get("type") in ("revolute", "prismatic") and el is not None and "gripper" not in j.get("name", ""):
                    lim[j.get("name")] = (float(el.get("lower", "-1e9")), float(el.get("upper", "1e9")))
        except ET.ParseError as exc:
            log("WARN", f"robot_description 解析失败：{exc}")
            return
        if lim and lim != st["limits"]:
            st["limits"] = lim
            log("INFO", f"已读取 {len(lim)} 个臂关节的 URDF 限位")

    node.create_subscription(MoveStatus, "/lite_move_controller/status", on_status, 10)
    node.create_subscription(JointState, "/joint_states", on_js, 50)
    node.create_subscription(String, "/robot_description", on_desc,
                             QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                                        reliability=ReliabilityPolicy.RELIABLE))

    def budget_ok() -> str | None:
        now = time.monotonic()
        while history and now - history[0] > args.window_s:
            history.popleft()
        if history and now - history[-1] < args.min_interval_s:
            return f"距上次恢复不足 {args.min_interval_s:.0f}s"
        if len(history) >= args.max_recoveries:
            return f"{args.window_s:.0f}s 内已恢复 {len(history)} 次"
        return None

    def recover(reason: str, clear_fault: bool, enable_motors: bool, enable_move: bool) -> None:
        plan = [s for s, on in (("clear_fault", clear_fault), ("两臂 set_enabled true", enable_motors),
                                ("Move enable", enable_move)) if on]
        if not plan:
            return
        with lock:
            if st["busy"] or st["lockout"]:
                return
            if not args.arm:
                # dry-run 不计入次数上限，只是同一件事每 min_interval 秒最多记一次
                if not history or time.monotonic() - history[-1] >= args.min_interval_s:
                    log("WARN", f"[DRY-RUN] 检测到：{reason}；将执行：{' → '.join(plan)}")
                    history.clear()
                    history.append(time.monotonic())
                return
            why_not = budget_ok()
            if why_not:
                if why_not.startswith("距上次"):
                    return          # 还在冷却，下个 tick 再看
                st["lockout"] = True
                log("ERROR", f"LOCKOUT：{why_not}，不再自动恢复（{reason}）。排查后重启看门狗。")
                return
            st["busy"] = True
            history.append(time.monotonic())

        def work() -> None:
            try:
                log("WARN", f"自动恢复开始（第 {len(history)} 次）：{reason}；步骤：{' → '.join(plan)}")
                if clear_fault:
                    ok, msg = service_call("/lite_move_controller/clear_fault", "std_srvs/srv/Trigger", "{}")
                    log("INFO" if ok else "ERROR", f"  clear_fault：{ok} {msg}")
                    if not ok:
                        return
                    time.sleep(1.0)
                if enable_motors:
                    # 动手前再确认一次：期间有人主动停机就放弃
                    if intent_mtime() > st["guard_since"]:
                        log("WARN", "  期间出现主动停机标记，放弃使能")
                        return
                    for a in ARMS:
                        ok, msg = service_call(f"/{a}/set_enabled", "std_srvs/srv/SetBool", "{data: true}")
                        log("INFO" if ok else "ERROR", f"  {a} set_enabled true：{ok} {msg}")
                    time.sleep(2.0)
                    snap = can.snapshot()
                    bad = {m: v for m, v in snap.items() if v is None or v[0] != "Run"}
                    log("INFO" if not bad else "ERROR",
                        "  CAN：16 个电机都是 Run" if not bad else f"  CAN：仍未 Run：{bad}")
                if enable_move:
                    ok, msg = service_call("/lite_move_controller/enable", "std_srvs/srv/Trigger", "{}")
                    log("INFO" if ok else "ERROR", f"  Move enable：{ok} {msg}")
                log("WARN", "自动恢复结束")
            finally:
                with lock:
                    st["busy"] = False
                    st["reset_since"] = None

        threading.Thread(target=work, daemon=True).start()

    def tick() -> None:
        now = time.monotonic()
        snap = can.snapshot()
        with lock:
            m = st["status"]
            stale = m is None or now - st["status_t"] > 2.0
            bridge_tracking = (not stale) and m.bridge_mode_name == "TRACKING"
            seen = {k: v for k, v in snap.items() if v is not None}
            all_run = len(seen) == len(EXPECTED_MOTORS) and all(v[0] == "Run" and v[1] == 0 for v in seen.values())
            # 主动停机：标记文件比「开始守护」的时刻新，或（状态新鲜时）桥不在 TRACKING
            marker_new = intent_mtime() > st["guard_since"]
            # 主动上劲（比最后一次停机标记新）：取消「主动停机」，给桥切 TRACKING 留出时间
            en = enable_mtime()
            if en > st["enable_seen"]:
                st["enable_seen"] = en
                if en > intent_mtime():
                    st["resume_until"] = now + RESUME_GRACE_S
                    if st["stopped_by_user"]:
                        st["stopped_by_user"] = False
                        log("INFO", "检测到主动上劲（resume_motors / 示例 start）：等 16 个电机 Run 后重新守护")
            in_resume = now < st["resume_until"]
            bridge_off = (not stale) and not bridge_tracking and not in_resume
            if marker_new or bridge_off:
                if not st["stopped_by_user"]:
                    st["stopped_by_user"] = True
                    if st["expected_on"]:
                        log("INFO", "检测到主动停机（标记文件更新或桥不在 TRACKING）：停止守护电机使能")
                st["expected_on"] = False
                if marker_new:
                    st["guard_since"] = intent_mtime()   # 这个标记已处理
            # 主动停机之后，要先看到电机真的掉 Reset、再看到重新全 Run，才重新守护
            # （否则停机标记刚写、电机还没失能的那几秒会被当成"重新上劲"）
            if st["stopped_by_user"] and not bridge_off and any(v[0] == "Reset" for v in seen.values()):
                st["stopped_by_user"] = False
            if all_run:
                st["last_all_run"] = time.time()
                if not st["expected_on"] and not st["stopped_by_user"]:
                    st["expected_on"] = True
                    st["guard_since"] = time.time()
                    log("INFO", "16 个电机都在 Run：开始守护（之后意外掉 Reset 会恢复）")
            faulted = {k: v for k, v in seen.items() if v[1] != 0}
            if faulted and st["fault_logged"] != faulted:
                st["fault_logged"] = faulted
                log("ERROR", f"电机故障位非 0（不会自动恢复）：{ {k: hex(v[1]) for k, v in faulted.items()} }")
            reset = sorted(k for k, v in seen.items() if v[0] == "Reset" and v[1] == 0)
            if st["expected_on"] and reset and not faulted:
                st["reset_since"] = st["reset_since"] or now
            else:
                st["reset_since"] = None
            reset_long = st["reset_since"] is not None and now - st["reset_since"] >= args.reset_debounce_s
            fault_oor = (not stale) and m.state_name == "FAULT" and OOR_MARK in m.state_detail
            fault_other = (not stale) and m.state_name == "FAULT" and OOR_MARK not in m.state_detail
            good = st["good_run"] >= args.good_frames
            expected_on, before = st["expected_on"], st["state_before_fault"]
        if fault_other and st.get("other_fault_logged") != m.state_detail:
            st["other_fault_logged"] = m.state_detail
            log("ERROR", f"Move FAULT（非越界类，不自动恢复）：{m.state_detail}")
        if fault_oor and good:
            recover(f"Move FAULT「{m.state_detail}」且读数已连续 {args.good_frames} 帧正常",
                    clear_fault=True,
                    enable_motors=expected_on and bool(reset),
                    enable_move=before in MOVE_ACTIVE_STATES)
        elif reset_long and not fault_oor and bridge_tracking:
            recover(f"电机意外掉回 Reset：{reset}（故障位 0，桥 TRACKING，无主动停机标记）",
                    clear_fault=False, enable_motors=True, enable_move=False)

    node.create_timer(0.1, tick)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        log("INFO", "看门狗退出")
        if can.proc:
            can.proc.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
