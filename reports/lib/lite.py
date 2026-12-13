#!/usr/bin/env python3
"""Prime Lite 命令行入口：一条命令完成一个动作，最后输出一行 JSON。Agent 用 `reports/lib/lite <子命令>` 调用。

    lite status                                   紧凑状态
    lite snap head arm:right [--crop arm:right=200,120,240,180]   取图（arm:X = 该臂自己的腕相机）
    lite px 707,515 662,628 [--plane 0.414]       像素 → world_root（测不到深度时按平面求交）
    lite power on|off [--force]                   上电（resume_motors/arm）/ 收工（gentle_stop）
    lite route left raise|lower|mid,high          走 poses.json 里已验证的路径
    lite move right '[.55,1.12,.17,1.08,.18,.06,0]' ['[...]'] [--speed .15] [--guard held]
    lite offset right 0 0 0.02 [--guard held]     保持姿态平移指尖（m）
    lite grip right open|close|firm|ease|set [值] [--min 0.012]
    双臂同步（双手端持）：
    lite move both '[左7 + 右7 共 14 个]' ['[...]'] [--speed .12] [--guard held]   两臂一条轨迹同时动
    lite offset both 0 0 0.03 [--guard held]      两只指尖一起平移同一个量，两手间距不变
    lite grip both close|open|set|firm|ease [值]  两只夹爪同时动作
    lite offset2 dxL,dyL,dzL dxR,dyR,dzR [--guard held]   两手各平移各的量，同一条轨迹（对夹/拉开/一动一保持）
    lite turn both --axis 1,0,0 --deg 10 [--pivot x,y,z] [--guard held]   两手像握同一刚体一样绕轴转（调平/倾倒/翻转）
    离线双臂：
    lite ik2 xL yL zL xR yR zR [--approach-l ..] [--approach-r ..] [--axis-l ..] [--axis-r ..] [--live]
                                                  两臂一起解 IK，给出可直接用于 move both 的 14 个数和两臂净空
    lite mirror right '[q7]'                      镜像出另一只臂的关节角（及两边指尖）
    lite dual plan.json|- [--dry] [--force] [--offline]
                                                  左右两份独立的单臂步骤表合成同步时间线同时执行（格式见 lite_dual.py）；
                                                  --dry 只编译预演（连机器人取起点），--offline 用 plan 里的 start 离线预演
    lite stop | lite hold
    离线（不连机器人）：
    lite fk left '[...]'                          正解
    lite ik left 0.086 -0.397 0.535 [--approach 0,-0.7,-0.7] [--axis 1,0,0] [--live]
    lite sweep left --to '[...]' [--from '[...]'] [--cyl x,y,r,ztop ...] [--live]
    lite crop 图片 x,y,w,h [--up 2]

公共参数：--task 名称（输出目录 reports/runs/<日期>-<名称>/，默认取 LITE_TASK）；
运动和夹爪命令可加 --after head,arm:right，动作完成后顺手取图。
退出码：0 成功；2 动作没完成（读 reason）；1 用法或连接错误。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

ONLINE = {"status", "snap", "px", "power", "route", "move", "offset", "offset2", "turn", "grip", "stop", "hold", "dual"}


def _vec(s: str, n: int | None = None) -> list[float]:
    s = s.strip()
    v = json.loads(s) if s.startswith("[") else [float(x) for x in s.split(",")]
    if n is not None and len(v) != n:
        raise SystemExit(f"需要 {n} 个数：{s}")
    return [float(x) for x in v]


def _kin():
    try:
        from lite_kin import Kin
        return Kin()
    except ImportError as e:  # 没 source rosenv.sh 时没有 pinocchio
        print(f"# 提示：无法加载运动学（{e}），末端误差不计算；请用 reports/lib/lite 包装脚本运行", file=sys.stderr)
        return None


def _default_state():
    from lite_exec import load_poses
    P = load_poses()
    return P["left"]["poses"]["home"]["q"] + P["right"]["poses"]["home"]["q"] + [0.0237, 0.0237]


async def _after(rb, spec: str | None, out: dict) -> None:
    if spec:
        from lite_vision import snap
        out["images"] = await snap(rb, [c.strip() for c in spec.split(",") if c.strip()], max_width=640)


async def online(a: argparse.Namespace) -> dict:
    from lite_mcp import connect
    import lite_exec as X
    import lite_vision as V

    async with connect(task=a.task) as rb:
        c = a.cmd
        if c == "status":
            out = await rb.snapshot()
        elif c == "snap":
            crops = {}
            for s in a.crop or []:
                k, _, box = s.partition("=")
                crops[k] = tuple(int(x) for x in box.split(","))
            out = {"images": await V.snap(rb, a.cams or ["head"], max_width=a.width, crops=crops)}
        elif c == "px":
            pts = [tuple(int(float(x)) for x in p.split(",")) for p in a.points]
            if a.width and a.width != V.W0:
                pts = [tuple(int(round(x)) for x in V.scale_uv(u, v, a.width)) for u, v in pts]
            out = {"points": await V.pixel_world(rb, pts, plane_z=a.plane)}
        elif c == "power":
            out = await (X.power_on(rb) if a.what == "on" else X.power_off(rb, force=a.force))
        elif c == "route":
            out = await X.route(rb, a.arm, a.spec, speed=a.speed, kin=_kin(), force=a.force)
        elif c == "move" and a.arm == "both":
            out = await X.move_both(rb, [_vec(t, 14) for t in a.targets], speed=a.speed,
                                    guard=a.guard, kin=_kin())
        elif c == "move":
            out = await X.move_arm(rb, a.arm, [_vec(t, 7) for t in a.targets], speed=a.speed,
                                   guard=a.guard, kin=_kin())
        elif c == "offset":
            k = _kin()
            if k is None:
                return {"ok": False, "reason": "offset 需要运动学，请用 reports/lib/lite 包装脚本（会 source rosenv.sh）"}
            if a.arm == "both":
                out = await X.offset_both(rb, k, [a.dx, a.dy, a.dz], speed=a.speed, guard=a.guard)
            else:
                out = await X.offset_move(rb, k, a.arm, [a.dx, a.dy, a.dz], speed=a.speed, guard=a.guard)
        elif c == "dual":
            import lite_dual as D
            k = _kin()
            if k is None:
                return {"ok": False, "reason": "dual 需要运动学，请用 reports/lib/lite 包装脚本"}
            out = await D.run_plan(rb, k, _load_plan(a.plan), dry=a.dry, force=a.force)
        elif c in ("offset2", "turn"):
            k = _kin()
            if k is None:
                return {"ok": False, "reason": f"{c} 需要运动学，请用 reports/lib/lite 包装脚本（会 source rosenv.sh）"}
            if c == "offset2":
                out = await X.offset_pair(rb, k, _vec(a.dl, 3), _vec(a.dr, 3), speed=a.speed, guard=a.guard)
            else:
                out = await X.turn_pair(rb, k, _vec(a.axis, 3), a.deg, pivot=_vec(a.pivot, 3) if a.pivot else None,
                                        speed=a.speed, guard=a.guard)
        elif c == "grip" and a.arm == "both":
            if a.action == "set" and a.value is None:
                return {"ok": False, "reason": "grip set 需要开度值（每指米）"}
            fn, args = {"open": (X.grip_open, ()), "close": (X.grip_close, (a.min,)),
                        "set": (X.grip_set, (a.value,)),
                        "firm": (X.grip_firm, (a.value if a.value is not None else 0.0005,)),
                        "ease": (X.grip_ease, (a.value if a.value is not None else 0.0002,))}[a.action]
            out = await X.grip_both(rb, fn, *args)
        elif c == "grip":
            f = {"open": lambda: X.grip_open(rb, a.arm),
                 "close": lambda: X.grip_close(rb, a.arm, a.min),
                 "firm": lambda: X.grip_firm(rb, a.arm, a.value if a.value is not None else 0.0005),
                 "ease": lambda: X.grip_ease(rb, a.arm, a.value if a.value is not None else 0.0002),
                 "set": lambda: X.grip_set(rb, a.arm, a.value)}[a.action]
            if a.action == "set" and a.value is None:
                return {"ok": False, "reason": "grip set 需要开度值（每指米）"}
            out = await f()
        elif c in ("stop", "hold"):
            out = await rb.call(c, check=False)
            out = {"ok": out.get("ok", True), "reply": str(out)[:300]}
        await _after(rb, getattr(a, "after", None), out)
        out.setdefault("run_dir", str(rb.out))
        return out


def offline(a: argparse.Namespace) -> dict:
    if a.cmd == "crop":
        from lite_vision import crop
        return {"ok": True, "image": crop(a.image, tuple(int(x) for x in a.box.split(",")), upscale=a.up)}
    from lite_kin import Kin, Scene
    k = Kin()
    if getattr(a, "live", False):
        v = asyncio.run(_live_joints(a.task))
    else:
        v = _default_state()
    k.set_state(v)
    if a.cmd == "fk":
        return {"ok": True, **k.report(a.arm, _vec(a.q, 7))}
    if a.cmd == "ik":
        r = k.ik(a.arm, [a.x, a.y, a.z], approach=_vec(a.approach, 3) if a.approach else None,
                 fingers_axis=_vec(a.axis, 3) if a.axis else None, tool_offset=a.tool_offset,
                 keep_state=True)
        r["clearance"] = k.clearance(a.arm, Scene())
        r["sweep_from_current"] = k.sweep(a.arm, np.asarray(v)[0:7] if a.arm == "left" else np.asarray(v)[7:14], r["q"], n=21)
        return {"ok": True, **r}
    if a.cmd == "ik2":
        sols, q14 = {}, []
        for arm, pos, app, ax in (("left", a.left, a.approach_l, a.axis_l), ("right", a.right, a.approach_r, a.axis_r)):
            r = k.ik(arm, pos, approach=_vec(app, 3) if app else None, fingers_axis=_vec(ax, 3) if ax else None,
                     keep_state=True)
            sols[arm] = r
            q14 += r["q"]
        k.set_state(q14 + [0.02, 0.02])
        cl = k.clearance("left")
        worst = max(max(r["pos_err_mm"], r.get("approach_err_deg", 0), r.get("axis_err_deg", 0)) for r in sols.values())
        hint = "两臂相距不足 3 cm，可能相撞：把两个目标点左右拉开" if cl.get("other_arm_mm", 99) < 30 else ""
        return {"ok": True, "q14": [round(x, 4) for x in q14], "left": sols["left"], "right": sols["right"],
                "arms_gap_mm": cl.get("other_arm_mm"), "worst_err": worst, **({"warning": hint} if hint else {})}
    if a.cmd == "mirror":
        from lite_exec import mirror_q
        q = _vec(a.q, 7)
        mq = mirror_q(q)
        o = "right" if a.arm == "left" else "left"
        rd = lambda x: np.round(np.asarray(x, float), 4).tolist()
        return {"ok": True, "arm": o, "q": mq, "tip_from": rd(k.tip(a.arm, q).translation), "tip_mirrored": rd(k.tip(o, mq).translation)}
    if a.cmd == "sweep":
        cyl = [tuple(_vec(c, 4)) for c in a.cyl or []]
        q0 = _vec(a.frm, 7) if a.frm else k.arm_q(a.arm).tolist()
        return {"ok": True, **k.sweep(a.arm, q0, _vec(a.to, 7), n=a.n, scene=Scene(cylinders=cyl))}
    raise SystemExit(f"未知命令 {a.cmd}")


async def _live_joints(task):
    from lite_mcp import connect
    async with connect(task=task) as rb:
        v, _, _ = await rb.joints()
        return v.tolist()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lite", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--task", default=os.environ.get("LITE_TASK"))
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("status")
    s = sp.add_parser("snap"); s.add_argument("cams", nargs="*"); s.add_argument("--width", type=int, default=640)
    s.add_argument("--crop", action="append", help="相机=x,y,w,h（返回图像素）")
    s = sp.add_parser("px"); s.add_argument("points", nargs="+"); s.add_argument("--plane", type=float)
    s.add_argument("--width", type=int, default=1280, help="像素取自多宽的图（默认原图 1280）")
    s = sp.add_parser("power"); s.add_argument("what", choices=["on", "off"]); s.add_argument("--force", action="store_true")
    for name in ("route", "move", "offset", "grip"):
        s = sp.add_parser(name)
        s.add_argument("arm", choices=["left", "right"] if name == "route" else ["left", "right", "both"])
        s.add_argument("--after", help="动作后取图，例如 head,arm:right")
        if name == "route":
            s.add_argument("spec"); s.add_argument("--speed", type=float, default=0.35); s.add_argument("--force", action="store_true")
        elif name == "move":
            s.add_argument("targets", nargs="+"); s.add_argument("--speed", type=float, default=0.3,
                                                                 help="空中移动 0.3–0.4；对准/接触/持物 0.1–0.15")
            s.add_argument("--guard", choices=["held", "effort"])
        elif name == "offset":
            for k in ("dx", "dy", "dz"):
                s.add_argument(k, type=float)
            s.add_argument("--speed", type=float, default=0.12); s.add_argument("--guard", choices=["held", "effort"])
        else:
            s.add_argument("action", choices=["open", "close", "firm", "ease", "set"])
            s.add_argument("value", nargs="?", type=float)
            s.add_argument("--min", type=float, default=0.0, help="close 的 min_opening_m（每指米）")
    s = sp.add_parser("offset2"); s.add_argument("dl", help="左手 dx,dy,dz"); s.add_argument("dr", help="右手 dx,dy,dz")
    s.add_argument("--speed", type=float, default=0.12); s.add_argument("--guard", choices=["held", "effort"])
    s.add_argument("--after", help="动作后取图，例如 head,arm:right")
    s = sp.add_parser("turn"); s.add_argument("arm", choices=["both"])
    s.add_argument("--axis", required=True, help="转轴 x,y,z（world_root）"); s.add_argument("--deg", type=float, required=True)
    s.add_argument("--pivot", help="转动中心 x,y,z，默认两指尖中点")
    s.add_argument("--speed", type=float, default=0.1); s.add_argument("--guard", choices=["held", "effort"])
    s.add_argument("--after", help="动作后取图，例如 head,arm:right")
    s = sp.add_parser("dual"); s.add_argument("plan", help="计划 JSON 文件路径、JSON 字符串，或 - 从 stdin 读")
    s.add_argument("--dry", action="store_true"); s.add_argument("--offline", action="store_true")
    s.add_argument("--force", action="store_true", help="两臂距离 <30 mm 也执行")
    s.add_argument("--after", help="全部完成后取图，例如 head,arm:left,arm:right")
    sp.add_parser("stop"); sp.add_parser("hold")
    s = sp.add_parser("fk"); s.add_argument("arm", choices=["left", "right"]); s.add_argument("q"); s.add_argument("--live", action="store_true")
    s = sp.add_parser("ik"); s.add_argument("arm", choices=["left", "right"])
    for k in ("x", "y", "z"):
        s.add_argument(k, type=float)
    s.add_argument("--approach"); s.add_argument("--axis"); s.add_argument("--tool-offset", type=float, default=0.0)
    s.add_argument("--live", action="store_true")
    s = sp.add_parser("sweep"); s.add_argument("arm", choices=["left", "right"]); s.add_argument("--to", required=True)
    s.add_argument("--from", dest="frm"); s.add_argument("--cyl", action="append"); s.add_argument("--n", type=int, default=31)
    s.add_argument("--live", action="store_true")
    s = sp.add_parser("ik2")
    s.add_argument("left", nargs=3, type=float, metavar=("xL", "yL", "zL"))
    s.add_argument("right", nargs=3, type=float, metavar=("xR", "yR", "zR"))
    for side in ("l", "r"):
        s.add_argument(f"--approach-{side}"); s.add_argument(f"--axis-{side}")
    s.add_argument("--live", action="store_true")
    s = sp.add_parser("mirror"); s.add_argument("arm", choices=["left", "right"]); s.add_argument("q")
    s = sp.add_parser("crop"); s.add_argument("image"); s.add_argument("box"); s.add_argument("--up", type=float, default=2.0)
    # 让 "-0.02,0,0" 这类负号开头的向量当作参数而不是选项（offset2、ik2 --approach-l 等）
    import re
    neg = re.compile(r'^-\.?\d[\d.eE+\-]*(,[\-+]?[\d.eE+\-]+)*$')
    for sub in [p, *sp.choices.values()]:
        sub._negative_number_matcher = neg
    return p


def _load_plan(src: str) -> dict:
    text = sys.stdin.read() if src == "-" else (pathlib.Path(src).read_text() if pathlib.Path(src).exists() else src)
    return json.loads(text)


def _dual_offline(a) -> dict:
    import lite_dual as D
    from lite_exec import load_poses
    k = _kin()
    if k is None:
        return {"ok": False, "reason": "dual 需要运动学，请用 reports/lib/lite 包装脚本"}
    plan = _load_plan(a.plan)
    P = load_poses()
    st = plan.get("start") or {"left": "home", "right": "home"}
    q14 = []
    for arm in ("left", "right"):
        v = st.get(arm, "home")
        q14 += P[arm]["poses"][v]["q"] if isinstance(v, str) else list(v)
    out = D.compile_plan(plan, k, q14, force=a.force)
    out.pop("_segs", None)
    out["offline"] = True
    return out


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    try:
        if a.cmd == "dual" and a.offline:
            out = _dual_offline(a)
        else:
            out = asyncio.run(online(a)) if a.cmd in ONLINE else offline(a)
    except (OSError, ConnectionError, BaseExceptionGroup) as e:
        out = {"ok": False, "reason": f"连接 MCP 失败：{e}（先 ss -ltn | grep 8765；服务不在就告诉用户，不要自己启动）"}
        print(json.dumps(out, ensure_ascii=False, default=str))
        return 1
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0 if out.get("ok", True) else 2


if __name__ == "__main__":
    sys.exit(main())
