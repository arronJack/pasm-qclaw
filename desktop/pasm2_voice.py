# -*- coding: utf-8 -*-
"""pasm2_voice —— 兼容门面：唯一实现已迁到 `pasm2.voice`（2026-12-31 平台化 P1）。

桌面侧（`pasm2_bridge` / `encoder_fp_guard` / 存量探针）仍按 `import pasm2_voice` 取它。
本文件不保留任何实现，只把属性读写转发到 `pasm2.voice` 模块对象本身——
所以探针对本模块做的 monkeypatch（`pasm2_voice._FACT_PAT = ...`、
`pasm2_voice._is_fact_line = ...`）落在唯一实现上，语义与迁移前一致。
"""
from __future__ import annotations

import sys
import types

from pasm2 import voice as _impl


class _VoiceShim(types.ModuleType):
    def __getattr__(self, name):           # 读：本模块字典没有的 → 唯一实现
        return getattr(_impl, name)

    def __setattr__(self, name, value):    # 写：探针 monkeypatch 转发到唯一实现
        if name.startswith("__") and name.endswith("__"):
            types.ModuleType.__setattr__(self, name, value)
        else:
            setattr(_impl, name, value)

    def __dir__(self):
        return sorted(set(globals()) | set(dir(_impl)))


sys.modules[__name__].__class__ = _VoiceShim
