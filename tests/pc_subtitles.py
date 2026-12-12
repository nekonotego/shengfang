# -*- coding: utf-8 -*-
"""v0.3 字幕和听写校对在真实引擎上走一遍（要先装「对齐与校对」组件）。

    python tests/pc_subtitles.py [--port 7871] [--zh zh-cosyvoice]

和 pc_multilang_flow 同一份日 / 英 / 中三语台词（两个角色、6 句）：
生成日语 → 身份音频 → 生成英语和中文（装了组件，生成完会自动听写校对）→
导出（勾字幕和时间表）→ 检查 srt / vtt / json → 故意把 3 句的台词换成别的句子再校对一次，
看能不能抓出来 → 换回去。导出的音频和时间表放进 outputs/_v03_subs/，并做一个跟读试听页
（播放时逐字高亮、显示口型）。跑完删掉测试用的台词库和身份音频。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import sfbuild  # noqa: E402
from pc_line_library import call, say  # noqa: E402
from pc_multilang_flow import CSV  # noqa: E402

OUT = os.path.join(ROOT, "outputs", "_v03_subs")
LIB = "v03subs"
SWAPS = [("anna_001", "ja", "ken_003"), ("ken_002", "en", "anna_002"), ("anna_003", "zh", "ken_001")]


def wait(base):
    while call(base, "/api/script/%s/job" % LIB).get("running"):
        time.sleep(2)
    return call(base, "/api/script/%s/job" % LIB)


def takes_report(lib):
    out = []
    for ln in lib["lines"]:
        for L in lib["languages"]:
            v = ln["langs"][L]
            for k, t in enumerate(v["takes"]):
                c = t.get("check") or {}
                out.append({"id": ln["id"], "lang": L, "take": k, "text": v["text"], "heard": c.get("heard"),
                            "score": c.get("score"), "suspect": v["suspect_takes"][k]})
    return out


PAGE = """<!doctype html><meta charset='utf-8'><title>声坊 · 字幕跟读</title><style>
body{font:15px system-ui;margin:24px;background:#16181d;color:#ddd}
.row{display:grid;grid-template-columns:130px 1fr 60px;gap:12px;align-items:center;padding:8px 0;border-bottom:1px solid #333}
.t span{padding:0 1px;border-radius:3px;transition:background .05s}.t span.on{background:#e8a33e;color:#111}
.m{font:700 28px monospace;text-align:center;color:#7ee2a8}small{color:#999}button{margin-right:6px}
.sus{color:#e8c87e;font-size:12px}</style>
<h1>字幕跟读</h1><p><small>点 ▶ 播放：字跟着声音亮起来，右边是那一刻的口型（A I U E O，N = 闭嘴）。
音频和 json 都是声坊导出的原样文件。</small></p><div id=list></div>
<script>
const DATA = %s;
let cur = null;
const list = document.getElementById("list");
DATA.forEach((d) => {
  const row = document.createElement("div"); row.className = "row";
  const head = document.createElement("div");
  head.innerHTML = "<b>" + d.id + "</b> " + d.lang + "<br><small>" + d.speaker + "</small>";
  const play = document.createElement("button"); play.textContent = "▶"; head.prepend(play);
  const t = document.createElement("div"); t.className = "t";
  const spans = (d.units && d.units.length ? d.units : [{text: d.text, start: d.speech_start, end: d.speech_end}])
    .map((u) => { const s = document.createElement("span"); s.textContent = u.text + (d.lang === "en" ? " " : ""); s.u = u; t.append(s); return s; });
  if (d.heard !== undefined) { const h = document.createElement("div"); h.className = "sus";
    h.textContent = (d.suspect ? "可能念错 · " : "") + "听写：" + d.heard + "（差 " + d.score + "）"; t.append(h); }
  const m = document.createElement("div"); m.className = "m"; m.textContent = "N";
  const a = new Audio(d.wav);
  play.onclick = () => { if (cur) cur.pause(); cur = a; a.currentTime = 0; a.play(); tick(); };
  function tick() {
    const x = a.currentTime;
    spans.forEach((s) => s.classList.toggle("on", x >= s.u.start && x < s.u.end));
    const mm = (d.mouth || []).find((k) => x >= k.start && x < k.end);
    m.textContent = mm ? mm.shape : "N";
    if (!a.paused) requestAnimationFrame(tick); else { spans.forEach((s) => s.classList.remove("on")); m.textContent = "N"; }
  }
  row.append(head, t, m); list.append(row);
});
</script>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int)
    ap.add_argument("--zh", default="zh-cosyvoice")
    a = ap.parse_args()
    base = sfbuild.find_app(a.port)
    os.makedirs(OUT, exist_ok=True)
    problems, timing, idents = [], {}, {}
    st = call(base, "/api/engine/align/status")
    if not st.get("installed"):
        raise SystemExit("还没装「对齐与校对」组件：" + str(st.get("error")))
    try:
        call(base, "/api/script/" + LIB, method="DELETE")
    except sfbuild.Fail:
        pass
    try:
        call(base, "/api/script/%s/import" % LIB, CSV.encode("utf-8"),
             headers={"Content-Type": "application/octet-stream", "X-Filename": "loc.csv", "X-Lang": "ja-irodori"})
        langs = {"zh": a.zh} if a.zh else {}
        call(base, "/api/script", {"file": LIB, "cast": {
            "アンナ": {"voice": "cap:f_calm30", "lang": "ja-irodori", "langs": langs},
            "ケン": {"voice": "cap:m_calm30", "lang": "ja-irodori", "langs": langs}}})
        t0 = time.time()
        call(base, "/api/script/%s/generate" % LIB, {"langs": ["ja"]})
        j = wait(base)
        timing["ja 生成+校对"] = round(time.time() - t0, 1)
        say("日语：%s 秒，校对 %s 版，可疑 %s，%s" % (timing["ja 生成+校对"], j.get("checked"), j.get("suspect"),
                                             j.get("check_note") or ""))
        if j.get("checked") != 6:
            problems.append("日语应自动校对 6 版，实际 %s（%s）" % (j.get("checked"), j.get("check_note")))
        for sp in ("アンナ", "ケン"):
            idents[sp] = call(base, "/api/script/%s/identity" % LIB, {"speaker": sp})["identity"]
        t0 = time.time()
        call(base, "/api/script/%s/generate" % LIB, {})
        j = wait(base)
        timing["en+zh 生成+校对"] = round(time.time() - t0, 1)
        for f in j.get("failed") or []:
            problems.append("失败 %s（%s）：%s" % (f["id"], f.get("lang"), f["原因"]))
        say("英语 + 中文：%s 秒，校对 %s 版，可疑 %s" % (timing["en+zh 生成+校对"], j.get("checked"), j.get("suspect")))
        lib = call(base, "/api/script/" + LIB)
        natural = takes_report(lib)
        for r in natural:
            say("  %s %s 差 %s 听写：%s" % (r["id"], r["lang"], r["score"], r["heard"]))

        # 导出：字幕和时间表（第一次要对齐，计时）
        t0 = time.time()
        data, _ = call(base, "/api/script/%s/export" % LIB, {"preset": "ue5", "subtitles": True}, raw=True)
        timing["导出+对齐 18 句"] = round(time.time() - t0, 1)
        t0 = time.time()
        call(base, "/api/script/%s/export" % LIB, {"preset": "ue5", "subtitles": True}, raw=True)
        timing["再导出（用记下的对齐）"] = round(time.time() - t0, 1)
        say("导出：%s 秒；再导出 %s 秒" % (timing["导出+对齐 18 句"], timing["再导出（用记下的对齐）"]))
        items = []
        by = {(r["id"], r["lang"]): r for r in natural if r["take"] == 0}
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
            note = z.read("导出说明.txt").decode("utf-8") if "导出说明.txt" in names else ""
            if "对齐" in note:
                problems.append("导出说明里有对齐问题：" + note[:300])
            for n in sorted(x for x in names if x.endswith(".json") and "/" in x):
                stem = n[:-5]
                for ext in (".wav", ".srt", ".vtt"):
                    if stem + ext not in names:
                        problems.append("缺 " + stem + ext)
                t = json.loads(z.read(n))
                srt = z.read(stem + ".srt").decode("utf-8")
                cues = srt.count(" --> ")
                if not t.get("units"):
                    problems.append("%s 没有逐字时间" % stem)
                else:
                    u = t["units"]
                    if any(x["end"] < x["start"] for x in u) or any(b["start"] < a2["start"] for a2, b in zip(u, u[1:])):
                        problems.append("%s 逐字时间顺序不对" % stem)
                    if u[-1]["end"] > t["duration"] + 0.01:
                        problems.append("%s 逐字时间超出音频长度" % stem)
                    if not any(m["shape"] != "N" for m in t.get("mouth") or []):
                        problems.append("%s 没有口型" % stem)
                wav = stem.replace("/", "_") + ".wav"
                with open(os.path.join(OUT, wav), "wb") as fh:
                    fh.write(z.read(stem + ".wav"))
                for ext in (".json", ".srt"):
                    with open(os.path.join(OUT, stem.replace("/", "_") + ext), "wb") as fh:
                        fh.write(z.read(stem + ext))
                r = by.get((t["id"], t["lang"]), {})
                items.append({**t, "wav": wav, "cues": cues, "speaker": next(
                    (ln["speaker"] for ln in lib["lines"] if ln["id"] == t["id"]), ""),
                    "heard": r.get("heard"), "score": r.get("score"), "suspect": r.get("suspect")})
        say("时间表 %d 份，平均每句 %.1f 条字幕" % (len(items), sum(i["cues"] for i in items) / max(1, len(items))))
        if len(items) != 18:
            problems.append("应有 18 份时间表，实际 %d" % len(items))

        # 故意念错：把 3 句的台词换成别的句子，已有的版本再听写一次
        texts = {ln["id"]: ln["texts"] for ln in lib["lines"]}
        for lid, L, other in SWAPS:
            call(base, "/api/script/%s/line" % LIB, {"id": lid, "lang": L, "text": texts[other][L]})
        t0 = time.time()
        call(base, "/api/script/%s/check" % LIB, {})
        j = wait(base)
        timing["换词后校对 3 版"] = round(time.time() - t0, 1)
        lib2 = call(base, "/api/script/" + LIB)
        swapped = []
        for lid, L, other in SWAPS:
            ln = next(x for x in lib2["lines"] if x["id"] == lid)
            c = ln["langs"][L]["takes"][0].get("check") or {}
            # 改了台词，这句就是「需重做」，整句不再计「可能念错」；看版本上的标记
            hit = ln["langs"][L]["suspect_takes"][0]
            swapped.append({"id": lid, "lang": L, "text": ln["langs"][L]["text"], "heard": c.get("heard"),
                            "score": c.get("score"), "suspect": hit})
            say("  换词 %s %s 差 %s → %s" % (lid, L, c.get("score"), "抓到" if hit else "没抓到"))
            if not hit:
                problems.append("换了台词的 %s（%s）没被标出来" % (lid, L))
        for lid, L, other in SWAPS:
            call(base, "/api/script/%s/line" % LIB, {"id": lid, "lang": L, "text": texts[lid][L]})

        with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
            fh.write(PAGE % json.dumps(items, ensure_ascii=False).replace("</", "<\\/"))
        with open(os.path.join(OUT, "result.json"), "w", encoding="utf-8") as fh:
            json.dump({"timing": timing, "natural": natural, "swapped": swapped, "problems": problems,
                       "items": [{k: i[k] for k in ("id", "lang", "cues", "speech_start", "speech_end", "duration")}
                                 for i in items]}, fh, ensure_ascii=False, indent=1)
    finally:
        for cid in idents.values():
            try:
                call(base, "/api/clone?id=" + cid, method="DELETE")
            except sfbuild.Fail:
                pass
        try:
            call(base, "/api/script/" + LIB, method="DELETE")
        except sfbuild.Fail:
            pass
    say("问题：%d 条" % len(problems))
    for p in problems:
        say("  - " + p)


if __name__ == "__main__":
    main()
