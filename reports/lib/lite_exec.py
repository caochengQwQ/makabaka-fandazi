"""Prime Lite 执行器：分段关节运动（带实测跟踪与停机）、相对平移、按 poses.json 走路径、夹爪原语、上电与失能。

提炼自 place19/run.py、straw/run.py（分段执行、跟踪检查、carry/loaded 持物检查）、eggplant_step.py
（start/recover/parkoff）、试管会话的 firm/ease，以及 Codex JS 里反复重写的 go/step/lift/carry/offset/grip/close。

判据统一按 AGENTS.md §3–§4，不比它更严：
- 到位：关节 ≤ 0.08 rad，或末端 ≤ 0.04 m。
- 跟踪：运动臂相对“实测起点→目标”插值的误差 ≤ 0.12 rad；保持臂相对本段实测起点的漂移 ≤ 0.15 rad。
- 关节反馈年龄 ≤ 0.2 s（与 Move 的阈值一致），偶发过期会自动重读一次。
- 只有运动进行中出现跟踪超限、持物丢失或状态异常时才调用 stop；没到位只报告，不停机（机器人已经静止）。

所有函数都返回 dict：ok、reason（失败时）、阶段实测数据。不在这里抛出到调用方，便于 Agent 直接读结果决定下一步。
"""
from __future__ import annotations

import asyncio
import json
import math
import pathlib
import time
from typing import Any, Sequence

import numpy as np

from lite_mcp import ARMS, Robot, ToolError, arm_slice, other

TOL_JOINT = 0.08
TOL_EE = 0.04
TRACK_MOVE = 0.12
TRACK_HOLD = 0.15
HOME_SNAP = 0.35   # 失能/上电后下垂静止位离 home 的单关节最大差（右肩实测 0.21），在此范围内先慢速回 home
MAX_AGE = 0.2
POLL = 0.08
SETTLE = 0.55
MIN_DUR = 1.5
SPEED_RANGE = (0.05, 0.45)   # 12-13 放开到 0.45：空中移动用 0.3–0.4
GRIP_TRAVEL = 0.047
POSES_FILE = pathlib.Path(__file__).with_name("poses.json")


class MotionError(RuntimeError):
    def __init__(self, kind: str, msg: str, data: Any = None):
        self.kind, self.data = kind, data
        super().__init__(msg)


# ---------- 跨 CLI 调用保存的小状态（运行目录里的 exec_state.json） ----------
def _state_path(rb: Robot) -> pathlib.Path:
    return rb.out / "exec_state.json"


def _load_state(rb: Robot) -> dict:
    p = _state_path(rb)
    return json.loads(p.read_text()) if p.exists() else {}


def _save_state(rb: Robot, st: dict) -> None:
    _state_path(rb).write_text(json.dumps(st, ensure_ascii=False, indent=1))


def _r(x: Any, n: int = 4) -> Any:
    return np.round(np.asarray(x, float), n).tolist()


# ---------- 状态采样 ----------
async def sample(rb: Robot, need_armed: bool = True) -> tuple[dict, np.ndarray, dict]:
    """读一次 status + joints，并检查能否继续运动。返回 (status, 16 维关节, 原始 joint dict)。"""
    for attempt in range(2):
        st = await rb.status()
        v, age, raw = await rb.joints()
        if age <= MAX_AGE:
            break
        await asyncio.sleep(0.1)
    ds = st.get("downstream", {})
    bad = []
    if age > MAX_AGE:
        bad.append(f"关节反馈连续两次过期（{age:.3f} s）")
    if not ds.get("available"):
        bad.append("下游 Move 不可用")
    if ds.get("saturated_joints"):
        bad.append(f"关节饱和 {ds['saturated_joints']}")
    if not np.isfinite(v).all():
        bad.append("关节读数含非数值")
    if need_armed:
        if not st.get("armed") or st.get("stopped"):
            bad.append(f"未 arm 或已 stop（armed={st.get('armed')}, stopped={st.get('stopped')}）")
        if not ds.get("authorized") or ds.get("should_hold"):
            bad.append(f"Move 未授权或要求保持（authorized={ds.get('authorized')}, should_hold={ds.get('should_hold')}）")
        if ds.get("state") not in ("DWELL", "RUNNING"):
            bad.append(f"Move 状态 {ds.get('state')}")
    if bad:
        raise MotionError("state", "；".join(bad), {"move_state": ds.get("state"), "armed": st.get("armed")})
    return st, v, raw


def _hold_ref(rb: Robot, arm: str, measured: np.ndarray) -> np.ndarray:
    """保持臂的目标。第一次用实测值，之后沿用同一个参考，避免每段都用下垂后的读数作目标、越垂越低。
    实测和参考差超过 0.15 rad（说明它被单独移动过）时，刷新为实测值。"""
    st = _load_state(rb)
    ref = st.get("hold_ref", {}).get(arm)
    if ref is None or np.max(np.abs(np.asarray(ref) - measured)) > TRACK_HOLD:
        ref = measured.tolist()
        st.setdefault("hold_ref", {})[arm] = ref
        _save_state(rb, st)
    return np.asarray(ref, float)


def _base_q(rb: Robot, arm: str, measured: np.ndarray) -> np.ndarray:
    """相对运动（offset / turn）的起点：上一次给这只臂的指令目标，和实测差不到 TRACK_HOLD 时用它，否则用实测。
    用实测当起点会把重力下垂和跟踪误差一段段叠上去（12-13 真机：右手连走三次 2 cm，没下指令的 y 方向漂了 5 cm），
    小位移也会被这些误差吞掉。只读，不改状态。"""
    ref = _load_state(rb).get("hold_ref", {}).get(arm)
    if ref is not None and np.max(np.abs(np.asarray(ref, float) - measured)) <= TRACK_HOLD:
        return np.asarray(ref, float)
    return np.asarray(measured, float)


def _set_base(rb: Robot, kin: Any, v: Sequence[float]) -> None:
    """把运动学模型设成实测状态，再把两只臂换成 _base_q。"""
    kin.set_state(v)
    for a in ARMS:
        kin.q[kin.aidx(a)] = _base_q(rb, a, kin.arm_q(a))
    kin.update()


def _set_ref(rb: Robot, arm: str, q7: Sequence[float]) -> None:
    st = _load_state(rb)
    st.setdefault("hold_ref", {})[arm] = list(map(float, q7))
    _save_state(rb, st)


# ---------- 运动 ----------
async def move_arm(rb: Robot, arm: str, targets: Sequence[Sequence[float]], speed: float = 0.15,
                   guard: str | None = None, kin: Any = None) -> dict:
    """一只臂按顺序走过若干 7 维关节目标，另一只臂保持。替代 run.py / JS 的 go、step、lift、carry。

    guard=None：普通运动；"held"：持物运动，夹爪 held 变 false 或 aborted 就 stop；
    "effort"：持物运动，夹爪力矩连续 4 次低于 0.085 就 stop（place19 loaded 模式）。
    kin：给了 lite_kin.Kin 就额外用 URDF 正解计算末端到位误差。
    """
    tg = [np.asarray(t, float) for t in targets]
    if not tg or any(t.shape != (7,) or not np.isfinite(t).all() for t in tg):
        return {"ok": False, "reason": "每个目标必须是 7 个有限数值"}
    return await _move(rb, [arm], [{arm: t} for t in tg], speed, guard, kin)


async def move_both(rb: Robot, targets: Sequence[Sequence[float]], speed: float = 0.15,
                    guard: str | None = None, kin: Any = None, guard_arms: Sequence[str] | None = None) -> dict:
    """两只臂在同一条轨迹里同时运动（一次 move_joints_linear 下 14 个关节），用于双手端持、双手同时接近。

    targets：若干 14 维目标 [左 7, 右 7]，按顺序走。两臂都按运动臂做跟踪检查；
    guard="held"/"effort" 对两只夹爪都检查。给了 kin 时每段额外报告两指尖间距的变化（只报告，不停机）。
    """
    tg = [np.asarray(t, float) for t in targets]
    if not tg or any(t.shape != (14,) or not np.isfinite(t).all() for t in tg):
        return {"ok": False, "reason": "双臂每个目标必须是 14 个有限数值（左 7 + 右 7）"}
    return await _move(rb, list(ARMS), [{"left": t[:7], "right": t[7:]} for t in tg], speed, guard, kin, guard_arms)


async def _move(rb: Robot, arms: list[str], stages_tg: list[dict], speed: float,
                guard: str | None, kin: Any, guard_arms: Sequence[str] | None = None) -> dict:
    """move_arm / move_both 的共同执行体。arms：运动的臂；不在 arms 里的臂按 hold_ref 保持。
    guard_arms：guard 只检查这些臂（默认 = arms）。lite dual 里只有拿着东西的那只手需要检查。"""
    garms = list(arms if guard_arms is None else guard_arms)
    speed = float(min(max(speed, SPEED_RANGE[0]), SPEED_RANGE[1]))
    # 跟踪误差按速度放宽：Kp=20 无重力补偿，快走时实测会滞后约半秒的行程（0.3 倍速 ≈ +0.07 rad）
    track_lim = TRACK_MOVE + 0.5 * speed * 0.46
    holds = [a for a in ARMS if a not in arms]
    msl = np.concatenate([np.arange(14)[arm_slice(a)] for a in arms])
    names = rb.joint_names[:14]
    stages: list[dict] = []
    moving = False
    label = arms[0] if len(arms) == 1 else "both"
    span0 = None
    try:
        _, base, _ = await sample(rb)
        hold = {o: _hold_ref(rb, o, base[arm_slice(o)]) for o in holds}
        if kin is not None and len(arms) == 2:
            kin.set_state(base)
            span0 = float(np.linalg.norm(kin.tip("left", base[0:7]).translation - kin.tip("right", base[7:14]).translation))
        for k, tg in enumerate(stages_tg):
            _, prev, _ = await sample(rb)
            goal = prev[:14].copy()
            for a in arms:
                goal[arm_slice(a)] = tg[a]
            for o in holds:
                goal[arm_slice(o)] = hold[o]
            dur = max(MIN_DUR, float(np.max(np.abs(goal - prev[:14]))) / (speed * 0.46))
            out = await rb.call("move_joints_linear", named=dict(zip(names, map(float, goal))),
                                duration_s=round(dur, 2), speed_scale=speed)
            moving = True
            plan = (out.get("status") or {}).get("plan") or {}
            dur = float(plan.get("duration_s") or dur)
            t0 = time.monotonic()
            max_track = max_hold = 0.0
            weak = {a: 0 for a in arms}
            while True:
                await asyncio.sleep(POLL)
                _, v, raw = await sample(rb)
                dt = time.monotonic() - t0
                exp = prev[:14] + (goal - prev[:14]) * min(1.0, dt / dur)
                e_move = float(np.max(np.abs(v[msl] - exp[msl])))
                e_hold = max([float(np.max(np.abs(v[arm_slice(o)] - prev[arm_slice(o)]))) for o in holds] or [0.0])
                max_track, max_hold = max(max_track, e_move), max(max_hold, e_hold)
                if guard == "held":
                    cmd = (await rb.gripper())["command"]
                    for a in garms:
                        c = cmd[a]
                        if not c.get("held") or c.get("aborted"):
                            raise MotionError("grip", f"{a} 持物丢失（held={c.get('held')}, aborted={c.get('aborted')}）", c)
                elif guard == "effort":
                    for a in garms:
                        eff = raw["joints"].get(f"{a}_gripper", {}).get("effort")
                        weak[a] = weak[a] + 1 if eff is not None and abs(eff) < 0.085 else 0
                        if weak[a] >= 4:
                            raise MotionError("grip", f"{a} 夹爪力矩持续偏低（{eff}），疑似打滑或脱落")
                if e_move > track_lim or e_hold > TRACK_HOLD:
                    raise MotionError("tracking", f"跟踪超限：运动臂 {e_move:.3f} rad（限 {track_lim:.3f}）/ 保持臂 {e_hold:.3f} rad",
                                      {"measured": _r(v[:14]), "expected": _r(exp)})
                if dt > dur + SETTLE:
                    break
            moving = False
            ee = await rb.ee()
            rec = {"stage": k + 1, "duration_s": round(dur, 2), "max_track": round(max_track, 3),
                   "hold_drift": round(max_hold, 3)}
            reached_all = True
            for a in arms:
                sl = arm_slice(a)
                j_err = float(np.max(np.abs(v[sl] - tg[a])))
                ra = {"target": _r(tg[a]), "measured": _r(v[sl]), "joint_err": round(j_err, 3), "ee": _r(ee[a])}
                reached = j_err <= TOL_JOINT
                if kin is not None:
                    aim = kin.tip(a, tg[a]).translation
                    ra["ee_err_mm"] = round(1000 * float(np.linalg.norm(ee[a] - aim)), 1)
                    reached = reached or ra["ee_err_mm"] <= 1000 * TOL_EE
                ra["reached"] = bool(reached)
                reached_all &= reached
                if len(arms) == 1:
                    rec.update(ra)
                else:
                    rec[a] = ra
            if span0 is not None:
                span = float(np.linalg.norm(np.asarray(ee["left"]) - np.asarray(ee["right"])))
                rec["span_change_mm"] = round(1000 * (span - span0), 1)
            rec["reached"] = bool(reached_all)
            stages.append(rec)
            if not reached_all:
                for a in arms:   # 停在哪就以哪为保持参考，免得下一条单臂命令把它拉回旧位置
                    _set_ref(rb, a, v[arm_slice(a)])
                return {"ok": False, "reason": f"第 {k + 1} 段未到位，机器人已静止，未调用 stop",
                        "arm": label, "stages": stages}
        for a in arms:           # 到位：以目标为保持参考（不用下垂后的实测值，避免越垂越低）
            _set_ref(rb, a, stages_tg[-1][a])
        return {"ok": True, "arm": label, "stages": stages}
    except MotionError as e:
        stopped = False
        if moving or e.kind != "state":
            await rb.call("stop", check=False)
            stopped = True
        return {"ok": False, "reason": str(e), "kind": e.kind, "detail": e.data, "stopped": stopped,
                "arm": label, "stages": stages}
    except ToolError as e:
        if moving:
            await rb.call("stop", check=False)
        return {"ok": False, "reason": str(e), "kind": "tool", "stopped": moving, "arm": label, "stages": stages}
    except BaseException:
        await rb.call("stop", check=False)
        raise


async def offset_move(rb: Robot, kin: Any, arm: str, d: Sequence[float], speed: float = 0.12,
                      guard: str | None = None, step_m: float = 0.05, max_dq: float = 0.5) -> dict:
    """保持夹爪姿态，指尖平移 d=(dx,dy,dz)（world_root，m）。超过 step_m 会自动拆成多段。替代 JS 的 offset/lo/lift。

    IK 残差大于 8 mm（接近关节限位）或单步关节变化大于 max_dq（IK 跳到另一个解支）时不执行，直接返回原因。
    """
    d = np.asarray(d, float)
    n = max(1, math.ceil(float(np.linalg.norm(d)) / step_m))
    v, _, _ = await rb.joints()
    _set_base(rb, kin, v)
    q = kin.arm_q(arm)
    t0 = kin.tip(arm, q)
    rot, p0 = t0.rotation.copy(), t0.translation.copy()
    targets, iks = [], []
    for i in range(1, n + 1):
        r = kin.ik(arm, p0 + d * i / n, rot=rot, seed=q, margin=0.01)
        r["max_dq"] = round(float(np.max(np.abs(np.array(r["q"]) - q))), 3)
        iks.append({k: r[k] for k in ("pos_err_mm", "max_dq", "tip")})
        if r["pos_err_mm"] > 8:
            return {"ok": False, "reason": f"IK 残差 {r['pos_err_mm']} mm，可能接近关节限位；换个方向或先调整姿态", "ik": iks}
        if r["max_dq"] > max_dq:
            return {"ok": False, "reason": f"IK 单步关节变化 {r['max_dq']} rad，疑似跳支；拆成更小的步", "ik": iks}
        q = np.array(r["q"])
        targets.append(q)
    res = await move_arm(rb, arm, targets, speed=speed, guard=guard, kin=kin)
    res["ik"] = iks
    res["offset"] = _r(d)
    return res


def _rotvec(axis: Sequence[float], deg: float) -> np.ndarray:
    """轴角 → 3×3 旋转矩阵（Rodrigues）。"""
    k = np.asarray(axis, float)
    k = k / np.linalg.norm(k)
    th = math.radians(deg)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(th) * K + (1 - math.cos(th)) * K @ K


async def _pair_move(rb: Robot, kin: Any, n: int, pose_at, speed: float, guard: str | None,
                     max_dq: float, extra: dict) -> dict:
    """双臂通用执行：pose_at(arm, i, p0, rot0) 给出第 i/n 段该臂指尖的 (位置, 姿态)，逐段求 IK，一起走 move_both。"""
    v, _, _ = await rb.joints()
    _set_base(rb, kin, v)
    vb = kin.q.copy()
    plan, iks = {}, {}
    for arm in ARMS:
        q = kin.arm_q(arm)
        t0 = kin.tip(arm, q)
        rot0, p0 = t0.rotation.copy(), t0.translation.copy()
        plan[arm], iks[arm] = [], []
        for i in range(1, n + 1):
            pos, rot = pose_at(arm, i, p0, rot0)
            r = kin.ik(arm, pos, rot=rot, seed=q, margin=0.01)
            r["max_dq"] = round(float(np.max(np.abs(np.array(r["q"]) - q))), 3)
            iks[arm].append({k: r[k] for k in ("pos_err_mm", "max_dq", "tip")})
            if r["pos_err_mm"] > 8:
                return {"ok": False, "reason": f"{arm} IK 残差 {r['pos_err_mm']} mm，可能接近关节限位；换个方向、减小幅度或先调整姿态", "ik": iks, **extra}
            if r["max_dq"] > max_dq:
                return {"ok": False, "reason": f"{arm} IK 单步关节变化 {r['max_dq']} rad，疑似跳支；减小幅度", "ik": iks, **extra}
            q = np.array(r["q"])
            plan[arm].append(q)
        kin.q = vb.copy()
        kin.update()
    targets = [np.concatenate([plan["left"][i], plan["right"][i]]) for i in range(n)]
    res = await move_both(rb, targets, speed=speed, guard=guard, kin=kin)
    res["ik"] = iks
    res.update(extra)
    return res


async def offset_pair(rb: Robot, kin: Any, d_left: Sequence[float], d_right: Sequence[float],
                      speed: float = 0.12, guard: str | None = None, step_m: float = 0.05,
                      max_dq: float = 0.5) -> dict:
    """两只夹爪各自保持姿态，指尖分别平移 d_left / d_right（world_root，m），在同一条轨迹里同时完成。
    两个量相同 = 双手端持平移；方向相反 = 两手对夹/拉开；只有一个非零 = 一手动、另一手在同一命令里保持。
    超过 step_m 自动拆段；任一臂 IK 残差 >8 mm 或跳支就不执行。"""
    dl, dr = np.asarray(d_left, float), np.asarray(d_right, float)
    n = max(1, math.ceil(max(np.linalg.norm(dl), np.linalg.norm(dr)) / step_m))
    d = {"left": dl, "right": dr}
    return await _pair_move(rb, kin, n, lambda arm, i, p0, rot0: (p0 + d[arm] * i / n, rot0),
                            speed, guard, max_dq, {"offset": {"left": _r(dl), "right": _r(dr)}})


async def offset_both(rb: Robot, kin: Any, d: Sequence[float], speed: float = 0.12,
                      guard: str | None = None, step_m: float = 0.05, max_dq: float = 0.5) -> dict:
    """两只指尖一起平移同一个 d，两手间距不变（双手端持的抬起、平移、放下）。"""
    return await offset_pair(rb, kin, d, d, speed=speed, guard=guard, step_m=step_m, max_dq=max_dq)


async def turn_pair(rb: Robot, kin: Any, axis: Sequence[float], deg: float,
                    pivot: Sequence[float] | None = None, speed: float = 0.1, guard: str | None = None,
                    step_deg: float = 8.0, max_dq: float = 0.5) -> dict:
    """两只手像握着同一个刚体一样，绕 pivot（默认两指尖中点）、绕 axis（world_root）一起转 deg 度：
    指尖位置和夹爪姿态都跟着转，两手间距不变。用于端持物体时调平、倾倒、翻转、整体转向。
    超过 step_deg 自动拆段。"""
    v, _, _ = await rb.joints()
    _set_base(rb, kin, v)
    if pivot is None:
        pivot = (kin.tip("left", kin.arm_q("left")).translation + kin.tip("right", kin.arm_q("right")).translation) / 2
    c = np.asarray(pivot, float)
    n = max(1, math.ceil(abs(deg) / step_deg))

    def pose_at(arm, i, p0, rot0):
        R = _rotvec(axis, deg * i / n)
        return c + R @ (p0 - c), R @ rot0

    return await _pair_move(rb, kin, n, pose_at, speed, guard, max_dq,
                            {"turn": {"axis": _r(axis), "deg": deg, "pivot": _r(c)}})


def mirror_q(q7: Sequence[float]) -> list[float]:
    """左右镜像（关于 x=0 平面）：q_left = q_right × [1,-1,-1,-1,-1,1,-1]，反之亦然（field-facts §3）。"""
    return _r(np.asarray(q7, float) * np.array([1, -1, -1, -1, -1, 1, -1]))


def load_poses() -> dict:
    return json.loads(POSES_FILE.read_text())


async def route(rb: Robot, arm: str, spec: str | Sequence[str], speed: float = 0.35, kin: Any = None,
                force: bool = False) -> dict:
    """按 poses.json 走一条已验证路径。spec 是路径名（raise/lower/…）或位姿名列表。

    从当前实测位置出发：如果它接近路径里的某个位姿（≤0.15 rad），就从下一个位姿接着走；
    接近 home 时，第一段先以 0.1 倍速走 4.5% 试探方向（place19 raise 的做法）。
    离 home 超过 0.15 但不超过 HOME_SNAP（0.35 rad，上电后的下垂静止位）时，先以 0.1 倍速回 home（结果里的 rehome）。
    当前位置离所有已知位姿都远时，直线插值可能扫过桌沿，默认拒绝，force=True 才执行。
    """
    P = load_poses()[arm]
    names = list(P["routes"][spec]) if isinstance(spec, str) and spec in P["routes"] else (
        [s.strip() for s in spec.split(",")] if isinstance(spec, str) else list(spec))
    unknown = [n for n in names if n not in P["poses"]]
    if unknown:
        return {"ok": False, "reason": f"未知位姿 {unknown}；可用：{list(P['poses'])}，路径：{list(P['routes'])}"}
    v, _, _ = await rb.joints()
    cur = v[arm_slice(arm)]
    dist = {n: float(np.max(np.abs(cur - np.array(p["q"])))) for n, p in P["poses"].items()}
    near = min(dist, key=dist.get)
    rehome = None
    if near == "home" and TRACK_HOLD < dist[near] <= HOME_SNAP:
        # 上电后的下垂静止位：先以 0.1 倍速回到 home（臂在桌沿以下，直线插值安全），再按从 home 出发处理
        r = await move_arm(rb, arm, [np.array(P["poses"]["home"]["q"])], speed=0.1, kin=kin)
        rehome = r.get("stages")
        if not r["ok"]:
            r.update(route=names, rehome=rehome)
            return r
        v, _, _ = await rb.joints()
        cur = v[arm_slice(arm)]
        dist = {n: float(np.max(np.abs(cur - np.array(p["q"])))) for n, p in P["poses"].items()}
        near = min(dist, key=dist.get)
    if near in names and dist[near] <= TRACK_HOLD:
        names = names[names.index(near) + 1:]
    elif dist[near] > TRACK_HOLD and not force:
        return {"ok": False, "reason": f"当前姿态离已知位姿都远（最近的 {near} 差 {dist[near]:.2f} rad），直线过去可能扫过桌沿。"
                                       "先用 kin.sweep 检查，或加 force",
                "nearest": near}
    if not names:
        return {"ok": True, "reason": f"已在 {near}，无需移动", "arm": arm, "stages": [], "rehome": rehome}
    targets = [np.array(P["poses"][n]["q"]) for n in names]
    out: dict = {"ok": True, "arm": arm, "route": names, "start_near": near, "stages": []}
    if near == "home" and dist[near] <= TRACK_HOLD:
        probe = cur + 0.045 * (targets[0] - cur)
        r = await move_arm(rb, arm, [probe], speed=0.1, kin=kin)
        out["probe"] = r.get("stages")
        if not r["ok"]:
            r["route"] = names
            return r
    r = await move_arm(rb, arm, targets, speed=speed, kin=kin)
    r.update(route=names, start_near=near, probe=out.get("probe"), rehome=rehome)
    return r


# ---------- 夹爪 ----------
async def grip_wait(rb: Robot, arm: str, timeout: float = 8.0) -> dict:
    t0 = time.monotonic()
    while True:
        await asyncio.sleep(0.2)
        g = await rb.gripper()
        c = g["command"][arm]
        if c.get("phase") != "moving" or time.monotonic() - t0 > timeout:
            break
    return {"phase": c.get("phase"), "opening_m": round(g["grippers"][arm]["opening_m"], 5),
            "gap_mm": round(1000 * g.get("gap_m", {}).get(arm, 0.0), 1), "contact_m": c.get("contact_m"),
            "held": c.get("held"), "aborted": c.get("aborted"), "timed_out": time.monotonic() - t0 > timeout}


async def grip_set(rb: Robot, arm: str, opening_m: float) -> dict:
    """张到指定开度（每指米，0 闭、0.047 全开）。"""
    x = float(min(max(opening_m, 0.0), GRIP_TRAVEL))
    try:
        await rb.call("set_gripper", arm=arm, opening_m=x)
    except ToolError as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, "cmd": "set", "target_m": x, **await grip_wait(rb, arm)}


async def grip_open(rb: Robot, arm: str) -> dict:
    try:
        await rb.call("open_gripper", arm=arm)
    except ToolError as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, "cmd": "open", **await grip_wait(rb, arm)}


async def grip_close(rb: Robot, arm: str, min_opening_m: float = 0.0) -> dict:
    """闭合到接触。min_opening_m 建议设为“物体半宽 − 3 mm”。接触点贴近下限时提示可能是误报。
    记住本次 contact_m，供 grip_firm / grip_ease 使用。"""
    try:
        await rb.call("close_gripper", arm=arm, min_opening_m=float(min_opening_m))
    except ToolError as e:
        return {"ok": False, "reason": str(e)}
    r = {"ok": True, "cmd": "close", "min_opening_m": min_opening_m, **await grip_wait(rb, arm)}
    c = r.get("contact_m")
    if c is not None:
        st = _load_state(rb)
        st.setdefault("contact", {})[arm] = c
        _save_state(rb, st)
        if abs(c - min_opening_m) < 0.0015:
            r["warning"] = "接触点贴近 min_opening，可能是到下限误报；把 min_opening 设为物体半宽−3 mm 后重夹"
    if not r.get("held"):
        r["warning"] = (r.get("warning", "") + "；held=false，未确认夹到物体").strip("；")
    r["next"] = "试提 1–2 cm，看物体是否随动；光滑物体先 grip firm"
    return r


async def _contact(rb: Robot, arm: str) -> float | None:
    c = _load_state(rb).get("contact", {}).get(arm)
    if c is None:
        c = (await rb.gripper())["command"][arm].get("contact_m")
    return c


async def grip_firm(rb: Robot, arm: str, squeeze_m: float = 0.0005) -> dict:
    """接触后再收紧一点，增加夹持力。close_gripper 只保留亚毫米预紧，夹玻璃会打滑。
    试管 place19：contact≈0.0204 → firm 0.02015。"""
    c = await _contact(rb, arm)
    if c is None:
        return {"ok": False, "reason": "没有 contact_m 记录，先 grip close"}
    r = await grip_set(rb, arm, c - squeeze_m)
    r.update(cmd="firm", contact_m=c, squeeze_m=squeeze_m)
    return r


async def grip_ease(rb: Robot, arm: str, extra_m: float = 0.0002) -> dict:
    """回到接触开度附近：两指仍贴着物体，但允许它在重力下绕指尖转动（试管第 3 次竖直的做法）。"""
    c = await _contact(rb, arm)
    if c is None:
        return {"ok": False, "reason": "没有 contact_m 记录，先 grip close"}
    r = await grip_set(rb, arm, c + extra_m)
    r.update(cmd="ease", contact_m=c, extra_m=extra_m)
    return r


# ---------- 上电 / 失能 ----------
async def grip_both(rb: Robot, fn, *args) -> dict:
    """两只夹爪同时执行同一个夹爪原语（fn 为 grip_open/grip_close/grip_set/grip_firm/grip_ease），双手端持合爪用。"""
    res = await asyncio.gather(*(fn(rb, a, *args) for a in ARMS))
    if fn is grip_close:   # 两个 grip_close 并发写 exec_state 可能互相覆盖，这里补存一次接触点
        st = _load_state(rb)
        for a, r in zip(ARMS, res):
            if r.get("contact_m") is not None:
                st.setdefault("contact", {})[a] = r["contact_m"]
        _save_state(rb, st)
    out = {"ok": all(r.get("ok") for r in res), "left": res[0], "right": res[1]}
    if not out["ok"]:
        out["reason"] = "；".join(f"{a}: {r.get('reason') or r.get('warning')}" for a, r in zip(ARMS, res) if not r.get("ok"))
    return out


async def power_on(rb: Robot) -> dict:
    """让机器人进入可运动状态。电机未上劲或 Move 在 SUSPENDED/STANDBY/FAULT 时用 resume_motors（会自动清错并 arm）；
    电机在、只是没 arm（例如 stop 之后的 DWELL）时只 arm。"""
    st = await rb.status()
    ds = st.get("downstream", {})
    state = ds.get("state")
    if st.get("armed") and not st.get("stopped") and state in ("DWELL", "RUNNING") and ds.get("authorized"):
        return {"ok": True, "action": "none", "move_state": state}
    try:
        if state in ("SUSPENDED", "STANDBY", "FAULT") or not ds.get("authorized"):
            r = await rb.call("resume_motors", confirm=True, arm_session=True)
            action = "resume_motors"
        else:
            r = await rb.call("arm", confirm=True)
            action = "arm"
    except ToolError as e:
        return {"ok": False, "reason": str(e), "move_state": state}
    await asyncio.sleep(0.5)
    try:
        st2, v, _ = await sample(rb)
    except MotionError as e:
        return {"ok": False, "action": action, "reason": f"{action} 返回后仍不能运动：{e}", "reply": str(r)[:300]}
    for a in ARMS:
        _set_ref(rb, a, v[arm_slice(a)])
    return {"ok": True, "action": action, "move_state": st2["downstream"]["state"]}


async def power_off(rb: Robot, force: bool = False, edge_y: float = -0.25) -> dict:
    """收工：gentle_stop（阻尼放下后断使能）。臂还在桌面上方时，阻尼下落可能砸到物体，默认拒绝，先 route lower。"""
    ee = await rb.ee()
    over = [a for a in ARMS if ee[a][1] < edge_y and ee[a][2] > 0.35]
    if over and not force:
        return {"ok": False, "reason": f"{over} 臂仍在桌面上方（{ {a: _r(ee[a], 3) for a in over} }），先 route <arm> lower 再失能"}
    try:
        r = await rb.call("gentle_stop", confirm=True)
    except ToolError as e:
        return {"ok": False, "reason": str(e)}
    st = await rb.status()
    _save_state(rb, {k: v for k, v in _load_state(rb).items() if k != "hold_ref"})
    return {"ok": True, "armed": st.get("armed"), "move_state": st.get("downstream", {}).get("state"),
            "reply": str(r)[:400],
            "note": "失能瞬间的“实测关节越界”FAULT 是已知假读数，下次 power on 会清除"}
