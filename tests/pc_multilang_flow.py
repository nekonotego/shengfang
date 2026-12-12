# -*- coding: utf-8 -*-
"""v0.3 三语台词库在真实引擎上走一遍。

    python tests/pc_multilang_flow.py [--port 7871]

导入一份日 / 英 / 中三语的 CSV（两个角色、6 句）→ 原文用 Irodori 预置描述 → 生成日语 →
给两个角色生成身份音频 → 生成英语和中文 → 导出 → 检查文件。各语言的选定版本和身份音频
复制到 outputs/_v03_multi/，并做一个并排试听页。跑完删掉测试用的台词库和身份音频。
"""
from __future__ import annotations

import argparse
import html
import io
import json
import os
import shutil
import sys
import time
import wave
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import sfbuild  # noqa: E402
from pc_line_library import call, audio_path, say  # noqa: E402

OUT = os.path.join(ROOT, "outputs", "_v03_multi")
LIB = "v03multi"
CSV = """id,speaker,text_ja,text_en,text_zh
anna_001,アンナ,おはよう。今日は早いね。,Morning. You're up early today.,早啊，你今天起得真早。
ken_001,ケン,目覚ましより先に起きちゃってさ。,I woke up before my alarm.,闹钟还没响我就醒了。
anna_002,アンナ,珍しいね。何かあったの？,That's rare. Did something happen?,真少见啊。发生什么事了吗？
ken_002,ケン,いや、ただ天気がいいからさ。,"No, the weather's just nice.",没有，就是天气好而已。
anna_003,アンナ,じゃあ、朝ごはんは外で食べようか。,Then shall we eat breakfast outside?,那我们去外面吃早饭吧？
ken_003,ケン,いいね。駅前のパン屋に行こう。,Sounds good. Let's go to the bakery by the station.,好啊，去车站前的面包店吧。
"""


def wait(base):
    while call(base, "/api/script/%s/job" % LIB).get("running"):
        time.sleep(2)
    return call(base, "/api/script/%s/job" % LIB)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    ap.add_argument("--en", help="英语用哪个引擎，如 en-qwen（默认按声坊的默认值）")
    ap.add_argument("--zh", help="中文用哪个引擎，如 zh-cosyvoice")
    a = ap.parse_args()
    base = sfbuild.find_app(a.port)
    os.makedirs(OUT, exist_ok=True)
    problems, timing = [], {}
    try:
        call(base, "/api/script/" + LIB, method="DELETE")
    except sfbuild.Fail:
        pass
    d = call(base, "/api/script/%s/import" % LIB, CSV.encode("utf-8"),
             headers={"Content-Type": "application/octet-stream", "X-Filename": "loc.csv", "X-Lang": "ja-irodori"})
    say("导入：%s，语言 %s" % (d["报告"], d["script"]["languages"]))
    langs = {k: v for k, v in (("en", a.en), ("zh", a.zh)) if v}
    call(base, "/api/script", {"file": LIB, "cast": {
        "アンナ": {"voice": "cap:f_calm30", "lang": "ja-irodori", "langs": langs},
        "ケン": {"voice": "cap:m_calm30", "lang": "ja-irodori", "langs": langs}}})
    t0 = time.time()
    call(base, "/api/script/%s/generate" % LIB, {"langs": ["ja"]})
    j = wait(base)
    timing["ja"] = round(time.time() - t0, 1)
    say("日语：%s 秒，失败 %d" % (timing["ja"], len(j.get("failed") or [])))
    idents = {}
    for sp in ("アンナ", "ケン"):
        t0 = time.time()
        r = call(base, "/api/script/%s/identity" % LIB, {"speaker": sp})
        idents[sp] = r["identity"]
        say("身份音频 %s：%s 秒" % (sp, round(time.time() - t0, 1)))
        shutil.copyfile(audio_path(r["file"]), os.path.join(OUT, "identity_%s.wav" % ("anna" if sp == "アンナ" else "ken")))
    lib = call(base, "/api/script/" + LIB)
    engines = {sp: lib["cast"][sp]["engines"] for sp in idents}
    say("各语言引擎：%s" % engines)
    t0 = time.time()
    call(base, "/api/script/%s/generate" % LIB, {})
    j = wait(base)
    timing["en+zh"] = round(time.time() - t0, 1)
    for f in j.get("failed") or []:
        problems.append("生成失败 %s（%s）：%s" % (f["id"], f.get("lang"), f["原因"]))
    say("英语 + 中文：%s 秒，失败 %d" % (timing["en+zh"], len(j.get("failed") or [])))
    lib = call(base, "/api/script/" + LIB)
    for L, c in lib["counts_by_lang"].items():
        if c["picked"] != 6:
            problems.append("%s 应有 6 句已选定，实际 %s" % (L, c))
    files = []
    for ln in lib["lines"]:
        for L in lib["languages"]:
            v = ln["langs"][L]
            if v["pick"] is None:
                continue
            f = "%s_%s.wav" % (ln["id"], L)
            shutil.copyfile(audio_path(v["takes"][v["pick"]]["file"]), os.path.join(OUT, f))
            files.append({"id": ln["id"], "speaker": ln["speaker"], "lang": L, "file": f, "text": v["text"]})
    data, _ = call(base, "/api/script/%s/export" % LIB, {"preset": "ue5"}, raw=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        wavs = sorted(n for n in z.namelist() if n.endswith(".wav"))
        for n in wavs:
            with wave.open(io.BytesIO(z.read(n))) as w:
                if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (48000, 1, 2):
                    problems.append("%s 格式不对" % n)
        manifest = z.read("manifest.csv").decode("utf-8-sig").splitlines()
    say("导出：%d 个 wav（%s），manifest %d 行" % (len(wavs), sorted({n.split("/")[0] for n in wavs}), len(manifest) - 1))
    if len(wavs) != 18:
        problems.append("导出应有 18 个 wav，实际 %d" % len(wavs))
    # 并排试听页
    rows = []
    for ln in lib["lines"]:
        cells = "".join("<td>%s<br><audio controls preload='none' src='%s'></audio></td>"
                        % (html.escape(f["text"]), html.escape(f["file"])) for f in files if f["id"] == ln["id"])
        rows.append("<tr><th>%s<br><small>%s</small></th>%s</tr>" % (html.escape(ln["id"]), html.escape(ln["speaker"]), cells))
    page = ("<!doctype html><meta charset='utf-8'><title>声坊 · 三语并排</title><style>body{font:15px system-ui;"
            "margin:24px;background:#16181d;color:#ddd}td,th{padding:6px 10px;border-bottom:1px solid #333;"
            "text-align:left;vertical-align:top}audio{width:220px}small{color:#999}</style><h1>三语并排</h1>"
            "<p>身份音频：アンナ <audio controls src='identity_anna.wav'></audio> ケン "
            "<audio controls src='identity_ken.wav'></audio></p><table><tr><th></th><th>日本語</th>"
            "<th>English</th><th>中文</th></tr>%s</table>" % "".join(rows))
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(page)
    # 收拾：台词库和两个身份音频
    for cid in idents.values():
        try:
            call(base, "/api/clone?id=" + cid, method="DELETE")
        except sfbuild.Fail:
            pass
    call(base, "/api/script/" + LIB, method="DELETE")
    with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as fh:
        json.dump({"files": files, "timing": timing, "engines": engines, "problems": problems}, fh,
                  ensure_ascii=False, indent=1)
    say("问题：%d 条" % len(problems))
    for p in problems:
        say("  - " + p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
