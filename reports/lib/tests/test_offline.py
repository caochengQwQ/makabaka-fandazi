"""lib 离线回归：不连机器人。运行：reports/lib/tests/run.sh

1. 视觉换算与老脚本公式、老日志数值一致
2. 运动学正解与老 eggplant_ik 完全一致；与 place19 日志里成对记录的 get_joint_state / get_ee_state 对比
3. IK 往返、offset 小步不跳支、poses.json 的 look 与老 look.py 一致
4. 执行器在模拟机器人上的行为：正常到位、跟踪超限会 stop、反馈偶发过期会重读、未 arm 不 stop、
   持物丢失会 stop、未到位只报告、route 试探段、下垂位回 home 与远位拒绝、夹爪 firm/ease、power_off 桌面上方拒绝
"""
from __future__ import annotations

import asyncio
import glob
import json
import math
import pathlib
import sys
import tempfile
import time

import numpy as np

LIB = pathlib.Path(__file__).resolve().parents[1]
REPORTS = LIB.parent
sys.path.insert(0, str(LIB))

import lite_vision as V  # noqa: E402
import lite_exec as X  # noqa: E402
from lite_mcp import JOINTS, ToolError  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, bool(ok), info))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


# ---------------- 1. 视觉 ----------------
def test_vision():
    rng = np.random.default_rng(0)
    worst = 0.0
    for _ in range(200):
        p = rng.uniform([-.3, -.3, .3], [.3, .3, 1.0])
        old = np.array([-p[0], -.108275 + (p[1] - p[2]) / math.sqrt(2), 1.01 - (p[1] + p[2]) / math.sqrt(2)])
        worst = max(worst, float(np.abs(V.cam_to_world(p) - old).max()))
    check("vision.cam_to_world 等价于老公式（depth.py）", worst < 1e-9, f"max diff {worst:.1e} m")

    # codex-tube/check.py 的射线公式与它在 check.log 里的输出
    def old_ray(u, v):
        x = (u - 653.6) / 907; y = (v - 375.5) / 907
        return np.array([-x, (y - 1) / 2 ** .5, -(y + 1) / 2 ** .5])
    o = np.array([0, -.108275, 1.010])
    ok = True
    for (u, v), logged in [((570, 577), [0.0631, -0.4851, 0.418]), ((604, 712), [0.0334, -0.3799, 0.418])]:
        r = old_ray(u, v); old = o + r * ((.418 - o[2]) / r[2])
        new = V.ray_plane(u, v, .418)
        ok &= np.abs(new - old).max() < 1e-9 and np.abs(new - logged).max() < 6e-5
    check("vision.ray_plane 与 codex-tube/check.log 一致", ok)

    # codex-uncap/assessment.md 表：u v depth → 名义世界坐标（由 get_point_at_pixel 点换算）
    rows = []
    for line in (REPORTS / "codex-uncap/assessment.md").read_text().splitlines():
        parts = line.split()
        if len(parts) == 6 and parts[0].isdigit():
            rows.append([float(x) for x in parts])
    errs = [np.linalg.norm(V.depth_to_world(u, v, d) - [x, y, z]) for u, v, d, x, y, z in rows]
    check("vision.depth_to_world 复现 assessment.md 的 11 个点", len(rows) == 11 and max(errs) < 0.006,
          f"max {1000 * max(errs):.1f} mm（窗口取深度的取整误差）")


# ---------------- 2/3. 运动学 ----------------
def test_kin():
    try:
        from lite_kin import Kin
    except ImportError as e:
        check("kin 可加载（需要 source rosenv.sh）", False, str(e)); return None
    k = Kin()
    P = X.load_poses()
    look = P["left"]["poses"]["look"]["q"]
    t = k.tip("left", look).translation
    check("kin.look 位姿指尖与老 look.py 输出一致", np.abs(t - [0.0867, -0.3978, 0.5337]).max() < 1e-4, str(np.round(t, 4)))

    # 老 eggplant_ik（需要在 Hackson 根目录 import）
    import os
    cwd = os.getcwd(); os.chdir(REPORTS.parent); sys.path.insert(0, str(REPORTS))
    try:
        import eggplant_ik as E
        rng = np.random.default_rng(1)
        worst = 0.0
        for _ in range(30):
            for a in ("left", "right"):
                q7 = rng.uniform(k.lo[k.aidx(a)], k.hi[k.aidx(a)])
                E.q[E.armidx(a)] = q7; E.update()
                worst = max(worst, float(np.abs(E.tip(a).translation - k.tip(a, q7).translation).max()))
        check("kin 正解与老 eggplant_ik 一致（60 个随机姿态）", worst < 1e-9, f"{worst:.1e} m")
    finally:
        os.chdir(cwd)

    # place19 日志里成对的关节读数与 get_ee_state
    pairs = []
    for f in sorted(glob.glob(str(REPORTS / "place19/*.log"))):
        j = e = None
        for line in open(f):
            if line.startswith("get_joint_state True "):
                j = json.loads(line.split(" ", 2)[2])
            elif line.startswith("get_ee_state True "):
                e = json.loads(line.split(" ", 2)[2])
        if j and e and "joints" in j and "arms" in e:
            pairs.append((j, e))
    devs = []
    for j, e in pairs:
        v = [j["joints"][n]["position"] for n in JOINTS]
        k.set_state(v)
        for a in ("left", "right"):
            devs.append(np.linalg.norm(k.tip(a).translation - e["arms"][a]["position"]))
    devs = np.array(devs)
    check("kin 正解 vs MCP get_ee_state（place19 日志成对读数）", len(devs) > 10 and np.median(devs) < 0.01,
          f"{len(pairs)} 组，中位 {1000 * np.median(devs):.1f} mm，最大 {1000 * devs.max():.1f} mm")

    # IK 往返
    rng = np.random.default_rng(2)
    errs = []
    k.set_state(P["left"]["poses"]["home"]["q"] + P["right"]["poses"]["home"]["q"] + [.02, .02])
    for _ in range(8):
        a = "left" if rng.random() < .5 else "right"
        base = np.array(P[a]["poses"]["look" if a == "left" else "near_look"]["q"])
        q7 = base + rng.normal(0, .15, 7)
        q7 = np.clip(q7, k.lo[k.aidx(a)] + .05, k.hi[k.aidx(a)] - .05)
        T = k.tip(a, q7); pos, rot = T.translation.copy(), T.rotation.copy()
        k.set_arm(a, base); k.update()
        r = k.ik(a, pos, rot=rot, seed=base)
        errs.append(r["pos_err_mm"])
    check("kin.ik 往返（位置+姿态）", max(errs) < 2.0, f"最大 {max(errs)} mm")

    r = k.offset("right", [0, 0, .02], P["right"]["poses"]["near_look"]["q"])
    check("kin.offset 2 cm 小步不跳支", r["pos_err_mm"] < 3 and r["max_dq"] < .3, f"err {r['pos_err_mm']} mm, max_dq {r['max_dq']}")

    s = k.sweep("left", P["left"]["poses"]["mid"]["q"], P["left"]["poses"]["high"]["q"], n=11)
    check("kin.sweep 能跑并给出桌面/另一臂净空", "table_mm" in s and "other_arm_mm" in s, json.dumps(s, ensure_ascii=False))
    return k


# ---------------- 4. 执行器 ----------------
class FakeRobot:
    """最小化的机器人模拟：线性插值 + 固定滞后 + 肩部下垂；可注入故障。"""

    def __init__(self, out, q0, fault=None, armed=True, ee_over_table=False):
        self.out = pathlib.Path(out)
        self.joint_names = list(JOINTS)
        self.q = np.array(q0, float)
        self.start = self.q.copy(); self.goal = self.q.copy(); self.t0 = time.monotonic(); self.dur = 0.01
        self.fault = fault or {}
        self.armed = armed
        self.stopped = False
        self.calls: list[str] = []
        self.stale_once = self.fault.get("stale_once", False)
        self.grip = {"left": {"opening": .03, "contact": None, "held": False},
                     "right": {"opening": .03, "contact": None, "held": False}}
        self.ee_over_table = ee_over_table
        self.n_get_grip = 0

    def _pos(self):
        u = min(1.0, (time.monotonic() - self.t0) / self.dur)
        q = self.start + (self.goal - self.start) * u
        if "stick" in self.fault:  # 运动臂卡在一定比例
            u2 = min(u, self.fault["stick"])
            q[:14] = self.start[:14] + (self.goal[:14] - self.start[:14]) * u2
        if "short" in self.fault:
            q[:14] = q[:14] - self.fault["short"] * np.sign(self.goal[:14] - self.start[:14] + 1e-12) * (u >= 1)
        q[0] += 0.02; q[7] -= 0.02  # 下垂
        return q

    async def call(self, name, check=True, **args):
        self.calls.append(name)
        if name == "move_joints_linear":
            if self.fault.get("reject"):
                if check:
                    raise ToolError(name, {"ok": False, "reason": "rejected"})
                return {"ok": False}
            cur = self._pos()
            self.start = cur.copy(); self.goal = cur.copy()
            for n, v in args["named"].items():
                self.goal[self.joint_names.index(n)] = v
            self.t0 = time.monotonic(); self.dur = 0.25
            return {"ok": True, "status": {"plan": {"duration_s": self.dur}}}
        if name in ("stop", "hold"):
            self.stopped = name == "stop"; cur = self._pos(); self.start = self.goal = cur
            return {"ok": True}
        if name == "set_gripper":
            g = self.grip[args["arm"]]; g["opening"] = max(args["opening_m"], g["contact"] or 0); g["held"] = bool(g["contact"])
            return {"ok": True}
        if name == "close_gripper":
            g = self.grip[args["arm"]]; g["contact"] = self.fault.get("contact", .0204); g["opening"] = g["contact"]; g["held"] = True
            return {"ok": True}
        if name == "open_gripper":
            g = self.grip[args["arm"]]; g.update(opening=.047, held=False, contact=None)
            return {"ok": True}
        if name == "gentle_stop":
            self.armed = False
            return {"ok": True, "steps": []}
        if name in ("arm", "resume_motors"):
            self.armed = True; self.stopped = False
            return {"ok": True}
        return {"ok": True}

    async def status(self):
        return {"armed": self.armed and not self.stopped, "stopped": self.stopped, "plan": None,
                "downstream": {"available": True, "state": "DWELL" if self.armed else "STANDBY",
                               "authorized": self.armed, "should_hold": False, "saturated_joints": []}}

    async def joints(self):
        age = 0.01
        if self.stale_once:
            self.stale_once = False; age = 0.5
        v = self._pos()
        raw = {"joints": {n: {"position": float(v[i]), "effort": 0.2} for i, n in enumerate(self.joint_names)}}
        return v, age, raw

    async def ee(self):
        if self.ee_over_table:
            return {"left": np.array([.08, -.40, .53]), "right": np.array([-.1, -.03, .23])}
        return {"left": np.array([.1, -.03, .23]), "right": np.array([-.1, -.03, .23])}

    async def gripper(self):
        self.n_get_grip += 1
        cmd = {}
        for a, g in self.grip.items():
            held = g["held"]
            if self.fault.get("drop_after") and a == "right" and self.n_get_grip > self.fault["drop_after"]:
                held = False
            cmd[a] = {"phase": "done", "contact_m": g["contact"], "held": held, "aborted": None}
        return {"grippers": {a: {"opening_m": g["opening"]} for a, g in self.grip.items()},
                "command": cmd, "gap_m": {a: 2 * g["opening"] for a, g in self.grip.items()}}


def test_exec(k):
    X.MIN_DUR = 0.25; X.SETTLE = 0.1
    P = X.load_poses()
    home = P["left"]["poses"]["home"]["q"] + P["right"]["poses"]["home"]["q"] + [.03, .03]
    out = pathlib.Path(tempfile.mkdtemp(prefix="lite_test_"))

    def run(coro):
        return asyncio.run(coro)

    def fresh(**kw):
        d = pathlib.Path(tempfile.mkdtemp(dir=out))
        return FakeRobot(d, home, **kw)

    tgt = P["right"]["poses"]["out"]["q"]
    rb = fresh(); r = run(X.move_arm(rb, "right", [tgt], kin=k))
    check("exec 正常运动：到位且不调用 stop", r["ok"] and "stop" not in rb.calls and r["stages"][0]["reached"],
          f"joint_err {r['stages'][0]['joint_err']}" if r.get("stages") else r.get("reason", ""))

    rb = fresh(fault={"stick": 0.2}); r = run(X.move_arm(rb, "right", [tgt]))
    check("exec 跟踪超限：调用 stop 并报告", not r["ok"] and r.get("kind") == "tracking" and "stop" in rb.calls, r.get("reason", ""))

    rb = fresh(fault={"stale_once": True}); r = run(X.move_arm(rb, "right", [tgt]))
    check("exec 反馈偶发过期：自动重读，不中止", r["ok"], r.get("reason", ""))

    rb = fresh(armed=False); r = run(X.move_arm(rb, "right", [tgt]))
    check("exec 未 arm：报告原因，不调用 stop", not r["ok"] and r.get("kind") == "state" and "stop" not in rb.calls, r.get("reason", ""))

    rb = fresh(fault={"short": 0.1}); r = run(X.move_arm(rb, "right", [tgt, P["right"]["poses"]["high"]["q"]]))
    check("exec 未到位：只报告、不 stop、不继续下一段", not r["ok"] and len(r["stages"]) == 1 and "stop" not in rb.calls, r.get("reason", ""))

    rb = fresh(fault={"reject": True}); r = run(X.move_arm(rb, "right", [tgt]))
    check("exec 运动被拒：返回原因，不 stop", not r["ok"] and r.get("kind") == "tool" and "stop" not in rb.calls, r.get("reason", ""))

    rb = fresh(fault={"drop_after": 3})
    run(X.grip_close(rb, "right", 0.012))
    r = run(X.move_arm(rb, "right", [tgt], guard="held"))
    check("exec guard=held 持物丢失：stop", not r["ok"] and r.get("kind") == "grip" and "stop" in rb.calls, r.get("reason", ""))

    rb = fresh(); r = run(X.route(rb, "left", "raise", kin=k))
    check("route 从 home 出发：先试探段再走 mid→high→look", r["ok"] and r.get("probe") and r["route"] == ["mid", "high", "look"],
          f"{len(r.get('stages', []))} 段")

    far = list(home); far[0:7] = [-1.2, -0.3, 1.0, -0.4, -1.0, 0.5, 0.5]
    rb = FakeRobot(pathlib.Path(tempfile.mkdtemp(dir=out)), far); r = run(X.route(rb, "left", "raise"))
    check("route 当前姿态远离已知位姿：拒绝且不动", not r["ok"] and "move_joints_linear" not in rb.calls, r.get("reason", "")[:60])

    sag = list(home); sag[8] -= 0.21; sag[7] -= 0.09  # 12-13 实测：上电后右肩下垂，离 home 0.21 rad
    rb = FakeRobot(pathlib.Path(tempfile.mkdtemp(dir=out)), sag); r = run(X.route(rb, "right", "raise", kin=k))
    check("route 下垂静止位（离 home 0.21）：先慢速回 home 再试探、走 out→high→near_look",
          r["ok"] and r.get("rehome") and r.get("probe") and r["route"] == ["out", "high", "near_look"],
          r.get("reason", "") or f"{len(r.get('stages', []))} 段")

    sag2 = list(home); sag2[8] -= 0.45
    rb = FakeRobot(pathlib.Path(tempfile.mkdtemp(dir=out)), sag2); r = run(X.route(rb, "right", "raise"))
    check("route 离 home 超过 0.35：仍拒绝且不动", not r["ok"] and "move_joints_linear" not in rb.calls, r.get("reason", "")[:60])

    sag3 = list(home); sag3[8] -= 0.21
    rb = FakeRobot(pathlib.Path(tempfile.mkdtemp(dir=out)), sag3); r = run(X.route(rb, "right", "lower"))
    check("route lower 在下垂静止位：回 home 后结束", r["ok"] and r.get("rehome") and r["stages"] == [], r.get("reason", ""))

    rb = fresh()
    c = run(X.grip_close(rb, "right", 0.012))
    f = run(X.grip_firm(rb, "right"))
    e = run(X.grip_ease(rb, "right"))
    check("grip close→firm→ease 用记住的 contact_m", c["ok"] and abs(f["target_m"] - (0.0204 - 0.0005)) < 1e-9
          and abs(e["target_m"] - (0.0204 + 0.0002)) < 1e-9, f"firm {f['target_m']:.5f} ease {e['target_m']:.5f}")

    rb = fresh(fault={"contact": 0.0125}); c = run(X.grip_close(rb, "right", 0.012))
    check("grip close 接触贴近下限时给出误报提示", "warning" in c and "下限" in c["warning"])

    rb = fresh(ee_over_table=True); r = run(X.power_off(rb))
    check("power off：臂在桌面上方时拒绝", not r["ok"] and "gentle_stop" not in rb.calls, r.get("reason", "")[:50])
    rb = fresh(); r = run(X.power_off(rb))
    check("power off：低位时调用 gentle_stop", r["ok"] and "gentle_stop" in rb.calls)

    rb = fresh(armed=False); r = run(X.power_on(rb))
    check("power on：STANDBY 时用 resume_motors", r["ok"] and r["action"] == "resume_motors")

    if k is not None:
        rb = fresh(); rb.q[7:14] = P["right"]["poses"]["near_look"]["q"]; rb.start = rb.goal = rb.q.copy()
        r = run(X.offset_move(rb, k, "right", [0, 0, 0.08]))
        check("offset_move 8 cm 自动拆成 2 段并执行", r["ok"] and len(r["stages"]) == 2, r.get("reason", "") or str(r["ik"]))


def test_both(k):
    """双臂同步：move_both / offset_both / grip_both，以及单臂运动后保持参考跟着更新。"""
    X.MIN_DUR = 0.25; X.SETTLE = 0.1
    P = X.load_poses()
    home = P["left"]["poses"]["home"]["q"] + P["right"]["poses"]["home"]["q"] + [.03, .03]
    out = pathlib.Path(tempfile.mkdtemp(prefix="lite_test_both_"))

    def fresh(**kw):
        return FakeRobot(pathlib.Path(tempfile.mkdtemp(dir=out)), home, **kw)

    run = asyncio.run
    tl, tr = P["left"]["poses"]["out"]["q"], P["right"]["poses"]["out"]["q"]
    rb = fresh(); r = run(X.move_both(rb, [tl + tr], kin=k))
    n_mv = rb.calls.count("move_joints_linear")
    ok = (r["ok"] and n_mv == 1 and "stop" not in rb.calls and r["stages"][0]["left"]["reached"]
          and r["stages"][0]["right"]["reached"] and np.allclose(rb.goal[:14], tl + tr))
    check("move_both：一条轨迹两臂同时到位、不 stop", ok, r.get("reason", "") or f"span_change {r['stages'][0].get('span_change_mm')} mm")

    rb = fresh(); r = run(X.move_both(rb, [tl]))
    check("move_both：目标不是 14 维时拒绝且不动", not r["ok"] and "move_joints_linear" not in rb.calls, r.get("reason", ""))

    rb = fresh(fault={"stick": 0.2}); r = run(X.move_both(rb, [tl + tr]))
    check("move_both 跟踪超限：stop", not r["ok"] and r.get("kind") == "tracking" and "stop" in rb.calls, r.get("reason", ""))

    rb = fresh(fault={"drop_after": 2})
    rb.grip["left"].update(held=True, contact=.02); rb.grip["right"].update(held=True, contact=.02)
    r = run(X.move_both(rb, [tl + tr], guard="held"))
    check("move_both guard=held 一只手掉了：stop", not r["ok"] and r.get("kind") == "grip" and "stop" in rb.calls, r.get("reason", ""))

    # 单臂动过以后，另一臂动时不应把它拉回旧的保持参考
    rb = fresh()
    run(X.move_arm(rb, "left", [P["left"]["poses"]["home"]["q"]]))      # 记下 right 的保持参考 = home
    right_new = list(np.asarray(P["right"]["poses"]["home"]["q"]) + [0.1, 0, 0, 0, 0, 0, 0])  # 小于 0.15，旧逻辑会被拉回
    run(X.move_arm(rb, "right", [right_new]))
    run(X.move_arm(rb, "left", [tl]))
    check("单臂运动后保持参考更新：再动另一臂时不把它拉回", np.allclose(rb.goal[7:14], right_new),
          f"right goal {np.round(rb.goal[7:14], 3).tolist()}")

    rb = fresh(); r = run(X.grip_both(rb, X.grip_close, 0.0))
    st = json.loads((rb.out / "exec_state.json").read_text())
    check("grip_both close：两只都夹住且都记下接触点", r["ok"] and set(st.get("contact", {})) == {"left", "right"}, str(st.get("contact")))

    if k is not None:
        rb = fresh()
        rb.q[0:7] = P["left"]["poses"]["side_high"]["q"]   # look 位上抬会碰关节限位，side_high 不会
        rb.q[7:14] = P["right"]["poses"]["near_look"]["q"]
        rb.start = rb.goal = rb.q.copy()
        q0 = run(rb.joints())[0]          # offset_both 以实测（含下垂）为起点
        k.set_state(q0)
        t0 = {a: k.tip(a, q0[0:7] if a == "left" else q0[7:14]).translation.copy() for a in ("left", "right")}
        r = run(X.offset_both(rb, k, [0, 0, 0.06]))
        if r["ok"]:
            k.set_state(rb.goal)
            t1 = {a: k.tip(a, rb.goal[0:7] if a == "left" else rb.goal[7:14]).translation for a in ("left", "right")}
            dz = [round(float(t1[a][2] - t0[a][2]), 4) for a in ("left", "right")]
            span = abs(np.linalg.norm(t1["left"] - t1["right"]) - np.linalg.norm(t0["left"] - t0["right"]))
            ok = len(r["stages"]) == 2 and all(abs(x - 0.06) < 0.003 for x in dz) and span < 0.003
            info = f"dz {dz}，间距变化 {1000 * span:.1f} mm"
        else:
            ok, info = False, r.get("reason", "")
        check("offset_both 6 cm：拆 2 段，两指尖都抬 6 cm、间距不变", ok, info)


def test_pair_tools(k):
    """通用双臂工具：offset_pair（两手不同位移）、turn_pair（刚体转动）、mirror_q。"""
    X.MIN_DUR = 0.25; X.SETTLE = 0.1
    P = X.load_poses()
    q_l = np.array(P["left"]["poses"]["side_high"]["q"]); q_r = np.array(P["right"]["poses"]["near_look"]["q"])
    if k is not None:
        qm = np.array(X.mirror_q(q_r))
        tr, tl = k.tip("right", q_r).translation, k.tip("left", qm).translation
        check("mirror_q：镜像后指尖 x 取反、y/z 相同", abs(tl[0] + tr[0]) < 0.003 and np.abs(tl[1:] - tr[1:]).max() < 0.003,
              f"{np.round(tr, 3).tolist()} → {np.round(tl, 3).tolist()}")
    if k is None:
        return
    out = pathlib.Path(tempfile.mkdtemp(prefix="lite_test_pair_"))

    def fresh():
        rb = FakeRobot(pathlib.Path(tempfile.mkdtemp(dir=out)), list(q_l) + list(q_r) + [.03, .03])
        return rb

    def tips(rb, q):
        k.set_state(q)
        return {a: k.tip(a, q[0:7] if a == "left" else q[7:14]).translation.copy() for a in ("left", "right")}

    run = asyncio.run
    rb = fresh(); q0 = run(rb.joints())[0]; t0 = tips(rb, q0)
    r = run(X.offset_pair(rb, k, [0.03, 0, 0], [-0.03, 0, 0]))     # 两手反向各 3 cm（左手往 +x、右手往 -x：拉开）
    if r["ok"]:
        t1 = tips(rb, rb.goal)
        dl, dr = t1["left"] - t0["left"], t1["right"] - t0["right"]
        ok = np.abs(dl - [0.03, 0, 0]).max() < 0.003 and np.abs(dr - [-0.03, 0, 0]).max() < 0.003 and rb.calls.count("move_joints_linear") == 1
        info = f"左 {np.round(dl, 3).tolist()} 右 {np.round(dr, 3).tolist()}"
    else:
        ok, info = False, r.get("reason", "")
    check("offset_pair：两手各走各的位移，一条轨迹", ok, info)

    rb = fresh(); q0 = run(rb.joints())[0]; t0 = tips(rb, q0)
    span0 = np.linalg.norm(t0["left"] - t0["right"])
    r = run(X.turn_pair(rb, k, [0, 1, 0], 10))                      # 绕 y 轴转 10°（左右高低差，调平/倾倒）
    if r["ok"]:
        t1 = tips(rb, rb.goal)
        span1 = np.linalg.norm(t1["left"] - t1["right"])
        dz = (t1["left"][2] - t1["right"][2]) - (t0["left"][2] - t0["right"][2])
        exp = span0 * math.sin(math.radians(10)) * np.sign((t0["left"][0] - t0["right"][0]))
        ok = abs(span1 - span0) < 0.004 and abs(abs(dz) - abs(exp)) < 0.01 and len(r["stages"]) == 2
        info = f"间距变化 {1000 * (span1 - span0):.1f} mm，高差变化 {1000 * dz:.0f} mm（期望 ±{1000 * abs(exp):.0f}），{len(r['stages'])} 段"
    else:
        ok, info = False, r.get("reason", "")
    check("turn_pair：两手绕中点转 10°，间距不变、高差按刚体变化", ok, info)


def test_dual(k):
    """lite dual：两份独立单臂流程 → 同步段；sync/hold/grip 对齐；碰撞拒绝；只检查拿东西的那只手。"""
    if k is None:
        return
    import lite_dual as D
    X.MIN_DUR = 0.25; X.SETTLE = 0.1
    P = X.load_poses()
    home = P["left"]["poses"]["home"]["q"] + P["right"]["poses"]["home"]["q"]
    out_l, out_r = P["left"]["poses"]["out"]["q"], P["right"]["poses"]["out"]["q"]
    plan = {"left": [{"move": "out"}, {"offset": [0, 0, 0.03]}, {"grip": "close"}, {"sync": "s"},
                     {"offset": [0, -0.03, 0], "guard": "held"}],
            "right": [{"move": "out"}, {"hold": 1}, {"grip": "open"}, {"offset": [0, 0, 0.02]}, {"sync": "s"},
                      {"offset": [-0.03, 0, 0.02]}]}
    c = D.compile_plan(plan, k, home)
    types = [s["type"] for s in c.get("segments", [])]
    exp = ["motion", "motion", "grip", "motion", "motion"]
    check("dual 编译：两份流程按 sync/hold/grip 对齐成段", c["ok"] and types == exp and c["segments"][3]["steps"] == {"right": 3},
          f"{types} {c.get('reason', '')}")
    bad = D.compile_plan({"left": [{"move": "out"}, {"pose": [0.02, -0.25, 0.45]}],
                          "right": [{"move": "out"}, {"pose": [-0.02, -0.25, 0.45]}]}, k, home)
    check("dual 编译：两手会相撞时拒绝", not bad["ok"] and "相撞" in bad["reason"], bad.get("reason", "")[:60])
    bad = D.compile_plan({"left": [{"sync": "a"}], "right": [{"sync": "b"}]}, k, home)
    check("dual 编译：sync 标签不一致时拒绝", not bad["ok"] and "sync" in bad["reason"], bad.get("reason", "")[:60])

    out = pathlib.Path(tempfile.mkdtemp(prefix="lite_test_dual_"))
    rb = FakeRobot(out, home + [.03, .03])
    r = asyncio.run(D.run_plan(rb, k, plan))
    k.set_state(list(rb.goal))
    tl, tr = k.tip("left", rb.goal[0:7]).translation.copy(), k.tip("right", rb.goal[7:14]).translation.copy()
    k.set_state(out_l + out_r + [.03, .03])
    el = k.tip("left", out_l).translation + [0, -0.03, 0.03]
    er = k.tip("right", out_r).translation + [-0.03, 0, 0.04]
    ok = r["ok"] and np.abs(tl - el).max() < 0.004 and np.abs(tr - er).max() < 0.004 and rb.grip["left"]["held"] \
        and rb.calls.count("move_joints_linear") == 4 and r["done_steps"] == {"left": 4, "right": 5}
    check("dual 执行：两手走完各自流程，终点位置正确（guard 只查左手，右手空着不报错）", ok,
          f"{r.get('reason', '')} 左差 {np.round(1000 * (tl - el), 1).tolist()} 右差 {np.round(1000 * (tr - er), 1).tolist()} done {r.get('done_steps')}")


if __name__ == "__main__":
    test_vision()
    k = test_kin()
    test_exec(k)
    test_both(k)
    test_pair_tools(k)
    test_dual(k)
    n_fail = sum(not ok for _, ok, _ in RESULTS)
    print(f"\n{len(RESULTS) - n_fail}/{len(RESULTS)} 通过")
    sys.exit(1 if n_fail else 0)
