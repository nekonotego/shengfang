"""声坊 · 显卡语音引擎后台进程（Qwen3-TTS / Irodori-TTS）。

由 app.py 用各引擎自己的 Python 环境启动，模型常驻内存。
用法：
  python tts_worker.py --engine qwen    --out-dir ./outputs --port 7862
  python tts_worker.py --engine irodori --out-dir ./outputs --port 7863 --repo ./irodori
  加 --mock 只测试通信，不加载模型（输出一段提示音）。

注意：这个文件里调用模型的部分是照官方 README / infer.py 写的，
写的时候没有条件下载模型实测，第一次在真实机器上运行时可能需要调整。
"""
import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import hmac
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("--engine", required=True, choices=["qwen", "irodori", "chatterbox", "cosyvoice", "align"])
parser.add_argument("--out-dir", required=True)
parser.add_argument("--port", type=int, required=True)
parser.add_argument("--repo", default=None, help="Irodori-TTS 代码所在目录")
parser.add_argument("--mock", action="store_true")
parser.add_argument("--selftest", default=None, help="JSON file: {text, lang, voice, instruct}")
args = parser.parse_args()

for _stream in (sys.stdout, sys.stderr):
    try:  # Windows 控制台默认不是 UTF-8，日语会让 print 直接崩掉
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

OUT = os.path.abspath(args.out_dir)
TOKEN = os.environ.get("SHENGFANG_WORKER_TOKEN", "")   # 主程序启动时给；手动单独运行时为空，只做来源校验
STATE = {"engine": args.engine, "ready": False, "error": None, "device": None, "gpu": None, "speakers": [],
         "load_seconds": None, "last_took": None, "note": ""}
LOCK = threading.Lock()

# ---------------- 用哪块设备 ----------------
# NVIDIA 是正式支持；AMD（ROCm）、Intel（XPU）是实验性；没有可用显卡就用 CPU。
# SHENGFANG_DEVICE=cpu 可以强制用 CPU（CPU 模式，也用来在有显卡的机器上测 CPU 路径）。
DEVICE_PREF = os.environ.get("SHENGFANG_DEVICE", "auto").strip().lower()
if DEVICE_PREF == "cpu":
    # 在 import torch 之前藏起显卡，CosyVoice 这类把 "cuda" 写死在库里的引擎也会乖乖用 CPU
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    os.environ["HIP_VISIBLE_DEVICES"] = "-1"


def pick_device():
    """返回 "cuda"、"xpu" 或 "cpu"。AMD 的 ROCm 版 PyTorch 也走 torch.cuda，所以它也是 "cuda"。"""
    import torch
    if DEVICE_PREF == "cpu":
        torch.cuda.is_available = lambda: False
        if hasattr(torch, "xpu"):
            torch.xpu.is_available = lambda: False
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    xpu = getattr(torch, "xpu", None)
    if xpu is not None and xpu.is_available():
        return "xpu"
    return "cpu"


def is_nvidia():
    """CUDA Graphs 这类只在 NVIDIA 上验证过的加速，只在这里打开。"""
    import torch
    return bool(torch.version.cuda) and not getattr(torch.version, "hip", None) and torch.cuda.is_available()


def gpu_label(dev):
    import torch
    try:
        if dev == "cuda":
            kind = "AMD ROCm" if getattr(torch.version, "hip", None) else "NVIDIA CUDA"
            return "%s · %s" % (kind, torch.cuda.get_device_name(0))
        if dev == "xpu":
            return "Intel XPU · %s" % torch.xpu.get_device_name(0)
    except Exception:
        pass
    return "CPU"


def empty_cache():
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        elif hasattr(torch, "xpu") and torch.xpu.is_available():
            torch.xpu.empty_cache()
    except Exception:
        pass


def set_device(dev, note=None):
    STATE.update(device=dev, gpu=gpu_label(dev))
    if note:
        STATE["note"] = note
    if dev != "cpu" and not is_nvidia():
        print("注意：%s 是实验性支持，没有在实机上验证过" % STATE["gpu"], flush=True)

QWEN_MODELS = {
    "preset": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",   # 预设音色 + 语气指示
    "design": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",   # 用文字描述声音
    "clone": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",           # 用参考音频克隆音色
}
# Qwen3-TTS 本身支持十种语言，模型只有一份，多开几种语言不占额外空间
QWEN_LANG = {"ja": "Japanese", "en": "English", "zh": "Chinese", "ko": "Korean",
             "fr": "French", "es": "Spanish", "it": "Italian",
             "de": "German", "ru": "Russian", "pt": "Portuguese"}
# Irodori-TTS v5-Small（MIT）。NVIDIA 显卡用作者发布的 INT8 权重：1.4 GB，原版 4.7 GB；
# 别的显卡和 CPU 没被作者验证过 INT8，用原版。SF_IRODORI_MODEL 可以改成别的变体。
IRODORI_MODEL_FULL = "Aratako/Irodori-TTS-v5-Small"
IRODORI_MODEL_INT8 = "Aratako/Irodori-TTS-v5-Small-Quantized/int8-weight-only"
IRODORI_CHARS = int(os.environ.get("IRODORI_CHARS", "200"))   # 每段字数上限（v5 单次上限 60 秒）
IRODORI_BATCH = int(os.environ.get("IRODORI_BATCH", "3"))     # 一次合并几段
# v5 的标签：[...] 里是英文的自由描述（表情、笑声、停顿……），<soft>...</soft> 这七个是成对的范围标签。
IRODORI_SCOPED = ("whisper", "emphasis", "soft", "fast", "slow", "stress", "forceful")
IRODORI_TAG_RE = re.compile(r"\[[A-Za-z][^\[\]\n]{0,80}\]|</?(?:%s)>" % "|".join(IRODORI_SCOPED))
# v0.3 及以前的「插入表现」按钮插的是 v4.1 认的 emoji：换成 v5 的标签，老台词不用改
IRODORI_EMOJI_TAGS = {"🤭": "[soft giggle]", "😮‍💨": "[breathy sigh]", "⏸️": "[pause]", "⏸": "[pause]",
                      "👂": "[whispering]", "🥺": "[trembling voice]", "😭": "[tearful, sobbing]",
                      "😪": "[sleepy, drowsy]", "🫶": "[gentle, tender]"}
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\uFE0F\u200D]+")   # 不动 ♪ ☆ 这类日文台词常用的符号


def irodori_text(text):
    """老 emoji 换成 v5 标签，认不出的 emoji 去掉（v5 会把它当字念或者忽略，结果说不准）。"""
    for e, tag in IRODORI_EMOJI_TAGS.items():
        text = text.replace(e, tag)
    return EMOJI_RE.sub("", text)


def split_tagged(text, limit):
    """和 split_sentences 一样切段，但标签算一个字、不会被从中间切开；
    范围标签跨段时，在段尾补上收尾标签、下一段开头重新打开，每段都是完整的。"""
    tags = []

    def hide(m):
        tags.append(m.group(0))
        return chr(0xE000 + len(tags) - 1)
    hidden = IRODORI_TAG_RE.sub(hide, text)
    chunks = [re.sub("[\uE000-\uF8FF]", lambda m: tags[ord(m.group(0)) - 0xE000], c)
              for c in split_sentences(hidden, limit)]
    out, carry = [], []
    for c in chunks:
        c = "".join("<%s>" % t for t in carry) + c
        stack = []
        for m in re.finditer(r"<(/?)(%s)>" % "|".join(IRODORI_SCOPED), c):
            if m.group(1):
                if m.group(2) in stack:
                    stack.remove(m.group(2))
            else:
                stack.append(m.group(2))
        c += "".join("</%s>" % t for t in reversed(stack))
        out.append(re.sub(r"<(%s)>\s*</\1>" % "|".join(IRODORI_SCOPED), "", c).strip())
        carry = stack
    return [c for c in out if c]


def _break_long(part, limit):
    """一句话本身就超长时，优先在逗号、再在空格处断开，都没有就硬切。"""
    if len(part) <= limit:
        return [part]
    out = []
    for piece in re.split(r"(?<=[、，,;；:：])", part):
        piece = piece.strip()
        if not piece:
            continue
        if len(piece) <= limit:
            out.append(piece)
            continue
        words = piece.split(" ")
        if len(words) > 1:
            cur = ""
            for w in words:
                if cur and len(cur) + len(w) + 1 > limit:
                    out.append(cur)
                    cur = ""
                cur += (" " if cur else "") + w
            if cur:
                out.append(cur)
        else:
            out += [piece[i:i + limit] for i in range(0, len(piece), limit)]
    return out


def split_sentences(text, limit):
    """按句切开，再把过长的句子拆小，最后合并成不超过 limit 字的段。"""
    parts = []
    for p in re.split(r"(?<=[。！？!?.\n])", text):
        p = p.strip()
        if p:
            parts += _break_long(p, limit)
    chunks, cur = [], ""
    for p in parts:
        if cur and len(cur) + len(p) > limit:
            chunks.append(cur)
            cur = ""
        cur += (" " if cur and re.search(r"[A-Za-z.!?]$", cur) else "") + p
    if cur:
        chunks.append(cur)
    return chunks


def _stft(x, n_fft, hop, win):
    pad = n_fft // 2
    xp = np.pad(x, pad, mode="reflect")
    n = 1 + (len(xp) - n_fft) // hop
    frames = np.lib.stride_tricks.as_strided(
        xp, shape=(n_fft, n), strides=(xp.strides[0], hop * xp.strides[0]))
    return np.fft.rfft(frames * win[:, None], axis=0)


def _istft(S, hop, win, length):
    n_fft = win.shape[0]
    frames = np.fft.irfft(S, n=n_fft, axis=0) * win[:, None]
    out = np.zeros(n_fft + hop * (S.shape[1] - 1), dtype=np.float64)
    wsum = np.zeros_like(out)
    w2 = win ** 2
    for i in range(S.shape[1]):
        out[i * hop:i * hop + n_fft] += frames[:, i]
        wsum[i * hop:i * hop + n_fft] += w2
    wsum[wsum < 1e-8] = 1e-8
    out /= wsum
    pad = n_fft // 2
    return out[pad:pad + length]


def _vocoder(S, rate, hop, n_fft):
    steps = np.arange(0, S.shape[1] - 1, rate)
    out = np.zeros((S.shape[0], len(steps)), dtype=complex)
    adv = hop * 2 * np.pi * np.arange(S.shape[0]) / n_fft
    phase = np.angle(S[:, 0])
    for i, step in enumerate(steps):
        k = int(step)
        frac = step - k
        mag = (1 - frac) * np.abs(S[:, k]) + frac * np.abs(S[:, k + 1])
        out[:, i] = mag * np.exp(1j * phase)
        d = np.angle(S[:, k + 1]) - np.angle(S[:, k]) - adv
        d -= 2 * np.pi * np.round(d / (2 * np.pi))
        phase = phase + adv + d
    return out


def apply_pitch(audio, sr, semitones, n_fft=2048, hop=512):
    """音高微调（半音），时长不变。相位声码器 + 重采样，只用 numpy。"""
    try:
        semitones = float(semitones or 0)
    except (TypeError, ValueError):
        return audio
    if abs(semitones) < 0.01 or len(audio) < n_fft * 2:
        return audio
    before = float(np.abs(audio).max())
    r = 2.0 ** (semitones / 12.0)
    win = np.hanning(n_fft)
    S = _stft(np.asarray(audio, dtype=np.float64), n_fft, hop, win)
    S = _vocoder(S, 1.0 / r, hop, n_fft)                   # 先把时间拉长 r 倍
    y = _istft(S, hop, win, int(round(len(audio) * r)))
    idx = np.arange(0, len(y) - 1, r)                      # 再按 r 倍快放，音高升 r 倍
    y = np.interp(idx, np.arange(len(y)), y)
    peak = float(np.abs(y).max())
    if peak > 0 and peak > before:                         # 移调会抬高峰值，压回去免得破音
        y = y * (before / peak)
    return y.astype(np.float32)


def apply_speed(audio, speed):
    """语速（v0.3）：Irodori 自己按时长缩放，其他引擎生成后变速，音高不变。"""
    try:
        speed = float(speed or 1.0)
    except (TypeError, ValueError):
        return audio
    if args.engine == "irodori" or abs(speed - 1.0) < 0.005:
        return audio
    import audio_post                                     # 和本文件同目录，只依赖 numpy
    return audio_post.time_stretch(audio, max(0.5, min(2.0, speed)))


def save(audio, sr, tag):
    """audio: 一维 numpy float 数组"""
    import soundfile as sf
    os.makedirs(OUT, exist_ok=True)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{tag}-{uuid.uuid4().hex[:10]}.wav"
    sf.write(os.path.join(OUT, name), audio, sr)
    return name, round(len(audio) / sr, 1)


# ---------------- 模拟引擎（只测通信） ----------------

class Mock:
    speakers = ["mock_a", "mock_b"]

    def load(self):
        STATE.update(device="mock", speakers=self.speakers)

    def synth(self, req):
        import numpy as np
        # 时长跟着字数走（每字约 0.12 秒，至少 0.6 秒），身份音频、字幕这些按长度判断的功能才测得到
        n = len(str(req.get("text", "")).strip())
        dur = max(0.6, min(30.0, 0.12 * n))
        t = np.arange(int(24000 * dur)) / 24000
        a = 0.3 * np.sin(2 * np.pi * 330 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
        return a.astype("float32"), 24000


# ---------------- Qwen3-TTS ----------------

class Qwen:
    """两个模型（预设音色 / 声音设计）按需加载，同一时间显存里只留一个。

    有 NVIDIA 显卡时用 faster-qwen3-tts：同一套模型权重，用 CUDA Graphs 把每一步解码
    录成一张图重放。RTX 5060 Laptop 上实测从 0.11 倍实时提到 1.3 倍实时，约快 11 倍
    （一句 5 秒的法语从 42 秒降到 3.8 秒），显存只多 0.3 GB。不需要 flash-attention。
    没有显卡、或这个包没装上时，退回官方的 qwen_tts，功能一样，只是慢。
    """

    def __init__(self):
        self.model = None
        self.mode = None
        self.fast = False
        self.dev = "cpu"

    def _load(self, mode):
        import torch
        if self.mode == mode:
            return
        self.model = None
        dev = pick_device()
        empty_cache()
        if is_nvidia():
            try:
                from faster_qwen3_tts import FasterQwen3TTS
                self.model = FasterQwen3TTS.from_pretrained(QWEN_MODELS[mode], device="cuda",
                                                            dtype=torch.bfloat16)
                self.fast = True
                self._warmup(mode)
            except ImportError:
                self.model = None
        if self.model is None:
            from qwen_tts import Qwen3TTSModel
            if dev == "cuda":
                kw = dict(device_map="cuda:0", dtype=torch.bfloat16)
            elif dev == "xpu":
                kw = dict(device_map="xpu", dtype=torch.bfloat16)
            else:
                kw = dict(device_map="cpu", dtype=torch.float32)
            self.model = Qwen3TTSModel.from_pretrained(QWEN_MODELS[mode], **kw)
            self.fast = False
        self.mode = mode
        self.dev = dev
        STATE["note"] = "faster-qwen3-tts（CUDA Graphs）" if self.fast else "qwen_tts（未加速）"

    def _warmup(self, mode):
        """加载后先空跑一次。第一次生成要捕获 CUDA 图，会打乱随机数：实测同一个种子，
        第一次和之后的输出不一样，而之后每次都逐点相同。"角色"靠种子固定说话人，
        所以必须把这第一次在加载时就用掉，别让它落在用户的生成上。"""
        if hasattr(self.model, "warmup"):
            self.model.warmup()
        if mode == "preset":
            self.model.generate_custom_voice(text="Hello.", speaker="Ryan", language="English")
        elif mode == "design":
            self.model.generate_voice_design(text="Hello.", instruct="A calm adult voice.", language="English")

    def load(self):
        import torch
        self._load("preset")
        set_device(self.dev)
        STATE.update(speakers=list(self.model.get_supported_speakers() or [])
                     if hasattr(self.model, "get_supported_speakers") else [])

    def synth(self, req):
        import numpy as np
        import torch
        ref = req.get("ref_wav")
        mode = "clone" if ref else ("design" if req.get("voice") == "design" else "preset")
        self._load(mode)
        lang = QWEN_LANG.get(req.get("lang", "ja"), "Auto")
        instruct = (req.get("instruct") or "").strip()
        ref_text = (req.get("ref_text") or "").strip()
        if mode == "design" and not instruct:
            raise ValueError("请先填写声音描述")
        pieces, sr = [], None
        for chunk in split_sentences(req["text"], 300):
            if req.get("seed") is not None:
                torch.manual_seed(int(req["seed"]))
            if mode == "clone":
                # 有参考文本时用 ICL 模式（更像），没有就只用说话人向量。两个库的参数名不一样
                only_xvec = {"xvec_only": not ref_text} if self.fast else {"x_vector_only_mode": not ref_text}
                wavs, sr = self.model.generate_voice_clone(
                    text=chunk, language=lang, ref_audio=ref,
                    ref_text=ref_text or ("" if self.fast else None), **only_xvec)
            elif mode == "design":
                wavs, sr = self.model.generate_voice_design(text=chunk, language=lang, instruct=instruct)
            elif instruct:
                wavs, sr = self.model.generate_custom_voice(text=chunk, language=lang, speaker=req["voice"], instruct=instruct)
            else:
                wavs, sr = self.model.generate_custom_voice(text=chunk, language=lang, speaker=req["voice"])
            pieces.append(np.asarray(wavs[0], dtype="float32").reshape(-1))
            pieces.append(np.zeros(int(sr * 0.12), dtype="float32"))
        return np.concatenate(pieces[:-1]), sr


# ---------------- Chatterbox（英语主力）----------------

class Chatterbox:
    """Resemble AI 的 Chatterbox。MIT 许可，盲测里胜过 ElevenLabs，350M–500M 很轻。

    输出带 PerTh 水印：嵌在人耳听不见的频段里，用来标明这段是 AI 生成的。
    我们不去掉它——听不见、不限制商用，而抹掉合成语音的来源标记只会给
    深度伪造检测添乱。
    """

    def __init__(self):
        self.model = None
        self._kw = None          # generate() 到底收哪些参数，运行时问它

    def load(self):
        import torch
        from chatterbox.tts import ChatterboxTTS
        dev = pick_device()
        if dev == "xpu":
            # chatterbox 只在 cpu/mps 时把权重先读进内存，其他设备直接按 CUDA 读，
            # 没有 CUDA 的 Intel 显卡上会读失败。所以先在 CPU 上建好，再整体搬到 xpu。
            self.model = ChatterboxTTS.from_pretrained(device="cpu")
            for part in ("t3", "s3gen", "ve"):
                setattr(self.model, part, getattr(self.model, part).to(dev))
            if getattr(self.model, "conds", None) is not None:
                self.model.conds = self.model.conds.to(dev)
            self.model.device = dev
        else:
            self.model = ChatterboxTTS.from_pretrained(device=dev)
        import inspect
        try:
            self._kw = set(inspect.signature(self.model.generate).parameters)
        except (TypeError, ValueError):
            self._kw = set()
        print("chatterbox generate 支持的参数: %s" % sorted(self._kw), flush=True)
        wm = self._watermark_state()
        set_device(dev)
        STATE.update(sr=getattr(self.model, "sr", None), watermark=wm)

    @staticmethod
    def _watermark_state():
        """确认 PerTh 水印确实在工作，而不是一个空壳。

        README、THIRD_PARTY.md 和三份上手说明里都写了"输出带听不见的
        PerTh 水印"。而 perth 这个包在某些 Python 版本上装成了空壳
        （PerthImplicitWatermarker 是 None），模型照样能跑、照样出声，
        只是水印没了——文档就成了一句假话。所以这里明着验一次，
        验不过就把话说出来，而不是让它静悄悄地名不副实。
        """
        try:
            import perth
        except Exception as e:
            print("注意：没有 perth，输出不带 PerTh 水印（%s）" % e, flush=True)
            return "缺少 perth，输出不带水印"
        w = getattr(perth, "PerthImplicitWatermarker", None)
        if not callable(w):
            print("注意：perth 装成了空壳，输出不带 PerTh 水印", flush=True)
            return "perth 是空壳，输出不带水印"
        try:
            inst = w()
        except Exception as e:
            print("注意：PerTh 水印初始化失败，输出不带水印（%s）" % e, flush=True)
            return "水印初始化失败，输出不带水印"
        if not hasattr(inst, "apply_watermark"):
            print("注意：PerTh 对象没有 apply_watermark，输出不带水印", flush=True)
            return "水印接口不对，输出不带水印"
        print("PerTh 水印可用", flush=True)
        return "可用"

    def synth(self, req):
        import numpy as np
        import torch
        ref = req.get("ref_wav")
        # 文档把这个参数叫 cfg，源码里也可能是 cfg_weight——不赌名字，按签名给
        extra = {}
        if "exaggeration" in self._kw:
            extra["exaggeration"] = float(req.get("emotion") or 0.5)
        for name in ("cfg_weight", "cfg"):
            if name in self._kw:
                extra[name] = float(req.get("cfg_caption") or 0.5)
                break
        if ref and "audio_prompt_path" in self._kw:
            extra["audio_prompt_path"] = ref

        pieces = []
        sr = getattr(self.model, "sr", 24000)
        for chunk in split_sentences(req["text"], 300):
            if req.get("seed") is not None:
                torch.manual_seed(int(req["seed"]))
            wav = self.model.generate(chunk, **extra)
            a = wav.detach().cpu().numpy() if hasattr(wav, "detach") else np.asarray(wav)
            pieces.append(np.asarray(a, dtype="float32").reshape(-1))
            pieces.append(np.zeros(int(sr * 0.12), dtype="float32"))
        return np.concatenate(pieces[:-1]), sr


# ---------------- CosyVoice 3（中文主力）----------------

# 官方示例里每句话都带这个前缀，模型是按这个格式训的，不能省


# CosyVoice3 的 LLM 里有硬断言：text 或 prompt_text 里必须出现 <|endofprompt|>
# （token 151646），否则线程直接挂掉，然后下游卷积拿到空序列报一个看不懂的
# "Kernel size can't be greater than actual input size"。
# eop 之前的部分被当作系统提示，之后的才是参考文字稿，所以前缀要放在最前面。
COSY_PREFIX = "You are a helpful assistant.<|endofprompt|>"


class CosyVoice:
    """阿里通义的 CosyVoice 3（Fun-CosyVoice3-0.5B）。Apache 2.0，中文最强，带方言。

    零样本模型：每次生成都要一段参考音频，没有"内置音色"这回事。
    仓库自带一段默认参考，所以装好就能出声；要自己的声线就先克隆一个。

    声线稳定靠 add_zero_shot_spk：参考音频只抽一次说话人向量，存下来复用。
    这比靠随机种子可靠——种子只固定随机性，说话人向量才真正决定音色。
    """

    # 仓库自带的参考音频，文字稿抄自官方 example.py。它是中文的，
    # 所以拿它读韩语/法语时属于跨语言，必须走 cross_lingual。
    DEFAULT_REF_TEXT = "希望你以后能够做的比我还好呦。"
    DEFAULT_REF_LANG = "zh"
    # 注意：<|zh|> <|en|> 这种语言标记只有初代 CosyVoice 用。CosyVoice3 的官方示例里
    # cross_lingual 只带 COSY_PREFIX，不标语言；标了它会把「zh」念出来
    # （v0.3 听写校对实测：每句中文开头多出「ZH」「zh」「Zhi」）。

    def __init__(self):
        self.model = None
        self.default_ref = None
        self.default_ref_text = ""
        self._spks = {}          # 参考音频 -> 存好的说话人 id

    def load(self):
        import torch
        repo = os.path.abspath(args.repo or os.path.join(os.path.dirname(__file__), "cosyvoice"))
        # 官方示例要求把 Matcha-TTS 加进路径
        sys.path.insert(0, os.path.join(repo, "third_party", "Matcha-TTS"))
        sys.path.insert(0, repo)
        self._patch_torchaudio_load()
        dev = pick_device()
        if dev == "xpu":
            # CosyVoice 在库里把 "cuda" 写死了，Intel 显卡用不上，只能 CPU
            dev = "cpu"
        from cosyvoice.cli.cosyvoice import AutoModel
        model_dir = os.path.join(repo, "pretrained_models", "Fun-CosyVoice3-0.5B")
        if not os.path.isdir(model_dir):
            raise RuntimeError("找不到模型目录 %s，先跑一次安装" % model_dir)
        self.model = AutoModel(model_dir=model_dir)
        cand = os.path.join(repo, "asset", "zero_shot_prompt.wav")
        if os.path.exists(cand):
            self.default_ref = cand
            self.default_ref_text = self.DEFAULT_REF_TEXT
        set_device(dev, None if dev != "cpu" or pick_device() != "xpu" else
                   "CosyVoice 只能用 NVIDIA / AMD 显卡，Intel 显卡上改用 CPU")
        STATE.update(sr=getattr(self.model, "sample_rate", None),
                     needs_ref=self.default_ref is None)

    @staticmethod
    def _patch_torchaudio_load():
        """让 torchaudio.load 走 soundfile。

        torchaudio 2.10 把旧后端拆掉了，load() 一律转给 TorchCodec，
        连 backend="soundfile" 都不再管用；而 TorchCodec 在 Windows 上
        还要另配 FFmpeg 的动态库，很容易装不上。
        CosyVoice 只在一个地方读 wav（utils/file_utils.load_wav），
        所以在这里换掉 load 比去改它的仓库干净——重新 clone 也不会丢。
        """
        import numpy as np
        import soundfile as sf
        import torch
        import torchaudio
        if getattr(torchaudio.load, "_shengfang_shim", False):
            return

        def load(path, *a, **kw):
            data, sr = sf.read(str(path), dtype="float32", always_2d=True)
            # torchaudio 给的是 [声道, 采样点]，soundfile 给的是反的
            return torch.from_numpy(np.ascontiguousarray(data.T)), sr

        load._shengfang_shim = True
        torchaudio.load = load
        print("已把 torchaudio.load 换成 soundfile（2.10 去掉了旧后端）", flush=True)

    def _spk_id(self, ref, ref_text):
        """把参考音频注册成一个固定说话人，返回它的 id（注册不了就返回 None）。"""
        if not hasattr(self.model, "add_zero_shot_spk") or not ref_text:
            return None
        key = os.path.abspath(ref) + "|" + ref_text
        if key in self._spks:
            return self._spks[key]
        sid = "sf_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
        try:
            if self.model.add_zero_shot_spk(ref_text, ref, sid) is True:
                self._spks[key] = sid
                return sid
        except Exception as e:
            print("add_zero_shot_spk 失败，退回每次传参考音频：%s" % e, flush=True)
        self._spks[key] = None
        return None

    def synth(self, req):
        import numpy as np
        import torch
        ref = req.get("ref_wav") or self.default_ref
        if not ref:
            raise ValueError("CosyVoice 每次生成都要一段参考音频，请先克隆一个音色")
        # 用自带参考时，文字稿是已知的
        ref_text = (req.get("ref_text") or "").strip()
        ref_lang = (req.get("ref_lang") or "").strip().lower()
        if os.path.abspath(ref) == os.path.abspath(self.default_ref or ""):
            ref_text = ref_text or self.default_ref_text
            ref_lang = ref_lang or self.DEFAULT_REF_LANG
        instruct = (req.get("instruct") or "").strip()
        if instruct and "<|endofprompt|>" not in instruct:
            # 官方 example.py 的写法是「You are a helpful assistant. 请用…说一句话。<|endofprompt|>」。
            # 缺了开头那句，CosyVoice3 会把指示语念出来或跑飞（实测「小声」生成了 10 秒的碎片）。
            if not instruct.lower().startswith("you are a helpful assistant"):
                instruct = "You are a helpful assistant. " + instruct
            instruct += "<|endofprompt|>"
        pieces = []
        sr = getattr(self.model, "sample_rate", 24000)
        for chunk in split_sentences(req["text"], 300):
            if req.get("seed") is not None:
                torch.manual_seed(int(req["seed"]))
            # 要生成的语言和参考音频的语言不是一回事时，必须走 cross_lingual。
            # 用 zero_shot 硬读会让 LLM 跑飞：拿中文参考读韩语，实测十一分钟
            # 都出不来一句，既不报错也不结束。
            want = (req.get("lang") or "zh").split("-")[0].lower()
            cross = bool(ref_lang) and want != ref_lang

            if instruct:
                gen = self.model.inference_instruct2(chunk, instruct, ref, stream=False)
            elif ref_text and not cross:
                gen = self.model.inference_zero_shot(
                    chunk, COSY_PREFIX + ref_text, ref, stream=False)
            else:
                # 跨语言，或者不知道参考音频说了什么：走跨语种模式（CosyVoice3 不标语言）
                gen = self.model.inference_cross_lingual(COSY_PREFIX + chunk, ref, stream=False)
            for j in gen:
                a = j["tts_speech"]
                a = a.detach().cpu().numpy() if hasattr(a, "detach") else np.asarray(a)
                pieces.append(np.asarray(a, dtype="float32").reshape(-1))
            pieces.append(np.zeros(int(sr * 0.12), dtype="float32"))
        return np.concatenate(pieces[:-1]), sr

# ---------------- Irodori-TTS ----------------

class Irodori:
    """Irodori-TTS v5：声音来自参考录音或「声音描述」（二选一），演法来自「风格描述」和文中的标签。"""

    def load(self):
        if not args.repo:
            raise RuntimeError("缺少 --repo")
        repo = os.path.abspath(args.repo)
        if not os.path.isfile(os.path.join(repo, "irodori_tts", "request.py")):
            # 0.3.1 及以前装的是 v4.1 的代码，和 v5 的模型不兼容
            raise RuntimeError("Irodori 还是旧版（v4.1）：请重新运行一次 setup_irodori，升级到 v5")
        os.chdir(repo)
        sys.path.insert(0, repo)
        from irodori_tts.inference_runtime import InferenceRuntime, RuntimeKey, download_hf_checkpoint
        device = pick_device()
        model = os.environ.get("SF_IRODORI_MODEL") or (
            IRODORI_MODEL_INT8 if device == "cuda" and is_nvidia() else IRODORI_MODEL_FULL)
        # bf16 只在 CUDA / XPU 上可用；INT8 权重作者要求配 bf16
        precision = "bf16" if device in ("cuda", "xpu") else "fp32"
        ckpt = download_hf_checkpoint(model)
        self.runtime = InferenceRuntime.from_key(RuntimeKey(
            checkpoint=str(ckpt), model_device=str(device), codec_device=str(device),
            model_precision=precision))
        STATE["model"] = model
        set_device(str(device))

    def _req(self, text, voice, style, refs, duration_scale, seed, want_speaker, want_caption):
        """组装一个 v5 请求。refs 是参考音频路径列表；有参考录音时不能再给声音描述。"""
        from irodori_tts.inference_runtime import SamplingRequest
        refs = list(refs or [])
        where = {"ref_wav": refs[0]} if len(refs) == 1 else ({"ref_wavs": refs} if refs else {})
        # 界面上的「描述强度」（默认 3）同时管声音描述和风格描述；风格的默认是 5，跟着同样的幅度挪
        return SamplingRequest(
            text=text, voice_caption=(voice or None) if not refs else None, style_caption=style or None,
            duration_scale=duration_scale, seed=seed,
            cfg_scale_speaker=want_speaker, cfg_scale_voice=want_caption,
            cfg_scale_style=min(10.0, max(1.0, 5.0 + want_caption - 3.0)), **where)

    def _run(self, reqs, batch=IRODORI_BATCH):
        """同设置的句子可以合并成一次调用，省掉按句重复编码参考音色的开销。
        显存不够就自动退回逐句，不让长文直接失败。"""
        out, i = [], 0
        while i < len(reqs):
            group = reqs[i:i + batch]
            try:
                out.extend(self.runtime.synthesize_batch(group, log_fn=None))
            except Exception as e:
                if len(group) == 1:
                    raise
                print("BATCH fallback (%s: %s)，改成逐句" % (type(e).__name__, e), flush=True)
                empty_cache()
                batch = 1
                continue
            i += len(group)
            print("  irodori %d/%d 段完成" % (len(out), len(reqs)), flush=True)
        return out

    def synth(self, req):
        import numpy as np
        import soundfile as sf
        voice = (req.get("instruct") or "").strip()      # 声音描述（预置音色就是它）
        style = (req.get("style") or "").strip()         # 演法：情绪、导演备注
        speed = float(req.get("speed") or 1.0)
        dscale = 1.0 / speed
        seed = req.get("seed")
        want_speaker = float(req.get("cfg_speaker") or 5.0)   # 越大越贴近参考录音
        want_caption = float(req.get("cfg_caption") or 3.0)   # 越大越照着文字描述演
        given = list(req.get("ref_wavs") or ([req["ref_wav"]] if req.get("ref_wav") else []))
        if given and voice:
            # v5 不能同时用参考录音和声音描述：克隆音色上写的描述只能当演法用
            style, voice = (voice + " " + style).strip(), ""
        chunks = split_tagged(irodori_text(req["text"]), IRODORI_CHARS)
        tmp_ref = os.path.join(OUT, "_irodori_ref.wav")
        made = []

        def batch(refs, texts, v):
            return self._run([self._req(t, v, style, refs, dscale, seed, want_speaker, want_caption) for t in texts])

        def pcm(r):
            a = r.audio.detach().to("cpu").float()
            return (a.mean(dim=0) if a.dim() > 1 else a).numpy().astype("float32"), int(r.sample_rate)

        if given:
            # 有参考录音：所有句子设置相同，可以一次批量跑完
            made = [pcm(r) for r in batch(given, chunks, "")]
        else:
            # 只靠文字描述：同一段描述换个句子就可能换个人，所以先生成第一段，再拿它当参考音色
            first = pcm(batch([], chunks[:1], voice)[0])
            made.append(first)
            if len(chunks) > 1:
                os.makedirs(OUT, exist_ok=True)
                sf.write(tmp_ref, first[0], first[1])
                made += [pcm(r) for r in batch([tmp_ref], chunks[1:], "")]
                os.remove(tmp_ref)

        sr = made[0][1]
        gap = np.zeros(int(sr * 0.12), dtype="float32")
        pieces = []
        for a, _ in made:
            pieces.append(a)
            pieces.append(gap)
        return np.concatenate(pieces[:-1]), sr


# ---------------- 对齐与校对（v0.3）----------------

ALIGN_LANG = {"ja": "Japanese", "en": "English", "zh": "Chinese", "ko": "Korean", "fr": "French",
              "es": "Spanish", "it": "Italian", "de": "German", "pt": "Portuguese", "ru": "Russian"}


class Align:
    """Qwen3-ForcedAligner-0.6B：已知台词 + 音频 → 每个字（词）的起止时间。
    Qwen3-ASR-0.6B：听写，用来校对生成的版本有没有念错。两个都是 Apache 2.0。"""

    ALIGNER = "Qwen/Qwen3-ForcedAligner-0.6B"
    ASR = "Qwen/Qwen3-ASR-0.6B"

    def __init__(self):
        self.aligner = None
        self.asr = None
        self.dev = "cpu"

    def _dtype(self):
        import torch
        return torch.bfloat16 if self.dev != "cpu" else torch.float32

    def load(self):
        from qwen_asr import Qwen3ForcedAligner
        self.dev = pick_device()
        set_device(self.dev)
        self.aligner = Qwen3ForcedAligner.from_pretrained(self.ALIGNER, dtype=self._dtype(),
                                                          device_map=self.dev if self.dev != "cpu" else "cpu")
        self._load_asr()            # 两个都在「加载」阶段下好、载好：第一次听写不会卡在下载上超时

    def _load_asr(self):
        if self.asr is None:
            from qwen_asr import Qwen3ASRModel
            # 台词最长 5000 字；token 上限给小了，长句的听写会被截断，被误判成念错
            self.asr = Qwen3ASRModel.from_pretrained(self.ASR, dtype=self._dtype(),
                                                     device_map=self.dev if self.dev != "cpu" else "cpu",
                                                     max_new_tokens=6144)

    def align(self, path, text, lang):
        import soundfile as sf
        audio, sr = sf.read(path, dtype="float32", always_2d=False)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        res = self.aligner.align(audio=(audio, sr), text=text, language=ALIGN_LANG.get(lang, "English"))
        # 返回 [ForcedAlignResult(items=[ForcedAlignItem(text, start_time, end_time), ...])]：
        # 日语、英语按词，中文按字
        r = res[0] if isinstance(res, (list, tuple)) and res else res
        items = getattr(r, "items", r)
        if items and isinstance(items[0], (list, tuple)):
            items = items[0]
        units = [{"text": getattr(x, "text", ""), "start": float(getattr(x, "start_time", 0) or 0),
                  "end": float(getattr(x, "end_time", 0) or 0)} for x in items]
        dur = len(audio) / sr
        if units and max(u["end"] for u in units) > dur * 5:      # 万一单位是毫秒
            for u in units:
                u["start"] /= 1000.0
                u["end"] /= 1000.0
        return units, round(dur, 3)

    def transcribe(self, path, lang):
        self._load_asr()
        res = self.asr.transcribe(audio=path, language=ALIGN_LANG.get(lang))
        r = res[0] if isinstance(res, (list, tuple)) else res
        return getattr(r, "text", str(r))


class MockAlign:
    """测试用：每个字（英文每个词）平均分配时间；听写原样返回一个固定句子。"""

    def load(self):
        STATE.update(device="mock")

    def align(self, path, text, lang):
        import soundfile as sf
        info = sf.info(path)
        toks = text.split() if lang not in ("ja", "zh") else [c for c in text if c.strip() and c not in "。、，！？!?.,"]
        step = info.duration / max(1, len(toks))
        return [{"text": t, "start": round(i * step, 3), "end": round((i + 0.9) * step, 3)}
                for i, t in enumerate(toks)], round(info.duration, 3)

    def transcribe(self, path, lang):
        return os.environ.get("SHENGFANG_MOCK_ASR", "")


if args.engine == "align":
    ENGINE = MockAlign() if args.mock else Align()
else:
    ENGINE = Mock() if args.mock else {"qwen": Qwen, "irodori": Irodori,
                                       "chatterbox": Chatterbox,
                                       "cosyvoice": CosyVoice}[args.engine]()


def load():
    try:
        t0 = time.time()
        ENGINE.load()
        STATE["load_seconds"] = round(time.time() - t0, 1)
        STATE["ready"] = True
        print("LOADED device=%s (%s) in %ss" % (STATE["device"], STATE["gpu"], STATE["load_seconds"]), flush=True)
    except Exception as e:
        import traceback
        traceback.print_exc()
        STATE["error"] = f"{type(e).__name__}: {e}"


if args.selftest:
    import traceback
    req = json.loads(open(os.path.abspath(args.selftest), encoding="utf-8").read())
    req.setdefault("speed", 1.0)
    print("SELFTEST engine=%s req=%s" % (args.engine, json.dumps(req)), flush=True)
    try:
        ENGINE.load()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
    print("LOADED device=%s (%s)" % (STATE["device"], STATE["gpu"]), flush=True)
    try:
        audio, sr = ENGINE.synth(req)
    except Exception:
        traceback.print_exc()
        sys.exit(2)
    audio = apply_pitch(audio, sr, req.get("pitch"))
    name, seconds = save(audio, sr, args.engine + "-selftest")
    print("OK file=%s seconds=%s sr=%s" % (name, seconds, sr), flush=True)
    sys.exit(0)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionError):
            pass

    def _local(self):
        """Host 必须是本机名字、不能带 Origin：浏览器里的网页（包括 DNS 重绑定过来的）一律不收。"""
        host = (self.headers.get("Host") or "").strip().lower()
        host = host[1:host.find("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost", "::1") and self.headers.get("Origin") is None

    def _authorized(self):
        """会生成、会退出的请求还要带主程序给的令牌，并且声明是 JSON——
        以前不管请求格式拿到就当 JSON 解析，网页用 text/plain 就能绕过浏览器预检直接驱动引擎。"""
        if not self._local():
            return False
        if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
            return False
        if not TOKEN:
            # 主程序启动引擎时一定会给令牌（SHENGFANG_WORKER_TOKEN）。没有令牌说明是手工
            # 拉起来的，那本机上任何程序都能驱动它——包括你打开的网页里的脚本。
            # 以前这种情况一律放行，等于白送一个无人看守的生成接口。
            return False
        return hmac.compare_digest(self.headers.get("X-Shengfang-Token", ""), TOKEN)

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "只接受本机访问"})
        self._send(200, STATE)

    def do_POST(self):
        if not self._authorized():
            return self._send(403, {"error": "拒绝：缺少令牌或来源不对"})
        if self.path.rstrip("/") == "/shutdown":
            self._send(200, {"ok": True})
            threading.Timer(0.2, lambda: os._exit(0)).start()
            return
        if not STATE["ready"]:
            return self._send(503, {"error": STATE["error"] or "模型还在加载"})
        if args.engine == "align":
            return self._align_post()
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if not str(req.get("text", "")).strip():
                return self._send(400, {"error": "文本不能为空"})
            t0 = time.time()
            with LOCK:
                audio, sr = ENGINE.synth(req)
                audio = apply_pitch(audio, sr, req.get("pitch"))
                audio = apply_speed(audio, req.get("speed"))
            name, seconds = save(audio, sr, args.engine)
            took = round(time.time() - t0, 1)
            STATE["last_took"] = took
            print("GEN took=%ss audio=%ss ratio=%.2fx" % (took, seconds, (took / seconds) if seconds else 0), flush=True)
            self._send(200, {"file": name, "seconds": seconds, "took": took})
        except Exception as e:
            self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def _align_post(self):
        """对齐组件：/align（file、text、lang → 逐字时间 + 元音）和 /transcribe（file、lang → 听写文字）。
        file 只能是输出文件夹里的文件名。"""
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            name = os.path.basename(str(req.get("file") or ""))
            path = os.path.join(OUT, name)
            if not name or not os.path.isfile(path):
                return self._send(404, {"error": "找不到音频文件"})
            lang = str(req.get("lang") or "en")[:5]
            t0 = time.time()
            with LOCK:
                if self.path.rstrip("/") == "/transcribe":
                    heard = ENGINE.transcribe(path, lang)
                    out = {"text": heard, "took": round(time.time() - t0, 2)}
                    want = str(req.get("text") or "").strip()
                    if want:                                    # 读音比对的库装在这个环境里
                        try:
                            import subs
                            out["score"] = subs.check_score(want, heard, lang)
                        except Exception as e:
                            print("校对分数算不出来：%s" % e, flush=True)
                    return self._send(200, out)
                if self.path.rstrip("/") != "/align":
                    return self._send(404, {"error": "没有这个接口"})
                text = str(req.get("text") or "").strip()
                if not text:
                    return self._send(400, {"error": "文本不能为空"})
                units, dur = ENGINE.align(path, text, lang)
            try:
                import subs                                     # 和本文件同目录
                subs.reading_vowels(units, text, lang)
            except Exception as e:                             # 读音库出问题不影响时间本身
                print("读音推不出来：%s" % e, flush=True)
            self._send(200, {"units": units, "duration": dur, "took": round(time.time() - t0, 2)})
        except Exception as e:
            self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass


if not TOKEN:
    print("注意：没有 SHENGFANG_WORKER_TOKEN，本进程只回状态，不接受生成请求。"
          "手工调试时请设置这个环境变量（任意 32 位以上的随机字符串）。", flush=True)

threading.Thread(target=load, daemon=True).start()
ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
