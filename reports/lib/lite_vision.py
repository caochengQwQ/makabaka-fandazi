"""头相机像素 → world_root 坐标、透明物体的桌面射线求交、取图与裁剪。

提炼自 place19/depth.py、eggplant_depth.py（像素→世界）、codex-tube/check.py（射线与平面求交），
以及 Codex JS 里反复重写的 see/crop/snap。

**精度**：头相机外参是名义值，从没标定过（AGENTS.md §4）。水平方向按 ±5 cm、高度按 ±3–4 cm 估计。
只用来选臂、定大致目标；最后 2 cm 用腕图闭环。eggplant_align.py 用 ICP 估出过 4–6 cm 的偏移，
如果重新估过，可以设环境变量 LITE_HEAD_OFFSET="dx,dy,dz"（米），它会加到每个世界坐标上。
"""
from __future__ import annotations

import math
import os
import pathlib
from typing import Any, Iterable

import numpy as np

# 1280×720 彩色图内参（codex-tube/check.py）
FX = FY = 907.0
CX, CY = 653.6, 375.5
W0, H0 = 1280, 720
# 名义外参：光心在 world_root (0, -0.108275, 1.010)，朝 -y（机器人前方）向下俯 45°
CAM_O = np.array([0.0, -0.108275, 1.010])
_S = 1 / math.sqrt(2)
# 列向量依次是相机光学系 x（右）、y（下）、z（前）在世界系中的方向
CAM_R = np.array([[-1.0, 0.0, 0.0],
                  [0.0, _S, -_S],
                  [0.0, -_S, -_S]])
# 12-12 现场实测的平面高度（world_root，m），透明物体求交时用
TABLE_Z = 0.414
RACK_TOP_Z = 0.50


def head_offset() -> np.ndarray:
    s = os.environ.get("LITE_HEAD_OFFSET")
    return np.array([float(x) for x in s.split(",")]) if s else np.zeros(3)


def scale_uv(u: float, v: float, width: int) -> tuple[float, float]:
    """把缩小图（例如 max_width=640）上的像素换回 1280×720 原图坐标。"""
    k = W0 / float(width)
    return u * k, v * k


def cam_to_world(p: Iterable[float]) -> np.ndarray:
    """相机光学系的点（x 右、y 下、z 前，单位 m）→ world_root。与老脚本里写死的公式完全等价。"""
    return CAM_O + CAM_R @ np.asarray(p, float) + head_offset()


def pixel_ray(u: float, v: float) -> tuple[np.ndarray, np.ndarray]:
    """像素对应的视线：返回 (起点, 单位方向)，都在 world_root 里。"""
    d = CAM_R @ np.array([(u - CX) / FX, (v - CY) / FY, 1.0])
    return CAM_O + head_offset(), d / np.linalg.norm(d)


def ray_plane(u: float, v: float, z: float = TABLE_Z) -> np.ndarray:
    """视线与水平面 z 的交点。用于玻璃、透明、黑色等测不到深度的物体：
    取它在桌面（或架面）上的接触点像素，用已知平面高度反推位置。"""
    o, d = pixel_ray(u, v)
    return o + d * ((z - o[2]) / d[2])


def depth_to_world(u: float, v: float, depth: float) -> np.ndarray:
    """已知光轴深度（米）时，用内参反投影得到世界坐标。"""
    return cam_to_world([(u - CX) / FX * depth, (v - CY) / FY * depth, depth])


async def pixel_world(rb: Any, pts: Iterable[tuple[int, int]], window_px: int = 5,
                      search_radius_px: int = 4, plane_z: float | None = None) -> list[dict]:
    """批量测像素的世界坐标。

    先用 get_point_at_pixel 测深度。测不到时，如果给了 plane_z，就退回到视线与该平面求交，
    并标记 source="plane"。spread_mm 大说明窗口跨了物体边缘，读数不可靠。
    """
    from lite_mcp import ToolError

    out = []
    for u, v in pts:
        rec: dict = {"u": int(u), "v": int(v)}
        try:
            r = await rb.call("get_point_at_pixel", u=int(u), v=int(v), window_px=window_px,
                              search_radius_px=search_radius_px, inline_preview=False)
            p = r["point"]
            w = cam_to_world([p["x"], p["y"], p["z"]])
            rec.update(xyz=np.round(w, 4).tolist(), depth=round(p["z"], 4),
                       spread_mm=round(1000 * float(p.get("spread_m") or 0), 1), source="depth")
        except (ToolError, KeyError, TypeError) as e:
            if plane_z is not None:
                rec.update(xyz=np.round(ray_plane(u, v, plane_z), 4).tolist(), source="plane",
                           note=f"无深度，按 z={plane_z} 平面求交")
            else:
                rec.update(xyz=None, source=None, note=str(e)[:160])
        out.append(rec)
    return out


def crop(src: str | pathlib.Path, box: tuple[int, int, int, int], out: str | pathlib.Path | None = None,
         upscale: float = 1.0) -> str:
    """裁剪图片。box=(x, y, w, h)，坐标按原图像素。可选放大，便于看清指尖和孔沿。"""
    from PIL import Image

    src = pathlib.Path(src)
    x, y, w, h = box
    im = Image.open(src).crop((x, y, x + w, y + h))
    if upscale != 1.0:
        im = im.resize((int(w * upscale), int(h * upscale)))
    if out is None:
        from lite_mcp import RUNS, run_dir
        # 源图已在运行目录里就放在旁边；否则（例如老目录里的图）放到当前运行目录，不往冻结目录写
        d = src.parent if RUNS in src.resolve().parents else run_dir()
        out = d / f"{src.stem}_crop{x}_{y}_{w}x{h}.jpg"
    out = pathlib.Path(out)
    im.save(out, quality=90)
    return str(out)


async def snap(rb: Any, cams: Iterable[str] = ("head",), max_width: int = 640,
               crops: dict[str, tuple[int, int, int, int]] | None = None) -> dict[str, list[str]]:
    """取一组相机图并按需裁剪。cams 可以写 head / wrist_left / wrist_right，
    也可以写 arm:left / arm:right，表示“该臂自己的腕相机”（自动套用实测的左右反向映射）。

    crops 的坐标按**返回图**的像素（max_width 缩放后）。返回 {相机名: [原图, 裁剪图…]}。
    """
    from lite_mcp import WRIST_CAM

    res: dict[str, list[str]] = {}
    for c in cams:
        cam = WRIST_CAM[c.split(":", 1)[1]] if c.startswith("arm:") else c
        r = await rb.call("get_camera_image", camera=cam, max_width=max_width)
        paths = list(r.get("_images", []))
        if crops and c in crops and paths:
            paths.append(crop(paths[0], crops[c], upscale=2.0))
        elif crops and cam in crops and paths:
            paths.append(crop(paths[0], crops[cam], upscale=2.0))
        res[c] = paths
    return res
