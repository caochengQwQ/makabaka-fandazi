#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓 X11 屏幕/窗口的一块区域存成 PNG。只用 ctypes + libX11 + PIL，不装任何东西。

    python3 face/screenshot.py out.png                 # 整个根窗口
    python3 face/screenshot.py out.png 3840 0 1280 1280  # 根窗口的一块
    python3 face/screenshot.py out.png 0 0 1280 1280 --drawable 0xa00003   # 指定窗口
"""
import argparse
import ctypes
from ctypes import POINTER, Structure, c_char_p, c_int, c_uint, c_ulong, c_void_p

from PIL import Image

X = ctypes.CDLL("libX11.so.6")
X.XOpenDisplay.restype = c_void_p
X.XOpenDisplay.argtypes = [c_char_p]
X.XDefaultRootWindow.restype = c_ulong
X.XDefaultRootWindow.argtypes = [c_void_p]
X.XGetImage.restype = c_void_p
X.XGetImage.argtypes = [c_void_p, c_ulong, c_int, c_int, c_uint, c_uint, c_ulong, c_int]
X.XDisplayWidth.argtypes = [c_void_p, c_int]
X.XDisplayHeight.argtypes = [c_void_p, c_int]


class XImage(Structure):
    _fields_ = [("width", c_int), ("height", c_int), ("xoffset", c_int), ("format", c_int),
                ("data", POINTER(ctypes.c_ubyte)), ("byte_order", c_int),
                ("bitmap_unit", c_int), ("bitmap_bit_order", c_int), ("bitmap_pad", c_int),
                ("depth", c_int), ("bytes_per_line", c_int), ("bits_per_pixel", c_int),
                ("red_mask", c_ulong), ("green_mask", c_ulong), ("blue_mask", c_ulong),
                ("obdata", c_void_p)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("x", nargs="?", type=int)
    ap.add_argument("y", nargs="?", type=int)
    ap.add_argument("w", nargs="?", type=int)
    ap.add_argument("h", nargs="?", type=int)
    ap.add_argument("--drawable", help="窗口 id（十六进制），默认抓根窗口")
    ap.add_argument("--display", default=None)
    a = ap.parse_args()

    dpy = X.XOpenDisplay(a.display.encode() if a.display else None)
    if not dpy:
        raise SystemExit("打不开 X 显示（DISPLAY 设了吗？）")
    draw = int(a.drawable, 16) if a.drawable else X.XDefaultRootWindow(dpy)
    if a.w is None:
        a.x = a.y = 0
        a.w, a.h = X.XDisplayWidth(dpy, 0), X.XDisplayHeight(dpy, 0)

    ptr = X.XGetImage(dpy, draw, a.x, a.y, a.w, a.h, 0xFFFFFFFF, 2)  # AllPlanes, ZPixmap
    if not ptr:
        raise SystemExit("XGetImage 失败（服务器拒绝或区域越界）")
    img = XImage.from_address(ptr)
    if img.bits_per_pixel != 32:
        raise SystemExit(f"只支持 32bpp，当前 {img.bits_per_pixel}")
    raw = ctypes.string_at(img.data, img.bytes_per_line * img.height)
    mode = "BGRX" if img.red_mask == 0x00FF0000 else "RGBX"
    im = Image.frombuffer("RGB", (img.width, img.height), raw, "raw", mode,
                          img.bytes_per_line, 1)
    im.save(a.out)
    print(f"{a.out} {im.size} mode={mode}")


if __name__ == "__main__":
    main()
