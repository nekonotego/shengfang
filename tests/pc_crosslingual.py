# -*- coding: utf-8 -*-
"""v0.3 的前置检查：一个日语声音，用各引擎的克隆说英语、中文，还是不是同一个人。

    python tests/pc_crosslingual.py [--port 7871]

声坊要开着（最好是不开窗口的那份）。做法：
1. 准备几个日语「源声音」：已有的日语克隆音色，再用 Irodori 预置描述、Qwen3 预置描述
   各生成一段日语，临时存成克隆音色。
2. 每个源声音都用各引擎的克隆念同样的日 / 英 / 中台词。
3. 文件放在 outputs/_v03_xling/，清单写进 result.json。临时克隆跑完删掉。

是不是同一个人，之后在云端用说话人向量判断：每段输出离自己的源声音近，
还是离别的源声音近。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import sfbuild  # noqa: E402
from pc_line_library import call, ensure_engine, audio_path, say  # noqa: E402

OUT = os.path.join(ROOT, "outputs", "_v03_xling")

SOURCE_TEXT = ("今日は朝から雨が降っていて、駅までの道がすっかり濡れていました。"
               "それでも、パン屋さんの前を通ると、焼きたての匂いがして、少しだけ元気が出ました。")

LINES = {
    "ja": ["おはよう。今日は早いね。", "そんなこと、最初から分かってたよ。"],
    "en": ["Morning. You're up early today.", "I knew that from the very beginning."],
    "zh": ["早啊，你今天起得真早。", "这件事我一开始就知道了。"],
}

# (目标语言代码, 用哪个引擎的克隆)
TARGETS = [("ja-irodori", "ja"), ("ja-qwen", "ja"), ("en-qwen", "en"), ("en-chatterbox", "en"),
           ("zh-qwen", "zh"), ("zh-cosyvoice", "zh")]


def make_source(base, lang, voice, name, seed=7):
    """用某个声音念一段日语，存成临时克隆音色，返回 (克隆 id, 源音频文件名)。"""
    ensure_engine(base, lang.split("-")[1])
    r = call(base, "/api/tts", {"text": SOURCE_TEXT, "lang": lang, "voice": voice, "seed": seed,
                                "no_history": True})
    src = os.path.join(OUT, "src_%s.wav" % name)
    shutil.copyfile(audio_path(r["file"]), src)
    with open(src, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    c = call(base, "/api/clone", {"name": "_xling_" + name, "engine": lang.split("-")[1],
                                  "clips": [{"audio_b64": b64, "filename": name + ".wav"}],
                                  "ref_text": SOURCE_TEXT})
    return c["id"], os.path.basename(src)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    a = ap.parse_args()
    base = sfbuild.find_app(a.port)
    say("声坊：" + base)
    os.makedirs(OUT, exist_ok=True)
    langs = {l["code"]: l for l in call(base, "/api/voices")["langs"]}
    installed = {code for code in langs}
    result = {"sources": [], "outputs": [], "problems": []}
    temp = []

    sources = []
    clones = [c for c in call(base, "/api/clone") if not c["name"].startswith("_xling_")
              and c.get("engine") == "irodori"]
    if clones:                                          # 用户自己的日语克隆（真人声音）
        c = clones[0]
        sources.append({"name": "mine", "label": "你的克隆「%s」" % c["name"], "clone": c["id"], "file": None})
    try:
        if "ja-irodori" in installed:
            cid, f = make_source(base, "ja-irodori", "cap:f_calm30", "irodori_f")
            temp.append(cid)
            sources.append({"name": "irodori_f", "label": "Irodori 预置描述（30 多岁女性）", "clone": cid, "file": f})
            cid, f = make_source(base, "ja-irodori", "cap:m_calm30", "irodori_m")
            temp.append(cid)
            sources.append({"name": "irodori_m", "label": "Irodori 预置描述（30 多岁男性）", "clone": cid, "file": f})
        if "ja-qwen" in installed:
            cid, f = make_source(base, "ja-qwen", "design:f_bright20", "qwen_f")
            temp.append(cid)
            sources.append({"name": "qwen_f", "label": "Qwen3 预置描述（20 多岁女性）", "clone": cid, "file": f})
        result["sources"] = sources

        for lang, tl in TARGETS:                        # 按引擎分组，少切换
            if lang not in installed:
                result["problems"].append("没装 " + lang)
                continue
            say("- " + lang)
            ensure_engine(base, lang.split("-")[1])
            for s in sources:
                for k, text in enumerate(LINES[tl], 1):
                    t0 = time.time()
                    try:
                        r = call(base, "/api/tts", {"text": text, "lang": lang, "voice": "ref:" + s["clone"],
                                                    "seed": 11, "no_history": True})
                    except sfbuild.Fail as e:
                        result["problems"].append("%s %s 第%d句：%s" % (lang, s["name"], k, e))
                        say("    !! %s %s：%s" % (s["name"], k, e))
                        continue
                    f = "%s__%s__%d.wav" % (s["name"], lang, k)
                    shutil.copyfile(audio_path(r["file"]), os.path.join(OUT, f))
                    result["outputs"].append({"source": s["name"], "lang": lang, "line": k, "file": f,
                                              "seconds": round(time.time() - t0, 1)})
                say("    %s 完成" % s["name"])
        # 用户自己的克隆没有现成的源音频文件：从克隆条目里拿参考音频
        for s in sources:
            if s["file"] is None:
                c = next(c for c in call(base, "/api/clone") if c["id"] == s["clone"])
                ref = os.path.join(ROOT, "refs", (c.get("files") or [c.get("file")])[0])   # 旧克隆只有 file
                s["file"] = "src_%s.wav" % s["name"]
                shutil.copyfile(ref, os.path.join(OUT, s["file"]))
    finally:
        for cid in temp:
            try:
                call(base, "/api/clone?id=" + cid, method="DELETE")
            except sfbuild.Fail:
                pass
    with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    say("完成：%d 段，问题 %d 条" % (len(result["outputs"]), len(result["problems"])))
    for p in result["problems"]:
        say("  - " + p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
