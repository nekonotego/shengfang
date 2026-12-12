# -*- coding: utf-8 -*-
"""声坊 · 字幕和口型（v0.3）的纯逻辑部分。

不碰模型：逐字时间由对齐组件（Qwen3-ForcedAligner）给，这里只负责
  - 求一段音频真正开口和说完的时间（去掉头尾静音）
  - 写 srt / vtt（长句按标点拆成几条）和时间表 JSON
  - 从文字读音推口型：A I U E O，加闭嘴 N
读音：日语用 pyopenjtalk、中文用 pypinyin（都是 MIT），装了才用；
英文按字母规则估，不依赖词典。缺库时退化成「有声就是 A」，口型仍会跟着节奏开合。
"""
from __future__ import annotations

import re

import numpy as np

SHAPES = ("A", "I", "U", "E", "O", "N")
PUNCT = "。！？!?…．.，,、；;：:"
SENT_BREAK = re.compile(r"(?<=[。！？!?…])|(?<=[.!?])(?=\s)")
COMMA_BREAK = re.compile(r"(?<=[，,、；;])")
MAX_CUE_CJK, MAX_CUE_LATIN = 24, 60   # 一条字幕超过这么长，才在逗号处再拆
MIN_SHAPE = 0.05        # 比这短的口型并进前一段，免得嘴巴乱闪
GAP_CLOSE = 0.06        # 字与字之间空出这么久就闭嘴


# ---------------------------------------------------------------- 有声范围

def speech_bounds(audio: np.ndarray, sr: int, floor_db: float = -40.0) -> tuple:
    """返回 (开口秒数, 说完秒数)。按 10 毫秒一帧算响度，比峰值低 floor_db 以上算静音。"""
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    hop = max(1, sr // 100)
    n = len(x) // hop
    if n == 0:
        return 0.0, round(len(x) / sr, 3)
    rms = np.sqrt(np.mean(x[:n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    thr = rms.max() * (10 ** (floor_db / 20))
    on = np.nonzero(rms > thr)[0]
    if not len(on):
        return 0.0, round(len(x) / sr, 3)
    return round(float(on[0] * hop / sr), 3), round(float(min(len(x), (on[-1] + 1) * hop) / sr), 3)


# ---------------------------------------------------------------- 字幕

def _ts(t: float, sep: str) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def cues(text: str, units: list | None, bounds: tuple) -> list:
    """字幕条目 [(开始, 结束, 文字)]。有逐字时间就按标点拆，没有就整句一条。"""
    text = text.strip()
    if not units:
        return [(bounds[0], bounds[1], text)]
    parts = []
    for sent in (p.strip() for p in SENT_BREAK.split(text) if p and p.strip()):
        cjk = any("\u3040" <= ch <= "\u9fff" for ch in sent)
        if len(sent) > (MAX_CUE_CJK if cjk else MAX_CUE_LATIN):
            parts += [p.strip() for p in COMMA_BREAK.split(sent) if p and p.strip()]
        else:
            parts.append(sent)
    if len(parts) <= 1:
        return [(units[0]["start"], units[-1]["end"], text)]
    # 把对齐单位按顺序分给各段：单位的文字在原文里依次出现
    out, ui = [], 0
    for part in parts:
        bare = re.sub(r"\s+", "", part)
        got, taken = "", []
        while ui < len(units) and len(_strip_punct(got)) < len(_strip_punct(bare)):
            got += units[ui]["text"]
            taken.append(units[ui])
            ui += 1
        if taken:
            out.append((taken[0]["start"], taken[-1]["end"], part))
        elif out:
            s, e, t = out[-1]
            out[-1] = (s, e, t + part)
    if ui < len(units) and out:
        s, e, t = out[-1]
        out[-1] = (s, units[-1]["end"], t)
    return out or [(bounds[0], bounds[1], text)]


def _strip_punct(s: str) -> str:
    return "".join(ch for ch in s if ch not in PUNCT and not ch.isspace() and ch not in "「」『』\"'“”‘’（）()")


def _one_block(t: str) -> str:
    """空行会让 srt / vtt 提前结束这一条：台词里的换行只留单个。"""
    return re.sub(r"\n\s*\n+", "\n", t.replace("\r", "")).strip()


def to_srt(items: list) -> str:
    return "".join(f"{i}\n{_ts(s, ',')} --> {_ts(e, ',')}\n{_one_block(t)}\n\n" for i, (s, e, t) in enumerate(items, 1))


def _vtt_text(t: str) -> str:
    # VTT 的正文里 & 和 < 是标记，--> 会被当成时间行
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_vtt(items: list) -> str:
    return "WEBVTT\n\n" + "".join(f"{_ts(s, '.')} --> {_ts(e, '.')}\n{_vtt_text(_one_block(t))}\n\n" for s, e, t in items)


# ---------------------------------------------------------------- 读音 → 元音

_KANA_V = {}
for _v, _row in (("A", "アカサタナハマヤラワガザダバパァャヮ"), ("I", "イキシチニヒミリギジヂビピィ"),
                 ("U", "ウクスツヌフムユルグズヅブプゥュヴ"), ("E", "エケセテネヘメレゲゼデベペェ"),
                 ("O", "オコソトノホモヨロヲゴゾドボポォョ")):
    for _k in _row:
        _KANA_V[_k] = _v
_SMALL = set("ァィゥェォャュョヮ")


def kana_vowels(kana: str) -> list:
    """カタカナ（或ひらがな）→ 元音序列。拗音并进前一个，ー延长前一个，ン、ッ闭嘴。"""
    out = []
    for ch in kana:
        if "ぁ" <= ch <= "ゖ":
            ch = chr(ord(ch) + 0x60)                      # ひらがな → カタカナ
        if ch in _SMALL and out and out[-1] != "N":
            out[-1] = _KANA_V[ch]
        elif ch in _KANA_V:
            out.append(_KANA_V[ch])
        elif ch == "ー" and out:
            out.append(out[-1])
        elif ch in "ンッ":
            out.append("N")
    return out


def pinyin_vowels(final: str) -> list:
    """拼音韵母 → 元音序列，如 ao → A O，iang → I A N。"""
    f = final.lower().replace("ü", "v").rstrip("12345")
    if not f:
        return ["N"]
    if f in ("er",):
        return ["E"]
    out = []
    i = 0
    while i < len(f):
        c = f[i]
        if c in "aoeiuv":
            out.append({"a": "A", "o": "O", "e": "E", "i": "I", "u": "U", "v": "U"}[c])
        elif c == "n":
            out.append("N")
            if f[i:i + 2] == "ng":
                i += 1
        i += 1
    return out or ["N"]


_EN_GROUPS = [("oo", "U"), ("ee", "I"), ("ea", "I"), ("ai", "E"), ("ay", "E"), ("ou", "A"), ("ow", "O"),
              ("oa", "O"), ("oi", "O"), ("au", "O"), ("aw", "O"), ("ie", "I"), ("ue", "U")]


def english_vowels(word: str) -> list:
    """英文单词按拼写估元音（够口型开合用，不是准确发音）。m、b、p 处闭嘴。"""
    w = re.sub(r"[^a-z]", "", word.lower())
    out, i = [], 0
    while i < len(w):
        pair = w[i:i + 2]
        hit = next((v for g, v in _EN_GROUPS if g == pair), None)
        if hit:
            out.append(hit)
            i += 2
            continue
        c = w[i]
        if c in "aeiouy":
            if not (c == "e" and i == len(w) - 1 and out):          # 词尾不发音的 e
                out.append({"a": "A", "e": "E", "i": "I", "o": "O", "u": "U", "y": "I"}[c])
        elif c in "mbp" and (not out or out[-1] != "N"):
            out.append("N")
        i += 1
    return out or ["N"]


def reading_vowels(units: list, text: str, lang: str) -> list:
    """给每个对齐单位配上元音序列（就地加 "vowels" 字段，也返回 units）。"""
    if lang == "ja":
        _ja_vowels(units, text)
    elif lang == "zh":
        try:
            from pypinyin import Style, pinyin
        except ImportError:
            pinyin = None
        for u in units:
            if pinyin is None:
                u["vowels"] = ["A"]
                continue
            vs = []
            for ch in u["text"]:
                if "一" <= ch <= "鿿":
                    vs += pinyin_vowels(pinyin(ch, style=Style.FINALS, strict=False)[0][0])
                elif ch.isalpha():
                    vs += english_vowels(ch)
            u["vowels"] = vs or ["N"]
    else:
        for u in units:
            u["vowels"] = english_vowels(u["text"])
    return units


def _ja_vowels(units: list, text: str) -> None:
    """日语：pyopenjtalk 给每个词的读音，按字所在的词分配。没装就只认假名。"""
    try:
        import pyopenjtalk
        words = [(w["string"], w["pron"].replace("’", "")) for w in pyopenjtalk.run_frontend(text)]
    except Exception:
        words = None
    if not words:
        for u in units:
            u["vowels"] = kana_vowels(u["text"]) or (["A"] if u["text"].strip() else ["N"])
        return
    # 每个字属于哪个词：按顺序在原文里走
    owner, pos = {}, 0
    spans = []
    for k, (surf, pron) in enumerate(words):
        at = text.find(surf, pos)
        if at < 0:
            continue
        spans.append((at, at + len(surf), kana_vowels(pron)))
        pos = at + len(surf)
    cursor = 0
    for i, u in enumerate(units):
        at = text.find(u["text"], cursor)
        if at < 0:
            continue
        cursor = at + len(u["text"])
        for j, (s, e, _) in enumerate(spans):
            if s <= at < e:
                owner.setdefault(j, []).append(i)
                break
    for u in units:
        u["vowels"] = []
    for j, idx in owner.items():
        vs = list(spans[j][2])
        if not vs:
            continue
        # 词里的假名（送り仮名等）自己的元音是确定的：先从读音两头扣掉，剩下的平分给汉字
        own = [kana_vowels(units[i]["text"]) for i in idx]
        head = 0
        while head < len(idx) and own[head]:
            head += 1
        tail = len(idx)
        while tail > head and own[tail - 1]:
            tail -= 1
        lead = sum(len(v) for v in own[:head])
        trail = sum(len(v) for v in own[tail:])
        for n in range(head):
            units[idx[n]]["vowels"] = own[n]
        for n in range(tail, len(idx)):
            units[idx[n]]["vowels"] = own[n]
        mid = vs[lead:len(vs) - trail if trail else len(vs)] or vs
        kanji = idx[head:tail]
        if not kanji:
            continue
        per = max(1, -(-len(mid) // len(kanji)))          # 向上取整
        for n, i in enumerate(kanji):
            units[i]["vowels"] = mid[n * per:(n + 1) * per] if n < len(kanji) - 1 else mid[n * per:]
    for u in units:
        if not u["vowels"]:
            u["vowels"] = kana_vowels(u["text"]) or (["N"] if not u["text"].strip() or u["text"] in PUNCT else ["A"])


# ---------------------------------------------------------------- 口型序列

def mouth_track(units: list, duration: float) -> list:
    """逐字时间 + 元音 → [{"shape", "start", "end"}]，从 0 铺到 duration。"""
    segs = []
    t = 0.0
    for u in units:
        s, e = float(u["start"]), float(u["end"])
        if s - t >= GAP_CLOSE or not segs:
            segs.append(["N", t, s])
        elif segs:
            segs[-1][2] = s
        vs = [v for v in u.get("vowels") or ["A"] if v in SHAPES] or ["N"]
        step = max(e - s, 1e-3) / len(vs)
        for k, v in enumerate(vs):
            segs.append([v, s + k * step, s + (k + 1) * step])
        t = e
    segs.append(["N", t, max(t, duration)])
    # 去掉零长、合并相同、太短的并进前一段
    out = []
    for v, s, e in segs:
        if e - s <= 1e-6:
            continue
        if out and (out[-1][0] == v or e - s < MIN_SHAPE):
            out[-1][2] = e
        else:
            out.append([v, s, e])
    return [{"shape": v, "start": round(s, 3), "end": round(e, 3)} for v, s, e in out]


def timing_json(line_id: str, lang: str, text: str, duration: float, bounds: tuple,
                units: list | None) -> dict:
    """时间表：整句有声范围；有逐字时间时再给 units 和 mouth。"""
    d = {"id": line_id, "lang": lang, "text": text, "duration": round(duration, 3),
         "speech_start": bounds[0], "speech_end": bounds[1]}
    if units:
        d["units"] = [{"text": u["text"], "start": round(u["start"], 3), "end": round(u["end"], 3)} for u in units]
        d["mouth"] = mouth_track(units, duration)
    return d


# ---------------------------------------------------------------- 听写校对

def _norm_for_check(text: str, lang: str) -> list:
    """把台词和听写结果化成可比的单位：日语比读音（假名），中文比拼音（不带声调），英文比单词。
    这样「今日」和「きょう」、同音的不同汉字不会被当成念错。"""
    t = text.strip()
    if lang == "ja":
        try:
            import pyopenjtalk
            t = pyopenjtalk.g2p(t, kana=True)
        except Exception:
            pass
        return [c for c in t if c.strip() and c not in PUNCT and c not in "「」『』ー・、。！？"]
    if lang == "zh":
        chars = [c for c in t if "一" <= c <= "鿿" or c.isalnum()]
        try:
            from pypinyin import Style, lazy_pinyin
            return lazy_pinyin("".join(chars), style=Style.NORMAL)
        except Exception:
            return chars
    return re.findall(r"[a-z0-9']+", t.lower())


def _edit_distance(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def check_score(text: str, heard: str, lang: str) -> float:
    """听写和台词差多少：0 = 一样，1 = 全不一样（可以超过 1，比如念了两遍）。"""
    a, b = _norm_for_check(text, lang), _norm_for_check(heard, lang)
    if not a:
        return 0.0
    return round(_edit_distance(a, b) / len(a), 3)


MISREAD = 0.25       # 差到这个程度就标「可能念错」
