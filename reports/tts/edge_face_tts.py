"""[TX-Air] 人脸语音：edge-tts（微软 Edge 朗读接口，免 key）→ wav，带本地缓存。

用 reports/tts/.venv 里的 python 跑（edge-tts 只装在那个 venv 里）：
    .venv/bin/python edge_face_tts.py --out /tmp/x.wav [--voice zh-CN-XiaoxiaoNeural] [--volume 65] < 文本
    .venv/bin/python edge_face_tts.py --prewarm < 每行一句     只把台词合成进缓存，不输出
人脸（reports/face/audio_feedback.py，--tts edge）每句话起一次这个进程，取消时直接杀掉它。

- 缓存：~/.cache/lite-face/edge/<sha1(音色,语速,音调,文本)>.wav（24 kHz 单声道 16 位，原始音量），
  固定台词合成过一次后断网也能播。
- 音量在本地按 0–100 缩放，不影响缓存。
- 代理：aiohttp trust_env，跟随 HTTPS_PROXY（本机 Clash）。
- 失败退出码非 0，stderr 一行原因；人脸那边只记错误、不说话，不会退回 eSpeak。
"""
import argparse
import asyncio
import hashlib
import subprocess
import sys
import wave
from array import array
from pathlib import Path
from sys import byteorder

CACHE = Path.home() / ".cache/lite-face/edge"
DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
RATE = 24000


def cache_path(text, voice, rate, pitch):
    h = hashlib.sha1("\0".join((voice, rate, pitch, text)).encode("utf-8")).hexdigest()
    return CACHE / f"{h}.wav"


async def _mp3(text, voice, rate, pitch):
    import edge_tts  # 只在 venv 里有
    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch,
                                            connect_timeout=8, receive_timeout=20).stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
    if not audio:
        raise RuntimeError("edge-tts 没有返回音频")
    return bytes(audio)


def synth(text, voice=DEFAULT_VOICE, rate="+0%", pitch="+0Hz"):
    """返回缓存 wav 路径（没有就联网合成并解码）。"""
    path = cache_path(text, voice, rate, pitch)
    if path.is_file():
        return path
    mp3 = asyncio.run(_mp3(text, voice, rate, pitch))
    # 输出裸 PCM、wav 头自己写（ffmpeg 往管道写 wav 时头里长度是空的，wave 模块读不了）
    proc = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16le", "-acodec", "pcm_s16le",
                           "-ar", str(RATE), "-ac", "1", "pipe:1"], input=mp3, capture_output=True, timeout=15)
    if proc.returncode or len(proc.stdout) < RATE // 10:
        raise RuntimeError("ffmpeg 解码失败: " + proc.stderr.decode("utf-8", "replace").strip()[:120])
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(proc.stdout)
    tmp.replace(path)
    return path


def write_scaled(src, out, volume):
    with wave.open(str(src)) as w:
        params, frames = w.getparams(), w.readframes(w.getnframes())
    if volume < 100:
        pcm = array("h", frames)
        if byteorder != "little":
            pcm.byteswap()
        g = max(0, volume) / 100
        pcm = array("h", (int(s * g) for s in pcm))
        if byteorder != "little":
            pcm.byteswap()
        frames = pcm.tobytes()
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(frames)


def main():
    ap = argparse.ArgumentParser(description="edge-tts → wav（人脸语音）")
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    ap.add_argument("--rate", default="+0%")
    ap.add_argument("--pitch", default="+0Hz")
    ap.add_argument("--volume", type=int, default=100)
    ap.add_argument("--out", help="输出 wav")
    ap.add_argument("--prewarm", action="store_true", help="stdin 每行一句，只填缓存")
    args = ap.parse_args()
    text = sys.stdin.read()
    try:
        if args.prewarm:
            lines = list(dict.fromkeys(l.strip() for l in text.splitlines() if l.strip()))
            for line in lines:
                synth(line, args.voice, args.rate, args.pitch)
            print(f"缓存好 {len(lines)} 句 → {CACHE}")
            return 0
        text = text.strip()
        if not text or not args.out:
            print("需要 --out 和 stdin 文本", file=sys.stderr)
            return 2
        write_scaled(synth(text, args.voice, args.rate, args.pitch), args.out, args.volume)
        return 0
    except Exception as e:  # 一行原因给人脸记错
        print(f"{type(e).__name__}: {e}"[:200], file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
