"""让 Irodori-TTS v5 的代码能在 Python 3.10 上跑。setup_irodori.bat 在 checkout 之后调用它。

v5 的代码只有一处用了 3.12 才有的写法（函数的泛型参数 def f[T](...)），
pyproject 也因此写了 requires-python >= 3.12。声坊的其他引擎都在 3.10 上，
同一个 PyTorch 可以在几个环境之间共享（硬链接，不重复占硬盘）；为了这一行单独上 3.12，
就要多存一整份 PyTorch（约 4 GB）。所以这里把那一行改成 3.10 也认的 TypeVar 写法。
改动是幂等的：跑几次结果都一样。
"""
import sys
from pathlib import Path

EDITS = [
    ("irodori_tts/config.py",
     b"def merge_dataclass_overrides[T](",
     b'T = typing.TypeVar("T")\n\n\ndef merge_dataclass_overrides('),
    ("pyproject.toml",
     b'requires-python = ">=3.12"',
     b'requires-python = ">=3.10"'),
]


def main(repo: str) -> int:
    root = Path(repo)
    for rel, old, new in EDITS:
        p = root / rel
        data = p.read_bytes()
        if old in data:
            crlf = b"\r\n" in data
            p.write_bytes(data.replace(old, new.replace(b"\n", b"\r\n") if crlf else new, 1))
            print("patched", rel)
        elif new.split(b"\n")[-1] in data:
            print("already patched", rel)
        else:
            print("NOT FOUND in", rel, "- Irodori changed; update irodori_compat.py")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "irodori"))
