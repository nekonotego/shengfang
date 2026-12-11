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
    ids = {ln["text"]: ln["id"] for ln in lib["lines"]}
    assert ids == {"A.": "anna_001", "B.": "anna_002", "inserted.": "anna_003"}
    assert [ln["text"] for ln in lib["lines"]] == ["A.", "inserted.", "B."]


def test_deleted_number_is_never_reused():
    lib, _ = lib_with(sl.parse_plain("Anna: A.\nAnna: B."), "plain")
    lib["lines"] = [ln for ln in lib["lines"] if ln["id"] != "anna_002"]
    sl.merge(lib, sl.parse_plain("Anna: C."), "plain")
    assert "anna_002" not in {ln["id"] for ln in lib["lines"]}


def test_reimport_marks_only_the_changed_line_stale():
    lib, _ = lib_with(sl.parse_csv(YARN)[1], "yarn-strings")
    for ln in lib["lines"]:
        ln["takes"] = [{"file": "x.wav", "seed": 1, "text_fp": sl.text_fp(ln, lib["lang"]), "voice_fp": "v"}]
        ln["pick"] = 0
    changed = YARN.replace("Hello there.", "Hello again.")
    rep = sl.merge(lib, sl.parse_csv(changed)[1], "yarn-strings")
    assert rep["改动"] == 1 and rep["不变"] == 2
    st = {ln["id"]: sl.status(ln, sl.text_fp(ln, lib["lang"]), "v") for ln in lib["lines"]}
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
    return [(ln["id"], ln["text"], bool(ln.get("removed"))) for ln in lib["lines"]]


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
