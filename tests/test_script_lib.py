"""台词库纯逻辑的测试：python -m pytest tests/test_script_lib.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import script_lib as sl  # noqa: E402

YARN = ("language,id,text,file,node,line_number,lock,comment\n"
        "en,line:a1,Anna: Hello there.,ch1.yarn,Start,3,abc,quietly\n"
        "en,line:a2,\"Ken: Well, \"\"hi\"\".\",ch1.yarn,Start,4,def,\n"
        "en,line:a3,The door creaks.,ch1.yarn,Start,5,ghi,\n")


def lib_with(rows, fmt):
    lib = sl.new_library("t", "en-chatterbox")
    rep = sl.merge(lib, rows, fmt)
    return lib, rep


def test_yarn_strings_parsed_with_speaker_split_and_quotes():
    fmt, rows = sl.parse_any(YARN.encode("utf-8"), "ch1.csv")
    assert fmt == "yarn-strings"
    assert [r["id"] for r in rows] == ["line:a1", "line:a2", "line:a3"]
    assert rows[0]["speaker"] == "Anna" and rows[0]["text"] == "Hello there."
    assert rows[0]["group"] == "Start" and rows[0]["direction"] == "quietly"
    assert rows[1]["text"] == 'Well, "hi".'
    assert rows[2]["speaker"] == "" and rows[2]["text"] == "The door creaks."


def test_csv_with_bom_and_newline_inside_quotes():
    data = "﻿id,speaker,text\nx1,Anna,\"line one\nline two\"\n".encode("utf-8")
    fmt, rows = sl.parse_any(data, "a.csv")
    assert fmt == "csv"
    assert rows == [{"id": "x1", "speaker": "Anna", "text": "line one\nline two",
                     "group": "", "direction": "", "lang": ""}]


def test_csv_missing_columns_is_a_clear_error():
    with pytest.raises(sl.ScriptError):
        sl.parse_any(b"name,words\na,b\n", "a.csv")


def test_non_utf8_csv_is_rejected_not_garbled():
    with pytest.raises(sl.ScriptError):
        sl.parse_csv("id,text\n1,こんにちは\n".encode("shift_jis"))


def test_plain_text_gets_readable_ids_per_speaker():
    lib, rep = lib_with(sl.parse_plain("Anna: Hi.\nKen: Yo.\nAnna: Bye.\nナレーション：静かな夜。"), "plain")
    assert rep["新增"] == 4
    assert [ln["id"] for ln in lib["lines"]] == ["anna_001", "ken_001", "anna_002", "c1_001"]


def test_inserting_a_plain_line_keeps_existing_ids_and_takes_next_number():
    lib, _ = lib_with(sl.parse_plain("Anna: A.\nAnna: B."), "plain")
    sl.merge(lib, sl.parse_plain("Anna: A.\nAnna: inserted.\nAnna: B."), "plain")
    ids = {ln["texts"]["en"]: ln["id"] for ln in lib["lines"]}
    assert ids == {"A.": "anna_001", "B.": "anna_002", "inserted.": "anna_003"}
    assert [ln["texts"]["en"] for ln in lib["lines"]] == ["A.", "inserted.", "B."]


def test_deleted_number_is_never_reused():
    lib, _ = lib_with(sl.parse_plain("Anna: A.\nAnna: B."), "plain")
    lib["lines"] = [ln for ln in lib["lines"] if ln["id"] != "anna_002"]
    sl.merge(lib, sl.parse_plain("Anna: C."), "plain")
    assert "anna_002" not in {ln["id"] for ln in lib["lines"]}


def test_reimport_marks_only_the_changed_line_stale():
    lib, _ = lib_with(sl.parse_csv(YARN)[1], "yarn-strings")
    for ln in lib["lines"]:
        ln["takes"] = {"en": [{"file": "x.wav", "seed": 1, "text_fp": sl.line_text_fp(lib, ln, "en"),
                               "voice_fp": "v"}]}
        ln["pick"] = {"en": 0}
    changed = YARN.replace("Hello there.", "Hello again.")
    rep = sl.merge(lib, sl.parse_csv(changed)[1], "yarn-strings")
    assert rep["改动"] == 1 and rep["不变"] == 2
    st = {ln["id"]: sl.line_status(lib, ln, "en", "v") for ln in lib["lines"]}
    assert st == {"line:a1": "stale", "line:a2": "picked", "line:a3": "picked"}


def test_reimport_without_a_line_marks_it_removed_not_deleted():
    lib, _ = lib_with(sl.parse_csv(YARN)[1], "yarn-strings")
    fewer = "\n".join(l for l in YARN.splitlines() if "line:a2" not in l) + "\n"
    rep = sl.merge(lib, sl.parse_csv(fewer)[1], "yarn-strings")
    assert rep["已从剧本删除"] == 1
    gone = next(ln for ln in lib["lines"] if ln["id"] == "line:a2")
    assert gone["removed"] and sl.status(gone, "", None) == "removed"
    rep2 = sl.merge(lib, sl.parse_csv(YARN)[1], "yarn-strings")   # 又加回来了
    assert not gone["removed"] and rep2["改动"] == 1


def test_voice_change_makes_stale_unless_kept():
    ln = {"id": "a", "text": "x", "takes": [{"text_fp": "t", "voice_fp": "old"}], "pick": 0}
    assert sl.status(ln, "t", "new") == "stale"
    ln["keep"] = True
    assert sl.status(ln, "t", "new") == "picked"


def test_status_todo_and_unpicked():
    assert sl.status({"takes": []}, "t", "v") == "todo"
    assert sl.status({"takes": [{"text_fp": "t", "voice_fp": "v"}], "pick": None}, "t", "v") == "unpicked"


def test_bad_and_duplicate_ids_are_reported_and_skipped():
    rows = [{"id": "ok_1", "speaker": "A", "text": "a"}, {"id": "ok_1", "speaker": "A", "text": "b"},
            {"id": "bad id/../x", "speaker": "A", "text": "c"}, {"id": "e", "speaker": "A", "text": ""}]
    lib, rep = lib_with(rows, "csv")
    assert [ln["id"] for ln in lib["lines"]] == ["ok_1"]
    assert len(rep["跳过"]) == 3


def test_export_stem_is_windows_safe():
    assert sl.export_stem("line:1a64a5") == "1a64a5"
    assert sl.export_stem("line:1a64a5", strip_prefix=False) == "line_1a64a5"
    assert sl.export_stem("../../evil") == "_.._evil" or "/" not in sl.export_stem("../../evil")
    assert "/" not in sl.export_stem("a/b\\c") and ":" not in sl.export_stem("a:b")


def test_take_seed_first_is_base_and_others_differ():
    assert sl.take_seed(1234, 0) == 1234
    assert len({sl.take_seed(1234, k) for k in range(5)}) == 5


def test_set_code_validates_and_rejects_duplicates():
    lib, _ = lib_with(sl.parse_plain("アンナ：やあ。\nKen: Yo."), "plain")
    sl.set_code(lib, "アンナ", "anna")
    assert lib["cast"]["アンナ"]["code"] == "anna"
    with pytest.raises(sl.ScriptError):
        sl.set_code(lib, "アンナ", "ken")
    with pytest.raises(sl.ScriptError):
        sl.set_code(lib, "アンナ", "アンナ")


def test_csv_round_trip_keeps_ids():
    lib, _ = lib_with(sl.parse_plain("Anna: Hi, \"you\".\nKen: Yo."), "plain")
    fmt, rows = sl.parse_any(sl.to_csv(lib).encode("utf-8"), "x.csv")
    assert fmt == "csv"
    assert [(r["id"], r["speaker"], r["text"]) for r in rows] == \
        [("anna_001", "Anna", 'Hi, "you".'), ("ken_001", "Ken", "Yo.")]


def test_pasted_csv_text_is_detected():
    fmt, rows = sl.parse_any("id,speaker,text\nq1,A,hello\n")
    assert fmt == "csv" and rows[0]["id"] == "q1"


def test_windows_reserved_names():
    assert sl.export_stem("CON") == "_CON"
    assert sl.export_stem("nul.1") == "_nul.1"
    assert sl.export_stem("com1") == "_com1"
    assert sl.export_stem("console") == "console"


SCENE = "Anna: Good morning.\nKen: You're up early.\nAnna: The weather is nice.\nKen: Let's go out.\nAnna: Okay."


def _ids(lib):
    return [(ln["id"], ln["texts"]["en"], bool(ln.get("removed"))) for ln in lib["lines"]]


def test_plain_reimport_with_an_edited_line_keeps_its_id():
    lib, _ = lib_with(sl.parse_plain(SCENE), "plain")
    rep = sl.merge(lib, sl.parse_plain(SCENE.replace("The weather is nice.", "The weather is so nice.")), "plain")
    assert rep["改动"] == 1 and rep["新增"] == 0 and rep["已从剧本删除"] == 0
    assert len(lib["lines"]) == 5
    assert ("anna_002", "The weather is so nice.", False) in _ids(lib)


def test_plain_reimport_without_a_middle_line_marks_it_removed():
    lib, _ = lib_with(sl.parse_plain(SCENE), "plain")
    rep = sl.merge(lib, sl.parse_plain(SCENE.replace("Ken: Let's go out.\n", "")), "plain")
    assert rep["已从剧本删除"] == 1
    assert ("ken_002", "Let's go out.", True) in _ids(lib)
    assert [x[0] for x in _ids(lib) if not x[2]] == ["anna_001", "ken_001", "anna_002", "anna_003"]


def test_plain_paste_of_a_part_leaves_the_rest_alone():
    lib, _ = lib_with(sl.parse_plain(SCENE), "plain")
    part = "Ken: You're up early!\nAnna: The weather is nice."
    rep = sl.merge(lib, sl.parse_plain(part), "plain")
    assert rep == {"新增": 0, "改动": 1, "不变": 1, "已从剧本删除": 0, "跳过": []}
    assert [x[0] for x in _ids(lib)] == ["anna_001", "ken_001", "anna_002", "ken_002", "anna_003"]
    assert not any(x[2] for x in _ids(lib))


def test_plain_paste_of_new_lines_is_appended():
    lib, _ = lib_with(sl.parse_plain(SCENE), "plain")
    rep = sl.merge(lib, sl.parse_plain("Ken: Chapter two begins.\nAnna: Already?"), "plain")
    assert rep["新增"] == 2 and rep["已从剧本删除"] == 0
    assert [x[0] for x in _ids(lib)][-2:] == ["ken_003", "anna_004"]


def test_plain_changed_speaker_is_a_new_line_not_an_edit():
    lib, _ = lib_with(sl.parse_plain(SCENE), "plain")
    rep = sl.merge(lib, sl.parse_plain(SCENE.replace("Anna: The weather", "Ken: The weather")), "plain")
    assert rep["新增"] == 1 and rep["已从剧本删除"] == 1


# ---------------- v0.3：多语言 ----------------

def _v02_lib():
    """v0.2 存下来的单语言台词库（version 1）。"""
    lib = {"version": 1, "name": "old", "lang": "ja-irodori", "takes": 1, "cast": {}, "source": None,
           "lines": [{"id": "anna_001", "speaker": "アンナ", "text": "おはよう。", "direction": "", "group": "",
                      "lang": "", "takes": [], "pick": None, "keep": False, "removed": False}]}
    ln = lib["lines"][0]
    old_fp = sl.text_fp(ln, lib["lang"])          # v0.2 的算法
    ln["takes"] = [{"file": "a.wav", "text_fp": old_fp, "voice_fp": "v"}]
    ln["pick"] = 0
    return lib


def test_v02_library_upgrades_without_becoming_stale():
    lib = sl.upgrade(_v02_lib())
    ln = lib["lines"][0]
    assert lib["languages"] == ["ja"] and ln["texts"] == {"ja": "おはよう。"}
    assert ln["takes"]["ja"][0]["file"] == "a.wav" and ln["pick"] == {"ja": 0}
    assert sl.line_status(lib, ln, "ja", "v") == "picked"
    assert sl.upgrade(lib) is lib and lib["languages"] == ["ja"]      # 再升级一次不变


MULTI = ("id,speaker,text_ja,text_en,direction\n"
         "anna_001,アンナ,おはよう。,Morning.,小声で\n"
         "anna_002,アンナ,行こう。,,\n")


def test_multilang_csv_fills_each_language_and_keeps_blanks_untranslated():
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    fmt, rows = sl.parse_any(MULTI.encode("utf-8"), "loc.csv")
    assert fmt == "csv-multi"
    rep = sl.merge(lib, rows, fmt)
    assert rep["新增"] == 2 and rep["跳过"] == []
    assert lib["languages"] == ["ja", "en"]
    a1, a2 = lib["lines"]
    assert a1["texts"] == {"ja": "おはよう。", "en": "Morning."} and a1["direction"] == "小声で"
    assert a2["texts"] == {"ja": "行こう。"}
    assert sl.line_status(lib, a2, "en", "v") == "notext"
    assert sl.line_status(lib, a2, "ja", "v") == "todo"


def _picked_all(lib):
    for ln in lib["lines"]:
        for lang, text in ln["texts"].items():
            ln["takes"][lang] = [{"file": "x.wav", "text_fp": sl.line_text_fp(lib, ln, lang), "voice_fp": "v"}]
            ln["pick"][lang] = 0


def test_changing_the_english_text_only_makes_english_stale():
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_any(MULTI.encode("utf-8"), "loc.csv")[1], "csv-multi")
    _picked_all(lib)
    rep = sl.merge(lib, sl.parse_any(MULTI.replace("Morning.", "Good morning.").encode("utf-8"), "loc.csv")[1],
                   "csv-multi")
    assert rep["改动"] == 1
    a1 = lib["lines"][0]
    assert sl.line_status(lib, a1, "en", "v") == "stale"
    assert sl.line_status(lib, a1, "ja", "v") == "picked"


def test_changing_the_direction_makes_every_language_stale():
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_any(MULTI.encode("utf-8"), "loc.csv")[1], "csv-multi")
    _picked_all(lib)
    sl.merge(lib, sl.parse_any(MULTI.replace("小声で", "大声で").encode("utf-8"), "loc.csv")[1], "csv-multi")
    a1 = lib["lines"][0]
    assert [sl.line_status(lib, a1, x, "v") for x in ("ja", "en")] == ["stale", "stale"]


def test_translated_yarn_table_does_not_rename_speakers_or_wipe_directions():
    ja = ("language,id,text,file,node,line_number,lock,comment\n"
          "ja,line:a1,アンナ: こんにちは。,c.yarn,Start,3,x,小声で\n")
    en = ("language,id,text,file,node,line_number,lock,comment\n"
          "en,line:a1,Anna: Hello.,c.yarn,Start,3,x,\n")
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_csv(ja)[1], "yarn-strings")
    rep = sl.merge(lib, sl.parse_csv(en)[1], "yarn-strings")
    ln = lib["lines"][0]
    assert rep["改动"] == 1 and rep["已从剧本删除"] == 0
    assert ln["speaker"] == "アンナ" and ln["direction"] == "小声で"
    assert ln["texts"] == {"ja": "こんにちは。", "en": "Hello."}
    assert "Anna" not in lib["cast"]                    # 译名没有变成新角色


def test_plain_text_can_only_import_the_original_language():
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_plain("アンナ：おはよう。"), "plain")
    with pytest.raises(sl.ScriptError):
        sl.merge(lib, sl.parse_plain("Anna: Morning."), "plain", text_lang="en")


def test_single_language_csv_with_a_chosen_language():
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_any(MULTI.encode("utf-8"), "loc.csv")[1], "csv-multi")
    sl.merge(lib, sl.parse_csv("id,text\nanna_001,早上好。\nanna_002,走吧。\n")[1], "csv", text_lang="zh")
    assert lib["languages"] == ["ja", "en", "zh"]
    assert lib["lines"][1]["texts"]["zh"] == "走吧。"
    assert not any(ln["removed"] for ln in lib["lines"])


def test_translator_table_round_trip():
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_any(MULTI.encode("utf-8"), "loc.csv")[1], "csv-multi")
    table = sl.to_csv(lib)
    assert table.splitlines()[0].lstrip("﻿") == "id,speaker,text_ja,text_en,direction,group"
    filled = table.replace("anna_002,アンナ,行こう。,,", "anna_002,アンナ,行こう。,Let's go.,")
    rep = sl.merge(lib, sl.parse_any(filled.encode("utf-8"), "loc.csv")[1], "csv-multi")
    assert lib["lines"][1]["texts"]["en"] == "Let's go." and rep["改动"] == 1


# ---------------- v0.3：表演控制 ----------------

def test_norm_perf_keeps_only_non_default_values():
    assert sl.norm_perf({}) == {} and sl.norm_perf(None) == {}
    assert sl.norm_perf({"emotion": "", "intensity": 3, "speed": 1.0}) == {}
    assert sl.norm_perf({"emotion": "HAPPY", "intensity": "9", "speed": "2"}) == {"emotion": "happy", "intensity": 3, "speed": 1.25}
    assert sl.norm_perf({"emotion": "开心"}) == {"emotion": "happy", "intensity": 2}
    assert sl.norm_perf({"emotion": "nope", "speed": 0.5}) == {"speed": 0.8}


def test_perf_changes_the_fingerprint_only_when_set():
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_plain("アンナ：おはよう。"), "plain")
    ln = lib["lines"][0]
    plain = sl.line_text_fp(lib, ln, "ja")
    assert plain == sl.text_fp({"text": "おはよう。", "direction": ""}, "ja-irodori")   # 和 v0.2 一样
    ln["perf"] = {"emotion": "happy", "intensity": 2}
    assert sl.line_text_fp(lib, ln, "ja") != plain
    ln["perf"] = {}
    assert sl.line_text_fp(lib, ln, "ja") == plain


def test_split_pauses():
    assert sl.split_pauses("待って。") == [("待って。", 0.0)]
    assert sl.split_pauses("待って。[0.5s]行かないで") == [("待って。", 0.5), ("行かないで", 0.0)]
    assert sl.split_pauses("[1s]あ[0.3s][0.2s]い[9s]") == [("", 1.0), ("あ", 0.5), ("い", 3.0)]
    assert sl.split_pauses("Wait [1.5 S] no") == [("Wait", 1.5), ("no", 0.0)]


def test_perf_columns_round_trip_and_survive_translations():
    csv_ja = "id,speaker,text,emotion,intensity,speed\nanna_001,アンナ,やった！,开心,3,1.1\nanna_002,アンナ,うん。,,,\n"
    lib = sl.upgrade(sl.new_library("t", "ja-irodori"))
    sl.merge(lib, sl.parse_csv(csv_ja)[1], "csv")
    a1, a2 = lib["lines"]
    assert a1["perf"] == {"emotion": "happy", "intensity": 3, "speed": 1.1} and "perf" not in a2
    out = sl.to_csv(lib)
    assert out.splitlines()[0].lstrip("﻿").endswith("emotion,intensity,speed")
    assert "happy,3,1.1" in out
    # 译文表没有表演列：不清掉原文设好的表演
    sl.merge(lib, sl.parse_csv("id,text\nanna_001,Yes!\nanna_002,Yeah.\n")[1], "csv", text_lang="en")
    assert lib["lines"][0]["perf"]["emotion"] == "happy"
    # 原文表没有表演列：也不清
    sl.merge(lib, sl.parse_csv("id,speaker,text\nanna_001,アンナ,やった！\nanna_002,アンナ,うん。\n")[1], "csv")
    assert lib["lines"][0]["perf"]["emotion"] == "happy"


def test_strip_tags_removes_irodori_v5_tags_and_old_emoji():
    t = "<soft>[gentle, breathy]おやすみ🤭なさい。</soft>[pause] また明日ね♪ [0.5s]"
    assert sl.strip_tags(t) == "おやすみなさい。 また明日ね♪ [0.5s]"
    assert sl.strip_tags("配列の[0]番目") == "配列の[0]番目"          # 英字で始まらない括弧は残す


def test_check_ref_drops_laughs_only_for_the_listening_check():
    import importlib
    app = importlib.import_module("app")
    assert app.check_ref("ふふ[soft giggle]、本当に？") == "本当に？"
    assert app.check_ref("Heh, really?") == "really?"
    assert app.check_ref("呵呵，真的吗？") == "真的吗？"
    assert app.check_ref("おい、待てって！") == "おい、待てって！"
    assert app.check_ref("ふふ。") == "ふふ。"            # 整句都是笑声：照原样比
    assert app.check_text("ふふ[soft giggle]、本当に？") == "ふふ、本当に？"   # 字幕照旧保留
