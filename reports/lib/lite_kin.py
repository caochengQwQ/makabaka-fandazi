"""Prime Lite 运动学：URDF 模型、IK、相对平移、净空与扫掠检查。纯离线，不连机器人。

提炼自 eggplant_ik.py（模型、test() 求解）、tube_check.py（凸包、solve()）、place19/route.py / verify.py
（桌面、障碍物、另一只臂的扫掠检查），以及 Codex JS 里的 ik / offset / check / back。

和老脚本的区别：
- import 时没有任何副作用；状态由调用方传入（通常是 Robot.joints() 的实时读数），不再从日志文件读。
- 同时支持左右臂，场景（桌面、障碍物）作为参数传入，不写死。
- 净空用的是连杆网格的凸包顶点，比实物胖，**只用来比较候选方案，不作为能不能执行的门禁**
  （见 prime-lite-field-facts §6）。

需要 ROS 环境里的 pinocchio：先 `source reports/rosenv.sh`。
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, Sequence

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull, cKDTree

from lite_mcp import ARMS, SUFFIX, arm_slice

SRC = pathlib.Path(__file__).resolve().parents[2] / "lite_hackthon_repo-main/lite_ws/src"
URDF = SRC / "lite_move_controller/lite_ik_node/config/model/lite_000_asm.urdf"
MESHES = SRC / "lite_motor_controller/lite_description/meshes"


@dataclass
class Scene:
    """桌面与障碍物（world_root，m）。默认值来自 12-12 现场（place19/route.py）。

    table_z：桌面高度；edge_y：桌子近端边缘的 y（y 比它更负才算在桌面上方）。
    cylinders：竖直圆柱障碍 (x, y, r, z_top)，从桌面一直到 z_top。
    """
    table_z: float = 0.417
    edge_y: float = -0.25
    cylinders: list[tuple[float, float, float, float]] = field(default_factory=list)


def _links(arm: str) -> list[str]:
    roll = "wrist_roll_link" if arm == "left" else "wrist_roll_motor_link"
    return [f"{arm}_{n}" for n in ("elbow_pitch_link", "wrist_yaw_motor_link", roll,
                                    "wrist_pitch_link", "gripper_finger_left_link",
                                    "gripper_finger_right_link")]


@lru_cache(maxsize=None)
def _hull(name: str) -> np.ndarray:
    f = MESHES / f"{name}_collision.stl"
    if not f.exists():
        f = MESHES / f"{name}_visual.stl"
    v = np.fromfile(f, dtype="3f,(3,3)f,u2", offset=84)["f1"].reshape(-1, 3).astype(float)
    v = np.unique(v, axis=0)
    return v[ConvexHull(v).vertices]


class Kin:
    def __init__(self):
        import pinocchio as pin

        self.pin = pin
        self.model = pin.buildModelFromUrdf(str(URDF))
        self.data = self.model.createData()
        self.q = pin.neutral(self.model)
        self.lo = self.model.lowerPositionLimit.copy()
        self.hi = self.model.upperPositionLimit.copy()
        self._fid: dict[str, int] = {}

    # ---- 状态 ----
    def jidx(self, name: str) -> int:
        return self.model.joints[self.model.getJointId(name)].idx_q

    def aidx(self, arm: str) -> list[int]:
        return [self.jidx(f"{arm}_{s}") for s in SUFFIX]

    def set_arm(self, arm: str, q7: Sequence[float]) -> None:
        self.q[self.aidx(arm)] = np.asarray(q7, float)

    def set_fingers(self, arm: str, opening_m: float) -> None:
        for n in ("_gripper", "_gripper_passive_joint"):
            try:
                self.q[self.jidx(arm + n)] = opening_m
            except Exception:
                pass

    def set_state(self, v16: Sequence[float]) -> "Kin":
        """v16：Robot.joints() 的 16 维读数（左 7、右 7、左夹爪、右夹爪）。"""
        v = np.asarray(v16, float)
        for a in ARMS:
            self.set_arm(a, v[arm_slice(a)])
        if len(v) >= 16:
            self.set_fingers("left", v[14])
            self.set_fingers("right", v[15])
        self.update()
        return self

    def arm_q(self, arm: str) -> np.ndarray:
        return self.q[self.aidx(arm)].copy()

    def update(self) -> None:
        self.pin.framesForwardKinematics(self.model, self.data, self.q)

    def frame(self, name: str):
        if name not in self._fid:
            self._fid[name] = self.model.getFrameId(name)
        return self.data.oMf[self._fid[name]]

    # ---- 正解 ----
    def tip(self, arm: str, q7: Sequence[float] | None = None):
        """夹爪指尖中点 `<arm>_gripper_tip_middle_link` 的位姿（SE3）。给 q7 时会改写模型里这只臂的关节。"""
        if q7 is not None:
            self.set_arm(arm, q7)
            self.update()
        return self.frame(f"{arm}_gripper_tip_middle_link")

    def report(self, arm: str, q7: Sequence[float] | None = None) -> dict:
        t = self.tip(arm, q7)
        return {"tip": np.round(t.translation, 4).tolist(),
                "approach": np.round(t.rotation[:, 2], 3).tolist(),   # 夹爪接近方向（tool z）
                "fingers_axis": np.round(t.rotation[:, 0], 3).tolist()}  # 两指张合方向（tool x）

    # ---- IK ----
    def ik(self, arm: str, pos: Sequence[float], *, rot: np.ndarray | None = None,
           approach: Sequence[float] | None = None, fingers_axis: Sequence[float] | None = None,
           seed: Sequence[float] | None = None, margin: float = 0.03, tool_offset: float = 0.0,
           keep_state: bool = False) -> dict:
        """求一只臂到达 pos 的关节角。

        rot：完整姿态（3×3）；approach：只约束夹爪接近方向（tool z）；fingers_axis：只约束两指张合方向
        （tool x，正反都算）；都不给就只约束位置。tool_offset：目标点在指尖前方多少米
        （tube_check 用 0.009 表示接触中心）。
        返回 {q, pos_err_mm, approach_err_deg, axis_err_deg, cost}。默认求完会恢复模型原状态。
        """
        ii = self.aidx(arm)
        lo, hi = self.lo[ii] + margin, self.hi[ii] - margin
        saved = self.q.copy()
        goal = np.asarray(pos, float)
        w = None if approach is None else np.asarray(approach, float) / np.linalg.norm(approach)
        u = None if fingers_axis is None else np.asarray(fingers_axis, float) / np.linalg.norm(fingers_axis)
        s = 1 if arm == "left" else -1
        seeds = [] if seed is None else [np.asarray(seed, float)]
        seeds += [saved[ii],
                  np.array([-.9, -1.35 * s, 0, -.55 * s, .1 * s, 0, .5 * s])]
        seeds += [np.array([-.94, -1.12 * s, y, -.93 * s, 0, 0, -.61 * s]) for y in (-1.35, 0, 1.35)]
        flips = (1, -1) if u is not None else (1,)
        best = None
        for x0 in seeds:
            x0 = np.clip(x0, lo, hi)
            for fl in flips:
                def cost(x, x0=x0, fl=fl):
                    self.q[ii] = x
                    self.update()
                    t = self.tip(arm)
                    R = t.rotation
                    r = [t.translation + tool_offset * R[:, 2] - goal]
                    if rot is not None:
                        r.append(0.12 * (R - rot).ravel())
                    if w is not None:
                        r.append(0.09 * (R[:, 2] - w))
                    if u is not None:
                        r.append(0.14 * (R[:, 0] - fl * u))
                    r.append(0.002 * (x - x0))
                    return np.concatenate(r)
                res = least_squares(cost, x0, bounds=(lo, hi), max_nfev=120)
                if best is None or res.cost < best[0].cost:
                    best = (res, fl)
        res, fl = best
        self.q[ii] = res.x
        self.update()
        t = self.tip(arm)
        R = t.rotation
        out = {
            "q": np.round(res.x, 4).tolist(),
            "pos_err_mm": round(1000 * float(np.linalg.norm(t.translation + tool_offset * R[:, 2] - goal)), 1),
            "tip": np.round(t.translation, 4).tolist(),
            "cost": float(res.cost),
        }
        if w is not None:
            out["approach_err_deg"] = round(float(np.degrees(np.arccos(np.clip(R[:, 2] @ w, -1, 1)))), 1)
        if u is not None:
            out["axis_err_deg"] = round(float(np.degrees(np.arccos(np.clip(abs(R[:, 0] @ u), -1, 1)))), 1)
        if not keep_state:
            self.q = saved
            self.update()
        return out

    def offset(self, arm: str, d: Sequence[float], q7: Sequence[float] | None = None,
               margin: float = 0.01) -> dict:
        """保持夹爪姿态不变，指尖平移 d=(dx,dy,dz)（world_root，m）。替代 JS 里的 offset/lo/lik。

        结果里的 max_dq 是关节最大变化量。小平移却出现大 max_dq，说明 IK 跳到了另一个解支，不要执行，
        应拆成更小的步。
        """
        if q7 is not None:
            self.set_arm(arm, q7)
            self.update()
        start = self.arm_q(arm)
        t = self.tip(arm)
        goal = t.translation + np.asarray(d, float)
        r = self.ik(arm, goal, rot=t.rotation.copy(), seed=start, margin=margin)
        r["max_dq"] = round(float(np.max(np.abs(np.array(r["q"]) - start))), 3)
        return r

    # ---- 净空 ----
    def shape(self, arm: str) -> np.ndarray:
        """这只臂肘部以下各连杆凸包顶点的世界坐标（按当前模型状态）。"""
        pts = []
        for n in _links(arm):
            f = self.frame(n)
            pts.append(_hull(n) @ f.rotation.T + f.translation)
        return np.vstack(pts)

    def clearance(self, arm: str, scene: Scene | None = None) -> dict:
        """当前状态下这只臂到桌面、各障碍物、另一只臂的最小距离（mm，负数表示凸包已经交叠）。"""
        scene = scene or Scene()
        p = self.shape(arm)
        out = {"table_mm": round(1000 * float(np.maximum(p[:, 2] - scene.table_z, p[:, 1] - scene.edge_y).min()), 1),
               "lowest_z": round(float(p[:, 2].min()), 4)}
        if scene.cylinders:
            out["obstacles_mm"] = [round(1000 * float(np.maximum(p[:, 2] - zt, np.linalg.norm(p[:, :2] - [x, y], axis=1) - r).min()), 1)
                                   for x, y, r, zt in scene.cylinders]
        o = self.shape("right" if arm == "left" else "left")
        out["other_arm_mm"] = round(1000 * float(cKDTree(o).query(p)[0].min()), 1)
        return out

    def sweep(self, arm: str, q_from: Sequence[float], q_to: Sequence[float], n: int = 31,
              scene: Scene | None = None) -> dict:
        """沿关节空间直线（move_joints_linear 的实际路径）采样，返回各项净空的最小值和出现位置。"""
        saved = self.q.copy()
        rows = []
        for x in np.linspace(np.asarray(q_from, float), np.asarray(q_to, float), n):
            self.set_arm(arm, x)
            self.update()
            c = self.clearance(arm, scene)
            rows.append(c)
        self.q = saved
        self.update()
        keys = ["table_mm", "other_arm_mm", "lowest_z"]
        out = {k: min(r[k] for r in rows) for k in keys}
        out["worst_at"] = {k: round(int(np.argmin([r[k] for r in rows])) / (n - 1), 2) for k in keys}
        if rows and "obstacles_mm" in rows[0]:
            out["obstacles_mm"] = [min(r["obstacles_mm"][i] for r in rows) for i in range(len(rows[0]["obstacles_mm"]))]
        return out
