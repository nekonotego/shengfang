#!/bin/bash
# 声坊启动脚本（macOS）——不受支持，只留作参考。
# 声坊只支持 Windows：四个语音引擎都需要 NVIDIA 的 CUDA，这个脚本从没在现在的引擎上测过。
# Not supported: Shengfang is Windows-only. Kept for reference; untested with the current engines.
echo "Shengfang only supports Windows. This macOS launcher is unsupported and untested." >&2
set -e
cd "$(dirname "$0")"

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "正在安装 uv（用来准备 Python 环境）…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

if [ ! -d .venv ]; then
  echo "正在创建 Python 3.12 环境并安装依赖…"
  uv venv --python 3.12 .venv
  uv pip install --python .venv/bin/python -r requirements.txt
fi

mkdir -p models
BASE="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  if [ ! -f "models/$f" ]; then
    echo "正在下载模型文件 $f …"
    curl -L --fail -o "models/$f.part" "$BASE/$f"
    mv "models/$f.part" "models/$f"
  fi
done

(sleep 3 && open "http://127.0.0.1:7860") &
.venv/bin/python app.py
