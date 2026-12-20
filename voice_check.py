"""声坊 · 声线一致性检查（只用 numpy）。

同一个角色生成几百句，偶尔会有一句「换了个人」：音高突然高了一截，或者音色发闷、发尖。
这种句子放进学习数据，学出来的模型就会忽高忽低。这里给每句算两样东西：

- 音高：有声帧的基频中位数，换成半音（12 * log2(f / 55)）；
- 音色：有声帧的对数频谱包络（24 个频带，减掉平均值，只看形状不看响度）。

然后在同一个分组（同一种风格）里跟中位数比：音高偏了几个半音、音色离大家多远。
用中位数和 MAD（中位数绝对偏差）而不是平均值，一两句跑偏的不会把基准带歪。
"""
from __future__ import annotations

import numpy as np

PITCH_ST = 2.5          # 音高离本组中位数超过这么多半音：算跑偏
TIMBRE_Z = 4.0          # 音色距离的稳健 z 分数超过这个：算跑偏
TIMBRE_MIN = 0.35       # 音色距离本身太小时不报（大家都很像，MAD 接近 0，z 会虚高）
MIN_GROUP = 5           # 一组少于这么多句，就跟整个台词库比
BANDS = 24
FMIN, FMAX = 70.0, 600.0


def _frames(x: np.ndarray, n: int, hop: int) -> np.ndarray:
    if len(x) < n:
        x = np.pad(x, (0, n - len(x)))
    count = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(count)[:, None]
    return x[idx]


def features(audio: np.ndarray, sr: int) -> dict | None:
    """一句话的音高（半音）和音色向量；几乎没有有声帧时返回 None。"""
    x = np.asarray(audio, dtype=np.float64)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != 16000:                                     # 统一到 16 kHz：线性插值够用了
        t = np.arange(int(len(x) * 16000 / sr)) / 16000
        x = np.interp(t, np.arange(len(x)) / sr, x)
        sr = 16000
    n, hop = 640, 160                                   # 40 ms 窗，10 ms 步
    fr = _frames(x, n, hop) * np.hanning(n)
    energy = np.sqrt((fr ** 2).mean(axis=1))
    if not energy.size or energy.max() <= 0:
        return None
    loud = energy > max(energy.max() * 0.1, 1e-4)
    # 基频：自相关的峰（只在 FMIN～FMAX 对应的延迟里找），峰够高才算有声
    spec = np.fft.rfft(fr, 2 * n)
    ac = np.fft.irfft(np.abs(spec) ** 2)[:, :n]
    ac = ac / np.maximum(ac[:, :1], 1e-12)
    lo, hi = int(sr / FMAX), int(sr / FMIN)
    lag = lo + np.argmax(ac[:, lo:hi], axis=1)
    peak = ac[np.arange(len(ac)), lag]
    voiced = loud & (peak > 0.45)
    if voiced.sum() < 5:
        return None
    f0 = sr / lag[voiced]
    pitch = float(np.median(12 * np.log2(f0 / 55.0)))
    # 音色：有声帧的对数功率谱，按对数频率分 24 段取平均，再减掉均值
    power = np.abs(np.fft.rfft(fr[voiced], 4096)) ** 2      # 补零到 4096：低频段也分得到频点
    freqs = np.fft.rfftfreq(4096, 1 / sr)
    edges = np.geomspace(80, 7600, BANDS + 1)
    env = np.array([np.log(power[:, (freqs >= a) & (freqs < b)].mean() + 1e-10)
                    for a, b in zip(edges[:-1], edges[1:])])
    env -= env.mean()
    return {"pitch": pitch, "timbre": env.tolist(), "voiced": float(voiced.mean())}


def _robust_z(values: np.ndarray) -> np.ndarray:
    med = np.median(values)
    mad = np.median(np.abs(values - med)) * 1.4826
    return (values - med) / max(mad, 1e-6)


def outliers(items: list[dict]) -> list[dict]:
    """items: [{"id", "group", "pitch", "timbre"}]。返回跑偏的句子和原因（按组比）。"""
    out = []
    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(it.get("group") or "", []).append(it)
    for name, members in groups.items():
        ref = members if len(members) >= MIN_GROUP else items
        if len(ref) < MIN_GROUP:
            continue
        pitch = np.array([m["pitch"] for m in ref])
        timbre = np.array([m["timbre"] for m in ref])
        center_p = float(np.median(pitch))
        center_t = np.median(timbre, axis=0)
        dist_ref = np.linalg.norm(timbre - center_t, axis=1)
        med_d = np.median(dist_ref)
        mad_d = max(np.median(np.abs(dist_ref - med_d)) * 1.4826, 1e-6)
        for m in members:
            dp = m["pitch"] - center_p
            d = float(np.linalg.norm(np.array(m["timbre"]) - center_t))
            z = (d - med_d) / mad_d
            why = []
            if abs(dp) > PITCH_ST:
                why.append(f"音高{'高' if dp > 0 else '低'}了 {abs(dp):.1f} 个半音")
            if z > TIMBRE_Z and d > TIMBRE_MIN:
                why.append("音色和同组其他句子差得远")
            if why:
                out.append({"id": m["id"], "group": name, "pitch_off": round(dp, 2),
                            "timbre_z": round(float(z), 1), "reason": "，".join(why)})
    return out
