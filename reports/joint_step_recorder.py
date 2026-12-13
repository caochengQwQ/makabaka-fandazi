#!/usr/bin/env python3
"""只读记录器：关节小步测试时，按时间记录「目标 / 实测 / 运控状态 / MCP 计划」。

本脚本**不发布任何话题、不调用任何服务**：只订阅
  /lite_move_controller/joint_target   （MCP 发给运控的目标，MoveTargetArray）
  /joint_states                        （实测）
  /lite_move_controller/status         （运控状态、限幅/拒收计数）
并每 0.2 s 调一次 MCP get_status（只读工具）取 plan.remaining_s / armed。

用法（队友在 MCP 那边跑测试时，主控上另开一个终端）：
  source ~/Projects/Hackson/reports/rosenv.sh
  ~/Projects/Hackson/reports/joint_step_recorder.py --joint left_shoulder_pitch --seconds 60
输出 CSV：reports/logs/joint_step_<joint>_<时间>.csv，结束时打印每一段（目标变化）的判定：
  REACHED      误差进入 tol 且计划结束
  NOT_REACHED  计划已结束、关节停住（速度≈0），但误差 > tol      → 查静差/限位/标定
  PLAN_STUCK   关节已在 tol 内，但 MCP 计划仍在（remaining_s 0 或不降）→ 查 MCP 计划结束逻辑
  NO_DATA      目标或反馈在这段时间没有新样本                        → 查调用/反馈卡住
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import pathlib
import threading
import time

import rclpy
from move_msgs.msg import MoveStatus, MoveTargetArray
from sensor_msgs.msg import JointState

LEFT = ["left_shoulder_pitch", "left_shoulder_roll", "left_shoulder_yaw", "left_elbow_pitch",
        "left_wrist_yaw", "left_wrist_roll", "left_wrist_pitch", "left_gripper"]
RIGHT = [n.replace("left_", "right_") for n in LEFT]


def mcp_poller(state: dict, stop: threading.Event, url: str, token: str) -> None:
    """Poll MCP get_status (read-only) and keep the latest plan fields + call latency."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async def run() -> None:
        async with streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                while not stop.is_set():
                    t0 = time.monotonic()
                    try:
                        res = await asyncio.wait_for(s.call_tool("get_status", {}), timeout=5.0)
                        st = json.loads(res.content[0].text).get("status", {})
                        plan = st.get("plan") or {}
                        state.update(mcp_t=time.time(), mcp_latency_s=time.monotonic() - t0,
                                     armed=st.get("armed"), plan_active=bool(st.get("plan")),
                                     remaining_s=plan.get("remaining_s"), progress=plan.get("progress"))
                    except Exception as exc:  # noqa: BLE001
                        state.update(mcp_t=time.time(), mcp_latency_s=time.monotonic() - t0,
                                     mcp_error=str(exc)[:80])
                    await asyncio.sleep(0.2)

    try:
        asyncio.run(run())
    except Exception as exc:  # noqa: BLE001
        state["mcp_error"] = f"poller stopped: {exc}"[:120]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--joint", required=True)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--tol", type=float, default=0.025)
    ap.add_argument("--rate", type=float, default=20.0, help="CSV 行频率 Hz")
    ap.add_argument("--mcp-url", default="http://127.0.0.1:8765/mcp")
    args = ap.parse_args()
    arm_names = LEFT if args.joint.startswith("left_") else RIGHT
    idx = arm_names.index(args.joint)
    arm = "left" if arm_names is LEFT else "right"

    st: dict = {}
    stop = threading.Event()
    token = os.environ.get("MCP_AUTH_TOKEN", "")
    if token:
        threading.Thread(target=mcp_poller, args=(st, stop, args.mcp_url, token), daemon=True).start()
    else:
        print("没有 MCP_AUTH_TOKEN（先 source rosenv.sh）：不记录 MCP 计划")

    rclpy.init()
    node = rclpy.create_node("joint_step_recorder")

    def on_target(m: MoveTargetArray) -> None:
        for t in m.targets:
            if t.arm == arm and t.target_type == t.TARGET_JOINTS and len(t.joint_positions) > idx:
                st.update(target=t.joint_positions[idx], target_t=time.time())

    def on_js(m: JointState) -> None:
        if args.joint in m.name:
            i = m.name.index(args.joint)
            st.update(meas=m.position[i], vel=m.velocity[i] if len(m.velocity) > i else float("nan"),
                      js_t=time.time())

    def on_status(m: MoveStatus) -> None:
        st.update(move_state=m.state_name, move_detail=m.state_detail[:60],
                  limit_clamped=getattr(m, "limit_clamped", None),
                  frames_rejected=getattr(m, "frames_rejected", None),
                  target_timeouts=getattr(m, "target_timeouts", None))

    node.create_subscription(MoveTargetArray, "/lite_move_controller/joint_target", on_target, 50)
    node.create_subscription(JointState, "/joint_states", on_js, 50)
    node.create_subscription(MoveStatus, "/lite_move_controller/status", on_status, 10)

    out_dir = pathlib.Path(__file__).resolve().parent / "logs"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"joint_step_{args.joint}_{time.strftime('%H%M%S')}.csv"
    cols = ["t", "target", "meas", "err", "vel", "target_age_s", "js_age_s", "move_state",
            "limit_clamped", "frames_rejected", "target_timeouts", "armed", "plan_active",
            "remaining_s", "progress", "mcp_latency_s", "mcp_age_s", "mcp_error", "move_detail"]
    rows = []
    t0 = time.time()
    next_row = t0
    print(f"记录 {args.joint} {args.seconds:.0f} s → {path}")
    try:
        while time.time() - t0 < args.seconds:
            rclpy.spin_once(node, timeout_sec=0.01)
            now = time.time()
            if now < next_row:
                continue
            next_row += 1.0 / args.rate
            tgt, meas = st.get("target"), st.get("meas")
            rows.append({
                "t": round(now - t0, 3), "target": tgt, "meas": meas,
                "err": None if tgt is None or meas is None else round(meas - tgt, 5),
                "vel": st.get("vel"),
                "target_age_s": None if "target_t" not in st else round(now - st["target_t"], 3),
                "js_age_s": None if "js_t" not in st else round(now - st["js_t"], 3),
                "mcp_age_s": None if "mcp_t" not in st else round(now - st["mcp_t"], 3),
                **{k: st.get(k) for k in ("move_state", "limit_clamped", "frames_rejected",
                                          "target_timeouts", "armed", "plan_active", "remaining_s",
                                          "progress", "mcp_latency_s", "mcp_error", "move_detail")},
            })
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        with open(path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        node.destroy_node()
        rclpy.shutdown()
    summarize(rows, args.tol)
    print(f"CSV：{path}")
    return 0


def summarize(rows: list[dict], tol: float) -> None:
    """Split by target changes (> 1 mrad) and classify the end of each segment."""
    segs, cur, last_tgt = [], [], None
    for r in rows:
        tgt = r["target"]
        if tgt is not None and last_tgt is not None and abs(tgt - last_tgt) > 1e-3 and cur and \
                abs(tgt - cur[0]["target"]) > 0.02:
            segs.append(cur)
            cur = []
        if tgt is not None:
            last_tgt = tgt
        cur.append(r)
    if cur:
        segs.append(cur)
    for i, seg in enumerate(segs):
        tail = seg[-10:]
        if any(r["target"] is None or r["meas"] is None or (r["js_age_s"] or 0) > 0.5 for r in tail):
            verdict = "NO_DATA"
        else:
            err = tail[-1]["err"]
            still = all(abs(r["vel"] or 0) < 0.01 for r in tail)
            plan = tail[-1]["plan_active"]
            if abs(err) <= tol and not plan:
                verdict = "REACHED"
            elif abs(err) <= tol and plan:
                verdict = "PLAN_STUCK"
            elif still:
                verdict = "NOT_REACHED"
            else:
                verdict = "STILL_MOVING"
        last = seg[-1]
        print(f"段 {i}: t={seg[0]['t']:.1f}–{last['t']:.1f}s 目标={last['target']} 实测={last['meas']} "
              f"误差={last['err']} 计划={last['plan_active']} remaining_s={last['remaining_s']} "
              f"运控={last['move_state']} 限幅={last['limit_clamped']} MCP延迟={last['mcp_latency_s']} → {verdict}")


if __name__ == "__main__":
    raise SystemExit(main())
