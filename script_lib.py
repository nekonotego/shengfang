"""声坊 · 台词库（v0.2）的纯逻辑部分。

这里只有数据怎么读、怎么合并、怎么判断要不要重做，不碰引擎、不碰网络，
所以可以单独测。接口和后台生成在 app.py 里。

一个台词库就是一个 JSON：
    {"name", "lang", "takes", "cast": {剧本角色名: {...}}, "source", "lines": [...]}
每句台词：
    {"id", "speaker", "text", "direction", "group", "lang", "takes": [...], "pick", "keep", "removed"}
每个版本（take）：
    {"file", "seed", "duration", "text_fp", "voice_fp", "created"}
状态不存，每次由版本、选中项和两个指纹算出来（见 status）。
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
SPEAKER_SPLIT = re.compile(r"^([^：:\n]{1,40})[：:]\s*(.+)$", re.S)

STATUS_LABEL = {"todo": "待生成", "unpicked": "未选定", "picked": "已选定",
                "stale": "需重做", "removed": "已从剧本删除"}


class ScriptError(ValueError):
    """给用户看的错误：导入格式不对、ID 冲突之类。"""


# ---------------- 基本结构 ----------------

def new_library(name: str, lang: str) -> dict:
    return {"version": 1, "name": name, "lang": lang, "takes": 1,
            "cast": {}, "source": None, "lines": []}


def fp(obj) -> str:
    """稳定的短哈希：同样的内容永远得到同样的值。"""
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def text_fp(line: dict, default_lang: str) -> str:
    """台词 + 语言 + 语气说明。剧本里这句改了，它就变。"""
    return fp([line.get("text", ""), line.get("lang") or default_lang, line.get("direction", "")])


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

def _clean(s) -> str:
    return (s or "").replace("\r\n", "\n").replace("\r", "\n").strip()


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
        for enc in ("utf-8-sig", "utf-16"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        raise ScriptError("文件不是 UTF-8 编码。用 Excel 时请选「CSV UTF-8」另存")
    return data.lstrip("﻿")


def parse_csv(data):
    """通用 CSV 或 Yarn Spinner 的 strings 表。返回 (格式名, 行列表)。"""
    text = _decode(data)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ScriptError("CSV 是空的")
    cols = {c.strip().lower(): c for c in reader.fieldnames if c}
    yarn = {"language", "id", "text", "node"} <= set(cols)
    if not yarn and not {"id", "text"} <= set(cols):
        raise ScriptError("CSV 至少要有 id 和 text 两列（Yarn Spinner 的 strings 表也可以）。现在的列是："
                          + "、".join(reader.fieldnames))
    get = lambda r, k: _clean(r.get(cols[k])) if k in cols else ""
    rows = []
    for r in reader:
        if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
            continue
        rid, body = get(r, "id"), get(r, "text")
        if yarn:
            speaker, body = split_speaker(body)       # Yarn 把「名字: 」写在台词开头
            rows.append({"id": rid, "speaker": speaker, "text": body,
                         "group": get(r, "node"), "direction": get(r, "comment"),
                         "lang": ""})
        else:
            speaker = get(r, "speaker") or get(r, "character")
            if not speaker:
                speaker, body = split_speaker(body)
            rows.append({"id": rid, "speaker": speaker, "text": body,
                         "group": get(r, "group"), "direction": get(r, "direction"),
                         "lang": get(r, "lang")})
    return ("yarn-strings" if yarn else "csv"), rows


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

def merge(lib: dict, rows: list, fmt: str, source_name: str = "") -> dict:
    """把一次导入的结果合并进台词库，返回报告。

    有 ID 的（CSV / Yarn）：按 ID 对；同 ID 改了台词就更新文本（版本保留，状态自然变成需重做）；
    新 ID 追加；这次没出现的旧 ID 标成"已从剧本删除"，不真删。
    纯文本没有 ID：见 _merge_plain。
    """
    if len(rows) > MAX_LINES:
        raise ScriptError(f"一次最多导入 {MAX_LINES} 句")
    rep = {"新增": 0, "改动": 0, "不变": 0, "已从剧本删除": 0, "跳过": []}
    items = []
    seen = set()
    for n, row in enumerate(rows, 1):
        text = _clean(row.get("text"))
        if not text:
            rep["跳过"].append(f"第 {n} 行：台词是空的")
            continue
        if len(text) > MAX_TEXT:
            rep["跳过"].append(f"第 {n} 行：台词超过 {MAX_TEXT} 字")
            continue
        fields = {"speaker": _clean(row.get("speaker"))[:40], "text": text,
                  "direction": _clean(row.get("direction"))[:500],
                  "group": _clean(row.get("group"))[:80],
                  "lang": _clean(row.get("lang"))[:40]}
        if fmt != "plain":
            rid = _clean(row.get("id"))
            if not ID_RE.match(rid or ""):
                rep["跳过"].append(f"第 {n} 行：ID「{rid[:40]}」为空或含有不能用的字符")
                continue
            if rid in seen:
                rep["跳过"].append(f"第 {n} 行：ID {rid} 重复出现，只用第一次的")
                continue
            seen.add(rid)
            fields["id"] = rid
        ensure_cast(lib, fields["speaker"])
        items.append(fields)

    if fmt == "plain":
        _merge_plain(lib, items, rep)
    else:
        by_id = {ln["id"]: ln for ln in lib["lines"]}
        order = []
        for f in items:
            ln = by_id.get(f["id"])
            if ln is None:
                ln = _new_line(f["id"], f)
                rep["新增"] += 1
            elif any(ln.get(k, "") != v for k, v in f.items() if k != "id") or ln.get("removed"):
                ln.update({k: v for k, v in f.items() if k != "id"})
                ln["removed"] = False
                rep["改动"] += 1
            else:
                rep["不变"] += 1
            order.append(ln)
        rest = [ln for ln in lib["lines"] if ln["id"] not in seen]
        for ln in rest:
            if not ln.get("removed"):
                ln["removed"] = True
                rep["已从剧本删除"] += 1
        lib["lines"] = order + rest
    lib["source"] = {"format": fmt, "file": source_name}
    return rep


def _new_line(rid: str, f: dict) -> dict:
    return {"id": rid, **{k: v for k, v in f.items() if k != "id"},
            "takes": [], "pick": None, "keep": False, "removed": False}


def _merge_plain(lib: dict, items: list, rep: dict) -> None:
    """纯文本没有 ID，按顺序和原来的台词对齐（difflib）。

    - 一样的行：沿用原 ID。
    - 对齐后同一位置、同一个角色、文字相近的行：当成"改了这句"，沿用原 ID，台词更新（于是需重做）。
    - 这次导入覆盖的范围之内、没对上的旧行：标"已从剧本删除"。
    - 范围之外的旧行（之前或之后）不动：只粘贴一段来补充或修改，不会把其余的判成删掉。
      一行都没对上，就当成追加。
    """
    old = [ln for ln in lib["lines"] if not ln.get("removed")]
    gone = [ln for ln in lib["lines"] if ln.get("removed")]
    match = [None] * len(items)
    edited = set()
    sm = difflib.SequenceMatcher(None, [(x["speaker"], x["text"]) for x in old],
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
                    r = difflib.SequenceMatcher(None, old[i]["text"], items[j]["text"]).ratio()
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
            ln["text"] = f["text"]          # 角色相同；语气说明等纯文本里没有，保留原值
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
    if not line.get("keep"):
        if t.get("text_fp") != cur_text_fp:
            return "stale"
        if cur_voice_fp is not None and t.get("voice_fp") != cur_voice_fp:
            return "stale"
    p = line.get("pick")
    return "picked" if isinstance(p, int) and 0 <= p < len(line["takes"]) else "unpicked"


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
    """把台词库写回通用 CSV，给纯文本用户固定 ID，也方便在表格软件里改。"""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["id", "speaker", "text", "direction", "group", "lang"])
    for ln in lib["lines"]:
        if ln.get("removed"):
            continue
        w.writerow([ln["id"], ln.get("speaker", ""), ln.get("text", ""), ln.get("direction", ""),
                    ln.get("group", ""), ln.get("lang", "")])
    return "﻿" + buf.getvalue()     # 带 BOM，Excel 直接打开不乱码
