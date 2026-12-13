"""lite dual：左右两份独立的单臂步骤表，合成一条同步时间线后同时执行。

AI 一次写好两只手各自要做的事（不要求对称），这里负责：
  1. 按每只臂的“计划位姿”顺序展开（offset 接在上一步的计划位姿后面，pose 用 IK 解），超过 5 cm 自动拆段；
  2. 把两份步骤逐个配对成段：两只手各取下一个运动步，一条 move_joints_linear 同时走完；
     一只手的步骤先用完（或停在 sync 点等另一只手）时，它在段里原地保持；
     一只手轮到夹爪、另一只手轮到运动时，两者在同一段里并发（夹爪那只手原地保持）；两只手都轮到夹爪时并发执行；
  3. 每一段沿关节直线插值检查两臂最近距离（<30 mm 拒绝，--force 可放行）和桌面净空（只提示）；
  4. 真机执行时逐段调用 move_both，任意一段失败就停在那里，报告两只手各做到第几步。

计划格式（JSON）：
{
  "left":  [{"move": "out"}, {"offset": [0, 0, 0.03]}, {"grip": "close", "min": 0.01}, {"sync": "拿稳"},
            {"offset": [0, 0.05, 0], "guard": "held"}],
  "right": [{"move": [7 个关节角]}, {"pose": [x, y, z], "approach": [0, 0, -1], "axis": [1, 0, 0]},
            {"grip": "set", "value": 0.02}, {"sync": "拿稳"}, {"hold": 1}],
  "start": {"left": "home", "right": "home"}     # 可选，只用于离线预演
}
步骤：move（命名姿态或 7 个关节角）、pose（指尖绝对位置，可带 approach/axis）、
offset（指尖相对平移，保持姿态）、grip（open/close/set/firm/ease，可带 value/min）、
hold（原地占一个运动段，用来让另一只手先走）、sync（同名标签处两只手互相等待）。
运动步可带 speed（默认 move/pose 0.3，offset 0.12）和 guard（"held"/"effort"，只检查这只手）。
"""
from __future__ import annotations

import asyncio
import math
from typing import Any, Sequence

import numpy as np

import lite_exec as X

ARMS = ("left", "right")
GRIP_ACTIONS = ("open", "close", "set", "firm", "ease")
MIN_GAP_MM = 30.0


def _expand(arm: str, steps: list, q0: np.ndarray, kin: Any, poses: dict, other_q: np.ndarray) -> tuple[list, list]:
    """把一只臂的步骤表展开成 items：("motion", q, speed, guard, idx) / ("grip", action, value, min, idx) / ("sync", name, idx)。"""
    items, errs = [], []
    q = np.asarray(q0, float)
    o = "right" if arm == "left" else "left"
    for idx, st in enumerate(steps):
        tag = f"{arm}[{idx}]"
        if not isinstance(st, dict) or not st:
            errs.append(f"{tag} 不是步骤对象")
            continue
        kind = next((k for k in ("move", "pose", "offset", "grip", "hold", "sync") if k in st), None)
        if kind is None:
            errs.append(f"{tag} 没有 move/pose/offset/grip/hold/sync 之一：{st}")
            continue
        guard = st.get("guard")
        if guard not in (None, "held", "effort"):
            errs.append(f"{tag} guard 只能是 held 或 effort")
            continue
        kin.q[kin.aidx(o)] = other_q
        if kind == "move":
            v = st["move"]
            if isinstance(v, str):
                pz = poses.get(arm, {}).get("poses", {})
                if v not in pz:
                    errs.append(f"{tag} 没有命名姿态 {v!r}（{arm} 可用：{', '.join(pz)}）")
                    continue
                v = pz[v]["q"]
            v = np.asarray(v, float)
            if v.shape != (7,):
                errs.append(f"{tag} move 需要姿态名或 7 个关节角")
                continue
            q = v
            items.append(("motion", q.copy(), float(st.get("speed", 0.3)), guard, idx))
        elif kind == "pose":
            kin.q[kin.aidx(arm)] = q
            kin.update()
            r = kin.ik(arm, st["pose"], approach=st.get("approach"), fingers_axis=st.get("axis"), seed=q, margin=0.01)
            worst = max(r["pos_err_mm"], r.get("approach_err_deg", 0), r.get("axis_err_deg", 0))
            if worst > 8:
                errs.append(f"{tag} pose {st['pose']} IK 误差 {worst}（mm/度）>8，够不到或姿态不可行")
                continue
            q = np.asarray(r["q"], float)
            items.append(("motion", q.copy(), float(st.get("speed", 0.3)), guard, idx))
        elif kind == "offset":
            d = np.asarray(st["offset"], float)
            if d.shape != (3,):
                errs.append(f"{tag} offset 需要 [dx, dy, dz]")
                continue
            kin.q[kin.aidx(arm)] = q
            kin.update()
            t0 = kin.tip(arm, q)
            rot, p0 = t0.rotation.copy(), t0.translation.copy()
            n = max(1, math.ceil(float(np.linalg.norm(d)) / 0.05))
            bad = False
            for i in range(1, n + 1):
                r = kin.ik(arm, p0 + d * i / n, rot=rot, seed=q, margin=0.01)
                dq = float(np.max(np.abs(np.asarray(r["q"]) - q)))
                if r["pos_err_mm"] > 8 or dq > 0.5:
                    errs.append(f"{tag} offset {d.tolist()} 第 {i}/{n} 段 IK 残差 {r['pos_err_mm']} mm / 关节变化 {dq:.2f} rad，"
                                "接近限位或跳支：减小幅度或换方向")
                    bad = True
                    break
                q = np.asarray(r["q"], float)
                items.append(("motion", q.copy(), float(st.get("speed", 0.12)), guard, idx))
            if bad:
                continue
        elif kind == "grip":
            a = st["grip"]
            if a not in GRIP_ACTIONS:
                errs.append(f"{tag} grip 只能是 {GRIP_ACTIONS}")
                continue
            if a == "set" and st.get("value") is None:
                errs.append(f"{tag} grip set 需要 value（每指米）")
                continue
            items.append(("grip", a, st.get("value"), float(st.get("min", 0.0)), idx))
        elif kind == "hold":
            for _ in range(max(1, int(st.get("hold") or 1))):
                items.append(("motion", q.copy(), float(st.get("speed", 0.3)), guard, idx))
        else:
            items.append(("sync", str(st["sync"]), idx))
    return items, errs


def _phases(items: list) -> list[list]:
    out, cur = [], []
    for it in items:
        if it[0] == "sync":
            out.append(cur)
            cur = []
        else:
            cur.append(it)
    out.append(cur)
    return out


def _check_segment(kin: Any, qa: np.ndarray, qb: np.ndarray, grips: tuple[float, float], n: int = 11) -> dict:
    """两臂沿 14 维关节直线插值时的最近距离和桌面净空。"""
    gap, table = 1e9, {"left": 1e9, "right": 1e9}
    for s in np.linspace(0, 1, n):
        q = qa + (qb - qa) * s
        kin.set_state(list(q) + list(grips))
        for a in ARMS:
            c = kin.clearance(a)
            table[a] = min(table[a], c.get("table_mm", 1e9))
            gap = min(gap, c.get("other_arm_mm", 1e9))
    return {"arms_gap_mm": round(gap, 1), "table_mm": {a: round(v, 1) for a, v in table.items()}}


def compile_plan(plan: dict, kin: Any, q14: Sequence[float], grips: Sequence[float] = (0.02, 0.02),
                 force: bool = False) -> dict:
    """两份步骤表 → 段列表。q14：起点（左 7 + 右 7）。不连机器人，可离线跑。"""
    poses = X.load_poses()
    q14 = np.asarray(q14, float)
    start = {"left": q14[:7], "right": q14[7:14]}
    kin.set_state(list(q14) + list(grips))
    items, errs = {}, []
    for a in ARMS:
        steps = plan.get(a) or []
        if not isinstance(steps, list):
            return {"ok": False, "reason": f"{a} 必须是步骤列表"}
        o = "right" if a == "left" else "left"
        kin.set_state(list(q14) + list(grips))
        items[a], e = _expand(a, steps, start[a], kin, poses, start[o])
        errs += e
    if errs:
        return {"ok": False, "reason": "；".join(errs)}
    ph = {a: _phases(items[a]) for a in ARMS}
    syncs = {a: [it[1] for it in items[a] if it[0] == "sync"] for a in ARMS}
    if syncs["left"] != syncs["right"]:
        return {"ok": False, "reason": f"两只手的 sync 标签必须同名同序：left {syncs['left']} / right {syncs['right']}"}

    segs, cur = [], {a: start[a].copy() for a in ARMS}
    warnings = []
    for pi in range(len(ph["left"])):
        qa, qb = list(ph["left"][pi]), list(ph["right"][pi])
        while qa or qb:
            ha, hb = (qa[0] if qa else None), (qb[0] if qb else None)
            ga, gb = bool(ha and ha[0] == "grip"), bool(hb and hb[0] == "grip")
            if ga != gb and (ha if gb else hb) is not None:
                # 一只手动夹爪、另一只手运动：同一段里并发，夹爪那只手原地保持
                ga_arm, mv_arm = ("left", "right") if ga else ("right", "left")
                gq, mq = (qa, qb) if ga else (qb, qa)
                h = gq.pop(0)
                _, tq, sp, gd, idx = mq.pop(0)
                cur[mv_arm] = tq
                segs.append({"type": "motion", "steps": {mv_arm: idx}, "speed": sp, "guard": gd,
                             "guard_arms": [mv_arm] if gd else [],
                             "grips": {ga_arm: {"action": h[1], "value": h[2], "min": h[3], "step": h[4]}},
                             "q14": np.concatenate([cur["left"], cur["right"]])})
                continue
            if ga or gb:
                g = {}
                for a, h, q in (("left", ha, qa), ("right", hb, qb)):
                    if h and h[0] == "grip":
                        g[a] = {"action": h[1], "value": h[2], "min": h[3], "step": h[4]}
                        q.pop(0)
                segs.append({"type": "grip", "grip": g})
                continue
            seg = {"type": "motion", "steps": {}, "guard_arms": []}
            speeds, guard = [], None
            for a, h, q in (("left", ha, qa), ("right", hb, qb)):
                if h:
                    _, tq, sp, gd, idx = q.pop(0)
                    cur[a] = tq
                    seg["steps"][a] = idx
                    speeds.append(sp)
                    if gd:
                        guard = gd
                        seg["guard_arms"].append(a)
            seg["speed"] = min(speeds)
            seg["guard"] = guard
            seg["q14"] = np.concatenate([cur["left"], cur["right"]])
            segs.append(seg)
    # 碰撞检查
    prev = q14.copy()
    worst_gap = 1e9
    for k, sg in enumerate(segs):
        if sg["type"] != "motion":
            continue
        c = _check_segment(kin, prev, sg["q14"], grips)
        sg["check"] = c
        worst_gap = min(worst_gap, c["arms_gap_mm"])
        if c["arms_gap_mm"] < MIN_GAP_MM:
            msg = f"第 {k + 1} 段两臂最近 {c['arms_gap_mm']} mm（<{MIN_GAP_MM:.0f}），可能相撞"
            if not force:
                return {"ok": False, "reason": msg + "：把两只手错开，或加 sync/hold 让一只手先走；确认没问题可加 --force",
                        "segments": _public(segs)}
            warnings.append(msg)
        low = [a for a, v in c["table_mm"].items() if v < 0]
        if low:
            warnings.append(f"第 {k + 1} 段 {low} 低于桌面平面（夹桌沿外的物体时正常）")
        prev = sg["q14"]
    out = {"ok": True, "segments": _public(segs), "n_segments": len(segs),
           "arms_gap_min_mm": None if worst_gap == 1e9 else round(worst_gap, 1), "_segs": segs}
    if warnings:
        out["warnings"] = warnings
    return out


def _public(segs: list) -> list:
    res = []
    for k, s in enumerate(segs):
        d = {"seg": k + 1, "type": s["type"]}
        if s["type"] == "motion":
            d.update(steps=s["steps"], speed=s["speed"], q14=X._r(s["q14"]))
            if s.get("grips"):
                d["grip_during"] = s["grips"]
            if s.get("guard"):
                d.update(guard=s["guard"], guard_arms=s["guard_arms"])
            if "check" in s:
                d["check"] = s["check"]
        else:
            d["grip"] = s["grip"]
        res.append(d)
    return res


async def _grip_one(rb: Any, arm: str, g: dict) -> dict:
    a = g["action"]
    if a == "open":
        return await X.grip_open(rb, arm)
    if a == "close":
        return await X.grip_close(rb, arm, g.get("min") or 0.0)
    if a == "set":
        return await X.grip_set(rb, arm, g["value"])
    if a == "firm":
        return await X.grip_firm(rb, arm, g["value"] if g.get("value") is not None else 0.0005)
    return await X.grip_ease(rb, arm, g["value"] if g.get("value") is not None else 0.0002)


async def run_plan(rb: Any, kin: Any, plan: dict, dry: bool = False, force: bool = False) -> dict:
    v, _, _ = await rb.joints()
    q14 = np.concatenate([X._base_q(rb, a, v[X.arm_slice(a)]) for a in ARMS])
    comp = compile_plan(plan, kin, q14, grips=(float(v[14]), float(v[15])), force=force)
    segs = comp.pop("_segs", None)
    if not comp["ok"] or dry:
        comp["dry"] = dry
        return comp
    done = {"left": -1, "right": -1}
    log = []
    for k, sg in enumerate(segs):
        if sg["type"] == "grip":
            arms = list(sg["grip"])
            res = await asyncio.gather(*(_grip_one(rb, a, sg["grip"][a]) for a in arms))
            if any(sg["grip"][a]["action"] == "close" for a in arms) and len(arms) == 2:
                st = X._load_state(rb)   # 两个 grip_close 并发写状态文件可能互相覆盖，补存接触点
                for a, r in zip(arms, res):
                    if r.get("contact_m") is not None:
                        st.setdefault("contact", {})[a] = r["contact_m"]
                X._save_state(rb, st)
            rec = {"seg": k + 1, "type": "grip", **{a: r for a, r in zip(arms, res)}}
            log.append(rec)
            bad = [a for a, r in zip(arms, res) if not r.get("ok")]
            for a in arms:
                if a not in bad:
                    done[a] = sg["grip"][a]["step"]
            if bad:
                return {"ok": False, "reason": f"第 {k + 1} 段夹爪失败：" + "；".join(
                    f"{a}: {dict(zip(arms, res))[a].get('reason') or dict(zip(arms, res))[a].get('warning')}" for a in bad),
                        "done_steps": done, "log": log, "plan": comp}
            continue
        mv = X.move_both(rb, [sg["q14"]], speed=sg["speed"], guard=sg.get("guard"), kin=kin,
                         guard_arms=sg.get("guard_arms") or None)
        gr = sg.get("grips") or {}
        if gr:
            r, *gres = await asyncio.gather(mv, *(_grip_one(rb, a, g) for a, g in gr.items()))
        else:
            r, gres = await mv, []
        gbad = [a for a, x in zip(gr, gres) if not x.get("ok")]
        for a, x in zip(gr, gres):
            if x.get("ok"):
                done[a] = gr[a]["step"]
        st = (r.get("stages") or [{}])[-1]
        log.append({"seg": k + 1, "type": "motion", "steps": sg["steps"], "ok": r["ok"],
                    "duration_s": st.get("duration_s"), "max_track": st.get("max_track"),
                    "ee": {a: st.get(a, {}).get("ee") for a in ARMS},
                    "joint_err": {a: st.get(a, {}).get("joint_err") for a in ARMS}})
        if gr:
            log[-1]["grip_during"] = {a: x for a, x in zip(gr, gres)}
        if not r["ok"] or gbad:
            why = r.get("reason") if not r["ok"] else "；".join(
                f"{a} 夹爪：{dict(zip(gr, gres))[a].get('reason') or dict(zip(gr, gres))[a].get('warning')}" for a in gbad)
            return {"ok": False, "reason": f"第 {k + 1} 段：{why}", "stopped": r.get("stopped"),
                    "done_steps": done, "log": log, "plan": comp}
        for a, idx in sg["steps"].items():
            done[a] = idx
    return {"ok": True, "done_steps": done, "log": log, "n_segments": len(segs),
            "arms_gap_min_mm": comp.get("arms_gap_min_mm"), **({"warnings": comp["warnings"]} if comp.get("warnings") else {})}
