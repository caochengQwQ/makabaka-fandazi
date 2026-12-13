#!/usr/bin/env python3
"""实时转发网关里 GPT（Codex）的反馈：跟踪 robot-logs/ 下最新的 jsonl，新请求开始时自动切换。

  python3 reports/codex-http/watch_gpt.py          # 从当前最新的请求开头开始播
  python3 reports/codex-http/watch_gpt.py --tail   # 只看接下来的新内容
只读，不碰机器人和网关。Ctrl+C 退出。
"""
import json
import pathlib
import re
import sys
import time

LOGS = pathlib.Path(__file__).resolve().parent / "robot-logs"
C = {"msg": "\033[1;36m", "cmd": "\033[33m", "ok": "\033[32m", "bad": "\033[31m", "dim": "\033[2m", "hdr": "\033[1;35m", "end": "\033[0m"}


def latest():
    fs = sorted(LOGS.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    return fs[-1] if fs else None


def short_cmd(c: str) -> str:
    c = re.sub(r"^/bin/bash -lc ", "", c).strip("'\"")
    c = re.sub(r"export LITE_TASK=\w+;\s*", "", c)
    c = c.replace('\\"', '"').replace("\\\\", "\\")
    return c if len(c) <= 400 else c[:400] + " …"


def summarize_output(out: str) -> str:
    out = (out or "").strip()
    res = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                d = json.loads(line)
            except ValueError:
                res.append(line[:200])
                continue
            bits = []
            if "ok" in d:
                bits.append("ok" if d["ok"] else "失败")
            for k in ("reason", "done_steps", "n_segments", "arms_gap_min_mm", "warnings", "move_state", "action"):
                if d.get(k) not in (None, "", []):
                    bits.append(f"{k}={d[k]}")
            if "images" in d:
                bits.append(f"images={d['images']}")
            if "log" in d:
                for s in d["log"]:
                    if s.get("type") == "motion":
                        bits.append(f"\n      段{s['seg']} {s.get('steps')} {s.get('duration_s')}s ee={s.get('ee')}")
                    else:
                        bits.append(f"\n      段{s['seg']} 夹爪 " + ", ".join(f"{a}:{(s.get(a) or {}).get('opening_m')}" for a in ('left', 'right') if a in s))
            res.append(" ".join(map(str, bits)) if bits else line[:300])
        elif line:
            res.append(line[:200])
    text = "\n    ".join(res[:12])
    return text if len(text) <= 1500 else text[:1500] + " …"


def show(d: dict) -> None:
    t = time.strftime("%H:%M:%S")
    if "gateway_request" in d:
        msgs = d["gateway_request"].get("messages", [])
        txt = msgs[-1]["content"] if msgs else ""
        print(f"\n{C['hdr']}══ {t} 新任务 ══{C['end']}\n{txt}\n", flush=True)
        return
    typ = d.get("type", "")
    it = d.get("item") or {}
    k = it.get("type")
    if typ == "item.completed" and k == "agent_message":
        print(f"{C['msg']}[{t}] GPT：{it.get('text', '')}{C['end']}", flush=True)
    elif typ == "item.started" and k == "command_execution":
        print(f"{C['cmd']}[{t}] ▶ {short_cmd(it.get('command', ''))}{C['end']}", flush=True)
    elif typ == "item.completed" and k == "command_execution":
        ok = it.get("exit_code") == 0
        print(f"{C['ok'] if ok else C['bad']}    ⮑ exit {it.get('exit_code')}  {summarize_output(it.get('aggregated_output', ''))}{C['end']}", flush=True)
    elif typ == "item.started" and k == "mcp_tool_call":
        print(f"{C['cmd']}[{t}] ▶ MCP {it.get('server', '')}.{it.get('tool', '')} {json.dumps(it.get('arguments'), ensure_ascii=False)[:300]}{C['end']}", flush=True)
    elif typ == "item.completed" and k == "mcp_tool_call":
        r = json.dumps(it.get("result") or it.get("error"), ensure_ascii=False)
        print(f"{C['dim']}    ⮑ {r[:400]}{C['end']}", flush=True)
    elif typ == "item.completed" and k == "reasoning":
        txt = (it.get("text") or "").strip().replace("\n", " ")
        if txt:
            print(f"{C['dim']}[{t}] 思考：{txt[:300]}{C['end']}", flush=True)
    elif typ == "turn.completed":
        print(f"{C['hdr']}══ {t} GPT 本轮结束 ══{C['end']}", flush=True)
    elif "end" in d or typ in ("error", "turn.failed"):
        print(f"{C['hdr']}══ {t} {json.dumps(d, ensure_ascii=False)[:300]} ══{C['end']}", flush=True)


def main() -> None:
    tail = "--tail" in sys.argv
    cur, fh = None, None
    print(f"{C['dim']}跟踪 {LOGS}（Ctrl+C 退出）{C['end']}", flush=True)
    while True:
        f = latest()
        if f and f != cur:
            if fh:
                fh.close()
            cur, fh = f, open(f, encoding="utf-8")
            if tail:
                fh.seek(0, 2)
                tail = False
            print(f"{C['dim']}— 文件 {f.name}{C['end']}", flush=True)
        line = fh.readline() if fh else ""
        if not line:
            time.sleep(0.5)
            continue
        try:
            show(json.loads(line))
        except ValueError:
            pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
