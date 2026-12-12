"""第一轮 10 人 QA 找到的问题的回归测试：python -m pytest tests/test_qa_round1.py"""
import json
import math
import urllib.parse

from test_script_api import H, env, wait_job, char, _fake_long  # noqa: F401  (env 是 fixture)

JA = "id,speaker,text\n" + "\n".join(f"s_{i:03d},アンナ,台詞その{i}です。" for i in range(1, 7))


def imp(c, name, body, fn="x.csv", **hdr):
    r = c.post(f"/api/script/{name}/import", headers={**H, "X-Filename": fn, **hdr}, content=body.encode())
    assert r.status_code == 200, r.text
    return r.json()


def test_partial_translation_keeps_source_lines(env):
    app, c, calls = env
    imp(c, "dual", JA)
    assert c.post("/api/script", headers=H, json={"file": "dual", "add_languages": ["en"]}).status_code == 200
    en = "id,text\ns_001,Line one.\ns_002,Line two.\nzz_999,Ghost line.\n"
    d = imp(c, "dual", en, **{"X-Text-Lang": "en"})
    rep, lib = d["报告"], d["script"]
    assert rep["已从剧本删除"] == 0
    assert any("zz_999" in x for x in rep["跳过"])                    # 没有原文的 ID 不会凭空新建
    assert [l["id"] for l in lib["lines"]] == [f"s_{i:03d}" for i in range(1, 7)]
    assert lib["counts_by_lang"]["ja"]["removed"] == 0
    assert lib["counts_by_lang"]["en"]["notext"] == 4


def test_draft_reimport_merges_when_takes_exist(env):
    app, c, calls = env
    imp(c, "_draft", "アンナ：こんにちは。\nアンナ：さようなら。", fn="x.txt")
    a = char(c, "アンナ")
    c.post("/api/script", headers=H, json={"file": "_draft", "cast": {"アンナ": {"character": a}}})
    assert c.post("/api/script/_draft/generate", headers=H, json={}).status_code == 200
    wait_job(c, "_draft")
    d = imp(c, "_draft", "アンナ：こんにちは。\nアンナ：またね。", fn="x.txt")
    st = {l["text"]: l["status"] for l in d["script"]["lines"] if l["status"] != "removed"}
    assert st["こんにちは。"] == "unpicked" or st["こんにちは。"] == "picked"   # 没改的那句版本还在
    assert st["またね。"] in ("todo", "stale")


def test_identity_goes_stale_when_source_voice_changes(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls)
    imp(c, "tri", JA)
    c.post("/api/script", headers=H, json={"file": "tri", "add_languages": ["en"],
                                           "cast": {"アンナ": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    imp(c, "tri", "id,text\ns_001,Line one.\n", **{"X-Text-Lang": "en"})
    r = c.post("/api/script/tri/identity", headers=H, json={"speaker": "アンナ"})
    assert r.status_code == 200, r.text
    assert r.json()["script"]["cast"]["アンナ"]["identity_stale"] is False
    lib = c.post("/api/script", headers=H, json={"file": "tri", "cast": {"アンナ": {"voice": "cap:m_calm30",
                                                                                  "lang": "ja-irodori"}}}).json()
    assert lib["cast"]["アンナ"]["identity_stale"] is True
    r = c.post("/api/script/tri/generate", headers=H, json={"langs": ["en"]})
    assert r.status_code == 400 and "身份音频" in r.json()["detail"]


def test_export_report_header_never_truncated_mid_escape(env):
    app, c, calls = env
    h = app.report_header({"导出": 1, "没导出": ["待生成的句子 s_%03d" % i for i in range(600)]})
    assert len(h) <= 7000
    assert json.loads(urllib.parse.unquote(h))["没导出"] == 600
    h = app.report_header([{"文件": "很长的名字" * 20}] * 200)
    assert isinstance(json.loads(urllib.parse.unquote(h)), list)


def test_csv_export_guards_formulas_and_round_trips(env):
    app, c, calls = env
    imp(c, "f", 'id,speaker,text\na_001,アンナ,"=HYPERLINK(""http://x"")"\na_002,アンナ,-ふつうの台詞\n')
    csv = c.get("/api/script/f/csv").text
    assert "'=HYPERLINK" in csv and "'-" not in csv
    lib = imp(c, "f", csv)["script"]
    assert lib["lines"][0]["text"].startswith("=HYPERLINK")


def test_unicode_project_names_do_not_collide(env):
    app, c, calls = env
    files = set()
    for n in ("第1章 オープニング", "第1章 エンディング", "ボス戦", "ラス戦", "보스전"):
        r = c.post("/api/project", headers=H, json={"name": n, "clips": []})
        assert r.status_code == 200, r.text
        files.add(r.json()["file"])
    assert len(files) == 5
    names = {p["name"] for p in c.get("/api/projects").json()}
    assert {"ボス戦", "ラス戦", "보스전"} <= names


def test_security_headers_and_bad_timeline_values(env):
    app, c, calls = env
    r = c.get("/")
    assert r.headers["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    for bad in ({"clips": [{"file": "a.wav", "start": math.nan}]}, {"clips": [{"file": "a.wav"}], "duration": math.inf},
                {"clips": [{"file": "a.wav", "start": -5}]}):
        r = c.post("/api/timeline/mix", headers={**H, "Content-Type": "application/json"},
                   content=json.dumps(bad).replace("NaN", "NaN").replace("Infinity", "Infinity"))
        assert r.status_code == 422, (bad, r.status_code)


def test_identity_clone_cannot_be_deleted_from_clone_list(env, monkeypatch):
    app, c, calls = env
    _fake_long(app, monkeypatch, calls)
    imp(c, "id1", JA)
    c.post("/api/script", headers=H, json={"file": "id1", "add_languages": ["en"],
                                           "cast": {"アンナ": {"voice": "cap:f_calm30", "lang": "ja-irodori"}}})
    ident = c.post("/api/script/id1/identity", headers=H, json={"speaker": "アンナ"}).json()["identity"]
    r = c.delete("/api/clone?id=" + ident, headers=H)
    assert r.status_code == 409
    assert app.find_clone("ref:" + ident)


def test_duplicate_character_name_rejected(env):
    app, c, calls = env
    char(c, "梅")
    r = c.post("/api/characters", headers=H, json={"name": "梅", "lang": "ja-irodori", "voice": "ref:none", "seed": 2})
    assert r.status_code == 400
