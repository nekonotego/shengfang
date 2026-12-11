# -*- coding: utf-8 -*-
"""台词库在真实引擎上的检查（要在装好引擎的电脑上、声坊开着的时候跑）。

    python tests/pc_line_library.py [--port 7860] [--only identity|flow]

第一部分「同一个人」：每个装好的引擎各取一个声音，用三个种子各生成一句，
再用第一个种子重生成一次看结果是否一模一样。生成的文件和一个试听页放在
outputs/_v02_check/，打开 index.html 听：同一行的三条是不是同一个人。
这决定「定声」是不是必须的——用文字描述设计的声音换种子可能换人。

第二部分「走一遍」：导入 20 句剧本 → 分配声音 → 生成 → 改一句重导入，
确认只有那一句要重做 → 重做 → 导出 UE5 → 检查 wav 格式和 manifest →
再用 sfbuild.py 导出一次。跑完删掉测试用的台词库。

结果打印出来，也写进 outputs/_v02_check/result.json。
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import os
import shutil
import subprocess
import sys
import time
import wave
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import sfbuild  # noqa: E402

OUT = os.path.join(ROOT, "outputs", "_v02_check")
LIB = "v02check"
SEEDS = (11, 22, 33)

LINE = {"ja": "今日はちょっと寒いけど、駅前のパン屋さんまで歩いて行こうか。",
        "en": "It's a little cold today, but shall we walk to the bakery by the station?",
        "zh": "今天有点冷，不过我们还是走到车站旁边的面包店去吧。"}

# 同一个种子、不同台词：台词库里一个角色的每句都用同一个种子，要确认句子之间还是同一个人
LINES = {"ja": ["おはよう。今日は早いね。", "ちょっと待って、鍵どこに置いたっけ。", "そんなこと、最初から分かってたよ。"],
         "en": ["Morning. You're up early.", "Wait, where did I put my keys?", "I knew that from the very beginning."],
         "zh": ["早啊，你今天起得真早。", "等一下，我把钥匙放哪儿了？", "这件事我一开始就知道了。"]}

SCRIPT_JA = """アンナ：おはよう。今日は早いね。
ケン：目覚ましより先に起きちゃってさ。
アンナ：珍しい。何かあったの？
ケン：いや、ただ天気がいいから。
アンナ：じゃあ、朝ごはん外で食べようか。
ケン：駅前のパン屋、もう開いてるかな。
アンナ：七時からだから、たぶん大丈夫。
ケン：クロワッサン、まだ残ってるといいけど。
アンナ：あそこのは昼前に売り切れるからね。
ケン：急ごう。
アンナ：待って、鍵どこに置いたっけ。
ケン：玄関の棚の上じゃない？
アンナ：あった。ありがとう。
ケン：傘はいらないよね。
アンナ：予報だと夕方から少し降るって。
ケン：じゃあ折りたたみだけ持っていくか。
アンナ：うん、それがいい。
ケン：よし、行こう。
アンナ：あ、ちょっと待って。窓閉めた？
ケン：閉めた閉めた。ほら、行くよ。"""

SCRIPT_EN = "\n".join(
    ("Anna: " if i % 2 == 0 else "Ken: ") + t for i, t in enumerate((
        "Morning. You're up early.", "I woke up before the alarm.", "That's rare. Something up?",
        "No, the weather's just nice.", "Then let's eat breakfast out.", "Is the bakery open yet?",
        "It opens at seven, so probably.", "I hope they still have croissants.",
        "They sell out before noon.", "Let's hurry.", "Wait, where did I put my keys?",
        "On the shelf by the door?", "Found them. Thanks.", "We don't need umbrellas, right?",
        "The forecast says rain this evening.", "Then just the folding one.", "Yeah, good idea.",
        "Okay, let's go.", "Oh, wait. Did you close the window?", "I did. Come on, let's go.")))

results = {"identity": [], "flow": {}, "problems": []}


def say(*a):
    print(*a, flush=True)


def problem(msg):
    results["problems"].append(msg)
    say("  !! " + msg)


def call(base, path, body=None, method=None, **kw):
    return sfbuild.request(base, path, body, method=method, timeout=kw.pop("timeout", 1800), **kw)


def samples(path):
    """读 wav 的采样（只认 PCM 整数）；读不了返回 None。"""
    try:
        with wave.open(path, "rb") as w:
            return w.getparams(), w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return None


def same_audio(a, b):
    """逐点一样 → True；只差显卡浮点误差那么一点（最大差不超过 16/32768）也算一样。"""
    sa, sb = samples(a), samples(b)
    if sa is None or sb is None:
        return hashlib.sha1(open(a, "rb").read()).digest() == hashlib.sha1(open(b, "rb").read()).digest()
    if sa[0][:3] != sb[0][:3] or len(sa[1]) != len(sb[1]):
        return False
    if sa[1] == sb[1] or sa[0][1] != 2:
        return sa[1] == sb[1]
    import array
    x, y = array.array("h", sa[1]), array.array("h", sb[1])
    return max(abs(p - q) for p, q in zip(x, y)) <= 16


def audio_path(name):
    return os.path.join(ROOT, "outputs", name)


def ensure_engine(base, engine):
    """引擎没开就开（声坊会先停掉别的引擎），等到能用。第一次加载可能很久。"""
    st = call(base, "/api/engine/%s/status" % engine)
    if st.get("ready"):
        return
    say("  启动 %s…" % engine)
    call(base, "/api/engine/%s/start" % engine, {})
    end = time.time() + 3600
    while time.time() < end:
        time.sleep(3)
        st = call(base, "/api/engine/%s/status" % engine)
        if st.get("ready"):
            return
        if st.get("error") and not st.get("running"):
            raise sfbuild.Fail("%s 起不来：%s" % (engine, st["error"]))
    raise sfbuild.Fail("%s 一小时还没加载好" % engine)


# ---------------------------------------------------------------- 同一个人
def identity_cases(base):
    langs = {l["code"]: l for l in call(base, "/api/voices")["langs"]}
    cases = []

    def first(code, pred):
        l = langs.get(code)
        if not l:
            return None
        return next((v for v in l["voices"] if pred(v)), None)

    for code, pred, why in (
            ("ja-irodori", lambda v: v["id"].startswith("cap:"), "Irodori · 预置描述"),
            ("ja-qwen", lambda v: v["id"].startswith("design:"), "Qwen3 · 预置描述"),
            ("ja-qwen", lambda v: ":" not in v["id"] and v["id"] not in ("design",), "Qwen3 · 内置说话人"),
            ("en-chatterbox", lambda v: v["id"] == "default", "Chatterbox · 默认音色"),
            ("zh-cosyvoice", lambda v: v["id"] == "default", "CosyVoice · 自带示例音色")):
        v = first(code, pred)
        if v:
            cases.append({"label": why, "lang": code, "voice": v["id"], "voice_name": v["name"]})
        else:
            say("  跳过 %s：没装或没有这类声音" % why)
    for code, l in langs.items():
        v = next((x for x in l["voices"] if x.get("cloned")), None)
        if v and code in ("ja-irodori", "ja-qwen", "en-chatterbox", "zh-cosyvoice"):
            cases.append({"label": "%s · 克隆「%s」" % (l["label"], v["name"]), "lang": code,
                          "voice": v["id"], "voice_name": v["name"]})
    cases.sort(key=lambda c: c["lang"].split("-")[1])     # 同一引擎的放一起，少切换几次
    return cases


def run_identity(base):
    say("\n== 第一部分：换种子还是不是同一个人 ==")
    os.makedirs(OUT, exist_ok=True)
    for i, c in enumerate(identity_cases(base)):
        text = LINE[c["lang"][:2]]
        say("- " + c["label"])
        try:
            ensure_engine(base, c["lang"].split("-")[1])
        except sfbuild.Fail as e:
            problem(str(e))
            continue
        row = dict(c, takes=[], deterministic=None)
        for seed in SEEDS + (SEEDS[0],):
            t0 = time.time()
            try:
                r = call(base, "/api/tts", {"text": text, "lang": c["lang"], "voice": c["voice"],
                                            "seed": seed, "no_history": True})
            except sfbuild.Fail as e:
                problem("%s 种子 %d 生成失败：%s" % (c["label"], seed, e))
                break
            dst = "case%d_seed%d%s.wav" % (i, seed, "_again" if len(row["takes"]) == 3 else "")
            shutil.copyfile(audio_path(r["file"]), os.path.join(OUT, dst))
            row["takes"].append({"seed": seed, "file": dst, "seconds": round(time.time() - t0, 1),
                                 "duration": r.get("duration")})
            say("    种子 %d：%s 秒生成，%s 秒长" % (seed, row["takes"][-1]["seconds"], r.get("duration")))
        if len(row["takes"]) == 4:
            row["deterministic"] = same_audio(os.path.join(OUT, row["takes"][0]["file"]),
                                              os.path.join(OUT, row["takes"][3]["file"]))
            say("    同一个种子再生成一次：%s" % ("一模一样" if row["deterministic"] else "不一样"))
        results["identity"].append(row)
    write_page()


def run_lines(base):
    say("\n== 第一部分 b：同一个种子、不同台词，是不是同一个人 ==")
    os.makedirs(OUT, exist_ok=True)
    for i, c in enumerate(identity_cases(base)):
        say("- " + c["label"])
        try:
            ensure_engine(base, c["lang"].split("-")[1])
        except sfbuild.Fail as e:
            problem(str(e))
            continue
        for k, text in enumerate(LINES[c["lang"][:2]], 1):
            try:
                r = call(base, "/api/tts", {"text": text, "lang": c["lang"], "voice": c["voice"],
                                            "seed": SEEDS[0], "no_history": True})
            except sfbuild.Fail as e:
                problem("%s 第 %d 句生成失败：%s" % (c["label"], k, e))
                break
            shutil.copyfile(audio_path(r["file"]), os.path.join(OUT, "case%d_line%d.wav" % (i, k)))
        say("    3 句已生成")


def write_page():
    rows = []
    for i, r in enumerate(results["identity"]):
        cells = "".join('<td>种子 %d<br><audio controls preload="none" src="%s"></audio></td>'
                        % (t["seed"], html.escape(t["file"])) for t in r["takes"][:3])
        det = {True: "同种子重生成：一模一样", False: "同种子重生成：不一样", None: "—"}[r["deterministic"]]
        rows.append("<tr><th>%d. %s<br><small>%s · %s</small></th>%s<td>%s</td></tr>"
                    % (i + 1, html.escape(r["label"]), html.escape(r["lang"]), html.escape(r["voice_name"]),
                       cells, det))
    page = """<!doctype html><meta charset="utf-8"><title>声坊 · 换种子还是不是同一个人</title>
<style>body{font:15px system-ui;margin:24px;background:#16181d;color:#ddd}td,th{padding:8px 12px;border-bottom:1px solid #333;text-align:left;vertical-align:top}
small{color:#999}audio{width:220px}</style>
<h1>换种子还是不是同一个人</h1>
<p>每一行是同一个声音、同一句台词，只换了种子。请听每一行的三条：是同一个人，还是换了人？</p>
<table>%s</table>""" % "\n".join(rows)
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    say("试听页：" + os.path.join(OUT, "index.html"))


# ---------------------------------------------------------------- 走一遍
def wait_job(base):
    q = "/api/script/%s/job" % LIB
    t0 = time.time()
    while True:
        time.sleep(2)
        j = call(base, q)
        if not j.get("running"):
            return j, round(time.time() - t0, 1)


def run_flow(base):
    say("\n== 第二部分：20 句剧本走一遍 ==")
    langs = {l["code"]: l for l in call(base, "/api/voices")["langs"]}
    if "ja-irodori" in langs:
        lang, script, pre = "ja-irodori", SCRIPT_JA, "cap:"
    elif "ja-qwen" in langs:
        lang, script, pre = "ja-qwen", SCRIPT_JA, "design:"
    elif "en-chatterbox" in langs:
        lang, script, pre = "en-chatterbox", SCRIPT_EN, "default"
    else:
        problem("没有可用于走一遍的引擎（Irodori / Qwen3 / Chatterbox 都没装）")
        return
    flow = results["flow"]
    flow["lang"] = lang
    try:
        call(base, "/api/script/" + LIB, method="DELETE")
    except sfbuild.Fail:
        pass
    imp = lambda text: call(base, "/api/script/%s/import" % LIB, text.encode("utf-8"),
                            headers={"Content-Type": "application/octet-stream",
                                     "X-Filename": "v02check.txt", "X-Lang": lang})
    d = imp(script)
    lib = d["script"]
    if len(lib["lines"]) != 20:
        problem("导入后应有 20 句，实际 %d" % len(lib["lines"]))
    voices = [v["id"] for v in langs[lang]["voices"] if v["id"].startswith(pre)]
    cast = {sp: {"voice": voices[i % len(voices)], "lang": lang} for i, sp in enumerate(lib["cast"])}
    call(base, "/api/script", {"file": LIB, "cast": cast})
    call(base, "/api/script/%s/generate" % LIB, {})
    j, secs = wait_job(base)
    flow["first_generate_seconds"] = secs
    lib = call(base, "/api/script/" + LIB)
    say("  生成 20 句：%s 秒，失败 %d" % (secs, len(j.get("failed") or [])))
    if lib["counts"]["picked"] != 20:
        problem("生成后应 20 句已选定，实际 %s" % lib["counts"])

    edited = script.replace(script.splitlines()[4].split("：" if "：" in script else ": ", 1)[1],
                            "じゃあ、朝ごはんは外で食べよう。" if lang.startswith("ja") else "Then breakfast outside.", 1)
    imp(edited)
    lib = call(base, "/api/script/" + LIB)
    say("  改一句重导入：%s" % lib["counts"])
    if lib["counts"]["stale"] != 1 or lib["counts"]["picked"] != 19:
        problem("改一句后应 1 句需重做、19 句已选定，实际 %s" % lib["counts"])
    call(base, "/api/script/%s/generate" % LIB, {})
    j, secs = wait_job(base)
    flow["redo_total"] = j.get("total")
    say("  只重做需要的：%s 句，%s 秒" % (j.get("total"), secs))
    if j.get("total") != 1:
        problem("重做时应只生成 1 句，实际 %s" % j.get("total"))

    data, _ = call(base, "/api/script/%s/export" % LIB, {"preset": "ue5"}, raw=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        wavs = [n for n in z.namelist() if n.endswith(".wav")]
        bad = []
        for n in wavs:
            with wave.open(io.BytesIO(z.read(n))) as w:
                if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (48000, 1, 2):
                    bad.append("%s %s" % (n, (w.getframerate(), w.getnchannels(), w.getsampwidth())))
        manifest = z.read("manifest.csv").decode("utf-8-sig").splitlines()
    flow["export_wavs"] = len(wavs)
    say("  导出 UE5：%d 个 wav，manifest %d 行" % (len(wavs), len(manifest) - 1))
    if len(wavs) != 20 or len(manifest) != 21:
        problem("导出应有 20 个 wav 和 20 行 manifest")
    if bad:
        problem("这些 wav 不是 48 kHz / 单声道 / 16-bit：" + "；".join(bad[:5]))

    out = os.path.join(OUT, "build")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "sfbuild.py"), LIB, "--out", out,
                        "--port", base.rsplit(":", 1)[1]], capture_output=True, text=True, encoding="utf-8")
    flow["sfbuild_exit"] = r.returncode
    say("  sfbuild.py 退出码 %d：%s" % (r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1:]))
    if r.returncode != 0:
        problem("sfbuild.py 退出码 %d" % r.returncode)
    call(base, "/api/script/" + LIB, method="DELETE")


def run_fix(base):
    """Qwen3 描述音色：定声前多出版本被拒，定声后多出的版本存到 fix_take*.wav 供比较。"""
    say("\n== 第三部分：Qwen3 描述音色定声 ==")
    langs = {l["code"]: l for l in call(base, "/api/voices")["langs"]}
    if "ja-qwen" not in langs:
        say("  跳过：没装 Qwen3")
        return
    voice = next(v["id"] for v in langs["ja-qwen"]["voices"] if v["id"].startswith("design:"))
    lib_name = "v02fix"
    cleanup_fix(base, lib_name)                         # 上次没跑完留下的
    text = "アンナ：駅前のパン屋さん、七時から開いてるから、朝ごはんはそこで買っていこうよ。"
    call(base, "/api/script/%s/import" % lib_name, text.encode("utf-8"),
         headers={"Content-Type": "application/octet-stream", "X-Lang": "ja-qwen"})
    call(base, "/api/script", {"file": lib_name, "cast": {"アンナ": {"voice": voice, "lang": "ja-qwen"}}})
    lib = call(base, "/api/script/" + lib_name)
    lid = lib["lines"][0]["id"]
    if not lib["cast"]["アンナ"].get("drifts"):
        problem("Qwen3 描述音色应标成 drifts")
    call(base, "/api/script/%s/generate" % lib_name, {})
    q = "/api/script/%s/job" % lib_name
    while call(base, q).get("running"):
        time.sleep(2)
    try:
        call(base, "/api/script/%s/generate" % lib_name, {"ids": [lid], "more": 2})
        problem("定声前多出版本应被拒")
    except sfbuild.Fail as e:
        say("  定声前多出版本被拒：" + str(e)[:40] + "…")
    r = call(base, "/api/script/%s/fix-voice" % lib_name, {"speaker": "アンナ"})
    say("  定声：" + r["script"]["cast"]["アンナ"]["voice"])
    call(base, "/api/script/%s/generate" % lib_name, {})
    while call(base, q).get("running"):
        time.sleep(2)
    call(base, "/api/script/%s/generate" % lib_name, {"ids": [lid], "more": 2})
    while call(base, q).get("running"):
        time.sleep(2)
    lib = call(base, "/api/script/" + lib_name)
    takes = lib["lines"][0]["takes"]
    say("  定声后 %d 个版本，种子 %s" % (len(takes), [t["seed"] for t in takes]))
    for k, t in enumerate(takes, 1):
        shutil.copyfile(audio_path(t["file"]), os.path.join(OUT, "fix_take%d.wav" % k))
    cleanup_fix(base, lib_name)


def cleanup_fix(base, lib_name="v02fix"):
    """删掉测试用的台词库和定声时生成的克隆音色。"""
    try:
        lib = call(base, "/api/script/" + lib_name)
        voice = lib["cast"].get("アンナ", {}).get("voice", "")
        if voice.startswith("ref:"):
            call(base, "/api/clone?id=" + voice[4:], method="DELETE")
        call(base, "/api/script/" + lib_name, method="DELETE")
    except sfbuild.Fail:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    ap.add_argument("--only", choices=("identity", "lines", "flow", "fix"))
    a = ap.parse_args()
    try:
        base = sfbuild.find_app(a.port)
        say("声坊：" + base)
        if a.only in (None, "identity"):
            run_identity(base)
        if a.only in (None, "lines"):
            run_lines(base)
        if a.only in (None, "flow"):
            run_flow(base)
        if a.only in (None, "fix"):
            run_fix(base)
    except sfbuild.Fail as e:
        problem("出错了：%s" % e)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    say("\n问题：%d 条" % len(results["problems"]))
    for p in results["problems"]:
        say("  - " + p)
    return 1 if results["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
