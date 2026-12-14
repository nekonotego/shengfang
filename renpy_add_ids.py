# -*- coding: utf-8 -*-
"""声坊 → Ren'Py：给剧本里的台词加上 id，让 Ren'Py 自动播放声坊导出的语音。

声坊导出的语音按台词 ID 命名（game/voice/<id>.ogg），game/shengfang_voice.rpy 里写了
    define config.auto_voice = "voice/{id}.ogg"
Ren'Py 播放一句台词时，会去找以这句的 id 命名的语音文件。默认的 id 是 Ren'Py 自己算的
（label 名 + 一串哈希），和声坊的台词 ID 对不上；在台词后面写上 id 子句就能指定：
    e "おはよう。" id hero_001

这个脚本做的就是这件事：读 voice_ids.csv（导出 zip 里有），在你的 .rpy 里按台词原文
找到对应的句子，在末尾补上 id。已经有 id 的句子不动；每个改过的文件先留一份 .bak。

用法（Python 3，不需要装别的包）：
    python renpy_add_ids.py <你的游戏的 game 文件夹>            # 先只看会改什么
    python renpy_add_ids.py <你的游戏的 game 文件夹> --write    # 真的改

匹配规则：去掉 Ren'Py 的文字标签（{b}、{w}……）、空白和声坊的演技标签后，原文完全一致才算。
同一句话出现多次时，按剧本里出现的顺序依次用掉声坊里同样原文的台词 ID；
剧本里比声坊多出来的那几次不加 id（同一个 id 不能用两次），会列在报告里。
"""
import csv
import os
import re
import sys

SKIP_WORDS = {"define", "default", "label", "image", "init", "python", "show", "scene", "hide", "play",
              "queue", "stop", "voice", "jump", "call", "return", "with", "pause", "window", "menu",
              "if", "elif", "else", "while", "for", "screen", "style", "transform", "translate",
              "nvl", "camera", "at", "old", "new", "centered_text"}
SAY_RE = re.compile(r'^(?P<indent>[ \t]*)(?:(?P<who>[A-Za-z_][\w.]*)[ \t]+)?'
                    r'(?:(?P<attrs>(?:[A-Za-z_@][\w-]*[ \t]+)*))?'
                    r'"(?P<text>(?:[^"\\]|\\.)*)"(?P<rest>.*)$')
TEXT_TAG = re.compile(r"\{[^{}]*\}")
SF_TAG = re.compile(r"\[[A-Za-z][^\[\]\n]{0,80}\]|</?(?:whisper|emphasis|soft|fast|slow|stress|forceful)>"
                    r"|[\[［]\s*\d*\.?\d+\s*(?:s|秒)\s*[\]］]")
ID_OK = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def norm(text):
    """比较用：去掉 Ren'Py 文字标签、声坊标签、转义和全部空白。"""
    t = text.replace('\\"', '"').replace("\\n", "")
    t = TEXT_TAG.sub("", SF_TAG.sub("", t))
    return re.sub(r"\s+", "", t)


def load_ids(path):
    """voice_ids.csv：id, text（第一种语言的原文）。返回 {规范化原文: [id, ...]}，按台词库顺序。"""
    pool = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if ID_OK.match(row.get("id", "")) and row.get("text"):
                pool.setdefault(norm(row["text"]), []).append(row["id"])
    return pool


def add_ids(source, pool, used=None):
    """给一份 .rpy 的文字加 id。pool 会被消耗（同一原文的 id 依次用掉）。
    返回 (新文字, 加了几处, 没对上的台词列表)。"""
    used = set() if used is None else used
    out, added, missing = [], 0, []
    for line in source.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        nl = line[len(body):]
        m = SAY_RE.match(body)
        if not m or body.lstrip().startswith(("#", "$")):
            out.append(line)
            continue
        who, rest = m.group("who"), m.group("rest")
        if who in SKIP_WORDS or rest.strip().endswith(":") or re.search(r"(?:^|\s)id\s+\w", rest):
            out.append(line)                       # 关键字、菜单选项、已有 id 的句子
            continue
        if who is None and m.group("attrs"):
            out.append(line)
            continue
        key = norm(m.group("text"))
        cands = [i for i in pool.get(key, []) if i not in used]
        if not key:
            out.append(line)
            continue
        if not cands:
            missing.append(m.group("text"))
            out.append(line)
            continue
        rid = cands[0]
        used.add(rid)
        comment = ""
        cm = re.search(r"\s+#.*$", rest)           # 行尾注释留在最后
        if cm and rest.count('"') % 2 == 0:
            rest, comment = rest[:cm.start()], rest[cm.start():]
        out.append(body[:m.start("rest")] + rest.rstrip() + " id " + rid + comment + nl)
        added += 1
    return "".join(out), added, missing


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    game = argv[0]
    write = "--write" in argv
    here = os.path.dirname(os.path.abspath(__file__))
    ids = next((p for p in (os.path.join(here, "voice_ids.csv"), os.path.join(game, "voice_ids.csv"))
                if os.path.isfile(p)), None)
    if not ids:
        print("找不到 voice_ids.csv：把它和本脚本放在同一个文件夹（导出 zip 里就是这样）。")
        return 1
    pool, used = load_ids(ids), set()
    total, files, missing = 0, 0, []
    for root, dirs, names in os.walk(game):
        dirs[:] = [d for d in dirs if d not in ("tl", "cache", "saves")]   # 译文和缓存不动
        for n in sorted(names):
            if not n.endswith(".rpy") or n == "shengfang_voice.rpy":
                continue
            p = os.path.join(root, n)
            with open(p, encoding="utf-8-sig") as f:
                src = f.read()
            new, added, miss = add_ids(src, pool, used)
            missing += [(os.path.relpath(p, game), t) for t in miss]
            if added:
                total += added
                files += 1
                print("%s：加 %d 处 id" % (os.path.relpath(p, game), added))
                if write:
                    with open(p + ".bak", "w", encoding="utf-8") as f:
                        f.write(src)
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(new)
    left = sum(1 for v in pool.values() for i in v if i not in used)
    print("\n共 %d 处，%d 个文件。%s" % (total, files, "已写入（原文件留了 .bak）。" if write else
                                       "这次只是预览，确认没问题再加 --write。"))
    if missing:
        print("\n剧本里有、但声坊里没有（或同一句多出来的）台词，没加 id（前 20 条）：")
        for p, t in missing[:20]:
            print("  %s：%s" % (p, t[:60]))
    if left:
        print("\n声坊里有 %d 句在剧本里没找到（原文改过？）。" % left)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
