"""声坊 · 在 Windows 上用一张显卡跑 Style-Bert-VITS2 的训练脚本。

它的训练脚本按多卡写：先 init_process_group（Windows 上用 gloo），再把模型包进
DistributedDataParallel。可是新版 PyTorch 的 Windows 包建不出 gloo 设备
（makeDeviceForHostname(): unsupported gloo device），而能用 gloo 的旧版 PyTorch 又不支持
RTX 50 系显卡。只有一张卡时根本不需要进程间通信，所以这里：

- 进程组用 PyTorch 自带的单进程「fake」后端（barrier、all_reduce 都是空操作）；
- DistributedDataParallel 换成只转发的壳，保留 .module，存出来的权重键名和原来一样。

用法（工作目录是 sbv2/）：python sbv2_onegpu.py train_ms_jp_extra.py <原来的参数>
"""
import runpy
import sys

import torch
import torch.distributed as dist
from torch.testing._internal.distributed.fake_pg import FakeStore


class OneGPU(torch.nn.Module):
    """DistributedDataParallel 的替身：只有一张卡，什么都不用同步。"""

    def __init__(self, module, *args, **kwargs):
        super().__init__()
        self.module = module

    def forward(self, *args, **kwargs):
        return self.module(*args, **kwargs)


def _init_process_group(*args, **kwargs):
    return _orig_init(backend="fake", store=FakeStore(), rank=0, world_size=1)


_orig_init = dist.init_process_group
dist.init_process_group = _init_process_group
torch.nn.parallel.DistributedDataParallel = OneGPU
torch.nn.parallel.distributed.DistributedDataParallel = OneGPU

if __name__ == "__main__":
    import os

    sys.path.insert(0, os.getcwd())        # 训练脚本 import 的 default_style 等模块在 sbv2/ 里
    script = sys.argv[1]
    sys.argv = sys.argv[1:]
    runpy.run_path(script, run_name="__main__")
