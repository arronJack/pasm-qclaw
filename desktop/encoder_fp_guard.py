"""编码器指纹旁路（零侵入）——换编码器/改特征方案时的"旧记忆串味"诚实告警。

## 为什么需要（2026-11-24 前提核验结论）

11-23 根因修复报告提出"指纹告警尚未接到记忆落盘层，要旁路写 .encoder_fp.json"，
但 11-24 实跑核验澄清了两条真实链路：

1. **桌面实时 V2 链（Pasm2Voice / Pasm2EngineAdapter）不落盘** —— 128 维编码器向量
   只在内存，没有 save/load 时刻，指纹告警在这条链上无处可挂（挂了就是悬空代码）。
2. **真正落 repr_vec 的链（pasm2/compat.py::WrappedEngine.save → harness.save_state）**
   用的是固定 8 维 `HashEmbedding`，与 `PASM_ENTITY_ENCODER` 无关 → **不会因换编码器串味**。

所以本模块**不假装桌面有落盘**，而是提供一个**通用、自证、零侵入**的旁路能力：
任何"用 128 维 Pasm2Voice 编码器 + harness.save_state 落盘"的调用方（含将来若启用
语义档的实时落盘、离线评测、自建持久化），在 save 时 `record()`、load 前 `check()`，
即可在编码器/特征方案变化时得到**结构化告警**，而不是静默变傻。

## 设计原则

- **零侵入**：不 import 也不修改 `pasm2/` 与 `pasm/` 任何文件；只读 state 文件的同目录旁路。
- **只提示不改向量**：check 只返回判定，绝不改写 repr_vec、绝不吞异常。
- **失败诚实**：sidecar 缺失/损坏/编码不匹配 → 明确状态，不猜"兼容"。
- **可自证**：`selftest()` 含负对照（改坏参数 → 必须告警），证明不是恒绿橡皮图章。

## 用法

```python
from encoder_fp_guard import record, check

# save_state(path) 之后：
record(state_path, voice.enc)            # 写 state_path + ".encoder_fp.json"

# load_state(path) 之前：
v = check(state_path, voice.enc)
if v["status"] == "mismatch":
    log.warning(v["message"])            # 旧记忆可能不在同一空间，提示重置/迁移
```
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

_SIDECAR_SUFFIX = ".encoder_fp.json"
_SCHEMA = "pasm-encoder-fp-1"


def _fp_of(encoder: Any) -> Optional[str]:
    """取编码器指纹；无 fingerprint() 的旧对象返回 None（诚实，不臆造）。"""
    fn = getattr(encoder, "fingerprint", None)
    if not callable(fn):
        return None
    try:
        fp = fn()
    except Exception:
        return None
    return str(fp) if fp else None


def _meta_of(encoder: Any) -> Dict[str, Any]:
    """编码器的可申报元信息（用于人读，不参与判定）。"""
    out: Dict[str, Any] = {}
    out["dim"] = int(getattr(encoder, "dim", -1))
    out["semantic"] = bool(getattr(encoder, "embedding_semantic", False))
    out["degraded"] = bool(getattr(encoder, "degraded", False))
    return out


def sidecar_path(state_path: str) -> str:
    """给 state 文件路径推导指纹旁路文件名（同目录，后缀追加，不覆盖 state）。"""
    return os.path.abspath(state_path) + _SIDECAR_SUFFIX


def record(state_path: str, encoder: Any) -> Dict[str, Any]:
    """在 state 落盘后记录当前编码器指纹到旁路文件。

    返回结构化结果；写失败如实报 status=error，不吞异常成"成功"。
    """
    fp = _fp_of(encoder)
    payload = {
        "schema": _SCHEMA,
        "encoder_fingerprint": fp,
        "encoder": _meta_of(encoder),
        "state_file": os.path.basename(os.path.abspath(state_path)),
    }
    path = sidecar_path(state_path)
    try:
        parent = os.path.dirname(path) or "."
        os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2, sort_keys=True)
        return {"ok": True, "status": "recorded", "path": path,
                "fingerprint": fp}
    except Exception as ex:  # noqa: BLE001 - 如实回报，不静默
        return {"ok": False, "status": "error",
                "message": "写指纹旁路失败: %s" % ex, "path": path}


def check(state_path: str, encoder: Any) -> Dict[str, Any]:
    """load_state 之前比对旁路指纹与当前编码器。

    状态机（`status`）：
      - ``match``    —— 指纹一致，可安全加载；
      - ``mismatch`` —— 编码器/特征方案变了，旧 repr_vec 可能不在同一空间（**告警**）；
      - ``no_sidecar``—— 旧 state 无旁路（历史数据），无法判定，提示"未知，建议记录"；
      - ``no_fingerprint`` —— 当前编码器无 fingerprint()，无法判定（诚实）；
      - ``error``    —— 旁路损坏/读取失败。

    永不抛异常；永远返回结构化 dict 供调用方决定日志级别/UI 提示。
    """
    cur = _fp_of(encoder)
    path = sidecar_path(state_path)
    if not os.path.exists(os.path.abspath(state_path)):
        return {"ok": False, "status": "no_state",
                "message": "state 文件不存在，无从比对", "path": path}
    if not os.path.exists(path):
        return {"ok": True, "status": "no_sidecar",
                "message": "旧 state 无指纹旁路，兼容性未知；建议 record() 一次",
                "path": path}
    try:
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "status": "error",
                "message": "指纹旁路损坏: %s" % ex, "path": path}
    if saved.get("schema") != _SCHEMA:
        return {"ok": False, "status": "error",
                "message": "指纹旁路 schema 不匹配: %r" % saved.get("schema"),
                "path": path}
    old = saved.get("encoder_fingerprint")
    if cur is None:
        return {"ok": False, "status": "no_fingerprint",
                "message": "当前编码器无 fingerprint()，无法比对；?"
                           "旧指纹=%s" % old, "path": path, "saved": old}
    if old == cur:
        return {"ok": True, "status": "match", "path": path,
                "fingerprint": cur, "encoder": saved.get("encoder", {})}
    return {"ok": False, "status": "mismatch", "path": path,
            "saved": old, "current": cur,
            "message": "编码器指纹变化（%s → %s）：旧记忆 repr_vec 可能不在同一向量空间，"
                       "检索会静默变差。建议重置记忆或重新灌入历史，"
                       "不要直接沿用旧 state。" % (old, cur)}


def selftest() -> str:
    """自证：含负对照（参数改坏→必须 mismatch），证明 check 非恒绿。"""
    import sys
    import tempfile

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from pasm2_voice import TextEncoder

    tmp = tempfile.mkdtemp(prefix="encfp_")
    state = os.path.join(tmp, "pasm2-state.json")
    with open(state, "w", encoding="utf-8") as f:
        f.write("{}")  # 只需文件存在

    checks: list = []

    # 1) record → check 一致
    e1 = TextEncoder()
    r = record(state, e1)
    v = check(state, e1)
    checks.append(("record+match", r["ok"] and v["status"] == "match"))

    # 2) 负对照：dim 改了 → 必须 mismatch（证明不是恒绿）
    e2 = TextEncoder(dim=256)
    v2 = check(state, e2)
    checks.append(("负对照 dim→mismatch", v2["status"] == "mismatch"))

    # 3) 负对照：权重改了 → mismatch
    e3 = TextEncoder(w_word=9.0)
    v3 = check(state, e3)
    checks.append(("负对照 weight→mismatch", v3["status"] == "mismatch"))

    # 4) hash 编码器现在有指纹（补齐接口缺陷）
    checks.append(("hash 有 fingerprint", bool(e1.fingerprint())))

    # 5) 无 sidecar → no_sidecar（诚实，不臆断兼容）
    state2 = os.path.join(tmp, "fresh-state.json")
    with open(state2, "w", encoding="utf-8") as f:
        f.write("{}")
    v4 = check(state2, e1)
    checks.append(("无旁路→no_sidecar", v4["status"] == "no_sidecar"))

    # 6) 损坏旁路 → error，不静默兼容
    with open(sidecar_path(state2), "w", encoding="utf-8") as f:
        f.write("{bad json")
    v5 = check(state2, e1)
    checks.append(("损坏旁路→error", v5["status"] == "error"))

    n_ok = sum(1 for _, ok in checks if ok)
    lines = ["encoder_fp_guard selftest: %d/%d" % (n_ok, len(checks))]
    lines += ["  [%s] %s" % ("OK" if ok else "FAIL", name)
              for name, ok in checks]
    return "\n".join(lines)


def selftest_ok() -> bool:
    """给调用方/探针用的结构化判定（不靠解析字符串）。"""
    return "FAIL" not in selftest()


if __name__ == "__main__":
    print(selftest())
    raise SystemExit(0 if selftest_ok() else 1)
