"""台词库接口的测试，用假引擎：python -m pytest tests/test_script_api.py

在临时目录里复制一份程序跑，不碰真实的 outputs、scripts、characters.json。
"""
import importlib
import json
import io
import os
import shutil
import sys
import time
import zipfile

import numpy as np
import pytest
import soundfile as sf

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = {"X-Shengfang": "1"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    for f in ("app.py", "script_lib.py", "audio_post.py", "subs.py", "voice_check.py", "index.html", "i18n.js",
              "unreal_import.py", "renpy_add_ids.py"):
        shutil.copy(os.path.join(HERE, f), tmp_path / f)
    (tmp_path / "outputs").mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))
    for m in ("app", "script_lib", "audio_post", "subs"):
        sys.modules.pop(m, None)
    app = importlib.import_module("app")
    calls = []

    def fake_generate(req):
        calls.append(req)
        sr = 24000
        t = np.arange(int(sr * 1.0)) / sr
        audio = (0.2 * np.sin(2 * np.pi * (200 + req.seed % 300) * t)).astype("float32")
        name = f"fake-{len(calls)}-{req.seed}.wav"
        sf.write(str(app.OUT / name), audio, sr)
        return {"file": name, "duration": 1.0, "seed": req.seed}

    monkeypatch.setattr(app, "generate_one", fake_generate)
    app._real_wait_engine = app._wait_engine
    monkeypatch.setattr(app, "_wait_engine", lambda engine, in_job=True: None)
    from fastapi.testclient import TestClient
    c = TestClient(app.app, base_url="http://127.0.0.1")
    return app, c, calls


def char(c, name, voice="ref:none", lang="ja-irodori", seed=111):
    r = c.post("/api/characters", headers=H, json={"name": name, "lang": lang, "voice": voice, "seed": seed})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def wait_job(c, name):
    for _ in range(200):
        j = c.get(f"/api/script/{name}/job").json()
        if not j.get("running"):
            return j
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_full_flow_import_generate_edit_regen_export(env):
    app, c, calls = env
    r = c.post("/api/script/ch1/import", headers={**H, "X-Filename": "ch1.txt"},
               content="Anna: Hello.\nKen: Hi there.\nAnna: Bye.".encode("utf-8"))
    assert r.status_code == 200, r.text
    lib = r.json()["script"]
    assert [l["id"] for l in lib["lines"]] == ["anna_001", "ken_001", "anna_002"]
    assert lib["counts"]["todo"] == 3

    # 没分配音色就生成：明确报错，而不是生成一半
    r = c.post("/api/script/ch1/generate", headers=H, json={})
    assert r.status_code == 400 and "Anna" in r.json()["detail"]

    a, k = char(c, "Anna", seed=111), char(c, "Ken", seed=222)
    r = c.post("/api/script", headers=H, json={"file": "ch1", "cast": {"Anna": {"character": a}, "Ken": {"character": k}}})
    assert r.status_code == 200, r.text

    r = c.post("/api/script/ch1/generate", headers=H, json={})
    assert r.status_code == 200, r.text
    j = wait_job(c, "ch1")
    assert j["done"] == 3 and not j["failed"], j
    lib = c.get("/api/script/ch1").json()
    assert lib["counts"]["picked"] == 3
    assert [x.seed for x in calls] == [111, 222, 111]          # 第一版用的就是角色种子

    # 改一句：只有它变成需重做
    r = c.post("/api/script/ch1/line", headers=H, json={"id": "ken_001", "text": "Hey."})
    st = {l["id"]: l["status"] for l in r.json()["lines"]}
    assert st == {"anna_001": "picked", "ken_001": "stale", "anna_002": "picked"}

    # 「生成需要的」只做这一句
    n = len(calls)
    c.post("/api/script/ch1/generate", headers=H, json={})
    wait_job(c, "ch1")
    assert len(calls) == n + 1 and calls[-1].text == "Hey."
    lib = c.get("/api/script/ch1").json()
    ken = next(l for l in lib["lines"] if l["id"] == "ken_001")
    assert ken["status"] == "picked" and len(ken["takes"]) == 1      # 旧版本被换掉

    # 角色设置改了：这个角色的句子都需重做；锁定的不变
    c.post("/api/script/ch1/line", headers=H, json={"id": "anna_002", "keep": True})
    c.post("/api/characters", headers=H, json={"id": a, "name": "Anna", "lang": "ja-irodori", "voice": "ref:none",
                                               "seed": 999})
    st = {l["id"]: l["status"] for l in c.get("/api/script/ch1").json()["lines"]}
    assert st == {"anna_001": "stale", "ken_001": "picked", "anna_002": "picked"}

    # 再出 2 版，然后挑第 2 个
    c.post("/api/script/ch1/generate", headers=H, json={"ids": ["ken_001"], "more": 2})
    wait_job(c, "ch1")
    ken = next(l for l in c.get("/api/script/ch1").json()["lines"] if l["id"] == "ken_001")
    assert len(ken["takes"]) == 3 and ken["pick"] == 0
    assert len({t["seed"] for t in ken["takes"]}) == 3
    r = c.post("/api/script/ch1/pick", headers=H, json={"id": "ken_001", "take": 2, "prune": True})
    ken = next(l for l in r.json()["lines"] if l["id"] == "ken_001")
    assert len(ken["takes"]) == 1 and ken["pick"] == 0

    # 导出：需重做的 anna_001 不导出但写进报告；文件名是 ID；有 manifest
    r = c.post("/api/script/ch1/export", headers=H, json={"preset": "ue5"})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"ja/ken_001.wav", "ja/anna_002.wav", "manifest.csv", "导出说明.txt"} <= names
    assert "ja/anna_001.wav" not in names
    assert "anna_001" in z.read("导出说明.txt").decode("utf-8")
    data, sr = sf.read(io.BytesIO(z.read("ja/ken_001.wav")))
    assert sr == 48000 and data.ndim == 1
    manifest = z.read("manifest.csv").decode("utf-8-sig").splitlines()
    assert manifest[0] == "id,speaker,text,file,seconds,engine,seed,lang,speech_start,speech_end"


def test_yarn_import_and_line_prefix_stripped_on_export(env):
    app, c, calls = env
    yarn = ("language,id,text,file,node,line_number,lock,comment\n"
            "en,line:1a64a5,Anna: Hello.,a.yarn,Start,1,x,\n")
    r = c.post("/api/script/y/import", headers={**H, "X-Filename": "y.csv", "X-Lang": "en-chatterbox"},
               content=yarn.encode("utf-8"))
    assert r.json()["格式"] == "yarn-strings"
    a = char(c, "Anna", lang="en-chatterbox")
    c.post("/api/script", headers=H, json={"file": "y", "cast": {"Anna": {"character": a}}})
    c.post("/api/script/y/generate", headers=H, json={})
    wait_job(c, "y")
    z = zipfile.ZipFile(io.BytesIO(c.post("/api/script/y/export", headers=H, json={"preset": "raw"}).content))
    assert "en/1a64a5.wav" in z.namelist()


def test_draft_reimport_replaces_lines_but_keeps_cast(env):
    app, c, calls = env
    c.post("/api/script/_draft/import", headers=H, content="Anna: A.".encode())
    a = char(c, "Anna")
    c.post("/api/script", headers=H, json={"file": "_draft", "cast": {"Anna": {"character": a}}})
    r = c.post("/api/script/_draft/import", headers=H, content="Anna: B.".encode())
    lib = r.json()["script"]
    assert [l["text"] for l in lib["lines"]] == ["B."]
    assert lib["cast"]["Anna"]["character"] == a


def test_user_name_autosave_like_draft_does_not_clobber_draft(env):
    app, c, calls = env
    assert app.script_file("draft") != app.script_file("_draft")
    assert app.script_file("../../etc/passwd").parent == app.SCRIPTS
    assert app.script_file("CON").name == "_CON.json"
    assert app.project_file("nul").name == "_nul.json"


def test_endpoints_need_client_header_and_local_host(env):
    app, c, calls = env
    assert c.post("/api/script/x/import", content=b"A: b").status_code == 403
    assert c.get("/api/scripts", headers={"Host": "evil.example"}).status_code == 403
    assert c.post("/api/script/x/import", headers={**H, "Origin": "http://evil.example"},
                  content=b"A: b").status_code == 403


def test_import_size_limit(env):
    app, c, calls = env
    r = c.post("/api/script/big/import", headers=H, content=b"A: b\n" * (1024 * 1024 + 1))
    assert r.status_code == 413


def test_fix_voice_turns_character_into_clone(env):
    app, c, calls = env
    a = char(c, "Anna", voice="design:f_calm30", lang="ja-irodori")
    sr = 24000
    sf.write(str(app.OUT / "good.wav"), np.zeros(sr * 4, dtype="float32") + 0.01, sr)
    r = c.post(f"/api/characters/{a}/fix-voice", headers=H, json={"file": "good.wav", "text": "テスト"})
    assert r.status_code == 200, r.text
    ch = r.json()
    assert ch["voice"].startswith("ref:") and ch["voice_before_fix"] == "design:f_calm30"
    clone = app.find_clone(ch["voice"])
    assert clone and clone["engine"] == "irodori"
    # 已经是克隆了就不再定声
    assert c.post(f"/api/characters/{a}/fix-voice", headers=H,
                  json={"file": "good.wav"}).status_code == 400


def _fake_long(app, monkeypatch, calls, seconds=4.0):
    """让假引擎生成够长（定声要 3 秒以上）。"""
    def gen(req):
        calls.append(req)
        sr = 24000
        audio = (0.2 * np.sin(2 * np.pi * 220 * np.arange(int(sr * seconds)) / sr)).astype("float32")
        name = f"long-{len(calls)}-{req.seed}.wav"
        sf.write(str(app.OUT / name), audio, sr)
        return {"file": name, "duration": seconds, "seed": req.seed}
    monkeypatch.setattr(app, "generate_one", gen)


def test_qwen_design_voice_needs_fix_before_extra_takes(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls)
    c.post("/api/script/q/import", headers={**H, "X-Lang": "ja-qwen"}, content="Anna: こんにちは。\nKen: やあ。".encode())
    c.post("/api/script", headers=H, json={"file": "q", "takes": 3, "cast": {
        "Anna": {"voice": "design:f_calm30", "lang": "ja-qwen"},
        "Ken": {"voice": "cap:m_calm30", "lang": "ja-irodori"}}})
    lib = c.get("/api/script/q").json()
    assert lib["cast"]["Anna"]["drifts"] is True       # Qwen3 描述音色：换种子会换人
    assert lib["cast"]["Ken"]["drifts"] is False       # Irodori 描述音色：实测不会
    assert c.post("/api/script/q/generate", headers=H, json={}).status_code == 200
    wait_job(c, "q")
    lib = c.get("/api/script/q").json()
    takes = {ln["speaker"]: len(ln["takes"]) for ln in lib["lines"]}
    assert takes == {"Anna": 1, "Ken": 3}              # 定声前 Anna 只出 1 版
    r = c.post("/api/script/q/generate", headers=H, json={"ids": ["anna_001"], "more": 2})
    assert r.status_code == 400 and "定声" in r.json()["detail"]
    # 定声：直接选的音色，改的是这个台词库里的分配
    r = c.post("/api/script/q/fix-voice", headers=H, json={"speaker": "Anna"})
    assert r.status_code == 200, r.text
    lib = r.json()["script"]
    assert lib["cast"]["Anna"]["voice"].startswith("ref:") and lib["cast"]["Anna"]["drifts"] is False
    assert app.find_clone(lib["cast"]["Anna"]["voice"])["engine"] == "qwen"
    assert [ln["status"] for ln in lib["lines"] if ln["speaker"] == "Anna"] == ["stale"]
    assert c.post("/api/script/q/generate", headers=H, json={"ids": ["anna_001"], "more": 2}).status_code == 200
    wait_job(c, "q")


def test_script_fix_voice_needs_a_long_picked_line(env):
    app, c, calls = env                                  # 默认假引擎只生成 1 秒
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-qwen"}, content="Anna: こんにちは。".encode())
    a = char(c, "Anna", voice="design:f_calm30", lang="ja-qwen")
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"character": a}}})
    r = c.post("/api/script/s/fix-voice", headers=H, json={"speaker": "Anna"})
    assert r.status_code == 400 and "3 秒" in r.json()["detail"]
    c.post("/api/script/s/generate", headers=H, json={})
    wait_job(c, "s")
    assert c.post("/api/script/s/fix-voice", headers=H, json={"speaker": "Anna"}).status_code == 400
    assert c.post("/api/script/s/fix-voice", headers=H, json={"speaker": "Nobody"}).status_code == 404


def test_script_fix_voice_on_a_character_changes_the_character(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls)
    c.post("/api/script/t/import", headers={**H, "X-Lang": "ja-qwen"}, content="Anna: こんにちは。".encode())
    a = char(c, "Anna", voice="design:f_calm30", lang="ja-qwen")
    c.post("/api/script", headers=H, json={"file": "t", "cast": {"Anna": {"character": a}}})
    c.post("/api/script/t/generate", headers=H, json={})
    wait_job(c, "t")
    r = c.post("/api/script/t/fix-voice", headers=H, json={"speaker": "Anna"})
    assert r.status_code == 200, r.text
    ch = next(x for x in c.get("/api/characters").json() if x["id"] == a)
    assert ch["voice"].startswith("ref:") and ch["voice_before_fix"] == "design:f_calm30"
    assert r.json()["script"]["cast"]["Anna"]["drifts"] is False


# ---------------- v0.3：多语言 ----------------

LOC = ("id,speaker,text_ja,text_en,direction\n"
       "anna_001,アンナ,おはよう、今日は早いね。,\"Morning, you're up early.\",\n"
       "anna_002,アンナ,行こう。,,\n")


def test_multilang_library_identity_generate_and_export(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls)
    r = c.post("/api/script/loc/import", headers={**H, "X-Filename": "loc.csv", "X-Lang": "ja-irodori"},
               content=LOC.encode())
    assert r.status_code == 200, r.text
    lib = r.json()["script"]
    assert lib["languages"] == ["ja", "en"]
    assert lib["counts_by_lang"]["en"]["notext"] == 1 and lib["counts_by_lang"]["ja"]["todo"] == 2
    c.post("/api/script", headers=H, json={"file": "loc", "cast": {"アンナ": {"voice": "cap:f_calm30",
                                                                            "lang": "ja-irodori"}}})
    # 没有身份音频：只点英文 → 拒绝；全部一起 → 原文照做，英文先跳过并说明
    r = c.post("/api/script/loc/generate", headers=H, json={"langs": ["en"]})
    assert r.status_code == 400 and "身份音频" in r.json()["detail"]
    r = c.post("/api/script/loc/generate", headers=H, json={})
    assert r.status_code == 200 and r.json()["total"] == 2 and "身份音频" in r.json()["held"]
    wait_job(c, "loc")
    # 身份音频：用原文的设置念身份句，存成克隆
    r = c.post("/api/script/loc/identity", headers=H, json={"speaker": "アンナ"})
    assert r.status_code == 200, r.text
    ident = r.json()["identity"]
    assert app.find_clone("ref:" + ident)["engine"] == "irodori"
    assert calls[-1].lang == "ja-irodori" and calls[-1].voice == "cap:f_calm30"
    lib = r.json()["script"]
    assert lib["cast"]["アンナ"]["identity"] == ident and lib["cast"]["アンナ"]["engines"]["en"] == "en-qwen"
    n = len(calls)
    assert c.post("/api/script/loc/generate", headers=H, json={}).status_code == 200
    wait_job(c, "loc")
    assert len(calls) == n + 1                        # 只有 anna_001 有英文
    assert calls[-1].lang == "en-qwen" and calls[-1].voice == "ref:" + ident
    lib = c.get("/api/script/loc").json()
    assert lib["counts_by_lang"]["en"]["picked"] == 1 and lib["counts_by_lang"]["ja"]["picked"] == 2
    # 只改英文：只有英文那句需重做
    r = c.post("/api/script/loc/line", headers=H, json={"id": "anna_001", "lang": "en", "text": "Good morning."})
    st = {L: v["status"] for L, v in r.json()["lines"][0]["langs"].items()}
    assert st == {"ja": "picked", "en": "stale"}
    # 导出：ja/ 和 en/ 两个文件夹，没译文的写进说明
    r = c.post("/api/script/loc/export", headers=H, json={"preset": "ue5"})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"ja/anna_001.wav", "ja/anna_002.wav"} <= names and "en/anna_001.wav" not in names
    note = z.read("导出说明.txt").decode("utf-8")
    assert "anna_001（en）：需重做" in note and "anna_002（en）：没有译文" in note
    r = c.post("/api/script/loc/export", headers=H, json={"preset": "ue5", "langs": ["ja"]})
    assert all(n.startswith("ja/") or "/" not in n for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist())


def test_v02_library_file_still_loads_and_exports(env, monkeypatch):
    app, c, calls = env
    app.SCRIPTS.mkdir(exist_ok=True)
    sr = 24000
    sf.write(str(app.OUT / "old.wav"), np.zeros(sr, dtype="float32") + 0.01, sr)
    lib = {"version": 1, "name": "old", "lang": "ja-irodori", "takes": 1,
           "cast": {"アンナ": {"code": "c1", "character": "", "voice": "cap:f_calm30", "lang": "ja-irodori",
                              "seed": 5}},
           "source": None,
           "lines": [{"id": "c1_001", "speaker": "アンナ", "text": "おはよう。", "direction": "", "group": "",
                      "lang": "", "takes": [], "pick": None, "keep": False, "removed": False}]}
    ln = lib["lines"][0]
    s = app.speaker_settings({**lib, "languages": ["ja"]}, "アンナ")
    ln["takes"] = [{"file": "old.wav", "seed": 5, "text_fp": app.slib.text_fp(ln, "ja-irodori"),
                    "voice_fp": app.voice_fp(s)}]
    ln["pick"] = 0
    (app.SCRIPTS / "old.json").write_text(json.dumps(lib, ensure_ascii=False), encoding="utf-8")
    got = c.get("/api/script/old").json()
    assert got["lines"][0]["status"] == "picked" and got["languages"] == ["ja"]
    r = c.post("/api/script/old/export", headers=H, json={"preset": "ue5"})
    assert r.status_code == 200 and "ja/c1_001.wav" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()


# ---------------- v0.3：表演控制 ----------------

def test_perf_edit_makes_line_stale_and_reaches_the_engine(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls, seconds=1.0)
    c.post("/api/script/p/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: やった。\nKen: うん。".encode())
    c.post("/api/script", headers=H, json={"file": "p", "cast": {
        "Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"},
        "Ken": {"voice": "default", "lang": "en-chatterbox"}}})
    c.post("/api/script/p/generate", headers=H, json={})
    wait_job(c, "p")
    r = c.post("/api/script/p/line", headers=H, json={"id": "anna_001", "perf": {"emotion": "happy", "intensity": 3, "speed": 1.2}})
    assert r.json()["lines"][0]["status"] == "stale" and r.json()["lines"][1]["status"] == "picked"
    c.post("/api/script/p/line", headers=H, json={"id": "ken_001", "perf": {"emotion": "angry", "intensity": 3}})
    n = len(calls)
    c.post("/api/script/p/generate", headers=H, json={})
    wait_job(c, "p")
    anna, ken = calls[n:]
    assert "とても嬉しそうに話す。" in anna.style and anna.speed == 1.2 and anna.cfg_caption == 4.5
    assert ken.exaggeration == 1.2 and ken.instruct == "" and ken.style == ""
    lib = c.get("/api/script/p").json()
    assert lib["cast"]["Anna"]["perf"]["ja"] == "yes" and lib["cast"]["Ken"]["perf"]["ja"] == "intensity"
    # 清掉表演：指纹回到原样，上一版（没有表演时生成的）不算需重做，但现在的版本是带表演生成的
    r = c.post("/api/script/p/line", headers=H, json={"id": "anna_001", "perf": {}})
    assert r.json()["lines"][0]["status"] == "stale"


def test_qwen_clone_gets_no_emotion_text(env):
    app, c, calls = env
    s = {"lang": "ja-qwen", "voice": "ref:abc", "speed": 1.0, "cfg_caption": 3.0}
    assert app.perf_support(s) == "no"
    assert app.apply_perf(s, {"emotion": "sad", "intensity": 2})["instruct_extra"] == ""
    s2 = {"lang": "zh-cosyvoice", "voice": "default", "speed": 1.0}
    assert app.apply_perf(s2, {"emotion": "shout", "intensity": 3})["instruct_extra"] == "请非常大声地说一句话。"
    s3 = {"lang": "en-qwen", "voice": "design:f_calm30", "speed": 1.0}
    assert app.apply_perf(s3, {"emotion": "tired", "intensity": 1})["instruct_extra"] == "Speak in a slightly tired tone."


def test_pauses_generate_segments_and_join_with_silence(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls, seconds=1.0)
    c.post("/api/script/z/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: 待って。[0.5s]行かないで。".encode())
    c.post("/api/script", headers=H, json={"file": "z", "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/z/generate", headers=H, json={})
    wait_job(c, "z")
    assert [x.text for x in calls] == ["待って。", "行かないで。"]
    assert calls[0].seed == calls[1].seed                           # 同一个人
    lib = c.get("/api/script/z").json()
    take = lib["lines"][0]["takes"][0]
    assert abs(take["duration"] - 2.5) < 0.05
    info = sf.info(str(app.OUT / take["file"]))
    assert abs(info.duration - 2.5) < 0.05
    assert not (app.OUT / ("long-1-%d.wav" % calls[0].seed)).exists()  # 分段的中间文件删掉了


def test_xlang_default_falls_back_to_an_installed_engine(env, monkeypatch):
    app, c, calls = env
    monkeypatch.setattr(app, "worker_installed", lambda e: e == "qwen")
    assert app.xlang_default("en") == "en-qwen"
    assert app.xlang_default("zh") == "zh-qwen"            # CosyVoice 没装，退到 Qwen3
    monkeypatch.setattr(app, "worker_installed", lambda e: e in ("chatterbox", "qwen", "cosyvoice"))
    assert app.xlang_default("en") == "en-qwen" and app.xlang_default("zh") == "zh-cosyvoice"   # v0.3.3：英语 Qwen3 优先
    monkeypatch.setattr(app, "worker_installed", lambda e: e == "chatterbox")
    assert app.xlang_default("en") == "en-chatterbox"      # 只装了 Chatterbox 也能用


# ---------------- v0.3：字幕和时间表 ----------------

def _gen_one(app, c, monkeypatch, calls, text):
    _fake_long(app, monkeypatch, calls, seconds=2.0)
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"}, content=("Anna: " + text).encode())
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/s/generate", headers=H, json={})
    wait_job(c, "s")


def test_subtitles_without_the_align_component_are_one_cue(env, monkeypatch):
    app, c, calls = env
    _gen_one(app, c, monkeypatch, calls, "おはよう。今日は早いね。")
    r = c.post("/api/script/s/export", headers=H, json={"preset": "ue5", "subtitles": True})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    srt = z.read("ja/anna_001.srt").decode("utf-8")
    assert srt.startswith("1\n00:00:00,") and "\n2\n" not in srt and "おはよう。今日は早いね。" in srt
    assert z.read("ja/anna_001.vtt").decode("utf-8").startswith("WEBVTT")
    t = json.loads(z.read("ja/anna_001.json"))
    assert "units" not in t and t["speech_end"] > t["speech_start"]
    assert "没装「对齐与校对」组件" in z.read("导出说明.txt").decode("utf-8")
    row = z.read("manifest.csv").decode("utf-8-sig").splitlines()[1].split(",")
    assert float(row[-1]) > float(row[-2])


def test_subtitles_with_alignment_split_cues_and_give_mouth_shapes(env, monkeypatch):
    app, c, calls = env
    _gen_one(app, c, monkeypatch, calls, "おはよう。今日は早いね。")
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": True, "running": True})
    monkeypatch.setattr(app, "worker_installed", lambda e: True)
    seen = []

    def fake_align(file, line_id, lang, take, text):
        seen.append((line_id, lang))
        chars = "おはよう今日は早いね"
        units = [{"text": ch, "start": 0.1 + 0.18 * i, "end": 0.1 + 0.18 * i + 0.15} for i, ch in enumerate(chars)]
        import subs
        return subs.reading_vowels(units, text, lang)
    monkeypatch.setattr(app, "_align_take", fake_align)
    r = c.post("/api/script/s/export", headers=H, json={"preset": "ue5", "subtitles": True, "trim": False})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    srt = z.read("ja/anna_001.srt").decode("utf-8")
    assert "1\n00:00:00,100 --> " in srt and "\n2\n" in srt and "今日は早いね。" in srt
    t = json.loads(z.read("ja/anna_001.json"))
    assert len(t["units"]) == 10 and t["mouth"][0]["shape"] == "N" and {m["shape"] for m in t["mouth"]} >= {"O", "A", "E"}
    assert seen == [("anna_001", "ja")]


def test_align_take_caches_on_the_take(env, monkeypatch):
    app, c, calls = env
    _gen_one(app, c, monkeypatch, calls, "おはよう。")
    lib = c.get("/api/script/s").json()
    take = lib["lines"][0]["takes"][0]
    posts = []
    monkeypatch.setattr(app, "_wait_engine", lambda e, in_job=True: None)
    monkeypatch.setattr(app, "http_json", lambda url, data=None, timeout=5, method=None:
                        posts.append(url) or {"units": [{"text": "お", "start": 0.1, "end": 0.2}], "duration": 2.0})
    u1 = app._align_take("s", "anna_001", "ja", take, "おはよう。")
    take2 = c.get("/api/script/s").json()["lines"][0]["takes"][0]
    u2 = app._align_take("s", "anna_001", "ja", take2, "おはよう。")
    assert u1 == u2 and len(posts) == 1 and posts[0].endswith("/align")


# ---------------- v0.3：听写校对 ----------------

def _fake_asr(app, monkeypatch, heard_by_text):
    """假的对齐组件：找到这个文件是哪句台词的版本，按台词给出「听到的」文字。"""
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": True, "running": True})
    monkeypatch.setattr(app, "worker_installed", lambda e: True)
    posts = []

    def fake_http(url, data=None, timeout=5, method=None):
        posts.append(url)
        assert url.endswith("/transcribe")
        lib = app.load_script("s")
        for ln in lib["lines"]:
            for L, takes in ln["takes"].items():
                if any(t["file"] == data["file"] for t in takes):
                    return {"text": heard_by_text(ln["texts"][L])}
        raise AssertionError(data)
    monkeypatch.setattr(app, "http_json", fake_http)
    return posts


def test_generation_is_followed_by_a_listening_check(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls, seconds=1.0)
    posts = _fake_asr(app, monkeypatch, lambda t: "請用小声說" + t if "眠い" in t else t)
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"},
           content="Anna: おはよう。\nAnna: 眠い[0.5s]ね。".encode())
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/s/generate", headers=H, json={})
    job = wait_job(c, "s")
    assert job["checked"] == 2 and job["suspect"] == 1 and len(posts) == 2
    lib = c.get("/api/script/s").json()
    a, b = lib["lines"]
    assert a["suspect"] is False and b["suspect"] is True and lib["suspects"]["ja"] == 1
    chk = b["takes"][0]["check"]
    assert chk["text"] == "眠いね。" and chk["score"] >= 0.25 and "請用小声" in chk["heard"]
    # 改了台词，旧的校对就不算数了（版本也变「需重做」）
    c.post("/api/script/s/line", headers=H, json={"id": b["id"], "text": "眠いよ。"})
    assert c.get("/api/script/s").json()["lines"][1]["suspect"] is False


def test_without_the_component_generation_skips_the_check(env, monkeypatch):
    app, c, calls = env
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: おはよう。".encode())
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/s/generate", headers=H, json={})
    job = wait_job(c, "s")
    assert job["checked"] == 0 and "没装" in job["check_note"]
    assert c.post("/api/script/s/check", headers=H, json={}).status_code == 400


def test_check_endpoint_fills_in_old_takes_and_flags_by_pick(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls, seconds=1.0)
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: おはよう。".encode())
    c.post("/api/script", headers=H, json={"file": "s", "takes": 2,
                                           "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/s/generate", headers=H, json={})
    wait_job(c, "s")                                         # 没装组件：没校对
    n = {"k": 0}

    def heard(t):
        n["k"] += 1
        return t if n["k"] == 1 else "こんばんは"
    _fake_asr(app, monkeypatch, heard)
    assert c.post("/api/script/s/check", headers=H, json={}).status_code == 200
    job = wait_job(c, "s")
    assert job["checked"] == 2 and job["suspect"] == 1
    ln = c.get("/api/script/s").json()["lines"][0]
    assert ln["langs"]["ja"]["suspect_takes"] == [False, True]
    assert ln["suspect"] is False                            # 还没选：不是所有版本都可疑
    c.post("/api/script/s/pick", headers=H, json={"id": ln["id"], "take": 1})
    assert c.get("/api/script/s").json()["lines"][0]["suspect"] is True
    assert c.post("/api/script/s/check", headers=H, json={}).status_code == 400   # 都校对过了


def test_pause_marks_stay_out_of_subtitles_and_alignment(env, monkeypatch):
    app, c, calls = env
    _gen_one(app, c, monkeypatch, calls, "眠い[0.3s]ね。")
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": True, "running": True})
    monkeypatch.setattr(app, "worker_installed", lambda e: True)
    sent = []
    monkeypatch.setattr(app, "_align_take", lambda f, i, L, t, text: sent.append(text) or [])
    z = zipfile.ZipFile(io.BytesIO(c.post("/api/script/s/export", headers=H,
                                          json={"preset": "ue5", "subtitles": True}).content))
    assert sent == ["眠いね。"] and "眠いね。" in z.read("ja/anna_001.srt").decode("utf-8")
    assert json.loads(z.read("ja/anna_001.json"))["text"] == "眠いね。"


def test_stale_stop_flag_does_not_block_export_or_identity_engine_wait(env, monkeypatch):
    app, c, calls = env
    wait = app._real_wait_engine
    seen = iter([{"ready": False, "installed": True, "running": False, "error": None}] +
                [{"ready": True, "installed": True, "running": True, "error": None}] * 5)
    monkeypatch.setattr(app, "worker_status", lambda e: next(seen))
    monkeypatch.setattr(app, "worker_start", lambda e: None)
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    app._job.update(cancel=True, running=False, phase="已停止")
    wait("align", in_job=False)                               # 上次点过停止：不该影响导出
    assert app._job["phase"] == "已停止"
    seen = iter([{"ready": False, "installed": True, "running": True, "error": None}] * 3)
    monkeypatch.setattr(app, "worker_status", lambda e: next(seen))
    with pytest.raises(RuntimeError):
        wait("align")                                         # 生成任务里照样认停止
    app._job.update(cancel=False)


def test_listening_check_uses_the_components_reading_score(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls, seconds=1.0)
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": True, "running": True})
    monkeypatch.setattr(app, "worker_installed", lambda e: True)
    sent = []
    # 组件按读音比：汉字写法不同但读音一样，分数 0
    monkeypatch.setattr(app, "http_json", lambda url, data=None, timeout=5, method=None:
                        sent.append(data) or {"text": "きょうははやいね", "score": 0.0})
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: 今日は早いね。".encode())
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/s/generate", headers=H, json={})
    assert wait_job(c, "s")["suspect"] == 0
    assert sent[0]["text"] == "今日は早いね。" and sent[0]["lang"] == "ja"
    assert c.get("/api/script/s").json()["lines"][0]["suspect"] is False


def test_stale_lines_are_not_counted_as_misread(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls, seconds=1.0)
    _fake_asr(app, monkeypatch, lambda t: "ぜんぜんちがう")
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: おはよう。".encode())
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/s/generate", headers=H, json={})
    wait_job(c, "s")
    lib = c.get("/api/script/s").json()
    assert lib["lines"][0]["suspect"] is True and lib["suspects"]["ja"] == 1
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"voice": "cap:f_bright20", "lang": "ja-irodori"}}})
    lib = c.get("/api/script/s").json()                     # 换了音色：要重做，旧的「念错」不再算
    assert lib["lines"][0]["status"] == "stale" and lib["lines"][0]["suspect"] is False and lib["suspects"]["ja"] == 0


def test_export_notes_lines_flagged_as_misread_and_stops_waiting_for_a_dead_component(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls, seconds=1.0)
    _fake_asr(app, monkeypatch, lambda t: "ぜんぜんちがう")
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: おはよう。\nAnna: やあ。".encode())
    c.post("/api/script", headers=H, json={"file": "s", "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    c.post("/api/script/s/generate", headers=H, json={})
    wait_job(c, "s")
    tries = []

    def broken(*a):
        tries.append(a)
        raise RuntimeError("组件起不来")
    monkeypatch.setattr(app, "_align_take", broken)
    monkeypatch.setattr(app, "worker_status", lambda e: {"installed": True, "ready": False, "running": False})
    monkeypatch.setattr(app, "worker_installed", lambda e: True)
    z = zipfile.ZipFile(io.BytesIO(c.post("/api/script/s/export", headers=H,
                                          json={"preset": "ue5", "subtitles": True}).content))
    note = z.read("导出说明.txt").decode("utf-8")
    assert len(tries) == 1 and "ja/anna_002.srt" in z.namelist()
    assert "可能念错" in note and "「ぜんぜんちがう」" in note and "没装" not in note and "没对齐上" in note


def test_library_listing_never_probes_engine_ports(env, monkeypatch):
    """Windows 上探一个没开的端口要 2 秒：列台词库不能去探（以前 6 句的库要 12 秒）。"""
    app, c, calls = env
    c.post("/api/script/s/import", headers={**H, "X-Lang": "ja-irodori"}, content="Anna: おはよう。".encode())
    c.post("/api/script", headers=H, json={"file": "s", "add_languages": ["en", "zh"],
                                           "cast": {"Anna": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})

    def boom(*a, **k):
        raise AssertionError("不该探引擎端口")
    monkeypatch.setattr(app, "worker_status", boom)
    monkeypatch.setattr(app, "http_json", boom)
    assert c.get("/api/scripts").status_code == 200 and c.get("/api/script/s").status_code == 200


def test_reaping_only_kills_real_engine_processes(env, monkeypatch):
    """pid 会被系统回收：pid 文件里的旧号码可能已经是别的 python，甚至是声坊自己。"""
    app, c, calls = env
    killed = []
    monkeypatch.setattr(app.os, "name", "nt")
    monkeypatch.setattr(app.subprocess, "run", lambda *a, **k: killed.append(a[0]))
    for pid, cmd in ((app.os.getpid(), "python -m uvicorn app:app"), (4242, "python other.py"),
                     (4343, "python tts_worker.py --engine irodori")):
        (app.OUT / "irodori.pid").write_text(str(pid), encoding="utf-8")
        monkeypatch.setattr(app, "_cmdline", lambda p, cmd=cmd: cmd)
        app.reap_stale_workers(["irodori"])
    assert killed == [["taskkill", "/PID", "4343", "/F"]]


def test_importing_app_without_serving_leaves_engines_alone(env, monkeypatch):
    app, c, calls = env
    posts = []
    monkeypatch.setattr(app, "_port_open", lambda port: True)
    monkeypatch.setattr(app, "http_json", lambda url, **k: posts.append(url))
    monkeypatch.setattr(app, "_procs", {})
    app._serving["on"] = False
    app._stop_workers()
    assert posts == []                         # 启动器 import app 检查环境：不能关别人的引擎
    app._serving["on"] = True
    app._stop_workers()
    assert posts and all(u.endswith("/shutdown") for u in posts)
    app._serving["on"] = False


def test_sbv2_export_writes_style_folders_and_esd_list(env):
    """Style-Bert-VITS2 学习数据：分组 = 风格文件夹，esd.list 写好，演技标签不进转写。"""
    app, c, calls = env
    csv_text = ("id,speaker,text,direction,group\n"
                "n_001,Mahiru,こんにちは。いい天気ですね。,,\n"
                "shy_001,Mahiru,[soft giggle] そ、そんなに褒めないでください。,照れて小声で,Shy\n"
                "shy_002,Mahiru,もう、知りません。,拗ねて,Shy/拗ね\n")
    r = c.post("/api/script/mahiru-data/import", headers={**H, "X-Filename": "m.csv", "X-Lang": "ja-irodori"},
               content=csv_text.encode("utf-8"))
    assert r.status_code == 200, r.text
    a = char(c, "Mahiru", seed=7)
    c.post("/api/script", headers=H, json={"file": "mahiru-data", "cast": {"Mahiru": {"character": a}}})
    c.post("/api/script/mahiru-data/generate", headers=H, json={})
    j = wait_job(c, "mahiru-data")
    assert j["done"] == 3 and not j["failed"], j

    r = c.post("/api/script/mahiru-data/export", headers=H, json={"preset": "sbv2", "ui_lang": "en"})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    base = "Data/mahiru-data"
    assert {f"{base}/raw/Neutral/n_001.wav", f"{base}/raw/Shy/shy_001.wav",
            f"{base}/raw/Shy/shy_002.wav", f"{base}/esd.list"} <= names   # 非 ASCII 的部分去掉
    esd = z.read(f"{base}/esd.list").decode("utf-8").splitlines()
    assert esd[0] == "Neutral/n_001.wav|mahiru-data|JP|こんにちは。いい天気ですね。"
    assert esd[1] == "Shy/shy_001.wav|mahiru-data|JP|そ、そんなに褒めないでください。"   # 标签不进转写
    data, sr = sf.read(io.BytesIO(z.read(f"{base}/raw/Shy/shy_001.wav")))
    assert sr == 44100 and data.ndim == 1
    note = next(n for n in names if n.endswith(".txt") and "manifest" not in n)
    assert "Style-Bert-VITS2" in z.read(note).decode("utf-8")


def test_sbv2_export_leaves_out_misread_and_too_short_lines(env):
    """学习数据：听写标了可能念错的、太短的都不放进去，并写进说明。"""
    app, c, calls = env
    csv_text = ("id,speaker,text,group\n"
                "a_001,M,おはようございます。,Neutral\n"
                "a_002,M,こんばんは。,Neutral\n"
                "a_003,M,はい。,Neutral\n")
    c.post("/api/script/d/import", headers={**H, "X-Filename": "d.csv", "X-Lang": "ja-irodori"},
           content=csv_text.encode("utf-8"))
    c.post("/api/script", headers=H, json={"file": "d", "cast": {"M": {"character": char(c, "M")}}})
    c.post("/api/script/d/generate", headers=H, json={})
    wait_job(c, "d")
    lib = app.load_script("d")
    for ln in lib["lines"]:
        take = ln["takes"]["ja"][0]
        if ln["id"] == "a_002":                      # 听写听成了别的话
            take["check"] = {"text": "こんばんは。", "heard": "こんにちは", "score": 1.0}
        if ln["id"] == "a_003":                      # 0.3 秒的音频
            f = app.OUT / take["file"]
            sr = 24000
            sf.write(str(f), (0.2 * np.sin(np.arange(int(sr * 0.3)) / 10)).astype("float32"), sr)
    app.save_script(lib)
    r = c.post("/api/script/d/export", headers=H, json={"preset": "sbv2"})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert [n for n in z.namelist() if n.endswith(".wav")] == ["Data/d/raw/Neutral/a_001.wav"]
    assert z.read("Data/d/esd.list").decode("utf-8").strip() == "Neutral/a_001.wav|d|JP|おはようございます。"
    note = z.read("导出说明.txt").decode("utf-8")
    assert "a_002" in note and "念错" in note and "a_003" in note


def test_sbv2_needs_a_fixed_voice_and_leaves_out_lines_whose_voice_drifted(env):
    """学习数据只能是同一个声音：没定声的角色不让导出；音高跑偏的句子挑出来、不放进去。"""
    app, c, calls = env
    rows = "".join(f"n_{i:03d},M,今日は{i}回目の練習です。,Neutral\n" for i in range(1, 9))
    c.post("/api/script/v/import", headers={**H, "X-Filename": "v.csv", "X-Lang": "ja-irodori"},
           content=("id,speaker,text,group\n" + rows).encode("utf-8"))
    designed = char(c, "M", voice="design", lang="ja-qwen", seed=5)          # 描述型、没定声
    c.post("/api/script", headers=H, json={"file": "v", "cast": {"M": {"character": designed}}})
    c.post("/api/script/v/generate", headers=H, json={})
    wait_job(c, "v")
    r = c.post("/api/script/v/export", headers=H, json={"preset": "sbv2"})
    assert r.status_code == 400 and "定声" in r.json()["detail"]

    fixed = char(c, "M2", voice="ref:abc", seed=5)
    c.post("/api/script", headers=H, json={"file": "v", "cast": {"M": {"character": fixed}}})
    c.post("/api/script/v/generate", headers=H, json={})
    wait_job(c, "v")
    assert c.get("/api/script/v/consistency").json()["outliers"] == []
    lib = app.load_script("v")                       # n_004 换成高了将近一个八度的声音
    take = next(ln for ln in lib["lines"] if ln["id"] == "n_004")["takes"]["ja"][0]
    sr = 24000
    t = np.arange(sr) / sr
    sf.write(str(app.OUT / take["file"]), (0.2 * np.sin(2 * np.pi * 400 * t)).astype("float32"), sr)
    rep = c.get("/api/script/v/consistency").json()
    assert rep["checked"] == 8 and [o["id"] for o in rep["outliers"]] == ["n_004"]
    assert "音高高了" in rep["outliers"][0]["reason"]
    z = zipfile.ZipFile(io.BytesIO(c.post("/api/script/v/export", headers=H, json={"preset": "sbv2"}).content))
    wavs = [n for n in z.namelist() if n.endswith(".wav")]
    assert len(wavs) == 7 and "Data/v/raw/Neutral/n_004.wav" not in wavs
    assert "n_004" in z.read("导出说明.txt").decode("utf-8")


FAKE_SBV2 = {
    "preprocess_all.py": "import sys; print('preprocess', sys.argv[1:])\n",
    "train_ms_jp_extra.py": (
        "import pathlib, sys\n"
        "m = pathlib.Path(sys.argv[sys.argv.index('--model') + 1]).name\n"
        "for e in (1, 2, 3):\n"
        "    print(f'====> Epoch: {e}, step: {e * 10}', flush=True)\n"
        "d = pathlib.Path('model_assets') / m\n"
        "d.mkdir(parents=True, exist_ok=True)\n"
        "(d / f'{m}_e3_s30.safetensors').write_bytes(b'weights')\n"),
    "convert_onnx.py": (
        "import pathlib, sys\n"
        "p = pathlib.Path(sys.argv[sys.argv.index('--model') + 1])\n"
        "p.with_suffix('.aivmx').write_bytes(b'AIVMX')\n"),
}


def test_train_exports_data_runs_the_steps_and_leaves_an_aivmx(env, monkeypatch, tmp_path):
    """训练：台词库导出成学习数据放进 sbv2/Data，后台跑预处理、训练、转换，最后有一个 .aivmx。"""
    app, c, calls = env
    r = c.get("/api/train").json()
    assert r["installed"] is False and r["running"] is False
    assert c.post("/api/train", headers=H, json={"library": "x"}).status_code == 400

    sb = app.SBV2_DIR
    (sb / ".venv" / "bin").mkdir(parents=True)
    os.symlink(sys.executable, sb / ".venv" / "bin" / "python")
    (sb / ".shengfang-setup-ok").write_text("ok")
    for name, code in FAKE_SBV2.items():
        (sb / name).write_text(code, encoding="utf-8")
    shutil.copy(os.path.join(HERE, "sbv2_runner.py"), app.ROOT / "sbv2_runner.py")
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    (tmp_path / "appdata" / "AivisSpeech-Engine").mkdir(parents=True)

    rows = "".join(f"l_{i:03d},M,これは{i}番目の文です。,Neutral\n" for i in range(1, 26))
    c.post("/api/script/voice1/import", headers={**H, "X-Filename": "v.csv", "X-Lang": "ja-irodori"},
           content=("id,speaker,text,group\n" + rows).encode("utf-8"))
    c.post("/api/script", headers=H, json={"file": "voice1", "cast": {"M": {"character": char(c, "M")}}})
    c.post("/api/script/voice1/generate", headers=H, json={})
    wait_job(c, "voice1")

    r = c.post("/api/train", headers=H, json={"library": "voice1", "epochs": 3})
    assert r.status_code == 200, r.text
    assert r.json()["model"] == "voice1" and r.json()["lines"] == 25
    assert (sb / "Data" / "voice1" / "esd.list").is_file()
    for _ in range(300):
        st = c.get("/api/train").json()
        if not st["running"]:
            break
        time.sleep(0.05)
    job = st["job"]
    assert job.get("done") and not job.get("error"), st
    assert job["epoch"] == 3 and job["phase"] == "完成"
    assert open(job["result"], "rb").read() == b"AIVMX"
    assert job["installed_to"].endswith(os.path.join("AivisSpeech-Engine", "Models", "voice1.aivmx"))
    assert "Epoch: 3" in st["log"]
    # 训练时引擎不能启动（显卡被占）：这里训练已结束，正常
    assert app.training_running() is False


def test_connect_to_claude_adds_the_connector_and_keeps_other_servers(env, monkeypatch, tmp_path):
    app, c, calls = env
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    monkeypatch.setenv("SHENGFANG_CLAUDE_CONFIG", str(cfg))
    assert c.get("/api/claude").json()["found"] is False
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}), encoding="utf-8")
    r = c.post("/api/claude/connect", headers=H, json={})
    assert r.status_code == 200 and r.json()["connected"] is True
    d = json.loads(cfg.read_text(encoding="utf-8"))
    assert d["theme"] == "dark" and d["mcpServers"]["other"] == {"command": "x"}
    assert d["mcpServers"]["shengfang"]["args"][0].endswith("shengfang_mcp.py")
    assert json.loads(cfg.with_name(cfg.name + ".bak").read_text(encoding="utf-8"))["theme"] == "dark"
    cfg.write_text("{broken", encoding="utf-8")                     # 坏掉的设置文件：不改它
    assert c.post("/api/claude/connect", headers=H, json={}).status_code == 400
    assert cfg.read_text(encoding="utf-8") == "{broken"


def test_mcp_connector_speaks_mcp_and_drives_the_line_library(env):
    """连接器：MCP 握手和工具列表走 stdio；工具调用打到正在运行的声坊。"""
    import socket
    import subprocess
    import threading

    import uvicorn

    app, c, calls = env
    shutil.copy(os.path.join(HERE, "shengfang_mcp.py"), app.ROOT / "shengfang_mcp.py")
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    p = subprocess.run([sys.executable, str(app.ROOT / "shengfang_mcp.py")], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                       capture_output=True, text=True, encoding="utf-8", timeout=30)
    out = [json.loads(x) for x in p.stdout.splitlines()]
    assert [o["id"] for o in out] == [1, 2]                         # 通知没有回复
    assert out[0]["result"]["serverInfo"]["name"] == "shengfang"
    names = {t["name"] for t in out[1]["result"]["tools"]}
    assert {"speak", "fix_voice", "voice_check", "train_start", "library_generate"} <= names

    port = next(pt for pt in range(7860, 7880)
                if socket.socket().connect_ex(("127.0.0.1", pt)) != 0)
    server = uvicorn.Server(uvicorn.Config(app.app, host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        sys.path.insert(0, str(app.ROOT))
        import shengfang_mcp as m
        m._base["url"] = f"http://127.0.0.1:{port}"
        call = lambda tool, **a: m.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                           "params": {"name": tool, "arguments": a}})
        r = call("library_import", library="mc", engine="ja-irodori",
                 content="id,speaker,text,group\na_001,M,おはよう。,Neutral\na_002,M,こんばんは。,Neutral\n")
        assert not r["isError"], r
        cid = json.loads(call("save_character", name="M", lang="ja-irodori", voice="ref:x", seed=3)["content"][0]["text"])["id"]
        assert not call("library_cast", library="mc", speaker="M", character_id=cid)["isError"]
        r = call("library_generate", library="mc")
        assert not r["isError"] and json.loads(r["content"][0]["text"])["job"]["done"] == 2
        lib = json.loads(call("library", library="mc")["content"][0]["text"])
        assert [ln["id"] for ln in lib["lines"]] == ["a_001", "a_002"]
        assert json.loads(call("voice_check", library="mc")["content"][0]["text"])["checked"] == 2
        r = call("export", library="mc", preset="raw")
        assert not r["isError"] and json.loads(r["content"][0]["text"])["zip"].endswith(".zip")
        r = call("fix_voice", character_id="nope", file="none.wav")
        assert r["isError"]                                          # 错误回给 Claude，连接不断
    finally:
        server.should_exit = True
        th.join(timeout=5)


def test_connect_to_claude_writes_every_claude_config_found(env, monkeypatch, tmp_path):
    """商店版和普通版的设置文件夹都在时，两边都写上。"""
    app, c, calls = env
    store = tmp_path / "Packages" / "Claude_x" / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json"
    plain = tmp_path / "Roaming" / "Claude" / "claude_desktop_config.json"
    gone = tmp_path / "Nowhere" / "Claude" / "claude_desktop_config.json"
    store.parent.mkdir(parents=True)
    plain.parent.mkdir(parents=True)
    plain.write_text(json.dumps({"mcpServers": {"obsidian": {"command": "o"}}}), encoding="utf-8")
    monkeypatch.setattr(app, "claude_config_paths", lambda: [store, plain, gone])
    assert c.get("/api/claude").json()["found"] is True
    r = c.post("/api/claude/connect", headers=H, json={}).json()
    assert r["connected"] is True and str(store) in r["config"] and str(plain) in r["config"]
    assert "shengfang" in json.loads(store.read_text(encoding="utf-8"))["mcpServers"]
    both = json.loads(plain.read_text(encoding="utf-8"))["mcpServers"]
    assert set(both) == {"obsidian", "shengfang"} and not gone.parent.exists()
