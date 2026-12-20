"""声坊 · 训练一个声音模型（Style-Bert-VITS2 JP-Extra），做成 AivisSpeech 用的 .aivmx。

声坊用 sbv2/.venv 的 Python 在后台跑它（不开窗口），工作目录是 sbv2/：
    python sbv2_runner.py --model mahiru --epochs 100 --batch 2 --status <状态.json>

学习数据（Data/<模型名>/raw/<风格>/*.wav 和 esd.list）由声坊事先放好。
四步：预处理 -> 训练 -> 转 ONNX 并打包 .aivmx -> 复制到输出文件夹（和 AivisSpeech 的模型文件夹）。
每一步的输出都写进日志；状态文件随时更新，声坊的界面读它显示进度。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

EPOCH_RE = re.compile(r"====> Epoch: (\d+), step: (\d+)")
# preprocess_all.py 某一步失败时只打日志、照样返回 0，得自己从输出里认出来
STEP_FAILED_RE = re.compile(r"Step \d+: \w+ failed")


class Runner:
    def __init__(self, args):
        self.a = args
        self.status_path = Path(args.status)
        self.state = {"phase": "准备", "step": 0, "steps": 4, "epoch": 0, "epochs": args.epochs,
                      "started": time.time(), "result": "", "installed_to": "", "error": "", "done": False}
        self.py = sys.executable

    def save(self, **kw):
        self.state.update(kw, updated=time.time())
        tmp = self.status_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.status_path)

    def run(self, cmd: list[str], watch_epochs: bool = False) -> None:
        print("$ " + " ".join(cmd), flush=True)
        # PyTorch 2.6 起 torch.load 默认只收纯权重；风格那一步用的说话人模型（pyannote）是老格式的
        # 完整存档，来自 Style-Bert-VITS2 指定的仓库，所以照旧允许。
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1",
                   TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD="1")
        failed = []
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", env=env)
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            if STEP_FAILED_RE.search(line):
                failed.append(STEP_FAILED_RE.search(line).group(0))
            m = EPOCH_RE.search(line) if watch_epochs else None
            if m:
                self.save(epoch=int(m.group(1)))
        if proc.wait() != 0:
            raise RuntimeError(f"{Path(cmd[1]).name} 失败了（返回 {proc.returncode}），详情见日志")
        if failed:
            raise RuntimeError(f"{Path(cmd[1]).name}：{failed[0]}，详情见日志")

    def main(self) -> int:
        a = self.a
        data = Path("Data") / a.model
        try:
            if not (data / "esd.list").is_file():
                raise RuntimeError(f"找不到学习数据 {data / 'esd.list'}")
            self.save(phase="预处理（重采样、读音、BERT 特征、风格）", step=1)
            self.run([self.py, "preprocess_all.py", "-m", a.model, "-b", str(a.batch), "-e", str(a.epochs),
                      "-s", str(a.save_every), "--use_jp_extra", "--yomi_error", "skip",
                      "--num_processes", str(max(1, (os.cpu_count() or 2) // 2))])

            # 训练脚本从 config.yml 读模型名和数据位置（Style-Bert-VITS2 自己的界面也是这样先改它）
            cfg = Path("config.yml")
            if cfg.is_file():
                import yaml

                y = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
                y["model_name"] = a.model
                y["dataset_path"] = str(data)
                cfg.write_text(yaml.dump(y, allow_unicode=True), encoding="utf-8")

            self.save(phase="训练", step=2)
            train = ["train_ms_jp_extra.py", "--config", str(data / "config.json"),
                     "--model", str(data), "--no_progress_bar"]
            if sys.platform == "win32":    # Windows 的 PyTorch 建不出 gloo：单卡改走 sbv2_onegpu.py
                train = [str(Path(__file__).with_name("sbv2_onegpu.py"))] + train
            self.run([self.py] + train, watch_epochs=True)

            self.save(phase="转成 ONNX，打包 .aivmx", step=3)
            assets = Path("model_assets") / a.model
            latest = max(assets.glob("*.safetensors"), key=lambda p: p.stat().st_mtime, default=None)
            if latest is None:
                raise RuntimeError(f"训练结束了，但 {assets} 里没有模型文件")
            self.run([self.py, "convert_onnx.py", "--model", str(latest), "--aivmx", "--force-convert"])
            aivmx = latest.with_suffix(".aivmx")
            if not aivmx.is_file():
                raise RuntimeError("没有生成 .aivmx 文件，详情见日志")

            self.save(phase="复制模型", step=4)
            out_dir = Path(a.out)
            out_dir.mkdir(parents=True, exist_ok=True)
            result = out_dir / f"{a.model}.aivmx"
            shutil.copy2(aivmx, result)
            installed = ""
            # AivisSpeech 装在这台电脑上的话，直接放进它的模型文件夹：重开 AivisSpeech 就能用
            appdata = os.environ.get("APPDATA")
            if appdata and Path(appdata, "AivisSpeech-Engine").is_dir():
                models = Path(appdata, "AivisSpeech-Engine", "Models")
                models.mkdir(exist_ok=True)
                shutil.copy2(aivmx, models / f"{a.model}.aivmx")
                installed = str(models / f"{a.model}.aivmx")
            self.save(phase="完成", step=4, result=str(result.resolve()), installed_to=installed, done=True)
            return 0
        except Exception as e:  # noqa: BLE001  状态里要有原因，界面才能告诉人
            print(f"ERROR: {e}", flush=True)
            self.save(error=str(e), done=True)
            return 1


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--batch", type=int, default=2)
    p.add_argument("--save-every", type=int, default=1000)
    p.add_argument("--status", required=True)
    p.add_argument("--out", required=True)
    sys.exit(Runner(p.parse_args()).main())
