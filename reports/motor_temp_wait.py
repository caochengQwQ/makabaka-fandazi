#!/usr/bin/env python3
"""等电机降温：每 60 s 被动读一次 candump（只读，不发帧），记录各电机温度，
所有电机都低于阈值（默认 45 °C）时退出。用法：python3 reports/motor_temp_wait.py [阈值] [间隔秒]"""
import subprocess
import sys
import time

LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 45.0
EVERY = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0


def read() -> dict:
    p = subprocess.run(["timeout", "-s", "INT", "1.5", "candump", "-L", "can0", "can1"],
                       capture_output=True, text=True)
    temps = {}
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) < 3 or "#" not in parts[2]:
            continue
        cid, data = parts[2].split("#", 1)
        c = int(cid, 16)
        if (c >> 24) & 0x1F != 2 or len(data) < 16:
            continue
        temps[(c >> 8) & 0xFF] = int.from_bytes(bytes.fromhex(data)[6:8], "big") / 10
    return temps


while True:
    t = read()
    if t:
        hot = {k: v for k, v in sorted(t.items()) if v >= LIMIT}
        top = sorted(t.items(), key=lambda kv: -kv[1])[:3]
        print(time.strftime("%H:%M:%S"), "最高", top, "超过阈值", hot or "无", flush=True)
        if not hot:
            print("全部低于", LIMIT, "°C", flush=True)
            break
    else:
        print(time.strftime("%H:%M:%S"), "没读到电机帧（CAN 无数据？）", flush=True)
    time.sleep(EVERY)
