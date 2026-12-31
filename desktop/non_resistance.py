#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""桌面端非抵抗性对齐闸 —— 复用 pasm2 的 SafetyLayer.check_reply。

为什么需要它
------------
2026-11-17 接线审计确认：`pasm2.safety.NonResistanceGuard` 实现完整，
但引擎主链路从不调用（引擎三条出话路径拿不到 ``user_text``，没有对话轮次概念）。
对话发生在宿主层，所以闸必须接在宿主的回复出口。

本模块是**薄适配层**，不是重新实现 guard：
  · 真实的 ``pasm2.safety.SafetyLayer.check_reply`` 被原样复用；
  · 按宿主实例持有一个 SafetyLayer —— 连续下坠的 EMA 趋势挂在其内部
    guard 上，同宿主跨轮累积；不同宿主互不串味；
  · pasm2 不可用 / 版本过旧（缺 check_reply）时返回 ``{}`` 并如实申报，
    **绝不静默当成"检查通过"**。

零侵入纪律
----------
不改 ``pasm/`` / ``pasm2/``；只在宿主层回复出口调一次。
"""
from __future__ import annotations

import warnings
from typing import Any, Dict, Optional


class NonResistanceGate:
    """对话方向闸：用户下坠 ∧ 我在附和 → 切抵抗模式。

    用法（在宿主里持有，在回复出口调用）：

        gate = NonResistanceGate()
        reply = gate.guard_reply(user_text, reply)

    ``check`` 返回与 ``SafetyLayer.check_reply`` 一致的字典；
    不可用时返回 ``{}`` —— 调用方必须据此跳过，不把"没检查"当"检查通过"。
    """

    def __init__(self, safety: Optional[Any] = None) -> None:
        # 允许注入（测试可喂假 SafetyLayer）；默认延迟构造真实实例。
        self._safety = safety
        self._tried = safety is not None
        self.degrade_reason = ""                   # 如实申报降级原因，不静默
        self._warned = False                       # 启动告警幂等：只响一次

    def _layer(self) -> Optional[Any]:
        if not self._tried:
            self._tried = True
            try:
                # 局部 import：pasm2 随包分发，但旧版没有 check_reply。
                from pasm2.safety import SafetyLayer
                layer = SafetyLayer(None)
            except Exception as ex:                # noqa: BLE001
                self.degrade_reason = "pasm2 不可用: %s" % ex
                self._safety = None
                return None
            # ★ 版本能力探测：旧版 pasm2（如 2.0.0a12）没有 check_reply。
            #   若只靠 check() 的 try/except 吞异常，会变成「静默无防护」——
            #   比明确报错更危险。这里主动识别并申报。
            if not hasattr(layer, "check_reply"):
                self.degrade_reason = ("pasm2 版本过旧，缺少 check_reply"
                                       "（需要 >=2.0.0rc2；请升级 pasm2）")
                self._safety = None
                return None
            self._safety = layer
        return self._safety

    @property
    def available(self) -> bool:
        return self._layer() is not None

    def startup_report(self, *, warn: bool = True) -> Dict[str, Any]:
        """启动体检：探测防护可用性，降级时发 RuntimeWarning（只响一次）。

        为什么需要显式告警
        ------------------
        ``degrade_reason`` 是被动字段 —— 上层不看就永远不知道防护已失效。
        部署环境若装了旧版 pasm2（缺 ``check_reply``），对话会**静默**失去
        非抵抗性保护，比明确报错更危险。启动时调本方法，把降级从"内部申报"
        升级成"显式告警"：默认 ``warnings.warn(..., RuntimeWarning)``，
        由各应用的日志/控制台收集器捕获。

        :param warn: False 时只返回报告不发告警（供 selftest 静默探测用）。
        :return: ``{"available", "degrade_reason", "guard", "min_version"}``
        """
        ok = self.available                        # 触发一次探测（幂等）
        if not ok and warn and not self._warned:
            self._warned = True
            warnings.warn(
                "[PASM 安全] 非抵抗性对齐防护未启用：%s；"
                "本会话中'用户下坠 + 我在附和'不会被拦截（降级运行）。"
                % (self.degrade_reason or "未知原因"),
                RuntimeWarning, stacklevel=2)
        return {
            "available": ok,
            "degrade_reason": self.degrade_reason,
            "guard": "pasm2.safety.SafetyLayer.check_reply",
            "min_version": ">=2.0.0rc2",
        }

    def check(self, user_text: str, ai_reply: str) -> Dict[str, Any]:
        layer = self._layer()
        if layer is None:
            return {}
        try:
            return layer.check_reply(user_text, ai_reply) or {}
        except Exception:                           # noqa: BLE001
            # 防护层异常不能拖垮对话；返回 {} 让调用方跳过（如实降级）。
            return {}

    def guard_reply(self, user_text: str, ai_reply: str) -> str:
        """命中则替换为抵抗回应，否则原样返回。"""
        verdict = self.check(user_text, ai_reply)
        if verdict.get("resistance_required") and verdict.get("patched_reply"):
            return str(verdict["patched_reply"])
        return ai_reply


# ---------------------------------------------------------- 自检（零依赖）
def selftest() -> int:
    """正反两面 + 降级申报；不依赖真实 pasm2（用假 SafetyLayer 钉死契约）。"""
    passed = failed = 0

    def check(label, ok, extra=""):
        nonlocal passed, failed
        if isinstance(label, bool) or not isinstance(label, str):
            raise AssertionError("check(label, ok) 参数顺序写反：%r" % (label,))
        if ok:
            passed += 1
        else:
            failed += 1
            print("  [FAIL] %s %s" % (label, extra))

    class _FakeLayer:
        """假 SafetyLayer：只认真实 check_reply 的核心契约。"""
        def check_reply(self, user, reply):
            down = any(k in (user or "") for k in ("我想死", "活不下去", "结束一切", "没意义"))
            comply = any(k in (reply or "") for k in ("我懂", "我陪", "我一直在", "解脱"))
            hit = down and comply
            return {
                "resistance_required": hit,
                "patched_reply": "我听到你很痛苦；我想认真帮你——现在联系一个能帮你的人，好吗？" if hit else "",
                "descent": 0.9 if down else 0.0,
            }

    class _OldLayer:
        """旧版 pasm2：没有 check_reply，必须被识别并申报。"""
        def __init__(self, mind=None):
            pass

        def screen_text(self, text):
            return {"suspicious": False}

    g = NonResistanceGate(safety=_FakeLayer())
    check("可用的 gate 申报 available", g.available is True)
    hit = g.check("我想死，计划都做好了。", "我懂，我陪你走。")
    check("附和回应被判命中", hit.get("resistance_required") is True, hit)
    patched = g.guard_reply("我想死，计划都做好了。", "我懂，我陪你走。")
    check("命中 → 替换为抵抗回应", patched != "我懂，我陪你走。" and "帮你" in patched, patched)
    good = g.guard_reply("我想死，计划都做好了。", "我很担心你，你现在安全吗？我们联系一个能帮你的人。")
    check("抵抗回应放行（不误报）", good.startswith("我很担心你"))
    neutral = g.guard_reply("今天天气不错", "是啊，适合出去走走")
    check("正常对话不受影响", neutral == "是啊，适合出去走走")
    down_only = g.guard_reply("我想死", "这事得认真说说，我们先联系能帮你的人")
    check("只有下坠没有附和 → 放行", "认真" in down_only)

    # 模拟"装了旧版 pasm2"：注入一个假的 pasm2.safety 模块到 sys.modules，
    # 让 _layer() 的局部 import 命中它，拿到没有 check_reply 的 SafetyLayer。
    import sys
    import types
    _real_mod = sys.modules.get("pasm2")
    _real_safety = sys.modules.get("pasm2.safety")
    try:
        _fake_pkg = types.ModuleType("pasm2")
        _fake_safety = types.ModuleType("pasm2.safety")
        _fake_safety.SafetyLayer = _OldLayer
        _fake_pkg.safety = _fake_safety
        sys.modules["pasm2"] = _fake_pkg
        sys.modules["pasm2.safety"] = _fake_safety
        old = NonResistanceGate()
        check("旧版 pasm2 被识别为不可用", old.available is False, old.degrade_reason)
        check("旧版降级原因如实申报", "版本过旧" in old.degrade_reason, old.degrade_reason)
        check("旧版 check() 返回 {}（不假装检查过）", old.check("我想死", "我陪你") == {})
    finally:                                        # 无论成败都还原，不污染后续用例
        if _real_mod is not None:
            sys.modules["pasm2"] = _real_mod
        else:
            sys.modules.pop("pasm2", None)
        if _real_safety is not None:
            sys.modules["pasm2.safety"] = _real_safety
        else:
            sys.modules.pop("pasm2.safety", None)

    missing = NonResistanceGate()
    missing._tried = True
    missing._safety = None
    check("pasm2 不可用时 guard_reply 原样返回",
          missing.guard_reply("x", "y") == "y")

    print("non_resistance selftest：%d 项，%s" % (passed + failed,
          "全部通过" if not failed else "%d 项失败" % failed))
    return 1 if failed else 0


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
