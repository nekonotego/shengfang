"""下载 CosyVoice 3 的权重。默认跳过推理路径用不到的文件。

单独写成 .py 而不是塞在 .bat 里：bat 里的长命令行很容易被引号弄坏，
而且这样跳过哪些文件、为什么跳过，看代码就清楚。
"""
import sys

REPO = "FunAudioLLM/Fun-CosyVoice3-0.5B-2512"
LOCAL = "pretrained_models/Fun-CosyVoice3-0.5B"

# 这三个文件推理时不会被加载，省下约 4.3 GB
SKIP = [
    "llm.rl.pt",                         # 代码里零引用
    "speech_tokenizer_v3.batch.onnx",    # 只在环境变量 onnx_path 设了时才用（训练路径）
    "flow.decoder.estimator.fp32.onnx",  # 只用来生成 TensorRT 引擎
]


def main() -> int:
    from huggingface_hub import snapshot_download
    skip = "--skip" in sys.argv
    kw = {"ignore_patterns": SKIP} if skip else {}
    if skip:
        print("跳过推理用不到的文件：" + "、".join(SKIP))
    else:
        print("下载全部文件（包含 TensorRT 用的 onnx）")
    path = snapshot_download(REPO, local_dir=LOCAL, **kw)
    print("模型在：%s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
