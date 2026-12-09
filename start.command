#!/bin/bash
# 声坊启动脚本（macOS）。双击运行；第一次会自动安装环境并下载模型（约 350 MB）。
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
