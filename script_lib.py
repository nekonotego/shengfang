"""声坊 · 台词库的纯逻辑部分。

这里只有数据怎么读、怎么合并、怎么判断要不要重做，不碰引擎、不碰网络，
所以可以单独测。接口和后台生成在 app.py 里。

一个台词库就是一个 JSON（version 2，v0.3 起可以装多种语言）：
    {"version": 2, "name", "lang", "languages": ["ja", "en"], "takes",
     "cast": {剧本角色名: {...}}, "source", "lines": [...]}
    lang 是原文用的引擎代号（如 ja-irodori），languages[0] 是原文语言。
每句台词：
    {"id", "speaker", "texts": {"ja": …, "en": …}, "direction", "group",
     "takes": {"ja": [...]}, "pick": {"ja": 0}, "keep", "removed"}
每个版本（take）：
    {"file", "seed", "duration", "text_fp", "voice_fp", "created"}
状态不存，按「句 × 语言」由版本、选中项和两个指纹算出来（见 line_status）。
v0.2 的台词库（version 1，单语言）读进来时由 upgrade 原地升级，指纹不变，什么都不用重做。
"""
import csv
import difflib
import hashlib
import io
import json
import re
import secrets

MAX_LINES = 20000
MAX_TEXT = 5000
ID_RE = re.compile(r"^[A-Za-z0-9_:.\-]{1,80}$")      # 导入的 ID 允许 Yarn 的 "line:xxx"
CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,23}$")       # 角色代号：生成 ID 用，只要英文
# 角色名里不会有句读；冒号后面紧跟数字的是时间（9:30），不是「角色名：」
SPEAKER_SPLIT = re.compile(r"^([^：:\n。．.！!？?、，,「」『』]{1,40})[：:](?!\d)\s*(.+)$", re.S)

STATUS_LABEL = {"todo": "待生成", "unpicked": "未选定", "picked": "已选定",
                "stale": "需重做", "removed": "已从剧本删除", "notext": "没有译文"}
LANG_RE = re.compile(r"^[a-z]{2}$")

# 表演控制（v0.3）：情绪预设、强度、语速；停顿写在台词里，如「待って。[0.5s]行かないで」
EMOTIONS = ("calm", "happy", "sad", "angry", "scared", "surprised", "tender", "tired", "whisper", "shout")
# CSV 里也可以写中文或日文的名字
EMOTION_ALIASES = {"平静": "calm", "开心": "happy", "难过": "sad", "生气": "angry", "害怕": "scared",
                   "吃惊": "surprised", "温柔": "tender", "疲惫": "tired", "小声": "whisper", "大喊": "shout",
                   "穏やか": "calm", "嬉しい": "happy", "悲しい": "sad", "怒り": "angry", "怖い": "scared",
                   "驚き": "surprised", "優しい": "tender", "疲れ": "tired", "ささやき": "whisper", "叫び": "shout"}
# [0.5s]、［0.5s］、[0.5秒]、[.5s] 都认：认不出来的标记会被当成台词念出来
PAUSE_RE = re.compile(r"[\[［]\s*(\d*\.?\d+)\s*(?:s|秒)\s*[\]］]", re.I)
# Irodori v5 的演技标签：[soft giggle] 这种英文自由描述，和 <soft>...</soft> 七个范围标签。
# 不会被念出来，所以字幕、对齐、校对、别的引擎都要先去掉它们。v0.3 以前用的 emoji 也一样。
TAG_RE = re.compile(r"\[[A-Za-z][^\[\]\n]{0,80}\]|</?(?:whisper|emphasis|soft|fast|slow|stress|forceful)>")
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\uFE0F\u200D]+")


def strip_tags(text: str) -> str:
    return re.sub(r"[ \t]{2,}", " ", EMOJI_RE.sub("", TAG_RE.sub("", text or ""))).strip()
MAX_PAUSE = 3.0
TEXT_COL_RE = re.compile(r"^text[_\-]([a-z]{2})$")
BARE_LANG_COLS = ("ja", "en", "zh", "ko", "fr", "es", "it", "de", "pt", "ru")


class ScriptError(ValueError):
    """给用户看的错误：导入格式不对、ID 冲突之类。"""


# ---------------- 基本结构 ----------------

def lang_code(tag) -> str:
    """'ja-irodori' / 'en-us' / 'zh' -> 'ja' / 'en' / 'zh'；认不出返回 ''。"""
    base = (tag or "").strip().split("-")[0].lower()
    return base if LANG_RE.match(base) else ""


def new_library(name: str, lang: str) -> dict:
    return {"version": 2, "name": name, "lang": lang, "languages": [lang_code(lang) or "ja"],
            "takes": 1, "cast": {}, "source": None, "lines": []}


def upgrade(lib: dict) -> dict:
    """v0.2（单语言）-> v0.3（多语言），原地改，可重复调用。

    原来的语言成为唯一一种语言；每句的旧 lang 字段留作 fp_lang，
    保证原文的文本指纹和 v0.2 一模一样，升级后不会凭空变成需重做。
    """
    if lib.get("version", 1) >= 2 and lib.get("languages"):
        return lib
    p = lang_code(lib.get("lang")) or "ja"
    lib["languages"] = [p]
    for ln in lib.get("lines", []):
        if "texts" not in ln:
            ln["texts"] = {p: ln.pop("text", "")}
        legacy = ln.pop("lang", "")
        if legacy:
            ln["fp_lang"] = legacy
        if not isinstance(ln.get("takes"), dict):
            ln["takes"] = {p: ln.get("takes") or []}
        if not isinstance(ln.get("pick"), dict):
            ln["pick"] = {p: ln.get("pick")}
    lib["version"] = 2
    return lib


def primary(lib: dict) -> str:
    return (lib.get("languages") or [lang_code(lib.get("lang")) or "ja"])[0]


def add_language(lib: dict, code: str) -> str:
    code = lang_code(code)
    if not code:
        raise ScriptError("语言代号要是两个小写字母，比如 ja、en、zh")
    if code not in lib.setdefault("languages", [primary(lib)]):
        lib["languages"].append(code)
    return code


def view(lib: dict, ln: dict, lang: str) -> dict:
    """某种语言下的「一句」，形状和 v0.2 的单语言台词一样，方便沿用 status 等函数。"""
    return {"id": ln["id"], "speaker": ln.get("speaker", ""), "text": (ln.get("texts") or {}).get(lang, ""),
            "direction": ln.get("direction", ""), "group": ln.get("group", ""),
            "takes": (ln.get("takes") or {}).get(lang) or [], "pick": (ln.get("pick") or {}).get(lang),
            "keep": ln.get("keep", False), "removed": ln.get("removed", False)}


def fp(obj) -> str:
    """稳定的短哈希：同样的内容永远得到同样的值。"""
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def text_fp(line: dict, default_lang: str) -> str:
    """台词 + 语言 + 语气说明。剧本里这句改了，它就变。"""
    return fp([line.get("text", ""), line.get("lang") or default_lang, line.get("direction", "")])


def line_text_fp(lib: dict, ln: dict, lang: str) -> str:
    """多语言版的文本指纹。原文沿用 v0.2 的算法（语言部分是引擎代号），升级后不变。
    设了表演（情绪、强度、语速）才把它算进去——没设的句子指纹和以前一样。"""
    text = (ln.get("texts") or {}).get(lang, "")
    key = (ln.get("fp_lang") or lib.get("lang", "")) if lang == primary(lib) else lang
    perf = norm_perf(ln.get("perf"))
    return fp([text, key, ln.get("direction", "")] + ([perf] if perf else []))


def norm_perf(perf) -> dict:
    """整理表演设定：只留有效的、和默认不同的项。全是默认就返回 {}。"""
    if not isinstance(perf, dict):
        return {}
    out = {}
    emo = str(perf.get("emotion") or "").strip()
    emo = EMOTION_ALIASES.get(emo, emo.lower())
    if emo in EMOTIONS:
        out["emotion"] = emo
        try:
            k = int(perf.get("intensity") or 2)
        except (TypeError, ValueError):
            k = 2
        out["intensity"] = min(3, max(1, k))
    try:
        sp = round(float(perf.get("speed") or 1.0), 2)
    except (TypeError, ValueError):
        sp = 1.0
    sp = min(1.25, max(0.8, sp))
    if abs(sp - 1.0) >= 0.01:
        out["speed"] = sp
    return out


def split_pauses(text: str) -> list:
    """按 [0.5s] 切开台词：返回 [(这一段文字, 之后停几秒), ...]。没有停顿标记就是一段。
    标记前后的空段会合并掉，开头和结尾的停顿也保留（游戏里有时要留气口）。"""
    parts, pos = [], 0
    for m in PAUSE_RE.finditer(text):
        parts.append([text[pos:m.start()].strip(), min(MAX_PAUSE, float(m.group(1)))])
        pos = m.end()
    parts.append([text[pos:].strip(), 0.0])
    out = []
    lead = 0.0
    for seg, pause in parts:
        if not seg:
            if out:
                out[-1][1] += pause
            else:
                lead += pause
            continue
        out.append([seg, pause])
    if out and lead:
        out.insert(0, ["", lead])
    # 整句只有停顿标记：没有要念的字（交给生成那边报「文本不能为空」），不能把标记本身送去念
    return [(a, min(MAX_PAUSE, b)) for a, b in out] or [(PAUSE_RE.sub("", text).strip(), 0.0)]


# ---------------- 角色代号和 ID ----------------

def ascii_code(name: str):
    """'Anna' -> 'anna'，'アンナ' -> None（不是英文就没法自动取代号）。"""
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")
    if not s or not s[0].isalpha():
        return None
    return s[:24]


def ensure_cast(lib: dict, speaker: str) -> dict:
    """给剧本里的角色名分一个条目和代号。代号一旦定下就不变（只影响之后新建的 ID）。"""
    cast = lib.setdefault("cast", {})
    if speaker in cast:
        return cast[speaker]
    used = {c.get("code") for c in cast.values()}
    code = ascii_code(speaker)
    if not code or code in used:
        n = 1
        while f"c{n}" in used:
            n += 1
        code = f"c{n}"
    entry = {"code": code, "character": "", "voice": "", "lang": "",
             "seed": secrets.randbelow(2 ** 31 - 1) + 1}   # 不用角色、直接选音色时也要固定说话人
    cast[speaker] = entry
    return entry


def next_id(lib: dict, speaker: str) -> str:
    """'anna_007' 式的 ID。序号只增不回收：删掉的号不再发，中间插的句子拿下一个空号。"""
    code = ensure_cast(lib, speaker)["code"]
    taken = {ln["id"] for ln in lib["lines"]}
    pat = re.compile(re.escape(code) + r"_(\d+)$")
    top = max((int(m.group(1)) for i in taken for m in [pat.match(i)] if m), default=0)
    top = max(top, lib["cast"][speaker].get("last", 0))
    n = top + 1
    while f"{code}_{n:03d}" in taken:
        n += 1
    lib["cast"][speaker]["last"] = n
    return f"{code}_{n:03d}"


def set_code(lib: dict, speaker: str, code: str) -> None:
    code = (code or "").strip().lower()
    if not CODE_RE.match(code):
        raise ScriptError("角色代号只能用小写英文字母、数字和下划线，且以字母开头，最多 24 个字符")
    if any(s != speaker and c.get("code") == code for s, c in lib.get("cast", {}).items()):
        raise ScriptError(f"代号 {code} 已经被别的角色用了")
    ensure_cast(lib, speaker)["code"] = code


# ---------------- 读入 ----------------

FORMULA_START = ("=", "+", "@")


def _clean(s) -> str:
    s = (s or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if s[:1] == "'" and s[1:2] in FORMULA_START:     # 导出时为防 Excel 公式加的引号：导回来去掉
        s = s[1:]
    return s


def _cell(v):
    """台词表是给 Excel 打开的：= + @ 开头的格子会被当公式执行（=HYPERLINK 之类），前面加一个引号。"""
    return "'" + v if isinstance(v, str) and v[:1] in FORMULA_START else v


def split_speaker(text: str):
    """'アンナ：こんにちは' / 'Anna: Hello' -> ('アンナ', 'こんにちは')。没有角色名就是 ('', text)。"""
    m = SPEAKER_SPLIT.match(text.strip())
    if not m:
        return "", text.strip()
    return m.group(1).strip(), m.group(2).strip()


def parse_plain(text: str) -> list:
    """现在剧本批量的写法：一行一句，「角色名：台词」。"""
    rows = []
    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        speaker, body = split_speaker(line)
        rows.append({"id": None, "speaker": speaker, "text": body})
    return rows


def _decode(data) -> str:
    if isinstance(data, bytes):
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):   # 只有带 BOM 才当 UTF-16：不然 Shift-JIS / GBK 也能"解"成乱码
            try:
                return data.decode("utf-16")
            except UnicodeDecodeError:
                pass
        raise ScriptError("文件不是 UTF-8 编码。用 Excel 时请选「CSV UTF-8」另存")
    return data.lstrip("﻿")


def parse_csv(data):
    """通用 CSV 或 Yarn Spinner 的 strings 表。返回 (格式名, 行列表)。

    每行可以带 lang（这句是哪种语言）。多语言 CSV 有 text_ja、text_en…（或直接叫 ja、en…）
    几列时，一行拆成每种语言一条；空格子 = 还没翻译，带 optional 标记，合并时不算错。
    """
    text = _decode(data)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ScriptError("CSV 是空的")
    cols = {c.strip().lower(): c for c in reader.fieldnames if c}
    lang_cols = {}
    for low, orig in cols.items():
        m = TEXT_COL_RE.match(low)
        if m:
            lang_cols[m.group(1)] = orig
        elif low in BARE_LANG_COLS and "text" not in cols:
            lang_cols[low] = orig
    yarn = {"language", "id", "text", "node"} <= set(cols)
    if not yarn and not ("id" in cols and ("text" in cols or lang_cols)):
        raise ScriptError("CSV 至少要有 id 和 text 两列（或者 text_ja、text_en 这样每种语言一列；"
                          "Yarn Spinner 的 strings 表也可以）。现在的列是：" + "、".join(reader.fieldnames))
    get = lambda r, k: _clean(r.get(cols[k])) if k in cols else ""
    perf_cols = [k for k in ("emotion", "intensity", "speed") if k in cols]
    perf_of = (lambda r: {"perf": {k: get(r, k) for k in perf_cols}}) if perf_cols else (lambda r: {})
    rows = []
    for r in reader:
        if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
            continue
        rid, body = get(r, "id"), get(r, "text")
        if yarn:
            speaker, body = split_speaker(body)       # Yarn 把「名字: 」写在台词开头
            rows.append({"id": rid, "speaker": speaker, "text": body,
                         "group": get(r, "node"), "direction": get(r, "comment"),
                         "lang": get(r, "language")})
            continue
        speaker = get(r, "speaker") or get(r, "character")
        common = {"id": rid, "group": get(r, "group"), "direction": get(r, "direction"), **perf_of(r)}
        if "text" in cols:
            sp, b2 = (speaker, body) if speaker else split_speaker(body)
            rows.append({**common, "speaker": sp, "text": b2, "lang": get(r, "lang")})
        for code, col in lang_cols.items():
            rows.append({**common, "speaker": speaker, "text": _clean(r.get(col)), "lang": code,
                         "optional": True})
    fmt = "yarn-strings" if yarn else ("csv-multi" if lang_cols else "csv")
    return fmt, rows


def parse_any(data, filename: str = ""):
    """按文件名和内容猜格式。粘贴进来的文本：第一行像 CSV 表头就当 CSV。"""
    name = (filename or "").lower()
    if name.endswith((".csv", ".tsv")):
        return parse_csv(data)
    text = _decode(data)
    head = text.split("\n", 1)[0].lower()
    if "," in head and "id" in [h.strip() for h in head.split(",")] and "text" in head:
        return parse_csv(text)
    return "plain", parse_plain(text)


# ---------------- 合并 ----------------

def merge(lib: dict, rows: list, fmt: str, source_name: str = "", text_lang: str = "") -> dict:
    """把一次导入的结果合并进台词库，返回报告。

    每行的语言：行里写了就用行里的，否则用 text_lang，再否则用原文语言。
    有 ID 的（CSV / Yarn）：按 (ID, 语言) 对；某种语言的台词改了只动那种语言（版本保留，
    状态自然变成需重做）；新 ID 追加；这次一句都没出现的旧 ID 标成"已从剧本删除"，不真删。
    角色名、语气说明、分组以原文那一行为准；译文行只在原来是空的时候补上——
    译者常把角色名也翻译了，不能因此把角色拆成两个。
    纯文本没有 ID：只能导入原文，见 _merge_plain。
    """
    if len(rows) > MAX_LINES * 4:
        raise ScriptError(f"一次最多导入 {MAX_LINES} 句")
    upgrade(lib)
    p = primary(lib)
    default = lang_code(text_lang) or p
    rep = {"新增": 0, "改动": 0, "不变": 0, "已从剧本删除": 0, "跳过": []}
    items, seen = [], set()
    for n, row in enumerate(rows, 1):
        lang = lang_code(row.get("lang")) or default
        text = _clean(row.get("text"))
        rid = _clean(row.get("id")) if fmt != "plain" else None
        if fmt != "plain":
            if not ID_RE.match(rid or ""):
                rep["跳过"].append(f"第 {n} 行：ID「{(rid or '')[:40]}」为空或含有不能用的字符")
                continue
            if (rid, lang) in seen:
                rep["跳过"].append(f"第 {n} 行：ID {rid}（{lang}）重复出现，只用第一次的")
                continue
            seen.add((rid, lang))
        if not text:
            if not row.get("optional") or lang == p:   # 原文那格空着也要说一声（译文空着是还没翻译，正常）
                rep["跳过"].append(f"第 {n} 行：{'原文' if lang == p else '台词'}是空的")
            items.append({"id": rid, "lang": lang, "text": "", "speaker": _clean(row.get("speaker"))[:40],
                          "direction": "", "group": "", "empty": True})
            continue
        if len(text) > MAX_TEXT:
            rep["跳过"].append(f"第 {n} 行：台词超过 {MAX_TEXT} 字")
            continue
        item = {"id": rid, "lang": lang, "text": text, "speaker": _clean(row.get("speaker"))[:40],
                "direction": _clean(row.get("direction"))[:500], "group": _clean(row.get("group"))[:80]}
        if "perf" in row:
            item["perf"] = norm_perf(row["perf"])
        items.append(item)

    if fmt == "plain":
        items = [f for f in items if not f.get("empty")]
        if any(f["lang"] != p for f in items):
            raise ScriptError(f"纯文本没有台词 ID，只能导入原文（{p}）。译文请用带 id 列的 CSV，"
                              "可以先「导出台词表 CSV」交给译者填。")
        for f in items:
            ensure_cast(lib, f["speaker"])
        _merge_plain(lib, items, rep)
    else:
        _merge_ids(lib, items, rep, p)
    for f in items:
        if not f.get("empty"):
            add_language(lib, f["lang"])
    lib["source"] = {"format": fmt, "file": source_name}
    return rep


def _merge_ids(lib: dict, items: list, rep: dict, p: str) -> None:
    by_id = {ln["id"]: ln for ln in lib["lines"]}
    has_primary = any(f["lang"] == p and not f.get("empty") for f in items)
    ids, changed, created, touched = [], set(), set(), set()
    for f in items:
        ln = by_id.get(f["id"])
        if f["id"] not in ids:
            ids.append(f["id"])
        if f.get("empty"):
            continue                                  # 这种语言还没翻译：ID 算出现过，别的不动
        if ln is None:
            if not has_primary and lib["lines"]:
                # 只导译文时，台词库里没有的 ID 不能凭空新建一句没有原文的台词
                rep["跳过"].append(f"ID {f['id']}（{f['lang']}）：台词库里没有这句，译文没导入")
                continue
            ensure_cast(lib, f["speaker"])
            ln = _new_line(f["id"], f)
            by_id[f["id"]] = ln
            created.add(f["id"])
            rep["新增"] += 1
            continue
        before = json.dumps([ln.get("texts"), ln.get("speaker"), ln.get("direction"), ln.get("group"),
                             ln.get("removed"), ln.get("perf")], ensure_ascii=False)
        ln.setdefault("texts", {})[f["lang"]] = f["text"]
        if f["lang"] == p:
            ensure_cast(lib, f["speaker"])
            ln.update(speaker=f["speaker"], direction=f["direction"], group=f["group"])
            if "perf" in f:                           # 表里有表演列才动；没有这几列就保留原设定
                _set_perf(ln, f["perf"])
        else:
            for k in ("direction", "group"):
                if not ln.get(k) and f[k]:
                    ln[k] = f[k]
            if f.get("perf") and not ln.get("perf"):
                _set_perf(ln, f["perf"])
        ln["removed"] = False
        after = json.dumps([ln.get("texts"), ln.get("speaker"), ln.get("direction"), ln.get("group"),
                            ln.get("removed"), ln.get("perf")], ensure_ascii=False)
        if before != after:
            changed.add(f["id"])
        touched.add(f["id"])
    # 报告按句算（不按「句 × 语言」）：这次新建的算新增，任何一种语言变了算改动
    rep["改动"] += len(changed - created)
    rep["不变"] += len(touched - changed - created)
    present = set(ids)
    rest = [ln for ln in lib["lines"] if ln["id"] not in present]
    if has_primary:
        # 只有原文剧本才能判定"删掉了哪句"；译者分批交的译文里没出现的句子只是还没翻译
        for ln in rest:
            if not ln.get("removed"):
                ln["removed"] = True
                rep["已从剧本删除"] += 1
    imported = [by_id[i] for i in ids if i in by_id]
    if has_primary:
        lib["lines"] = imported + rest                # 原文决定顺序
    else:
        known = {ln["id"] for ln in lib["lines"]}
        lib["lines"] = lib["lines"] + [ln for ln in imported if ln["id"] not in known]


def _new_line(rid: str, f: dict) -> dict:
    ln = {"id": rid, "speaker": f["speaker"], "texts": {f["lang"]: f["text"]},
          "direction": f.get("direction", ""), "group": f.get("group", ""),
          "takes": {}, "pick": {}, "keep": False, "removed": False}
    _set_perf(ln, f.get("perf"))
    return ln


def _set_perf(ln: dict, perf) -> None:
    p = norm_perf(perf)
    if p:
        ln["perf"] = p
    else:
        ln.pop("perf", None)


def _merge_plain(lib: dict, items: list, rep: dict) -> None:
    """纯文本没有 ID，按顺序和原来的台词对齐（difflib）。

    - 一样的行：沿用原 ID。
    - 对齐后同一位置、同一个角色、文字相近的行：当成"改了这句"，沿用原 ID，台词更新（于是需重做）。
    - 这次导入覆盖的范围之内、没对上的旧行：标"已从剧本删除"。
    - 范围之外的旧行（之前或之后）不动：只粘贴一段来补充或修改，不会把其余的判成删掉。
      一行都没对上，就当成追加。
    """
    p = primary(lib)
    old = [ln for ln in lib["lines"] if not ln.get("removed")]
    otext = lambda ln: (ln.get("texts") or {}).get(p, "")
    gone = [ln for ln in lib["lines"] if ln.get("removed")]
    match = [None] * len(items)
    edited = set()
    sm = difflib.SequenceMatcher(None, [(x["speaker"], otext(x)) for x in old],
                                 [(x["speaker"], x["text"]) for x in items], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                match[j1 + k] = i1 + k
        elif tag == "replace":
            free = list(range(i1, i2))
            for j in range(j1, j2):
                best, score = None, 0.5
                for i in free:
                    if old[i]["speaker"] != items[j]["speaker"]:
                        continue
                    r = difflib.SequenceMatcher(None, otext(old[i]), items[j]["text"]).ratio()
                    if r >= score:
                        best, score = i, r
                if best is not None:
                    free.remove(best)
                    match[j] = best
                    edited.add(j)
    hit = [i for i in match if i is not None]
    lo, hi = (min(hit), max(hit)) if hit else (len(old), len(old))
    used = set(hit)
    new_lines = []
    for j, f in enumerate(items):
        if match[j] is None:
            new_lines.append(_new_line(next_id(lib, f["speaker"]), f))
            rep["新增"] += 1
            continue
        ln = old[match[j]]
        if j in edited:
            ln.setdefault("texts", {})[p] = f["text"]   # 角色相同；语气说明等纯文本里没有，保留原值
            rep["改动"] += 1
        else:
            rep["不变"] += 1
        new_lines.append(ln)
    dropped = []
    for i in range(lo, hi + 1 if hit else lo):
        if i not in used:
            old[i]["removed"] = True
            dropped.append(old[i])
            rep["已从剧本删除"] += 1
    lib["lines"] = old[:lo] + new_lines + old[hi + 1:] + dropped + gone


# ---------------- 状态 ----------------

def ref_take(line: dict):
    takes = line.get("takes") or []
    if not takes:
        return None
    p = line.get("pick")
    return takes[p] if isinstance(p, int) and 0 <= p < len(takes) else takes[-1]


def status(line: dict, cur_text_fp: str, cur_voice_fp) -> str:
    """cur_voice_fp 为 None 表示这个角色还没定音色，没法判断声线有没有变。"""
    if line.get("removed"):
        return "removed"
    t = ref_take(line)
    if t is None:
        return "todo"
    # 台词改了一定要重做（锁定也一样：不然导出的音频和台词对不上）；锁定只挡「角色声音改了」
    if t.get("text_fp") != cur_text_fp:
        return "stale"
    if not line.get("keep") and cur_voice_fp is not None and t.get("voice_fp") != cur_voice_fp:
        return "stale"
    p = line.get("pick")
    return "picked" if isinstance(p, int) and 0 <= p < len(line["takes"]) else "unpicked"


def line_status(lib: dict, ln: dict, lang: str, cur_voice_fp) -> str:
    """某句在某种语言下的状态。这种语言还没有文本就是「没有译文」。"""
    if ln.get("removed"):
        return "removed"
    if not (ln.get("texts") or {}).get(lang):
        return "notext"
    return status(view(lib, ln, lang), line_text_fp(lib, ln, lang), cur_voice_fp)


def take_seed(base: int, k: int) -> int:
    """第 k 个版本的种子。k=0 就是角色本身的种子，所以第一版和在「语音合成」页生成的一样。"""
    return (int(base) + k * 1000003) % (2 ** 31 - 1) or 1


# ---------------- 导出 ----------------

FILE_SAFE = re.compile(r"[^0-9A-Za-z_\-.]")


def export_stem(line_id: str, strip_prefix: bool = True) -> str:
    """台词 ID -> 文件名主干。'line:1a64a5' 的冒号不能进 Windows 文件名。"""
    s = line_id
    if strip_prefix and s.startswith("line:"):
        s = s[5:]
    s = FILE_SAFE.sub("_", s).strip("._")[:80] or "line"
    return "_" + s if is_reserved(s) else s


# Windows 把这些名字当设备，带扩展名也一样（CON.wav 打不开、删不掉）
WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | \
    {"COM%d" % i for i in range(10)} | {"LPT%d" % i for i in range(10)}


def is_reserved(stem: str) -> bool:
    return stem.split(".")[0].upper().rstrip(" ") in WIN_RESERVED


def to_csv(lib: dict) -> str:
    """把台词库写成 CSV：给纯文本用户固定 ID，也是交给译者的表。

    只有一种语言时和 v0.2 的格式一样（text 列）；多种语言时每种语言一列 text_ja、text_en…，
    还没翻译的格子留空，译者填好原样导入。
    """
    upgrade(lib)
    langs = lib["languages"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    multi = len(langs) > 1
    has_perf = any(norm_perf(ln.get("perf")) for ln in lib["lines"])
    w.writerow(["id", "speaker", *(["text_" + x for x in langs] if multi else ["text"]),
                "direction", "group", *([] if multi else ["lang"]),
                *(["emotion", "intensity", "speed"] if has_perf else [])])
    for ln in lib["lines"]:
        if ln.get("removed"):
            continue
        texts = ln.get("texts") or {}
        perf = norm_perf(ln.get("perf"))
        w.writerow([_cell(x) for x in [ln["id"], ln.get("speaker", ""), *[texts.get(x, "") for x in langs],
                    ln.get("direction", ""), ln.get("group", ""), *([] if multi else [ln.get("fp_lang", "")]),
                    *([perf.get("emotion", ""), perf.get("intensity", "") if perf.get("emotion") else "",
                       perf.get("speed", "")] if has_perf else [])]])
    return "\ufeff" + buf.getvalue()     # 带 BOM，Excel 直接打开不乱码
