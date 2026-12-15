import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import subs  # noqa: E402


def test_kana_and_pinyin_and_english_vowels():
    assert subs.kana_vowels("キョーワハヤイネ") == ["O", "O", "A", "A", "A", "I", "E"]
    assert subs.kana_vowels("がっこう") == ["A", "N", "O", "U"]
    assert subs.pinyin_vowels("iang") == ["I", "A", "N"] and subs.pinyin_vowels("ao") == ["A", "O"]
    assert subs.english_vowels("time") == ["I", "N"] and subs.english_vowels("book") == ["N", "U"]


def test_speech_bounds_skip_leading_and_trailing_silence():
    sr = 24000
    x = np.zeros(sr * 2)
    x[int(0.3 * sr):int(1.5 * sr)] = 0.3 * np.sin(np.arange(int(1.2 * sr)) * 0.1)
    assert subs.speech_bounds(x, sr) == (0.3, 1.5)


def test_cues_split_at_sentence_ends_but_not_short_commas():
    zh = "早啊，你今天起得真早。"
    units = [{"text": ch, "start": 0.2 * i, "end": 0.2 * i + 0.18} for i, ch in enumerate("早啊你今天起得真早")]
    assert len(subs.cues(zh, units, (0, 2))) == 1
    ja = "おはよう。今日は早いね。"
    units = [{"text": ch, "start": 0.15 * i, "end": 0.15 * i + 0.13} for i, ch in enumerate("おはよう今日は早いね")]
    c = subs.cues(ja, units, (0, 2))
    assert [t for _, _, t in c] == ["おはよう。", "今日は早いね。"] and c[1][0] == 0.6
    long = "今天天气真好，我打算先去车站旁边那家小面包店，买些刚出炉的面包，然后沿着河边慢慢走回家。"
    units = [{"text": ch, "start": 0.2 * i, "end": 0.2 * i + 0.18} for i, ch in enumerate(subs._strip_punct(long))]
    assert len(subs.cues(long, units, (0, 9))) == 4
    assert subs.cues("Hi.", None, (0.1, 0.5)) == [(0.1, 0.5, "Hi.")]


def test_srt_and_vtt_timestamps():
    items = [(0.1, 1.25, "あ"), (3661.5, 3662.0, "い")]
    assert subs.to_srt(items).startswith("1\n00:00:00,100 --> 00:00:01,250\nあ\n\n2\n01:01:01,500")
    assert subs.to_vtt(items).startswith("WEBVTT\n\n00:00:00.100 --> 00:00:01.250\nあ")


def test_japanese_readings_give_kanji_their_share_and_kana_their_own():
    pytest.importorskip("pyopenjtalk")
    text = "目覚ましより先に起きちゃってさ。"
    units = [{"text": ch, "start": 0.1 * i, "end": 0.1 * i + 0.09} for i, ch in enumerate("目覚ましより先に起きちゃってさ")]
    subs.reading_vowels(units, text, "ja")
    got = {u["text"]: u["vowels"] for u in units}
    assert got["目"] == ["E"] and got["覚"] == ["A"] and got["先"] == ["A", "I"] and got["っ"] == ["N"]


def test_mouth_track_closes_in_gaps_and_merges_short_shapes():
    units = [{"text": "a", "start": 0.2, "end": 0.4, "vowels": ["A"]},
             {"text": "b", "start": 0.41, "end": 0.43, "vowels": ["I"]},
             {"text": "c", "start": 0.8, "end": 1.0, "vowels": ["O"]}]
    m = subs.mouth_track(units, 1.5)
    assert [x["shape"] for x in m] == ["N", "A", "N", "O", "N"]
    assert m[0]["start"] == 0 and m[-1]["end"] == 1.5
    assert all(b["start"] == a["end"] for a, b in zip(m, m[1:]))


def test_check_score_compares_readings_not_spelling():
    pytest.importorskip("pypinyin")        # 中文按拼音比；没装就只能逐字比
    assert subs.check_score("早啊，你今天起得真早。", "早啊你今天起的真早", "zh") == 0.0    # 同音字不算错
    assert subs.check_score("Morning. You're up early.", "morning you're up early", "en") == 0.0
    assert subs.check_score("你真的觉得这样就可以了吗？", "请用小声说你真的觉得", "zh") >= subs.MISREAD
    assert subs.check_score("やあ。", "おはよう。", "ja") >= subs.MISREAD
    assert subs.check_score("", "anything", "en") == 0.0


def test_check_score_japanese_kanji_vs_kana():
    pytest.importorskip("pyopenjtalk")
    assert subs.check_score("今日は早いね。", "きょうははやいね", "ja") == 0.0
    assert subs.check_score("今日は早いね。", "今日は早いね今日は早いね", "ja") >= 0.9   # 念了两遍


def test_cues_with_apostrophes_keep_words_in_their_sentence():
    text = "I'm here. You're late, aren't you? Let's go."
    words = ["I'm", "here", "You're", "late", "aren't", "you", "Let's", "go"]
    units = [{"text": w, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, w in enumerate(words)]
    c = subs.cues(text, units, (0, 3))
    assert [t for _, _, t in c] == ["I'm here.", "You're late, aren't you?", "Let's go."]
    assert round(c[1][0], 3) == 0.6 and round(c[2][0], 3) == 1.8


def test_subtitle_text_cannot_break_the_file():
    items = [(0, 1, "a < b && c --> d"), (1, 2, "上\n\n下")]
    vtt = subs.to_vtt(items)
    assert "a &lt; b &amp;&amp; c --&gt; d" in vtt and "上\n下" in vtt
    assert "1\n00:00:00,000 --> 00:00:01,000\na < b && c --> d\n\n2\n" in subs.to_srt(items)


def test_japanese_word_level_units_get_all_their_vowels():
    pytest.importorskip("pyopenjtalk")
    text = "おはよう。今日は早いね。"
    units = [{"text": "おはよう", "start": 0.0, "end": 0.8}, {"text": "今日", "start": 1.44, "end": 1.76},
             {"text": "は", "start": 1.76, "end": 1.92}, {"text": "早い", "start": 1.92, "end": 2.4},
             {"text": "ね", "start": 2.4, "end": 2.8}]
    subs.reading_vowels(units, text, "ja")
    assert [u["vowels"] for u in units] == [["O", "A", "O", "O"], ["O", "O"], ["A"], ["A", "A", "I"], ["E"]]
    c = subs.cues(text, units, (0, 2.8))
    assert c == [(0.0, 0.8, "おはよう。"), (1.44, 2.8, "今日は早いね。")]


def test_english_contractions_are_not_misreads():
    assert subs.check_score("No, the weather's just nice.", "No, the weather is just nice.", "en") == 0.0
    assert subs.check_score("I can't go, we're late.", "I cannot go. We are late.", "en") == 0.0
    assert subs.check_score("Let's go.", "Let us go.", "en") > 0      # 'let us' 不一样，照常算
