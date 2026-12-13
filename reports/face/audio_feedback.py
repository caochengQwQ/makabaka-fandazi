"""Generate short local sound effects and play offline speech away from GTK."""

from array import array
from functools import lru_cache
from io import BytesIO
from math import pi, sin
from pathlib import Path
from shutil import which
from subprocess import DEVNULL, PIPE, Popen, TimeoutExpired
from sys import byteorder
from tempfile import TemporaryDirectory
from threading import Condition, Thread
from time import monotonic
import wave


# Pitch in Hz and duration in seconds. Rests use a pitch of zero.
CUES = {
    "tap":      ((530, .065), (405, .095)),
    "wink":     ((680, .055), (910, .080)),
    "shy":      ((550, .075), (730, .070), (620, .100)),
    "love":     ((525, .085), (660, .090), (790, .155)),
    "drag":     ((480, .055), (600, .055)),
    "release":  ((640, .075),),
    "received": ((575, .075), (755, .105)),
    "planning": ((420, .080), (530, .095)),
    "move":     ((490, .055), (620, .095)),
    "grip":     ((640, .045), (0, .028), (500, .075)),
    "settled":  ((525, .080), (660, .075), (880, .16)),
    "stop":     ((480, .080), (320, .15)),
    "rejected": ((550, .078), (390, .10), (350, .12)),
    "fault":    ((330, .11), (0, .05), (290, .19)),
    "offline":  ((390, .090), (300, .12)),
}
PRIORITY_CUES = {"stop", "fault", "rejected"}


@lru_cache(maxsize=64)
def cue_wav(cue, side, volume):
    rate = 22050
    gains = {"left": (1, .47), "right": (.47, 1), "both": (.78, .78)}[side]
    samples = array("h")
    for pitch, duration in CUES[cue]:
        frames = int(duration * rate)
        for i in range(frames):
            t = i / rate
            envelope = min(1, t / .009, (duration - t) / .04)
            phase = 2 * pi * pitch * t
            value = volume * 65 * envelope * (sin(phase) + .18 * sin(phase * 2))
            samples.extend((round(value * gains[0]), round(value * gains[1])))
    if byteorder != "little":
        samples.byteswap()
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())
    return output.getvalue()


class AudioFeedback:
    """One pending job per lane keeps feedback current during rapid interactions."""

    def __init__(self, *, muted=False, speech=True, volume=65, voice=None, tts="espeak"):
        self.player = ()
        for name, flags in (("paplay", ()), ("pw-play", ()), ("aplay", ("-q",))):
            if path := which(name):
                self.player = (path, *flags)
                break
        native_synth = which("espeak-ng")
        self.synth = native_synth or which("espeak")
        self.voice = voice or ("cmn" if native_synth else "zh")
        # [TX-Air] --tts edge：微软 Edge 朗读（reports/tts/edge_face_tts.py，跑在它自己的 venv 里）
        self.engine = "espeak"
        self.edge = ()
        if tts == "edge":
            tts_dir = Path(__file__).resolve().parent.parent / "tts"
            py, script = tts_dir / ".venv/bin/python", tts_dir / "edge_face_tts.py"
            if py.exists() and script.exists():
                self.engine, self.edge = "edge", (str(py), str(script))
                self.voice = voice or "zh-CN-XiaoxiaoNeural"
                self.synth = None          # edge 失败时不退回 eSpeak（听不懂），只记错误
            else:
                self.synth = None          # 要了 edge 但没装好：不说话，也不退回 eSpeak
        self.condition = Condition()
        self.muted, self.speech, self.volume = muted, speech, volume
        self.pending = {}
        self.active = {}
        self.generation = {"cue": 0, "speech": 0}
        self.workers = {}
        self.last_cue = (None, 0.)
        self.errors = {}
        self.speaking = False
        self.closed = False

    def status(self):
        with self.condition:
            return {"muted": self.muted, "speech": self.speech, "volume": self.volume,
                    "player": Path(self.player[0]).name if self.player else None,
                    "voice": self.voice if (self.synth or self.edge) else None, "engine": self.engine,
                    "speaking": self.speaking, "errors": dict(self.errors)}

    def configure(self, *, muted=None, speech=None, volume=None):
        if muted is not None and type(muted) is not bool:
            raise ValueError("muted 要用布尔值")
        if speech is not None and type(speech) is not bool:
            raise ValueError("speech 要用布尔值")
        if volume is not None and (type(volume) is not int or not 0 <= volume <= 100):
            raise ValueError("volume 要在 0–100 之间")
        with self.condition:
            if muted is not None:
                self.muted = muted
            if speech is not None:
                self.speech = speech
            if volume is not None:
                self.volume = volume
            if self.muted or not self.volume:
                self._cancel("cue")
                self._cancel("speech")
            elif not self.speech:
                self._cancel("speech")

    def toggle(self):
        with self.condition:
            self.configure(muted=not self.muted)
            return self.muted

    def _cancel(self, lane):
        self.pending.pop(lane, None)
        self.generation[lane] += 1
        if lane == "speech":
            self.speaking = False
        process = self.active.get(lane)
        if process:
            try:
                process.terminate()
            except OSError:
                pass

    def close(self):
        with self.condition:
            self.closed = True
            self._cancel("cue")
            self._cancel("speech")
            self.condition.notify_all()
        for worker in self.workers.values():
            worker.join(.35)

    def _queue(self, lane, payload):
        self.pending[lane] = (payload, self.generation[lane], self.volume)
        if lane not in self.workers:
            worker = Thread(target=self._worker, args=(lane,), daemon=True)
            self.workers[lane] = worker
            worker.start()
        self.condition.notify_all()

    def cue(self, name, side="both"):
        with self.condition:
            if self.closed or self.muted or not self.volume or not self.player:
                return
            now = monotonic()
            signature = (name, side)
            if self.last_cue[0] == signature and now - self.last_cue[1] < .18:
                return
            self.last_cue = (signature, now)
            if name in PRIORITY_CUES:
                self._cancel("cue")
            elif "cue" in self.pending and self.pending["cue"][0][0] in PRIORITY_CUES:
                return
            self._queue("cue", (name, side))

    def speak(self, text):
        with self.condition:
            if (self.closed or self.muted or not self.volume or not self.player
                    or not (self.synth or self.edge) or not self.speech):
                return
            self._queue("speech", text)

    def _worker(self, lane):
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.closed or lane in self.pending)
                if self.closed:
                    return
                payload, generation, volume = self.pending.pop(lane)
                if lane == "speech":
                    self.speaking = True
            try:
                with TemporaryDirectory(prefix="lite-face-") as folder:
                    path = Path(folder) / "feedback.wav"
                    if lane == "speech" and self.edge:
                        # 联网合成可能要一两秒；缓存命中几乎是瞬间
                        self._process(lane, generation, (
                            *self.edge, "--voice", self.voice, "--volume", str(volume), "--out", str(path),
                        ), payload.encode("utf-8"), timeout=25)
                    elif lane == "speech":
                        self._process(lane, generation, (
                            self.synth, "-v", self.voice, "-s", "163", "-a", str(volume),
                            "-w", str(path), "--stdin",
                        ), payload.encode("utf-8"))
                    else:
                        path.write_bytes(cue_wav(*payload, volume))
                    if path.exists():
                        with wave.open(str(path)) as wav:
                            timeout = wav.getnframes() / wav.getframerate() + 5
                        self._process(lane, generation, (*self.player, str(path)), timeout=timeout)
                with self.condition:
                    self.errors.pop(lane, None)
            except (OSError, RuntimeError, EOFError, wave.Error) as error:
                with self.condition:
                    self.errors[lane] = str(error)[:160]
            finally:
                if lane == "speech":
                    with self.condition:
                        self.speaking = False

    def _process(self, lane, generation, command, data=None, timeout=5):
        with self.condition:
            if self.closed or generation != self.generation[lane]:
                return None
            proc = Popen(command, stdin=PIPE if data is not None else DEVNULL,
                         stdout=DEVNULL, stderr=PIPE)
            self.active[lane] = proc
        try:
            try:
                _, stderr = proc.communicate(data, timeout=timeout)
            except TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise RuntimeError(f"{Path(command[0]).name} 播放超时") from None
            with self.condition:
                if generation != self.generation[lane]:
                    return None
            if proc.returncode:
                message = stderr.decode("utf-8", "replace").strip()
                raise RuntimeError(message or f"{Path(command[0]).name} 退出码 {proc.returncode}")
        finally:
            with self.condition:
                self.active.pop(lane, None)
