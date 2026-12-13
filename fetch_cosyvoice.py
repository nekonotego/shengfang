"""下载 CosyVoice 3 的权重。默认跳过推理路径用不到的文件。

单独写成 .py 而不是塞在 .bat 里：bat 里的长命令行很容易被引号弄坏，
而且这样跳过哪些文件、为什么跳过，看代码就清楚。

LLM 用的是官方的 RL 版（llm.rl.pt）：官方评测里中文字错率 0.81%，基础版 1.21%，
英文 1.68% 对 2.24%；说话人相似度低一点点（77.4 对 78.0）。CosyVoice 的代码只认
llm.pt 这个名字，所以下载 RL 版之后把它改名成 llm.pt，基础版就不下载了——
两个文件一样大（2 GB），换过来不多占硬盘。
"""
import os
import sys
from pathlib import Path

REPO = "FunAudioLLM/Fun-CosyVoice3-0.5B-2512"
LOCAL = "pretrained_models/Fun-CosyVoice3-0.5B"
MARK = "llm.variant.txt"          # 记下 llm.pt 现在是哪个版本

# 这几个文件推理时不会被加载
SKIP = [
    "llm.pt",                            # 基础版 LLM：用 RL 版代替（见上）
    "speech_tokenizer_v3.batch.onnx",    # 只在环境变量 onnx_path 设了时才用（训练路径）
    "flow.decoder.estimator.fp32.onnx",  # 只用来生成 TensorRT 引擎
]


def use_rl(local: Path, keep_base: bool) -> None:
    """把下好的 llm.rl.pt 换成 llm.pt。keep_base：原来的基础版留作 llm.base.pt，否则直接覆盖掉。"""
    rl, llm = local / "llm.rl.pt", local / "llm.pt"
    if not rl.exists():
        return
    if llm.exists() and keep_base:
        os.replace(llm, local / "llm.base.pt")
    os.replace(rl, llm)                  # 有旧的基础版 llm.pt 就直接覆盖，不留两份
    (local / MARK).write_text("rl\n", encoding="utf-8")
    print("LLM 换成了 RL 版（llm.rl.pt -> llm.pt）")


def main() -> int:
    from huggingface_hub import snapshot_download
    local = Path(LOCAL)
    full = "--skip" not in sys.argv
    is_rl = (local / MARK).exists() and (local / MARK).read_text(encoding="utf-8").strip() == "rl"
    ignore = [] if full else list(SKIP)
    if is_rl:
        ignore += ["llm.pt", "llm.rl.pt"]   # 已经换好了：别再下一遍
    if full:
        print("下载全部文件（包含 TensorRT 用的 onnx）")
    else:
        print("跳过推理用不到的文件：" + "、".join(SKIP))
    path = snapshot_download(REPO, local_dir=LOCAL, ignore_patterns=ignore or None)
    use_rl(local, keep_base=full or bool(os.environ.get("SF_COSY_KEEP_BASE")))
    print("模型在：%s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
