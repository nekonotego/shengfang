"""音频后处理：响度归一化（LUFS / ITU-R BS.1770-4）、淡入淡出、游戏引擎导出。

只依赖 numpy 和 soundfile。故意不用 scipy：scipy 会给打包出来的 exe
增加近 100 MB，而这里需要的东西（双二阶 IIR、重采样）用 numpy 写得下。
"""
from __future__ import annotations

import math
import numpy as np

# ---------------------------------------------------------------- IIR 滤波

def _first_order(x: np.ndarray, p, state=0.0) -> np.ndarray:
    """y[n] = x[n] + p * y[n-1]，分块向量化。

    块内用闭式解 y[n] = p^(n+1)*s + p^n * cumsum(x[k] * p^-k)。
    p^-k 会随 k 增长，所以块长按 |p| 选，保证 |p|^-L 不超过约 1e6，
    这样浮点精度不会丢。
    """
    # 极点是实数时全程用实数：复数运算要两倍的内存和运算量，
    # 而 K 加权的高通那一级本来就是实极点。
    dt = np.complex128 if isinstance(p, complex) and p.imag else np.float64
    x = np.asarray(x, dtype=dt)
    n = x.size
    if n == 0:
        return x

    mag = abs(p)
    if mag < 1e-12:
        # 极点几乎为零，退化成直通
        out = x.copy()
        out[0] += p * state
        return out
    if mag >= 1.0:
        # 不该发生（滤波器应当稳定）；保险起见退回逐样本
        out = np.empty(n, dtype=x.dtype)
        acc = state
        for i in range(n):
            acc = x[i] + p * acc
            out[i] = acc
        return out

    # |p|^-L <= 1e6  ->  L <= 6*ln10 / -ln|p|
    lim = 6.0 * math.log(10.0) / (-math.log(mag))
    block = int(max(64, min(1 << 16, lim)))

    # p^k 和 p^-k 只和块长有关，整段都一样——以前每块重算一次，
    # 十分钟的音频要算八百多次六万长的复数幂，测一次响度要二十秒。
    # 提到循环外面算一次，最后一个不满的块切一下就行。
    k = np.arange(block)
    PK = p ** k
    INV = p ** (-k)

    out = np.empty(n, dtype=x.dtype)
    s = x.dtype.type(state)
    for start in range(0, n, block):
        chunk = x[start:start + block]
        m = chunk.size
        pk = PK if m == block else PK[:m]
        inv = INV if m == block else INV[:m]
        out[start:start + m] = p * pk * s + pk * np.cumsum(chunk * inv)
        s = out[start + m - 1]
    return out


def biquad(x: np.ndarray, b, a) -> np.ndarray:
    """双二阶滤波。b=[b0,b1,b2], a=[1,a1,a2]。零初始状态。"""
    x = np.asarray(x, dtype=np.float64)
    b0, b1, b2 = (float(v) for v in b)
    _, a1, a2 = (float(v) for v in a)

    # FIR 部分：w[n] = b0 x[n] + b1 x[n-1] + b2 x[n-2]
    w = b0 * x
    if x.size > 1:
        w[1:] += b1 * x[:-1]
    if x.size > 2:
        w[2:] += b2 * x[:-2]

    # 分母 1 + a1 z^-1 + a2 z^-2 = (1 - p1 z^-1)(1 - p2 z^-1)
    disc = a1 * a1 - 4.0 * a2
    if disc >= 0:
        r = math.sqrt(disc)
        p1 = (-a1 + r) / 2.0          # 实极点，_first_order 会走实数路径
        p2 = (-a1 - r) / 2.0
    else:
        r = math.sqrt(-disc)
        p1 = complex(-a1 / 2.0, r / 2.0)
        p2 = complex(-a1 / 2.0, -r / 2.0)

    y = _first_order(w, p1)
    y = _first_order(y, p2)
    return np.real(y)


def k_weighting(fs: float):
    """BS.1770-4 的 K 加权两级系数，对任意采样率解析求出。"""
    # 第一级：高频搁架
    f0 = 1681.974450955533
    G = 3.999843853973347
    Q = 0.7071752369554196
    K = math.tan(math.pi * f0 / fs)
    Vh = 10.0 ** (G / 20.0)
    Vb = Vh ** 0.4996667741545416
    den = 1.0 + K / Q + K * K
    shelf_b = [(Vh + Vb * K / Q + K * K) / den,
               2.0 * (K * K - Vh) / den,
               (Vh - Vb * K / Q + K * K) / den]
    shelf_a = [1.0, 2.0 * (K * K - 1.0) / den, (1.0 - K / Q + K * K) / den]

    # 第二级：高通
    f0 = 38.13547087602444
    Q = 0.5003270373238773
    K = math.tan(math.pi * f0 / fs)
    den = 1.0 + K / Q + K * K
    hp_b = [1.0, -2.0, 1.0]
    hp_a = [1.0, 2.0 * (K * K - 1.0) / den, (1.0 - K / Q + K * K) / den]

    return (shelf_b, shelf_a), (hp_b, hp_a)


# ---------------------------------------------------------------- 响度测量

def _finite(x):
    """把 NaN / Inf 换成 0，并返回换掉了几个。

    为什么要这一层：损坏的浮点 wav 里可能带 NaN，而 NaN 会一路穿过
    测量和归一化（np.clip 也拦不住），最后写出一个无效的音频文件。
    这里就地清掉，并把数量报出去——静默修正和静默损坏一样糟。
    """
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return x, 0
    ok = np.isfinite(x)
    if ok.all():
        return x, 0
    n = int(np.count_nonzero(~ok))
    return np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0), n


def _as_2d(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    return x[:, None] if x.ndim == 1 else x


def loudness_lufs(x: np.ndarray, fs: int) -> float:
    """整体响度（integrated loudness），单位 LUFS。按 BS.1770-4 做门限。"""
    x, _ = _finite(x)
    x = _as_2d(x)
    n, ch = x.shape
    win = int(round(0.400 * fs))
    if n < win:
        return float("-inf")
    step = int(round(0.100 * fs))          # 75% 重叠

    (sb, sa), (hb, ha) = k_weighting(fs)
    filt = np.empty_like(x)
    for c in range(ch):
        filt[:, c] = biquad(biquad(x[:, c], sb, sa), hb, ha)

    # 每块每声道的均方：用前缀和算，省掉逐块循环
    sq = filt * filt
    csum = np.concatenate([np.zeros((1, ch)), np.cumsum(sq, axis=0)], axis=0)
    starts = np.arange(0, n - win + 1, step)
    z = (csum[starts + win] - csum[starts]) / win     # (块数, 声道)

    # 声道加权：单声道/立体声都是 1.0
    g = np.ones(ch)
    if ch == 5:                                        # L R C Ls Rs
        g = np.array([1.0, 1.0, 1.0, 1.41, 1.41])
    power = z @ g
    with np.errstate(divide="ignore"):
        l = -0.691 + 10.0 * np.log10(power)

    keep = l > -70.0                                   # 绝对门限
    if not keep.any():
        return float("-inf")
    rel = -0.691 + 10.0 * np.log10(power[keep].mean()) - 10.0
    keep &= l > rel                                    # 相对门限
    if not keep.any():
        return float("-inf")
    return float(-0.691 + 10.0 * np.log10(power[keep].mean()))


def true_peak_db(x: np.ndarray, fs: int, over: int = 4) -> float:
    """真峰值（dBTP）。用 FFT 做 4 倍过采样，比直接取样点峰值准。"""
    x, _ = _finite(x)       # 不清的话 rfft 会对 Inf 抛数值警告并产出 NaN
    x = _as_2d(x)
    n = x.shape[0]
    if n == 0:
        return float("-inf")
    if n > 1:
        spec = np.fft.rfft(x, axis=0)
        up = np.fft.irfft(spec, n=n * over, axis=0) * over
    else:
        up = x
    peak = float(np.max(np.abs(up)))
    peak = max(peak, float(np.max(np.abs(x))))
    return 20.0 * math.log10(peak) if peak > 0 else float("-inf")


def normalize(x: np.ndarray, fs: int, target_lufs: float = -16.0,
              ceiling_db: float = -1.0):
    """把响度推到 target_lufs，并保证真峰值不超过 ceiling_db。

    返回 (处理后音频, 信息字典)。
    """
    x, nonfinite = _finite(x)
    before = loudness_lufs(x, fs)
    info = {"响度前": before, "目标": target_lufs, "上限": ceiling_db}
    if nonfinite:
        info["清掉的异常样本"] = nonfinite

    if not math.isfinite(before):
        info["结论"] = "整段近乎无声，没有调整"
        info["增益dB"] = 0.0
        info["响度后"] = before
        info["真峰后"] = true_peak_db(x, fs)
        return x, info

    gain_db = target_lufs - before
    tp = true_peak_db(x, fs)
    room = ceiling_db - tp                      # 峰值还能抬多少
    limited = False
    if gain_db > room:
        gain_db = room
        limited = True

    y = x * (10.0 ** (gain_db / 20.0))
    info["增益dB"] = gain_db
    info["削顶保护"] = limited
    info["响度后"] = loudness_lufs(y, fs)
    info["真峰后"] = true_peak_db(y, fs)
    info["结论"] = ("为了不削顶，增益被峰值上限挡住了"
                    if limited else "已对齐到目标响度")
    if nonfinite:
        info["结论"] += "（原文件里有 %d 个 NaN/Inf 样本，已置零）" % nonfinite
    return y, info


# ---------------------------------------------------------------- 淡入淡出

def fade(x: np.ndarray, fs: int, in_ms: float = 0.0, out_ms: float = 0.0,
         shape: str = "equal_power") -> np.ndarray:
    """淡入淡出。shape: linear（线性）| equal_power（等功率，听上去更顺）。"""
    x, _ = _finite(x)
    x = x.copy()
    n = x.shape[0]

    def curve(m: int, rising: bool) -> np.ndarray:
        t = np.linspace(0.0, 1.0, m, endpoint=False) if rising else \
            np.linspace(1.0, 0.0, m, endpoint=False)
        return np.sin(t * math.pi / 2.0) if shape == "equal_power" else t

    ni = min(int(round(in_ms * fs / 1000.0)), n)
    if ni > 0:
        c = curve(ni, True)
        x[:ni] = (x[:ni].T * c).T if x.ndim > 1 else x[:ni] * c
    no = min(int(round(out_ms * fs / 1000.0)), n)
    if no > 0:
        c = curve(no, False)
        x[n - no:] = (x[n - no:].T * c).T if x.ndim > 1 else x[n - no:] * c
    return x


def trim_silence(x: np.ndarray, fs: int, thresh_db: float = -50.0,
                 keep_ms: float = 30.0):
    """掐掉首尾的静音，两端各留一点余量。返回 (音频, 掐掉的毫秒数)。"""
    x, _ = _finite(x)
    mono = _as_2d(x).mean(axis=1)
    n = mono.size
    if n == 0:
        return x, (0.0, 0.0)
    win = max(1, int(round(0.010 * fs)))
    pad = (-n) % win
    frames = np.concatenate([np.abs(mono), np.zeros(pad)]).reshape(-1, win)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    peak = rms.max()
    if peak <= 0:
        return x, (0.0, 0.0)
    live = np.nonzero(rms > peak * (10.0 ** (thresh_db / 20.0)))[0]
    if live.size == 0:
        return x, (0.0, 0.0)
    keep = int(round(keep_ms * fs / 1000.0))
    a = max(0, live[0] * win - keep)
    b = min(n, (live[-1] + 1) * win + keep)
    return x[a:b], (a * 1000.0 / fs, (n - b) * 1000.0 / fs)


# ---------------------------------------------------------------- 重采样

def resample(x: np.ndarray, fs_in: int, fs_out: int) -> np.ndarray:
    """FFT 重采样。语音这种干净素材够用，而且不额外依赖库。"""
    x, _ = _finite(x)
    if fs_in == fs_out:
        return x
    n = x.shape[0]
    m = int(round(n * fs_out / fs_in))
    if n < 2 or m < 2:
        return x
    spec = np.fft.rfft(x, axis=0)
    keep = min(spec.shape[0], m // 2 + 1)
    out_spec = np.zeros((m // 2 + 1,) + spec.shape[1:], dtype=spec.dtype)
    out_spec[:keep] = spec[:keep]
    return np.fft.irfft(out_spec, n=m, axis=0) * (m / n)


# ---------------------------------------------------------------- 变速（音高不变）

def time_stretch(x: np.ndarray, rate: float, n_fft: int = 2048, hop: int = 512) -> np.ndarray:
    """按 rate 倍速播放，音高不变（相位声码器）。rate>1 变快变短。

    给原生不支持语速的引擎（Qwen3、Chatterbox、CosyVoice）用；0.8–1.25 倍之内听感正常。
    """
    x = np.asarray(x, dtype=np.float64)
    if abs(rate - 1.0) < 0.005 or len(x) < n_fft * 2:
        return x.astype(np.float32)
    win = np.hanning(n_fft)
    pad = n_fft // 2
    xp = np.pad(x, pad, mode="reflect")
    n = 1 + (len(xp) - n_fft) // hop
    frames = np.lib.stride_tricks.as_strided(xp, shape=(n_fft, n), strides=(xp.strides[0], hop * xp.strides[0]))
    S = np.fft.rfft(frames * win[:, None], axis=0)
    steps = np.arange(0, S.shape[1] - 1, rate)
    adv = hop * 2 * np.pi * np.arange(S.shape[0]) / n_fft
    phase = np.angle(S[:, 0])
    out = np.zeros((S.shape[0], len(steps)), dtype=complex)
    for i, step in enumerate(steps):
        k = int(step)
        frac = step - k
        mag = (1 - frac) * np.abs(S[:, k]) + frac * np.abs(S[:, k + 1])
        out[:, i] = mag * np.exp(1j * phase)
        d = np.angle(S[:, k + 1]) - np.angle(S[:, k]) - adv
        d -= 2 * np.pi * np.round(d / (2 * np.pi))
        phase = phase + adv + d
    length = int(round(len(x) / rate))
    fr = np.fft.irfft(out, n=n_fft, axis=0) * win[:, None]
    y = np.zeros(n_fft + hop * (out.shape[1] - 1))
    wsum = np.zeros_like(y)
    for i in range(out.shape[1]):
        y[i * hop:i * hop + n_fft] += fr[:, i]
        wsum[i * hop:i * hop + n_fft] += win ** 2
    wsum[wsum < 1e-8] = 1e-8
    y = (y / wsum)[pad:pad + length]
    peak, before = float(np.abs(y).max() or 0), float(np.abs(x).max() or 0)
    if peak > before > 0:
        y = y * (before / peak)
    return y.astype(np.float32)
