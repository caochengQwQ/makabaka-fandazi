#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机器人脸 —— 跑在外接屏上的表情动画（宿主原生，不进 Docker）。

依赖只有宿主已有的 PyGObject(GTK3) + pycairo + Pango，不需要装任何东西。

    python3 face/robot_face.py                     # 自动挑外接屏，全屏
    python3 face/robot_face.py --mood love --say "你好呀"
    python3 face/robot_face.py --no-mcp            # 不连机器人，纯表情

控制接口（默认 127.0.0.1:8766）：
    curl -X POST localhost:8766/say  -d '{"text":"该干活了"}'
    curl -X POST localhost:8766/mood -d '{"mood":"thinking"}'   # {"mood":"auto"} 交还自动
    curl -X POST localhost:8766/poke
    curl localhost:8766/state

连上机器人时（MCP 端点可达），脸会跟着状态变：未连接→打盹，已解锁→专注，规划中→思考。
"""
import argparse
import json
import math
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from audio_feedback import AudioFeedback
from motion_feedback import MotionFeedback, finite_number

os.environ.setdefault("GDK_BACKEND", "x11")  # 要能自己定位/全屏到指定屏，Wayland 下做不到

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

# ---------------------------------------------------------------- 表情参数
BASE = dict(open=1.0, wide=1.0, pupil=1.0, brow=0.0, brow_h=0.0, smile=0.35,
            mouth=0.0, squint=0.0, blush=0.25)
MOODS = {
    "happy":     dict(BASE, smile=0.85, squint=0.25, blush=0.5),
    "curious":   dict(BASE, open=1.12, pupil=1.15, brow=-0.15, brow_h=0.35, smile=0.15),
    "thinking":  dict(BASE, open=0.85, brow=-0.3, brow_h=0.2, smile=-0.05),
    "surprised": dict(BASE, open=1.3, wide=1.08, pupil=0.7, brow_h=0.6, smile=0.0, mouth=0.55),
    "sleepy":    dict(BASE, open=0.28, smile=0.1, blush=0.35),
    "love":      dict(BASE, open=1.05, pupil=1.25, smile=0.9, blush=0.9),
    "focused":   dict(BASE, open=0.72, brow=0.35, brow_h=-0.1, smile=0.05, pupil=0.9),
    "dizzy":     dict(BASE, smile=-0.2),
    "angry":     dict(BASE, open=0.8, brow=0.75, brow_h=-0.25, smile=-0.6),
    "shy":       dict(BASE, open=0.75, smile=0.5, blush=1.0, brow=-0.35, brow_h=0.1),
    "wink":      dict(BASE, smile=0.85, blush=0.6),
    "moving":    dict(BASE, open=0.83, brow=0.17, smile=0.42, pupil=0.94),
    "grip":      dict(BASE, open=0.76, brow=0.33, smile=0.38, blush=0.48),
    "proud":     dict(BASE, open=0.83, smile=1.05, squint=0.65, blush=0.85),
    "paused":    dict(BASE, open=0.69, smile=0.04, brow=-0.12),
}
EXTRAS = ("hearts", "zzz", "spin", "bang", "dizzy", "sweat", "sparkle")
EXTRA_OF = {"love": "hearts", "sleepy": "zzz", "thinking": "spin",
            "surprised": "bang", "dizzy": "dizzy", "shy": "sweat", "proud": "sparkle"}

IDLE_LINES = [
    "您好，欢迎光临！", "今天想吃点什么呀？", "您慢慢选，不着急。", "闻到香味了吗？",
    "吃得开心呀！", "您慢用，不着急。", "今天也要好好吃饭呀！",
    "和您打个招呼！", "见到您真开心！",
]
SAY_ARMED = ["好嘞，马上来！", "我来帮忙啦！"]
SAY_PLAN = ["请稍等一下。", "我先看看怎么走。"]
SAY_IDLE = ["您慢用。", "祝您用餐愉快！"]
SAY_OFFLINE = ["暂时连不上，请稍候。", "连接中断，请稍等。"]

# 巡演：机器人还没好的时候，让脸自己把表情轮着放一遍
SHOWCASE = [
    ("happy", "您好，欢迎光临！"),
    ("curious", "今天想吃点什么呀？"),
    ("thinking", "让我看看菜单。"),
    ("surprised", "哇，好香呀！"),
    ("love", "这道菜我也喜欢！"),
    ("focused", "我来帮您端菜。"),
    ("shy", "您一夸我就脸红。"),
    ("dizzy", "好吃的太多，挑花眼啦！"),
    ("angry", "偷吃一口？那可不行！"),
    ("wink", "久等啦，给您上菜！"),
    ("moving", "送餐经过，借过一下。"),
    ("grip", "热汤上桌，小心烫哦！"),
    ("proud", "菜上好啦，请慢用！"),
    ("paused", "好，我在这儿等您。"),
    ("sleepy", "谢谢光临，您慢走。"),
]

PLATE = (0.063, 0.102, 0.212)
EYE = (0.957, 0.969, 1.0)
PUPIL = (0.051, 0.071, 0.125)
ACCENT = (0.302, 0.890, 1.0)
PAUSE_TOOLS = {"stop", "hold", "disarm"}
COMMANDS = {
    "move_joints_linear": ("moving", "好嘞，请稍等。"),
    "move_pose_linear": ("moving", "我慢慢挪一下。"),
    "move_pose_global": ("thinking", "我先看看怎么走。"),
    "open_gripper": ("grip", "我轻轻放下哦。"),
    "close_gripper": ("grip", "我来端稳它。"),
    "set_gripper": ("grip", "我来调整一下。"),
    "arm": ("focused", "好嘞，我来啦！"),
    "stop": ("paused", "好的，先停一下。"),
    "hold": ("paused", "好，我等您。"),
    "disarm": ("paused", "好，我先歇一会儿。"),
}
ROBOT_CUES = {"moving": "move", "grip": "grip", "thinking": "planning", "proud": "settled",
              "angry": "fault", "surprised": "rejected", "sleepy": "offline"}
FLASH_COLOR = {"shy": (1.0, .45, .60), "love": (1.0, .45, .60),
               "stop": (1.0, .72, .40), "rejected": (1.0, .72, .40), "fault": (1.0, .45, .40)}


@dataclass
class Contact:
    sequence: object
    start_x: float
    start_y: float
    x: float
    y: float
    started: float
    dragged: bool = False
    held: bool = False


def clamp(v, lo=-1.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def rrect(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def heart(cr, cx, cy, s):
    cr.move_to(cx, cy + 0.9 * s)
    cr.curve_to(cx - 1.4 * s, cy - 0.1 * s, cx - 0.7 * s, cy - 1.0 * s, cx, cy - 0.35 * s)
    cr.curve_to(cx + 0.7 * s, cy - 1.0 * s, cx + 1.4 * s, cy - 0.1 * s, cx, cy + 0.9 * s)
    cr.close_path()


# ---------------------------------------------------------------- MCP 桥
class MCP:
    """最小 Streamable HTTP 客户端：只要 stdlib。"""

    def __init__(self, url, token):
        self.url, self.token, self.sid, self.n = url, token, None, 0
        self.protocol = None

    def _post(self, payload, reply=True):
        req = urllib.request.Request(self.url, data=json.dumps(payload).encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        if self.sid:
            req.add_header("Mcp-Session-Id", self.sid)
        if self.protocol:
            req.add_header("Mcp-Protocol-Version", self.protocol)
        with urllib.request.urlopen(req, timeout=2.5) as r:
            sid = r.headers.get("Mcp-Session-Id")
            if sid:
                self.sid = sid
            body = r.read().decode("utf-8", "replace")
            ctype = r.headers.get("Content-Type", "")
        if not reply or not body.strip():
            return None
        if "text/event-stream" in ctype:
            msgs = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")]
            objs = [json.loads(m) for m in msgs if m]
            return objs[-1] if objs else None
        return json.loads(body)

    def call(self, method, params=None):
        self.n += 1
        resp = self._post({"jsonrpc": "2.0", "id": self.n, "method": method,
                           "params": params or {}})
        if not resp or "error" in resp:
            raise RuntimeError(resp.get("error") if resp else "空响应")
        return resp.get("result", {})

    def tool(self, name, args=None):
        res = self.call("tools/call", {"name": name, "arguments": args or {}})
        if res.get("isError"):
            return {"ok": False}
        for block in res.get("content", ()):
            if block.get("type") == "text":
                return json.loads(block["text"])
        return res.get("structuredContent") or {}

    def handshake(self):
        st = self.call("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                      "clientInfo": {"name": "robot-face", "version": "1"}})
        self.protocol = st.get("protocolVersion")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, reply=False)


# ---------------------------------------------------------------- 脸
class Face:
    def __init__(self, args, audio=None):
        self.args = args
        self.audio = audio if audio is not None else AudioFeedback()
        self.t = 0.0
        self.last = time.monotonic()
        self.cur = dict(MOODS["happy"])
        self.mood = "happy"
        self.visible_mood = "happy"
        self.auto = True
        self.alpha = {k: 0.0 for k in EXTRAS}
        self.contact = None
        self.touch_cue = None
        self.ripple = None
        self.flash = None
        self.command = None
        # 眨眼
        self.blink_in = 1.5
        self.blink_phase = -1.0
        # 视线
        self.gx = self.gy = 0.0
        self.gx_t = self.gy_t = 0.0
        self.saccade_in = 0.8
        self.pointer = None
        self.pointer_seen = 0.0
        # 小动作
        self.wink_side, self.wink_t = 0, 0.0
        self.roll_t = 0.0
        self.bounce = 0.0
        self.quirk_in = random.uniform(5, 10)
        # 说话
        self.say_queue, self.say_text, self.say_shown = [], None, 0.0
        self.say_hold, self.say_id, self.cps = 0.0, 0, 15.0
        # 机器人
        self.robot = {"ok": False, "armed": False, "planning": False, "progress": 0.0,
                      "mode": "", "error": "", "moving": False, "side": "both", "fault": False}
        self.robot_key = None
        self.settled_until = 0.0
        self.say_cooldown = 0.0
        self.auto_mood_in = random.uniform(8, 14)
        self.quit = False
        # 巡演模式（gap>0 时循环播放 SHOWCASE）
        self.showcase_gap, self.showcase_in = 0.0, 0.0
        self.showcase_i, self.showcase_left, self.showcase_once = -1, 0, False

        self.disp = Gdk.Display.get_default()
        self.make_window()
        self.disp.connect("monitor-added", lambda *_a: self.relocate())
        self.disp.connect("monitor-removed", lambda *_a: self.relocate())
        GLib.timeout_add(33, self.tick)

    # -------------------------------------------------- 窗口（自愈）
    def make_window(self):
        self.contact = None
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        win.set_title("robot-face")
        win.set_decorated(self.args.windowed)
        win.set_keep_above(not self.args.windowed)
        win.set_default_size(640, 640)
        self.area = Gtk.DrawingArea()
        self.area.add_events(Gdk.EventMask.TOUCH_MASK | Gdk.EventMask.BUTTON_PRESS_MASK
                             | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK)
        self.area.connect("draw", self.on_draw)
        self.area.connect("touch-event", self.on_touch)
        self.area.connect("button-press-event", self.on_button)
        self.area.connect("button-release-event", self.on_button)
        self.area.connect("motion-notify-event", self.on_motion)
        win.add(self.area)
        win.connect("delete-event", lambda *_a: True)   # 不让 WM 关掉
        win.connect("destroy", self.rebuild)            # 被弄没了就重建，别退出
        win.connect("key-press-event", self.on_key)
        self.win = win
        self.mon = self.pick_monitor(self.disp, self.args.monitor)
        geo = self.mon.get_geometry()
        self.geo = (geo.x, geo.y, geo.width, geo.height)
        if self.args.windowed:
            win.show_all()
            return
        # [TX-Air] mutter 会把窗口全屏到它“当前所在”的屏，忽略 fullscreen_on_monitor 的指定，
        # 所以先把窗口摆到目标屏上再全屏
        win.set_default_size(geo.width, geo.height)
        win.move(geo.x, geo.y)
        win.show_all()
        win.move(geo.x, geo.y)
        win.fullscreen_on_monitor(win.get_screen(), self.mon_idx)
        self.cursor_shown = None
        self.show_cursor(False)

    def show_cursor(self, shown):
        """[TX-Air] 脸上隐藏光标；鼠标移到黑边（退出按钮那块）时显示，方便点。"""
        if self.args.windowed or shown == getattr(self, "cursor_shown", None):
            return
        self.cursor_shown = shown
        try:
            self.win.get_window().set_cursor(
                None if shown else Gdk.Cursor.new_from_name(self.disp, "none"))
        except Exception:
            pass

    def rebuild(self, *_a):
        GLib.timeout_add(500, self._rebuild)

    def _rebuild(self):
        print("窗口没了，重建", flush=True)
        self.make_window()
        return False

    def relocate(self, *_a):
        GLib.timeout_add(500, self._relocate)

    def _relocate(self):
        try:
            self.mon = self.pick_monitor(self.disp, self.args.monitor)
            geo = self.mon.get_geometry()
            self.geo = (geo.x, geo.y, geo.width, geo.height)
            if not self.args.windowed:
                self.win.unfullscreen()
                self.win.move(geo.x, geo.y)
                self.win.fullscreen_on_monitor(self.win.get_screen(), self.mon_idx)
            print(f"屏幕变化，重新摆到 #{self.mon_idx} {self.geo}", flush=True)
        except Exception as e:
            print("重新定位失败:", e, flush=True)
        return False

    def view_size(self):
        """[TX-Air] 有效画布（逻辑像素）。--panel 时只有窗口左上角 panel 个设备像素真的显示在屏上。"""
        w = self.area.get_allocated_width()
        h = self.area.get_allocated_height()
        if self.args.panel:
            sf = self.area.get_scale_factor() or 1
            w = min(w, self.args.panel[0] / sf)
            h = min(h, self.args.panel[1] / sf)
        return w, h

    def exit_button(self):
        """[TX-Air] 退出按钮放在 --panel 截掉的黑色区域里（脸屏上看不到，不影响脸；
        窗口跑到笔记本屏上时能用鼠标点）。没有黑边时返回 None。"""
        W = self.area.get_allocated_width()
        H = self.area.get_allocated_height()
        vw, vh = self.view_size()
        bw, bh = 168, 56
        if W - vw >= bw + 40:          # 右侧黑边：放在右侧黑区的上方居中
            x, y = vw + (W - vw - bw) / 2, min(vh, H) / 2 - bh / 2
        elif H - vh >= bh + 40:        # 底部黑边
            x, y = min(vw, W) / 2 - bw / 2, vh + (H - vh - bh) / 2
        else:
            return None
        return x, max(8, y), bw, bh

    def on_exit_button(self, x, y):
        b = self.exit_button()
        return b is not None and b[0] <= x <= b[0] + b[2] and b[1] <= y <= b[1] + b[3]

    def quit_face(self):
        print("退出按钮：主动退出", flush=True)
        self.quit = True
        Gtk.main_quit()

    # -------------------------------------------------- 屏幕选择
    def pick_monitor(self, disp, want):
        mons = [disp.get_monitor(i) for i in range(disp.get_n_monitors())]
        if want is not None:
            self.mon_idx = int(want)
            return mons[self.mon_idx]
        for i, m in enumerate(mons):          # 方形屏（脸屏）
            g = m.get_geometry()
            if g.width == g.height and g.width >= 600:
                self.mon_idx = i
                return m
        for i, m in enumerate(mons):          # 名字带 HDMI
            if "HDMI" in (m.get_model() or "").upper():
                self.mon_idx = i
                return m
        for i, m in enumerate(mons):          # 非主屏
            if not m.is_primary():
                self.mon_idx = i
                return m
        self.mon_idx = 0
        return mons[0]

    # -------------------------------------------------- 状态
    def set_mood(self, mood, auto=False):
        if mood not in MOODS:
            return False
        self.mood, self.auto = mood, auto
        return True

    def say(self, text):
        text = (text or "").strip()
        if text:
            self.say_id += 1
            self.say_queue.append(text)
        return self.say_id

    def showcase_off(self):
        """退出巡演，表情交还给机器人状态。"""
        self.showcase_gap, self.showcase_once = 0.0, False
        self.set_mood(self.robot_key or "happy", auto=True)

    def poke(self):
        self.touch_reaction("surprised", 1.2, .85, random.choice(["您叫我呀？", "嗨，我在呢！"]))
        self.feedback("tap")

    def feedback(self, cue, side="both"):
        self.audio.cue(cue, side)
        self.flash = (FLASH_COLOR.get(cue, ACCENT), time.monotonic())

    def sound_button(self, w, h):
        size = min(w, h)
        return w - .078 * size, .975 * h, size

    def on_sound_button(self, x, y, w, h):
        button_x, button_y, size = self.sound_button(w, h)
        return abs(x - button_x) <= .047 * size and abs(y - button_y) <= .034 * size

    def toggle_audio(self):
        if not self.audio.toggle():
            self.feedback("received")

    def touch_reaction(self, mood, duration, bounce, line=None):
        self.touch_cue = (mood, time.monotonic() + duration)
        self.bounce = max(self.bounce, bounce)
        if line and not self.say_text and not self.say_queue:
            self.say(line)

    def contact_event(self, phase, sequence, x, y):
        now = time.monotonic()
        if phase == "begin":
            if self.contact is None:
                self.contact = Contact(sequence, x, y, x, y, now)
                self.ripple = (x, y, now)
            return

        contact = self.contact
        if contact is None or contact.sequence != sequence:
            return
        if phase == "cancel":
            self.contact = None
            return

        w, h = self.view_size()
        size = min(w, h)
        contact.x, contact.y = x, y
        if not contact.dragged and math.hypot(x - contact.start_x, y - contact.start_y) > .045 * size:
            contact.dragged = True
            self.feedback("drag", "left" if x < w / 2 else "right")
        if phase == "update":
            return

        self.check_hold(now)
        self.contact = None
        self.ripple = (x, y, now)
        if contact.held:
            self.touch_reaction("love", .85, .28)
        elif contact.dragged:
            self.touch_reaction("curious", .55, .23)
            self.feedback("release")
        else:
            side = -1 if x < w / 2 else 1
            audio_side = "left" if side < 0 else "right"
            cheek_x = w / 2 + side * .31 * size
            eye_x = w / 2 + side * .20 * size
            cheek_y = .585 * h
            eye_y = .43 * h
            if self.on_sound_button(x, y, w, h):
                self.toggle_audio()
            elif ((x - cheek_x) / (.092 * size)) ** 2 + ((y - cheek_y) / (.061 * size)) ** 2 <= 1:
                self.touch_reaction("shy", 1.25, .42, "哎呀，我脸红啦！")
                self.feedback("shy", audio_side)
            elif ((x - eye_x) / (.119 * size)) ** 2 + ((y - eye_y) / (.15 * size)) ** 2 <= 1:
                self.touch_reaction("wink", .85, .42)
                self.wink_side, self.wink_t = side, .56
                self.feedback("wink", audio_side)
            else:
                self.poke()

    def check_hold(self, now):
        contact = self.contact
        if contact and not (contact.dragged or contact.held) and now - contact.started >= .55:
            if self.on_sound_button(contact.x, contact.y, *self.view_size()):
                return
            contact.held = True
            self.touch_reaction("love", 1.1, .46, "送您一颗小爱心！")
            self.feedback("love")

    def on_touch(self, _widget, event):
        phases = {Gdk.EventType.TOUCH_BEGIN: "begin", Gdk.EventType.TOUCH_UPDATE: "update",
                  Gdk.EventType.TOUCH_END: "end", Gdk.EventType.TOUCH_CANCEL: "cancel"}
        self.contact_event(phases[event.type], event.get_event_sequence(), event.x, event.y)
        return True

    def on_button(self, _widget, event):
        device = event.get_source_device()
        if event.button != 1 or (device and device.get_source() == Gdk.InputSource.TOUCHSCREEN):
            return False
        if event.type in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
            press = event.type == Gdk.EventType.BUTTON_PRESS
            if press:
                self.exit_armed = self.on_exit_button(event.x, event.y)
            if getattr(self, "exit_armed", False):
                if not press:
                    self.exit_armed = False
                    if self.on_exit_button(event.x, event.y):
                        self.quit_face()
                self.area.queue_draw()
                return True
            vw, vh = self.view_size()
            if event.x > vw or event.y > vh:      # 黑边里点了不算摸脸；从脸上拖出来松手就取消
                if not press:
                    self.contact_event("cancel", "mouse", event.x, event.y)
                return True
            phase = "begin" if press else "end"
            self.contact_event(phase, "mouse", event.x, event.y)
        return True

    def on_motion(self, _widget, event):
        device = event.get_source_device()
        if device and device.get_source() == Gdk.InputSource.TOUCHSCREEN:
            return False
        vw, vh = self.view_size()
        self.show_cursor(event.x > vw or event.y > vh)
        self.exit_hover = self.on_exit_button(event.x, event.y)
        if event.x > vw or event.y > vh:
            return True
        self.pointer, self.pointer_seen = (event.x, event.y), time.monotonic()
        self.contact_event("update", "mouse", event.x, event.y)
        return True

    def expression(self, now):
        if self.auto and self.robot["fault"]:
            return "angry", "both"
        command = self.command if self.auto else None
        if command and now >= command["until"]:
            command = None
        if command:
            tool, phase, side = command["tool"], command["phase"], command["side"]
            if phase == "rejected":
                return "surprised", side
            if phase == "interrupted" or tool in PAUSE_TOOLS:
                return "paused", side
        if self.contact and self.contact.held:
            return "love", "both"
        if self.touch_cue and now < self.touch_cue[1]:
            return self.touch_cue[0], "both"
        if command:
            if phase == "received" or now - command["started"] < .45:
                return "curious", side
            if not (self.robot["moving"] or self.robot["planning"] or self.mood == "proud"):
                mood = COMMANDS[tool][0]
                return ("focused" if mood == "moving" else mood), side
        side = self.robot["side"] if self.auto and self.robot["moving"] else "both"
        return self.mood, side

    # -------------------------------------------------- 循环
    def tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self.last)
        self.last = now
        self.t += dt
        self.check_hold(now)
        mood, direction = self.expression(now)
        if mood == "wink" and self.visible_mood != "wink" and not self.wink_t:
            self.wink_side, self.wink_t = random.choice((-1, 1)), .56
        if mood == "proud" and self.visible_mood != "proud":
            self.bounce = max(self.bounce, .53)
        self.visible_mood = mood
        tgt = MOODS[mood]
        k = 1 - math.exp(-dt * 9.0)
        for key, v in tgt.items():
            self.cur[key] += (v - self.cur[key]) * k
        for name in EXTRAS:
            goal = 1.0 if name == EXTRA_OF.get(mood) else 0.0
            self.alpha[name] += (goal - self.alpha[name]) * (1 - math.exp(-dt * 6.0))

        # 眨眼
        if self.blink_phase >= 0:
            self.blink_phase += dt / 0.17
            if self.blink_phase >= 1:
                self.blink_phase = -1.0
        else:
            self.blink_in -= dt
            if self.blink_in <= 0:
                self.blink_phase = 0.0
                self.blink_in = random.uniform(2.2, 6.0) if random.random() > 0.15 else 0.28

        # 手指、机器人动作、鼠标和自然扫视依次接管眼神。
        mw, mh = self.view_size()
        if self.contact:
            self.gx_t = clamp((self.contact.x - mw / 2) / (mw * .44))
            self.gy_t = clamp((self.contact.y - .43 * mh) / (mh * .48))
        elif direction in ("left", "right"):
            self.gx_t, self.gy_t = (-.85 if direction == "left" else .85), .20
        elif self.pointer and now - self.pointer_seen < 4.0:
            self.gx_t = clamp((self.pointer[0] - mw / 2) / (mw * 0.6))
            self.gy_t = clamp((self.pointer[1] - mh / 2) / (mh * 0.6))
        elif self.roll_t > 0:
            self.roll_t -= dt
            self.gx_t, self.gy_t = math.cos(self.t * 7) * 0.8, math.sin(self.t * 7) * 0.8
        else:
            self.saccade_in -= dt
            if self.saccade_in <= 0:
                self.gx_t = random.uniform(-1, 1)
                self.gy_t = random.uniform(-0.7, 0.7)
                self.saccade_in = random.uniform(0.7, 3.2)
        kg = 1 - math.exp(-dt * 11.0)
        self.gx += (self.gx_t - self.gx) * kg
        self.gy += (self.gy_t - self.gy) * kg

        # 小动作
        if self.wink_t > 0:
            self.wink_t -= dt
            if self.wink_t <= 0:
                self.wink_side = 0
        self.bounce *= math.exp(-dt * 7.0)
        self.quirk_in -= dt
        if self.quirk_in <= 0 and not self.contact and mood in ("happy", "curious", "sleepy"):
            self.quirk_in = random.uniform(6, 15)
            pick = random.choice(["wink", "roll", "bounce", "none"])
            if pick == "wink":
                self.wink_side = random.choice((-1, 1))
                self.wink_t = 0.45
            elif pick == "roll":
                self.roll_t = 1.3
            elif pick == "bounce":
                self.bounce = 1.0

        # 说话
        if self.say_text is None and self.say_queue:
            self.say_text = self.say_queue.pop(0)
            self.say_shown, self.say_hold = 0.0, 2.6
            self.bounce = max(self.bounce, 0.5)
            self.audio.speak(self.say_text)
        if self.say_text is not None:
            if self.say_shown < len(self.say_text):
                self.say_shown = min(len(self.say_text), self.say_shown + dt * self.cps)
            elif not self.audio.speaking:
                self.say_hold -= dt
                if self.say_hold <= 0:
                    self.say_text = None

        # 巡演：按间隔轮换表情，机器人状态只显示在状态条里，不打断
        if self.showcase_gap > 0:
            self.showcase_in -= dt
            if self.showcase_in <= 0:
                if self.showcase_once and self.showcase_left <= 0:
                    self.showcase_off()
                else:
                    self.showcase_i = (self.showcase_i + 1) % len(SHOWCASE)
                    mood, line = SHOWCASE[self.showcase_i]
                    self.set_mood(mood, auto=False)
                    self.say(line)
                    self.showcase_in = self.showcase_gap
                    if self.showcase_once:
                        self.showcase_left -= 1

        # 自动换表情：只在没连上机器人、也没手动锁定时；连上机器人时表情由状态驱动
        if self.auto and self.args.no_mcp:
            self.auto_mood_in -= dt
            if self.auto_mood_in <= 0:
                self.auto_mood_in = random.uniform(9, 18)
                pool = [m for m in MOODS if m not in (self.mood, "angry")]
                self.set_mood(random.choice(pool), auto=True)
                if random.random() < 0.5:
                    self.say(random.choice(IDLE_LINES))

        self.area.queue_draw()
        return True

    def on_key(self, _w, ev):
        key = Gdk.keyval_name(ev.keyval)
        names = list(MOODS)
        if key and key.isdigit() and 0 <= int(key) < len(names):
            self.set_mood(names[int(key)], auto=False)
        elif key == "space":
            self.wink_side, self.wink_t = random.choice((-1, 1)), 0.45
        elif key in ("t", "T"):
            self.say(random.choice(IDLE_LINES))
        elif key in ("p", "P"):
            self.poke()
        elif key in ("m", "M"):
            self.toggle_audio()
        elif key == "Escape":
            self.quit = True
            Gtk.main_quit()
        return True

    # -------------------------------------------------- 画
    def text(self, cr, s, cx, cy, size, rgba, bold=True, max_w=None):
        layout = PangoCairo.create_layout(cr)
        fd = Pango.FontDescription()
        fd.set_family("Noto Sans CJK SC, AR PL UMing CN, sans-serif")
        fd.set_size(max(6, int(size * Pango.SCALE)))
        fd.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
        layout.set_font_description(fd)
        layout.set_text(s)
        if max_w:
            layout.set_width(int(max_w * Pango.SCALE))
            layout.set_alignment(Pango.Alignment.CENTER)
        w, h = layout.get_pixel_size()
        cr.save()
        cr.set_source_rgba(*rgba)
        # 设了 max_w 时文字在盒子里居中，盒子要按 max_w 摆，否则整段会偏右
        cr.move_to(cx - (max_w or w) / 2, cy - h / 2)
        PangoCairo.show_layout(cr, layout)
        cr.restore()
        return w, h

    def draw_exit_button(self, cr):
        b = self.exit_button()
        if b is None:
            return
        x, y, bw, bh = b
        hot = getattr(self, "exit_hover", False) or getattr(self, "exit_armed", False)
        rrect(cr, x, y, bw, bh, 12)
        cr.set_source_rgba(0.85, 0.25, 0.25, 0.85 if hot else 0.55)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.8)
        cr.set_line_width(2)
        cr.stroke()
        self.text(cr, "退出人脸", x + bw / 2, y + bh / 2, 22, (1, 1, 1, 0.95))

    def on_draw(self, _w, cr):
        cr.set_source_rgb(0.02, 0.03, 0.06)
        cr.paint()
        self.draw_exit_button(cr)
        w, h = self.view_size()
        if self.args.panel:
            cr.rectangle(0, 0, w, h)
            cr.clip()
        S = min(w, h)
        c, t = self.cur, self.t
        now = time.monotonic()

        cr.save()
        color, strength = ACCENT, 0.0
        if self.flash:
            tint, started = self.flash
            strength = max(0., 1 - (now - started) / .58) ** 2
            color = tuple(a + (b - a) * strength for a, b in zip(ACCENT, tint))
        s = 1 + self.bounce * 0.045
        cr.translate(w / 2, h / 2)
        cr.scale(s, s)
        cr.translate(-w / 2, -h / 2)

        # 面板
        rrect(cr, 0.04 * S, 0.04 * S, w - 0.08 * S, h - 0.08 * S, 0.09 * S)
        cr.set_source_rgb(*PLATE)
        cr.fill_preserve()
        cr.set_source_rgba(*color, .28 + .58 * strength)
        cr.set_line_width(0.006 * S)
        cr.stroke()

        eye_y = 0.43 * h
        eye_dx = 0.20 * S
        rx0 = 0.105 * S * c["wide"]
        ry0 = 0.135 * S
        blink = 1 - math.sin(math.pi * self.blink_phase) if self.blink_phase >= 0 else 1.0

        for side in (-1, 1):
            cx = w / 2 + side * eye_dx
            closed = 1.0 if (self.wink_side == side and self.wink_t > 0) else 0.0
            openness = max(0.0, c["open"] * blink * (1 - closed))
            ry = ry0 * openness
            if openness < 0.16:                      # 闭眼：笑眼弧线 or 睡眼直线
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_line_width(0.024 * S)
                cr.set_source_rgb(*EYE)
                cr.move_to(cx - rx0 * 0.9, eye_y + 0.01 * S)
                if c["smile"] > 0.25:
                    cr.curve_to(cx - rx0 * 0.4, eye_y - 0.07 * S,
                                cx + rx0 * 0.4, eye_y - 0.07 * S,
                                cx + rx0 * 0.9, eye_y + 0.01 * S)
                else:
                    cr.curve_to(cx - rx0 * 0.4, eye_y + 0.03 * S,
                                cx + rx0 * 0.4, eye_y + 0.03 * S,
                                cx + rx0 * 0.9, eye_y + 0.01 * S)
                cr.stroke()
                continue

            cr.save()
            cr.translate(cx, eye_y)
            cr.scale(rx0, ry)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            cr.set_source_rgb(*EYE)
            cr.fill_preserve()
            cr.save()
            cr.clip()
            # 瞳孔
            pr = min(rx0, ry) * 0.62 * c["pupil"]
            px = cx + self.gx * rx0 * 0.45
            py = eye_y + self.gy * ry * 0.40
            cr.arc(px, py, pr, 0, 2 * math.pi)
            cr.set_source_rgb(*PUPIL)
            cr.fill()
            cr.arc(px, py, pr * 1.02, 0, 2 * math.pi)
            cr.set_source_rgba(ACCENT[0], ACCENT[1], ACCENT[2], 0.55)
            cr.set_line_width(pr * 0.16)
            cr.stroke()
            cr.arc(px - pr * 0.35, py - pr * 0.35, pr * 0.28, 0, 2 * math.pi)
            cr.set_source_rgba(1, 1, 1, 0.95)
            cr.fill()
            # 装饰：思考转圈 / 晕
            a = self.alpha["spin"]
            if a > 0.02:
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_line_width(0.016 * S)
                cr.set_source_rgba(ACCENT[0], ACCENT[1], ACCENT[2], a)
                for i in range(3):
                    st = t * 5 + i * 2.1 + side
                    cr.arc(cx, eye_y, rx0 * 0.55, st, st + 1.3)
                    cr.stroke()
            a = self.alpha["dizzy"]
            if a > 0.02:
                cr.set_line_width(0.012 * S)
                cr.set_source_rgba(ACCENT[0], ACCENT[1], ACCENT[2], a)
                for i in range(4):
                    st = t * 6 + i * math.pi / 2
                    cr.arc(cx, eye_y, rx0 * (0.18 + 0.12 * i), st, st + 2.0)
                    cr.stroke()
            # 下眼睑（笑眯）
            if c["squint"] > 0.02:
                cr.rectangle(cx - rx0 * 1.2, eye_y + ry * (1 - 0.5 * c["squint"]),
                             rx0 * 2.4, ry * 1.2)
                cr.set_source_rgb(*PLATE)
                cr.fill()
            cr.restore()

            # 爱心眼
            a = self.alpha["hearts"]
            if a > 0.02:
                hs = rx0 * 0.55 * (1 + 0.09 * math.sin(t * 6))
                heart(cr, cx, eye_y + 0.01 * S, hs)
                cr.set_source_rgba(1.0, 0.36, 0.48, a)
                cr.fill()

            # 眉毛
            by = eye_y - ry0 * 1.05 - 0.045 * S - c["brow_h"] * 0.05 * S
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(0.026 * S)
            cr.set_source_rgba(ACCENT[0], ACCENT[1], ACCENT[2], 0.9)
            cr.move_to(cx - side * rx0 * 0.78, by + c["brow"] * 0.04 * S)
            cr.line_to(cx + side * rx0 * 0.78, by - c["brow"] * 0.03 * S)
            cr.stroke()

        # 腮红
        for side in (-1, 1):
            cr.save()
            cr.translate(w / 2 + side * 0.31 * S, 0.585 * h)
            cr.scale(0.07 * S, 0.04 * S)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            cr.set_source_rgba(1.0, 0.45, 0.6, 0.5 * c["blush"])
            cr.fill()

        # 嘴
        mx, my, mw = w / 2, 0.665 * h, 0.20 * S
        flap = 0.0
        if self.say_text is not None and (self.say_shown < len(self.say_text) or self.audio.speaking):
            flap = abs(math.sin(t * 13)) * 0.55
        mo = clamp(max(c["mouth"], flap), 0, 1)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if mo > 0.08:
            rx = mw * 0.5 * (0.6 + 0.3 * mo)
            ry = 0.065 * S * mo
            cr.save()
            cr.translate(mx, my + ry * 0.2)
            cr.scale(rx, ry)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            cr.set_source_rgb(0.16, 0.06, 0.12)
            cr.fill_preserve()
            cr.set_source_rgb(*EYE)
            cr.set_line_width(0.012 * S)
            cr.stroke()
            if mo > 0.35:
                cr.save()
                cr.translate(mx, my + ry * 0.75)
                cr.scale(rx * 0.55, ry * 0.45)
                cr.arc(0, 0, 1, 0, 2 * math.pi)
                cr.restore()
                cr.set_source_rgba(1.0, 0.45, 0.55, 0.9)
                cr.fill()
        else:
            cr.set_line_width(0.024 * S)
            cr.set_source_rgb(*EYE)
            cr.move_to(mx - mw / 2, my)
            cr.curve_to(mx - mw * 0.25, my + c["smile"] * 0.11 * S,
                        mx + mw * 0.25, my + c["smile"] * 0.11 * S,
                        mx + mw / 2, my)
            cr.stroke()

        # 装饰：Zzz / 感叹号 / 汗
        a = self.alpha["zzz"]
        if a > 0.02:
            for i in range(3):
                ph = (t * 0.45 + i / 3) % 1.0
                self.text(cr, "Z", w * 0.74 + ph * 0.12 * S, h * 0.30 - ph * 0.17 * S,
                          0.055 * S * (0.6 + ph), (ACCENT[0], ACCENT[1], ACCENT[2], a * (1 - ph)))
        a = self.alpha["bang"]
        if a > 0.02:
            self.text(cr, "!", w / 2, 0.17 * h - 0.012 * S * abs(math.sin(t * 9)),
                      0.13 * S, (1.0, 0.85, 0.3, a))
        a = self.alpha["sweat"]
        if a > 0.02:
            dy = (t * 0.25) % 1.0
            sx, sy = w * 0.80, 0.27 * h + dy * 0.05 * S
            cr.move_to(sx, sy - 0.03 * S)
            cr.curve_to(sx + 0.022 * S, sy, sx + 0.018 * S, sy + 0.022 * S, sx, sy + 0.022 * S)
            cr.curve_to(sx - 0.018 * S, sy + 0.022 * S, sx - 0.022 * S, sy, sx, sy - 0.03 * S)
            cr.set_source_rgba(0.55, 0.85, 1.0, a * (1 - dy * 0.6))
            cr.fill()

        a = self.alpha["sparkle"]
        if a > .02:
            for side in (-1, 1):
                x, y = w / 2 + side * .33 * S, .285 * h
                radius = S * (.028 + .005 * math.sin(t * 6 + side))
                cr.set_source_rgba(*ACCENT, .83 * a)
                cr.set_line_width(.007 * S)
                cr.move_to(x - radius, y)
                cr.line_to(x + radius, y)
                cr.move_to(x, y - radius)
                cr.line_to(x, y + radius)
                cr.stroke()

        # 对话气泡
        if self.say_text:
            shown = self.say_text[: int(self.say_shown)]
            pad = 0.035 * S
            tw, th = self.text(cr, shown, -9999, -9999, 0.052 * S, (0, 0, 0, 0),
                               max_w=0.78 * S)
            bw, bh = min(0.86 * S, tw + 2 * pad), th + 2 * pad
            bx, by2 = w / 2 - bw / 2, 0.845 * h - bh / 2
            rrect(cr, bx, by2, bw, bh, 0.04 * S)
            cr.set_source_rgba(0.96, 0.97, 1.0, 0.95)
            cr.fill()
            cr.move_to(w / 2 - 0.03 * S, by2)
            cr.line_to(w / 2, by2 - 0.035 * S)
            cr.line_to(w / 2 + 0.03 * S, by2)
            cr.close_path()
            cr.fill()
            self.text(cr, shown, w / 2, 0.845 * h, 0.052 * S, (0.06, 0.09, 0.18, 1),
                      max_w=0.78 * S)

        cr.restore()

        # 用面板现有的青色描边确认触点，拖动时光点跟着手指。
        if self.ripple:
            x, y, started = self.ripple
            age = (now - started) / .45
            if 0 <= age < 1:
                cr.set_source_rgba(*ACCENT, .58 * (1 - age) ** 2)
                cr.set_line_width(.004 * S)
                cr.arc(x, y, S * (.021 + .069 * age), 0, 2 * math.pi)
                cr.stroke()
        if self.contact:
            contact = self.contact
            color = FLASH_COLOR["love"] if contact.held else ACCENT
            cr.set_source_rgba(*color, .65)
            cr.arc(contact.x, contact.y, .009 * S, 0, 2 * math.pi)
            cr.fill()
            if not contact.dragged and not self.on_sound_button(contact.x, contact.y, w, h):
                progress = clamp((now - contact.started) / .55, 0, 1)
                radius = .026 + (.004 * math.sin(t * 7) if contact.held else 0)
                cr.set_line_width(.004 * S)
                cr.arc(contact.x, contact.y, radius * S, -math.pi / 2, (2 * progress - .5) * math.pi)
                cr.stroke()

        # 状态条
        r = self.robot
        robot = "机器人离线" if not r["ok"] else (
            "运控故障" if r["fault"] else "动作中" if r["moving"] else
            "规划中" if r["planning"] else "已解锁" if r["armed"] else "待机")
        stamp = time.strftime("%H:%M")
        self.text(cr, f"{stamp}  ·  {robot}  ·  {self.visible_mood}", w / 2, 0.976 * h,
                  0.026 * S, (0.75, 0.82, 0.95, 0.45), bold=False)
        x, y, _ = self.sound_button(w, h)
        silent = self.audio.muted or not self.audio.volume or not self.audio.player
        cr.set_source_rgba(*ACCENT, .48 if silent else .8)
        cr.set_line_width(.0025 * S)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(x - .016 * S, y - .005 * S)
        cr.line_to(x - .009 * S, y - .005 * S)
        cr.line_to(x, y - .012 * S)
        cr.line_to(x, y + .012 * S)
        cr.line_to(x - .009 * S, y + .005 * S)
        cr.line_to(x - .016 * S, y + .005 * S)
        cr.close_path()
        cr.stroke()
        if silent:
            cr.move_to(x + .006 * S, y - .004 * S)
            cr.line_to(x + .014 * S, y + .004 * S)
            cr.move_to(x + .006 * S, y + .004 * S)
            cr.line_to(x + .014 * S, y - .004 * S)
        else:
            for radius in (.008, .016):
                cr.new_sub_path()
                cr.arc(x + .002 * S, y, radius * S, -.72, .72)
        cr.stroke()
        return False

    # -------------------------------------------------- 机器人状态
    def apply_robot(self, key, say_pool=None):
        if key == self.robot_key:
            return
        self.robot_key = key
        if self.auto:
            self.set_mood(key, auto=True)
            cue = ROBOT_CUES.get(key)
            stopped = self.command and self.command["tool"] in PAUSE_TOOLS and time.monotonic() < self.command["until"]
            if cue and (not stopped or key in ("angry", "surprised", "sleepy")):
                self.feedback(cue, self.robot["side"])
        if say_pool and self.auto and not self.showcase_gap and time.monotonic() > self.say_cooldown:
            self.say(random.choice(say_pool))
            self.say_cooldown = time.monotonic() + 6.0

    def command_event(self, event):
        now = time.monotonic()
        tool, phase, side = event["tool"], event["phase"], event["side"]
        if phase == "received":
            self.command = dict(event, started=now, until=now + 1.8)
            line = COMMANDS[tool][1]
            cue = "stop" if tool in PAUSE_TOOLS else "received"
            self.settled_until = 0.0
        elif (self.command and self.command["id"] == event["id"] and
              self.command["tool"] == tool and self.command["phase"] == "received"):
            self.command.update(phase=phase, until=now + 1.65)
            line = {"rejected": "抱歉，暂时办不到。", "interrupted": "服务中断，请稍候。"}.get(phase)
            cue = "rejected" if phase == "rejected" else "stop" if phase == "interrupted" else None
        else:
            return
        if self.auto and not self.showcase_gap:
            if cue:
                self.feedback(cue, side)
            if line and not self.say_text and not self.say_queue:
                self.say(line)

    def update_robot(self, status, motion, error=""):
        moving, side, gripper, settled = motion
        if status is None:
            self.robot.update(ok=False, armed=False, planning=False, moving=False, side="both",
                              fault=False, progress=0.0, mode="", error=error)
            self.settled_until = 0.0
            self.apply_robot("sleepy", SAY_OFFLINE)
            return

        mode = status.get("mode") or ""
        downstream = status.get("downstream")
        fault = str(mode).upper() == "FAULT" or (isinstance(downstream, dict) and
                                                downstream.get("state_name") == "FAULT")
        plan = status.get("plan")
        progress = plan.get("progress") if isinstance(plan, dict) else None
        armed, planning = bool(status.get("armed")), status.get("planning") is True
        self.robot.update(ok=True, armed=armed, planning=planning, moving=moving, side=side,
                          fault=fault, progress=progress if finite_number(progress) else 0.0,
                          mode=mode, error="")
        now = time.monotonic()
        if settled:
            self.settled_until = now + 1.4
        elif moving or fault:
            self.settled_until = 0.0

        if fault:
            self.apply_robot("angry", ["设备故障，请联系店员。"])
        elif moving:
            self.apply_robot("grip" if gripper else "moving")
        elif planning:
            self.apply_robot("thinking", SAY_PLAN)
        elif status.get("last_plan_error"):
            self.apply_robot("surprised", ["这边过不去，请稍候。"])
        elif now < self.settled_until:
            self.apply_robot("proud")
        elif armed:
            self.apply_robot("focused", SAY_ARMED if self.robot_key in ("happy", "sleepy", None) else None)
        else:
            self.apply_robot("happy", SAY_IDLE if self.robot_key in ("focused", "paused") else None)

    def poll_robot(self, url, token):
        cli = None
        tracking = MotionFeedback()
        while True:
            try:
                if cli is None:
                    cli = MCP(url, token)
                    cli.handshake()
                reply = cli.tool("get_status")
                status = reply.get("status")
                if not reply.get("ok") or not isinstance(status, dict):
                    raise RuntimeError(reply.get("reason") or "状态读取失败")
                joints = cli.tool("get_joint_state")
                motion = tracking.update(joints, time.monotonic())
                GLib.idle_add(self.update_robot, status, motion)
            except Exception as e:
                cli = None
                motion = tracking.update({}, time.monotonic())
                GLib.idle_add(self.update_robot, None, motion, str(e)[:80])
            time.sleep(.4 if cli is not None else 2.0)


# ---------------------------------------------------------------- 控制接口
def serve(face, port):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/state":
                contact = face.contact
                touch = ("drag" if contact.dragged else "hold" if contact.held else "press") if contact else None
                self._json({"mood": face.visible_mood, "base_mood": face.mood, "auto": face.auto,
                            "robot": face.robot, "touch": touch, "audio": face.audio.status(),
                            "say_id": face.say_id, "saying": face.say_text,
                            "showcase": face.showcase_gap > 0,
                            "moods": list(MOODS), "screen": face.geo})
            elif u.path == "/":
                self._json({"ok": True, "moods": list(MOODS)})
            elif u.path == "/audio":
                self._json({"ok": True, **face.audio.status()})
            else:
                self._json({"ok": False, "reason": "not found"}, 404)

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 <= n <= 8192:
                self._json({"ok": False, "reason": "请求大小无效"}, 400)
                return
            raw = self.rfile.read(n).decode("utf-8", "replace")
            try:
                data = json.loads(raw) if raw.strip().startswith("{") else {"text": raw}
            except json.JSONDecodeError:
                data = {"text": raw}
            path = urllib.parse.urlparse(self.path).path
            if path == "/say":
                if not isinstance(data.get("text"), str):
                    self._json({"ok": False, "reason": "需要文字内容"}, 400)
                    return
                sid = face.say(data.get("text", ""))
                self._json({"ok": True, "say_id": sid})
            elif path == "/mood":
                m = (data.get("mood") or "").strip()
                if m in ("auto", ""):
                    face.showcase_off()
                    self._json({"ok": True, "mood": face.mood, "auto": True})
                elif face.set_mood(m):
                    self._json({"ok": True, "mood": face.mood, "auto": False})
                else:
                    self._json({"ok": False, "reason": f"未知表情 {m}", "moods": list(MOODS)}, 400)
            elif path == "/showcase":
                if data.get("on", True):
                    face.showcase_gap = float(data.get("gap") or 4.5)
                    face.showcase_once = bool(data.get("once"))
                    face.showcase_i, face.showcase_in = -1, 0.3
                    face.showcase_left = len(SHOWCASE) if face.showcase_once else 0
                    self._json({"ok": True, "showcase": True, "gap": face.showcase_gap,
                                "once": face.showcase_once})
                else:
                    face.showcase_off()
                    self._json({"ok": True, "showcase": False, "mood": face.mood})
            elif path == "/poke":
                GLib.idle_add(face.poke)
                self._json({"ok": True})
            elif path == "/audio":
                if data.keys() - {"muted", "speech", "volume"}:
                    self._json({"ok": False, "reason": "支持 muted、speech 和 volume"}, 400)
                    return
                try:
                    face.audio.configure(**data)
                except ValueError as error:
                    self._json({"ok": False, "reason": str(error)}, 400)
                    return
                self._json({"ok": True, **face.audio.status()})
            elif path == "/event":
                tool, phase, event_id = (data.get(key) for key in ("tool", "phase", "id"))
                side = data.get("side", "both")
                if (not isinstance(tool, str) or tool not in COMMANDS or
                    phase not in ("received", "accepted", "rejected", "interrupted") or
                    not isinstance(event_id, str) or not 1 <= len(event_id) <= 80 or
                    side not in ("left", "right", "both")):
                    self._json({"ok": False, "reason": "指令事件参数无效"}, 400)
                    return
                GLib.idle_add(face.command_event, {"tool": tool, "phase": phase, "id": event_id, "side": side})
                self._json({"ok": True})
            else:
                self._json({"ok": False, "reason": "not found"}, 404)

    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


def main():
    ap = argparse.ArgumentParser(description="机器人脸")
    ap.add_argument("--mood", choices=list(MOODS), help="锁定表情（不随机器人状态变）")
    ap.add_argument("--say", help="开场说一句话")
    ap.add_argument("--mute", action="store_true", help="启动时静音")
    ap.add_argument("--no-voice", action="store_true", help="只播放提示音")
    ap.add_argument("--volume", type=int, default=65, metavar="0-100", help="音量（默认 65）")
    ap.add_argument("--voice", help="语音名称（eSpeak 默认 cmn；edge 默认 zh-CN-XiaoxiaoNeural）")
    ap.add_argument("--tts", choices=("espeak", "edge"), default="espeak",
                    help="[TX-Air] 语音引擎；edge = 微软 Edge 朗读（reports/tts，免 key、要联网、有缓存）")
    ap.add_argument("--monitor", help="屏幕序号（默认自动挑方形/HDMI/非主屏）")
    ap.add_argument("--windowed", action="store_true", help="用普通窗口预览")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--mcp", default=os.environ.get("LITE_MCP_URL", "http://127.0.0.1:8765/mcp"))
    ap.add_argument("--token", default=os.environ.get("MCP_AUTH_TOKEN", ""))
    ap.add_argument("--token-file", help="token 文件（也可用环境变量 MCP_TOKEN_FILE）")
    ap.add_argument("--no-mcp", action="store_true", help="不连机器人")
    ap.add_argument("--showcase", nargs="?", const=4.5, type=float, metavar="秒",
                    help="表情巡演循环（默认 4.5 秒一张）")
    ap.add_argument("--no-server", action="store_true", help="不开控制接口")
    ap.add_argument("--panel", metavar="WxH",
                    type=lambda s: tuple(int(v) for v in s.lower().split("x")),
                    help="[TX-Air] 屏上实际只显示窗口左上角 WxH 设备像素时用（如 800x800），脸和触控都只用这块；"
                         "截掉的黑边里放一个退出按钮")
    args = ap.parse_args()
    if not 0 <= args.volume <= 100:
        ap.error("--volume 要在 0–100 之间")

    if not args.token and not args.no_mcp:
        tok = (args.token_file or os.environ.get("MCP_TOKEN_FILE")
               or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "mcp_auth_token.txt"))
        if os.path.exists(tok):
            args.token = open(tok, encoding="utf-8").read().strip()
        elif not args.token:
            print(f"没找到 token 文件 {tok}（可用 --token / MCP_AUTH_TOKEN / --no-mcp）", flush=True)

    audio = AudioFeedback(muted=args.mute, speech=not args.no_voice, volume=args.volume, voice=args.voice,
                          tts=args.tts)
    audio_status = audio.status()
    if not audio_status["player"]:
        print("没找到音频播放器。安装 pipewire-bin 或 alsa-utils 可启用声音。", flush=True)
    elif audio_status["engine"] == "edge":
        print(f"语音引擎 edge（{audio_status['voice']}）", flush=True)
    elif args.tts == "edge":
        print("没找到 reports/tts/.venv 或 edge_face_tts.py，语音不可用", flush=True)
    elif not audio_status["voice"] and not args.no_voice:
        print("没找到 eSpeak NG，当前只有提示音。", flush=True)
    face = Face(args, audio)
    if args.mood:
        face.set_mood(args.mood, auto=False)
    if args.showcase:
        face.showcase_gap = args.showcase
        face.showcase_in = .5
    hour = time.localtime().tm_hour
    greet = "早上好！" if hour < 12 else "下午好！" if hour < 18 else "晚上好！"
    face.say(args.say or f"{greet}欢迎光临！")

    if not args.no_server:
        threading.Thread(target=serve, args=(face, args.port), daemon=True).start()
        print(f"控制接口 http://127.0.0.1:{args.port}  (/say /mood /poke /state /event /audio)", flush=True)
    if not args.no_mcp:
        threading.Thread(target=face.poll_robot, args=(args.mcp, args.token), daemon=True).start()
        print(f"机器人状态 {args.mcp}", flush=True)
    print(f"屏幕 #{face.mon_idx} {face.geo}", flush=True)
    # 主循环偶尔会被合成器/会话事件弄退出（退出码 0、无报错），这里兜底重进
    try:
        while not face.quit:
            Gtk.main()
            if face.quit:
                break
            print("主循环退出了，重建窗口并重进", flush=True)
            time.sleep(1.0)
            try:
                face.make_window()
            except Exception as e:
                print("重建窗口失败:", e, flush=True)
                time.sleep(3.0)
    finally:
        audio.close()


if __name__ == "__main__":
    sys.exit(main())
