"""检查 index.html：JS 语法、重复 id、$() 引用了不存在的元素、标签闭合。

写这个的起因：改界面时最容易犯的错是 JS 里 $("exFoo") 指向一个
HTML 里并不存在的 id——页面不报错，按钮就是没反应，很难查。
每次改完 index.html 跑一次，几秒钟。

用法：python check_ui.py        （有 node 就连 JS 语法一起查）
"""
from __future__ import annotations

import collections
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
fails: list[str] = []


def ck(name: str, ok: bool, detail: str = "") -> None:
    print(("  OK   " if ok else "没过   ") + name + (("   " + detail) if detail else ""))
    if not ok:
        fails.append(name)


def main() -> int:
    f = ROOT / "index.html"
    if not f.exists():
        print("找不到 index.html")
        return 1
    src = f.read_text(encoding="utf-8")

    scripts = re.findall(r"<script[^>]*>(.*?)</script>", src, re.S)
    ck("有 script 块", bool(scripts), "%d 个" % len(scripts))
    js = "\n".join(scripts)

    # JS 语法：有 node 才能查，没有就跳过而不是假装通过
    node = shutil.which("node")
    if node:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                         encoding="utf-8") as tmp:
            tmp.write(js)
            path = tmp.name
        r = subprocess.run([node, "--check", path], capture_output=True, text=True)
        Path(path).unlink(missing_ok=True)
        ck("JS 语法", r.returncode == 0, (r.stderr or "")[:500])
    else:
        print("  跳过 JS 语法检查（这台机器没有 node）")

    ids = re.findall(r'\bid="([^"]+)"', src)
    dup = [k for k, v in collections.Counter(ids).items() if v > 1]
    ck("没有重复 id", not dup, str(dup))

    idset = set(ids)
    refs = sorted(set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', js)))
    missing = [r for r in refs if r not in idset]
    ck("$() 引用的元素都存在", not missing, str(missing))
    print("       （查了 %d 个引用）" % len(refs))

    # setTab 的页面表：["key", "pageKey"] 要同时有 pageKey 和 tabKey
    for key, page in re.findall(r'\["(\w+)", "(page\w+)"\]', js):
        tab = "tab" + key[0].upper() + key[1:]
        lack = [x for x in (page, tab) if x not in idset]
        ck("切页 %s" % key, not lack, ("缺 " + "、".join(lack)) if lack else "")

    for tag in ("section", "aside", "main", "nav", "select", "textarea", "label", "svg"):
        o = len(re.findall(r"<%s\b" % tag, src))
        c = len(re.findall(r"</%s>" % tag, src))
        ck("<%s> 开闭一致" % tag, o == c, "开 %d 闭 %d" % (o, c))

    check_i18n(src)

    print()
    if fails:
        print("没过 %d 项：%s" % (len(fails), "、".join(fails)))
        return 1
    print("全部通过")
    return 0


def check_i18n(src: str) -> None:
    """语言包和页面对不对得上。

    这个检查的意义：词典是以中文原文作为键的，键里错一个字、少一个标点，
    那一条就永远不会生效，而页面上看起来只是"这句没翻"，很难发现。
    所以两边都查：页面上有中文但词典里没有的（会留着中文），
    以及词典里有键但页面和脚本里都找不到的（写错了，是死条目）。
    """
    import collections
    f = ROOT / "i18n.js"
    if not f.exists():
        print("  跳过语言包检查（没有 i18n.js）")
        return
    js = f.read_text(encoding="utf-8")

    # 先验 i18n.js 本身能不能解析。
    # 这一条是补的：上一版只用正则读词典内容，不管 i18n.js 的语法，
    # 结果文件里多了一个逗号、整个语言包加载失败，检查却照样报"全部通过"。
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        ck("i18n.js 语法", r.returncode == 0, (r.stderr or "")[:400])
    else:
        print("  跳过 i18n.js 语法检查（没有 node）")

    def dict_keys(name):
        try:
            i = js.index("var %s = {" % name)
            j = js.index("\n  };", i)
        except ValueError:
            return set()
        return set(re.findall(r'\n    "((?:[^"\\]|\\.)*)":', js[i:j]))

    en, ja = dict_keys("EN"), dict_keys("JA")
    ck("语言包里有 EN 词条", bool(en), "%d 条" % len(en))
    ck("EN 和 JA 条目对齐", en == ja,
       ("日文缺 %d 条" % len(en - ja)) if en - ja else
       ("日文多出 %d 条" % len(ja - en)))

    # 页面上的中文有没有被覆盖
    cjk = re.compile(r"[\u4e00-\u9fff]")
    body = src
    for blk in re.findall(r"<script[^>]*>(.*?)</script>", src, re.S):
        body = body.replace(blk, "")
    page = set()
    for t in re.findall(r">([^<>]+)<", body):
        t = t.strip()
        # 跳过 CSS：样式块已经去掉了，但保险起见排除明显不是文案的
        if t and cjk.search(t) and "{" not in t and len(t) < 300:
            page.add(t)
    for attr in ("placeholder", "title", "aria-label", "alt"):
        for v in re.findall(r'%s="([^"]*)"' % attr, body):
            if v.strip() and cjk.search(v):
                page.add(v.strip())
    # 这些是"内容"不是"界面"，不该翻：示例台词和语言名本身。
    # 日语示例是给用户看模型效果的，翻掉就没意义了。
    page = {x for x in page
            if not re.search(r"[\u3040-\u309f\u30a0-\u30ff]", x)}
    page -= {"中文"}
    uncovered = sorted(x for x in page if x not in en)
    ck("页面中文都在语言包里", not uncovered,
       "%d 条没覆盖：%s" % (len(uncovered), "、".join(x[:18] for x in uncovered[:6])))

    # 词典里有没有死条目（键写错了，永远匹配不上）
    #
    # 要跨文件找：有些文案是后端发过来的，在 app.py 和 tts_worker.py 里。
    # 而且只比前缀：后端的长句在源码里是相邻字面量拼接的，运行时才是一整串，
    # 整串去源码里搜必然搜不到。
    haystack = src
    for extra in ("app.py", "tts_worker.py", "script_lib.py"):
        f2 = ROOT / extra
        if f2.exists():
            haystack += "\n" + f2.read_text(encoding="utf-8")
    # 只比开头那段连续中文：像「女声 · af_alloy」这种是运行时拼出来的
    # （"女声 · " + 音色 id），整串在源码里根本不存在。
    # 这个检查只能抓中文部分的错字；拼接出来的后半截（音色 id 之类）
    # 靠的是浏览器实测——那些键是直接从跑着的程序的 API 里取的。
    dead = []
    for k in en:
        if not k:
            continue
        m = re.search(r"[\u4e00-\u9fff]+", k)
        probe = m.group(0)[:10] if m else (k[:10] if len(k) > 10 else k)
        if probe and probe not in haystack:
            dead.append(k)
    dead.sort()
    ck("语言包没有死条目", not dead,
       "%d 条在任何源码里都找不到：%s" % (len(dead), "、".join(x[:18] for x in dead[:6])))


if __name__ == "__main__":
    sys.exit(main())
