"""Prime Lite MCP 客户端（全项目只用这一份）。

提炼自 tube_read.py / eggplant_read.py / place19/run.py / straw/run.py / grip.py 里各自重写的连接与解包代码。

用法::

    import asyncio
    from lite_mcp import connect
    async def main():
        async with connect(task="uncap") as rb:
            st = await rb.snapshot()
    asyncio.run(main())

约定：
- token 只从 ~/.config/lite-mcp/robot.token 读，不打印。
- 所有返回都解包成 dict。工具返回 ok=false 时抛 ToolError（check=False 时直接返回 dict）。
- 返回里的图片自动存到本次运行目录（reports/runs/<日期>-<task>/），路径放在 data["_images"]。
- 除 get_* 和 capabilities 以外的调用都追加写入运行目录的 calls.jsonl，方便事后打包复盘。
"""
from __future__ import annotations

import base64
import contextlib
import datetime as _dt
import json
import os
import pathlib
import time
from typing import Any

import numpy as np

# 本机有 Clash 代理变量。连 127.0.0.1 时必须绕开（AGENTS.md 第 5 节）。
for _k in ("ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)
_np = os.environ.get("NO_PROXY", "")
for _h in ("127.0.0.1", "localhost"):
    if _h not in _np.split(","):
        _np = f"{_np},{_h}".strip(",")
os.environ["NO_PROXY"] = os.environ["no_proxy"] = _np

URL = os.environ.get("LITE_MCP_URL", "http://127.0.0.1:8765/mcp")
TOKEN_FILE = pathlib.Path.home() / ".config/lite-mcp/robot.token"
HACKSON = pathlib.Path(__file__).resolve().parents[2]
RUNS = HACKSON / "reports" / "runs"

ARMS = ("left", "right")
SUFFIX = ("shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow_pitch",
          "wrist_yaw", "wrist_roll", "wrist_pitch")
# capabilities 的 joint_names 顺序（12-12 实测），连接后会再从 capabilities 刷新一次
JOINTS = [f"{a}_{s}" for a in ARMS for s in SUFFIX] + ["left_gripper", "right_gripper"]
# 实测：MCP 的 wrist_left 拍的是右臂，wrist_right 拍的是左臂（茄子 #174、拧盖 22:12 两次确认）
WRIST_CAM = {"left": "wrist_right", "right": "wrist_left"}


def arm_slice(arm: str) -> slice:
    """16 维关节向量里某只臂 7 个关节的位置。"""
    return slice(0, 7) if arm == "left" else slice(7, 14)


def other(arm: str) -> str:
    return "right" if arm == "left" else "left"


class ToolError(RuntimeError):
    def __init__(self, name: str, data: Any):
        self.name, self.data = name, data
        reason = data.get("reason") if isinstance(data, dict) else None
        super().__init__(f"{name}: {reason or str(data)[:400]}")


def unwrap(res: Any) -> Any:
    """把 MCP 返回统一成 dict（兼容 structuredContent、text JSON 和 {"result":[json]} 三种形态）。"""
    data = res.structuredContent
    if data is None:
        raw = "".join(getattr(c, "text", "") or "" for c in res.content)
        try:
            data = json.loads(raw)
        except ValueError:
            data = {"text": raw}
    if isinstance(data, dict) and isinstance(data.get("result"), list) and data["result"]:
        first = data["result"][0]
        if isinstance(first, str):
            try:
                data = json.loads(first)
            except ValueError:
                pass
    return data


def run_dir(task: str | None = None) -> pathlib.Path:
    """本次任务的输出目录：reports/runs/<YYYYmmdd>-<task>/。task 默认取环境变量 LITE_TASK，再缺省为 scratch。"""
    task = task or os.environ.get("LITE_TASK") or "scratch"
    d = RUNS / f"{_dt.datetime.now():%Y%m%d}-{task}"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Robot:
    """一条 MCP 会话。只封装调用与解包，运动逻辑在 lite_exec。"""

    def __init__(self, session: Any, out: pathlib.Path):
        self.s = session
        self.out = out
        self.joint_names = list(JOINTS)
        self.caps: dict = {}
        self._seq = len(list(out.glob("*.jpg")))

    # ---- 基础调用 ----
    async def call(self, name: str, check: bool = True, **args: Any) -> dict:
        t0 = time.time()
        res = await self.s.call_tool(name, args)
        data = unwrap(res)
        if not isinstance(data, dict):
            data = {"value": data}
        imgs = self._save_images(name, args, res, data)
        if imgs:
            data["_images"] = imgs
        ok = (not res.isError) and data.get("ok", True) is not False
        if not name.startswith("get_") and name != "capabilities":
            self._log({"t": t0, "tool": name, "args": args, "ok": ok,
                       "reply": _short(data), "dt": round(time.time() - t0, 3)})
        if check and not ok:
            raise ToolError(name, data)
        return data

    def _save_images(self, name: str, args: dict, res: Any, data: dict) -> list[str]:
        paths = []
        cams: list[str] = []
        if name == "get_camera_image":
            meta = data.get("images") if isinstance(data.get("images"), list) else []
            cams = [m.get("camera", "cam") for m in meta if isinstance(m, dict)]
            if not cams:
                cam = args.get("camera", "head")
                cams = ["head", "wrist_left", "wrist_right"] if cam == "all" else [cam]
        for c in res.content:
            if getattr(c, "type", "") != "image":
                continue
            self._seq += 1
            label = cams.pop(0) if cams else name.replace("get_", "")
            p = self.out / f"{self._seq:03d}_{_dt.datetime.now():%H%M%S}_{label}.jpg"
            p.write_bytes(base64.b64decode(c.data))
            paths.append(str(p))
        return paths

    def _log(self, rec: dict) -> None:
        with open(self.out / "calls.jsonl", "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    # ---- 常用读数 ----
    async def refresh_caps(self) -> dict:
        self.caps = await self.call("capabilities")
        names = self.caps.get("joint_names")
        if names and len(names) >= 14:
            self.joint_names = list(names)
        return self.caps

    async def joints(self) -> tuple[np.ndarray, float, dict]:
        """返回 (16 维位置，按 joint_names 顺序；age_s；原始 dict)。"""
        j = await self.call("get_joint_state")
        v = np.array([j["joints"][n]["position"] for n in self.joint_names[:16]], float)
        return v, float(j.get("age_s") or 0.0), j

    async def status(self) -> dict:
        return (await self.call("get_status"))["status"]

    async def ee(self) -> dict:
        """{arm: np.array(xyz)} world_root。"""
        e = await self.call("get_ee_state")
        return {a: np.array(e["arms"][a]["position"]) for a in ARMS}

    async def gripper(self) -> dict:
        return await self.call("get_gripper_state")

    async def snapshot(self) -> dict:
        """一次取回选路需要的紧凑状态（替代每次手写的 read/now/status 片段）。"""
        st = await self.status()
        v, age, _ = await self.joints()
        g = await self.gripper()
        ds = st.get("downstream", {})
        return {
            "armed": st.get("armed"), "stopped": st.get("stopped"),
            "move_state": ds.get("state"), "authorized": ds.get("authorized"),
            "should_hold": ds.get("should_hold"), "saturated": ds.get("saturated_joints"),
            "plan": bool(st.get("plan")), "joint_age_s": round(age, 3),
            "joints": {a: np.round(v[arm_slice(a)], 4).tolist() for a in ARMS},
            "ee": {a: np.round(st["current_pose"][a]["position"], 4).tolist()
                   for a in ARMS if st.get("current_pose")},
            "gripper": {a: {"opening_m": round(g["grippers"][a]["opening_m"], 5),
                            "phase": g["command"][a]["phase"],
                            "contact_m": g["command"][a]["contact_m"],
                            "held": g["command"][a]["held"],
                            "aborted": g["command"][a]["aborted"]} for a in ARMS},
        }


def _short(d: Any, n: int = 600) -> Any:
    s = json.dumps(d, ensure_ascii=False, default=str)
    return d if len(s) <= n else s[:n] + "…"


def _probe(url: str, timeout: float = 1.5) -> None:
    """先探端口，服务没开时给出一行清楚的错误，而不是 httpx 的异常组。"""
    import socket
    from urllib.parse import urlparse

    u = urlparse(url)
    try:
        socket.create_connection((u.hostname, u.port or 80), timeout=timeout).close()
    except OSError as e:
        raise ConnectionError(f"{u.hostname}:{u.port} 没有监听（{e.strerror or e}）") from None


@contextlib.asynccontextmanager
async def connect(task: str | None = None, url: str = URL):
    """打开一条 MCP 会话，yield Robot。"""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    _probe(url)
    token = TOKEN_FILE.read_text().strip()
    async with streamablehttp_client(url, headers={"Authorization": "Bearer " + token}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            rb = Robot(s, run_dir(task))
            await rb.refresh_caps()
            yield rb
