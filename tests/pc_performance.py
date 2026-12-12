# -*- coding: utf-8 -*-
"""v0.3 表演控制的实测：每个引擎用「平静 / 开心 / 生气 / 小声」各念同一句，看情绪有没有区别。

    python tests/pc_performance.py [--port 7871]

声坊要开着。文件和试听页放在 outputs/_v03_perf/，另外算两个粗指标写进 result.json：
响度（小声应明显低）和音高的平均值（开心、生气通常比平静高）。真正的判断还是靠听。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import time
import sys

import numpy as np
import soundfile as sf

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import sfbuild  # noqa: E402
from pc_line_library import call, ensure_engine, audio_path, say  # noqa: E402

OUT = os.path.join(ROOT, "outputs", "_v03_perf")
EMOS = [("", "（不设）"), ("calm", "平静"), ("happy", "开心"), ("angry", "生气"), ("whisper", "小声")]
LINE = {"ja": "本当に、それでいいと思ってるの？", "en": "Do you really think that's okay?",
        "zh": "你真的觉得这样就可以了吗？"}
CASES = [("ja-irodori", "cap:f_calm30", "Irodori 预置描述"), ("ja-qwen", "design:f_calm30", "Qwen3 预置描述"),
         ("ja-qwen", "Ono_Anna", "Qwen3 内置说话人"), ("en-chatterbox", "default", "Chatterbox 默认"),
         ("zh-cosyvoice", "default", "CosyVoice 示例")]


def stats(path):
    x, sr = sf.read(path, dtype="float32", always_2d=False)
    if x.ndim > 1:
        x = x.mean(axis=1)
    rms = float(np.sqrt(np.mean(x ** 2)) + 1e-9)
    f0s, n = [], int(sr * 0.04)
    for i in range(0, len(x) - n, n):                       # 粗略的自相关基频，只算响的帧
        fr = x[i:i + n] - x[i:i + n].mean()
        if np.sqrt(np.mean(fr ** 2)) < rms * 0.5:
            continue
        ac = np.correlate(fr, fr, "full")[n - 1:]
        lo, hi = int(sr / 500), int(sr / 70)
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.3 * ac[0]:
            f0s.append(sr / k)
    return {"db": round(20 * np.log10(rms), 1), "f0": round(float(np.median(f0s)), 0) if f0s else None,
            "seconds": round(len(x) / sr, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    ap.add_argument("--only", help="只测名字里含这几个字的声音，如 CosyVoice")
    a = ap.parse_args()
    base = sfbuild.find_app(a.port)
    os.makedirs(OUT, exist_ok=True)
    langs = {l["code"] for l in call(base, "/api/voices")["langs"]}
    rows, problems = [], []
    lib = "v03perf"
    for i, (lang, voice, label) in enumerate(CASES):
        if a.only and a.only not in label:
            continue
        if lang not in langs:
            problems.append("没装 " + lang)
            continue
        say("- " + label)
        ensure_engine(base, lang.split("-")[1])
        text = LINE[lang[:2]]
        for emo, emo_label in EMOS:
            # 走台词库的生成路径，这样用到的就是 apply_perf 的真实翻译
            try:
                call(base, "/api/script/" + lib, method="DELETE")
            except sfbuild.Fail:
                pass
            call(base, "/api/script/%s/import" % lib, ("A: " + text).encode("utf-8"),
                 headers={"Content-Type": "application/octet-stream", "X-Lang": lang})
            call(base, "/api/script", {"file": lib, "cast": {"A": {"voice": voice, "lang": lang}}})
            if emo:
                call(base, "/api/script/%s/line" % lib, {"id": "a_001", "perf": {"emotion": emo, "intensity": 3}})
            call(base, "/api/script/%s/generate" % lib, {})
            while call(base, "/api/script/%s/job" % lib).get("running"):
                time.sleep(1)
            got = call(base, "/api/script/" + lib)
            takes = got["lines"][0]["takes"]
            if not takes:
                problems.append("%s %s 没生成出来" % (label, emo_label))
                continue
            f = "case%d_%s.wav" % (i, emo or "none")
            shutil.copyfile(audio_path(takes[0]["file"]), os.path.join(OUT, f))
            st = stats(os.path.join(OUT, f))
            rows.append({"case": label, "emotion": emo_label, "file": f, **st,
                         "support": got["cast"]["A"]["perf"][lang[:2]]})
            say("    %s：%s dB，基频 %s Hz，%s 秒" % (emo_label, st["db"], st["f0"], st["seconds"]))
    try:
        call(base, "/api/script/" + lib, method="DELETE")
    except sfbuild.Fail:
        pass
    page = ["<!doctype html><meta charset='utf-8'><title>声坊 · 表演控制实测</title>",
            "<style>body{font:15px system-ui;margin:24px;background:#16181d;color:#ddd}td,th{padding:6px 10px;"
            "border-bottom:1px solid #333;text-align:left}audio{width:200px}small{color:#999}</style>",
            "<h1>表演控制实测</h1><p>每行同一个声音、同一句，只换情绪（强度都是「强」）。听听情绪有没有区别。</p><table>"]
    for case in dict.fromkeys(r["case"] for r in rows):
        cells = "".join("<td>%s<br><audio controls preload='none' src='%s'></audio><br><small>%s dB · %s Hz</small></td>"
                        % (html.escape(r["emotion"]), html.escape(r["file"]), r["db"], r["f0"])
                        for r in rows if r["case"] == case)
        page.append("<tr><th>%s</th>%s</tr>" % (html.escape(case), cells))
    page.append("</table>")
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(page))
    with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as f:
        json.dump({"rows": rows, "problems": problems}, f, ensure_ascii=False, indent=1)
    say("完成：%d 段，问题 %d 条；试听页 %s" % (len(rows), len(problems), os.path.join(OUT, "index.html")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
