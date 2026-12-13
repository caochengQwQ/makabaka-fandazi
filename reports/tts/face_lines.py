"""[TX-Air] 从 reports/face/robot_face.py 里抽出人脸会说的固定台词（每行一句），给 edge_face_tts.py --prewarm 用。"""
import ast, re, sys
from pathlib import Path

src = Path(__file__).resolve().parent.parent / "face/robot_face.py"
tree = ast.parse(src.read_text(encoding="utf-8"))
CJK = re.compile(r"[一-鿿]")
lines = []
LISTS = {"IDLE_LINES", "SAY_ARMED", "SAY_PLAN", "SAY_IDLE", "SAY_OFFLINE", "SHOWCASE", "COMMANDS"}
CALLS = {"say", "touch_reaction", "apply_robot", "choice"}
for node in ast.walk(tree):
    if isinstance(node, ast.Assign) and any(getattr(t, "id", None) in LISTS for t in node.targets):
        lines += [c.value for c in ast.walk(node.value) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
    elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", None)) in CALLS:
        lines += [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
    elif isinstance(node, ast.Dict):   # command_event 里 rejected / interrupted 的台词
        vals = [v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
        if any("请稍候" in v or "办不到" in v for v in vals):
            lines += vals
for hello in ("早上好！", "下午好！", "晚上好！"):
    lines.append(f"{hello}欢迎光临！")
out = [l for l in dict.fromkeys(lines) if CJK.search(l) and len(l) <= 30 and "{" not in l]
sys.stdout.write("\n".join(out) + "\n")
