"""台词库接口的测试，用假引擎：python -m pytest tests/test_script_api.py

在临时目录里复制一份程序跑，不碰真实的 outputs、scripts、characters.json。
"""
import importlib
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
    for f in ("app.py", "script_lib.py", "audio_post.py", "index.html", "i18n.js"):
        shutil.copy(os.path.join(HERE, f), tmp_path / f)
    (tmp_path / "outputs").mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))
    for m in ("app", "script_lib", "audio_post"):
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
    monkeypatch.setattr(app, "_wait_engine", lambda engine: None)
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
    assert manifest[0] == "id,speaker,text,file,seconds,engine,seed"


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
