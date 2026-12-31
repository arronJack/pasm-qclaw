# -*- coding: utf-8 -*-
"""桌面端可选云记忆（P1 账号接入）：平台地址 + API Key + 用户标识。

定位：**默认关闭、本地优先**。只有设置里显式勾选「开启云同步记忆」并填好
平台地址与 API Key，才会把用户的发言以 **best-effort 后台线程**推送到
PASM 平台（`server/`，`docs/platform_transition.md` P0/P1 记忆 API）；任何
网络/服务失败只记日志，**绝不阻断本地对话**，也不会把本地历史改写到云端。

账号字段（存本机 config.json，与其它设置同一份）：
  · `platform_url`   平台地址，如 `http://127.0.0.1:8000`
  · `platform_key`   租户 API Key（`pk_…`，由平台 `/v1/admin/tenants` 发放）
  · `cloud_sync`     开关，默认 False
  · `cloud_user_id`  本机用户标识；首次开启时自动生成 `desktop-…`，可在多台
                     设备上改成同一个值以共享同一份云记忆

自动补同步（P1.3）：开关已开但地址/Key 还没配全时，用户发言先落到本机
`cloud_pending.json`（有界，保留最近 200 条）；等配置补全并保存（或调用
`resume_async`）时按顺序补推；同时把本地 V2 已记下的用户原话去重补推一遍，
让开启云同步前/开启时段的记忆也能到云端（多设备立即对齐）。

实时心境同源（P1.4）：桌面把 `Pasm2Voice.digest()` 算出的**实时心境**
（valence / arousal）随发言一起推（`observe(..., mood=...)` → 请求体 `mood`），
或由 `set_mood` 单独推（`POST /v1/memory/mood`）。云端在 30 分钟内用这份快照
作为替身心境行（`mood_source=desktop`），与桌面实时心境同一个值；过期/没推过
才退回按记忆条目算。心境是**实时值**，不进待补队列（补推时它已经过期）。
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import Counter
from typing import Dict, List, Optional

DEFAULT_TIMEOUT = 4.0
PENDING_MAX = 200            # 待补队列上限（与 V2 用户原话窗口 200 一致）
_UA = "pasm-desktop-cloud/1.0"
_PENDING_LOCK = threading.RLock()


class CloudMemoryError(Exception):
    """云记忆调用失败（网络错误 / HTTP 错误 / 响应不是 JSON）。"""


def ensure_user_id(cfg: dict) -> str:
    """取（必要时生成并写回）本机云用户标识。"""
    uid = str(cfg.get("cloud_user_id") or "").strip()
    if not uid:
        uid = "desktop-" + uuid.uuid4().hex[:12]
        cfg["cloud_user_id"] = uid
    return uid


def clean_mood(mood) -> Optional[Dict[str, float]]:
    """归一化实时心境为 `{"valence": v, "arousal": a}`；非 dict / 非有限数返回 None。"""
    if not isinstance(mood, dict):
        return None
    try:
        v = float(mood.get("valence"))            # type: ignore[arg-type]
        a = float(mood.get("arousal") or 0.0)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(v) and math.isfinite(a)):
        return None
    return {"valence": max(-1.0, min(1.0, v)), "arousal": max(0.0, min(1.0, a))}


def mood_from_voice(voice) -> Optional[Dict[str, float]]:
    """从桌面 V2 语音层取**实时心境**（`Pasm2Voice.digest()` 的 valence/arousal）。

    拿不到（非 V2 / 没引擎 / 异常）返回 None —— 调用方就不带 mood 推，云端退回记忆条目心境。
    """
    try:
        d = voice.digest() if (voice is not None and hasattr(voice, "digest")) else None
    except Exception:                              # noqa: BLE001
        return None
    if not isinstance(d, dict) or d.get("valence") is None:
        return None
    return clean_mood({"valence": d.get("valence"), "arousal": d.get("arousal")})


class CloudMemoryClient:
    """平台记忆 API 的最小客户端（纯标准库 urllib，零新依赖）。"""

    def __init__(self, base_url: str, api_key: str, user_id: str = "",
                 timeout: float = DEFAULT_TIMEOUT) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.user_id = (user_id or "").strip() or "default"
        self.timeout = float(timeout)

    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def _req(self, method: str, path: str, body=None):
        if not self.configured():
            raise CloudMemoryError("未配置平台地址或 API Key")
        data = None
        headers = {"X-API-Key": self.api_key, "User-Agent": _UA,
                   "Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + path, data=data,
                                     method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                return json.loads(raw or "{}")
        except urllib.error.HTTPError as ex:
            detail = ""
            try:
                detail = ex.read().decode("utf-8", "replace")[:200]
            except Exception:                       # noqa: BLE001
                pass
            raise CloudMemoryError("HTTP %s %s" % (ex.code, detail or ex.reason)) from None
        except Exception as ex:                     # noqa: BLE001
            raise CloudMemoryError(str(ex)) from None

    def _user_path(self, suffix: str) -> str:
        return "/v1/memory/%s%s" % (urllib.parse.quote(self.user_id, safe=""), suffix)

    # ---- API ----
    def ping(self) -> dict:
        """校验地址与 Key（GET /v1/me）。"""
        return self._req("GET", "/v1/me")

    def observe(self, text: str, mood: Optional[Dict[str, float]] = None) -> dict:
        body: Dict[str, object] = {"user_id": self.user_id, "text": text}
        m = clean_mood(mood)
        if m is not None:
            body["mood"] = m
        return self._req("POST", "/v1/memory/observe", body)

    def set_mood(self, valence: float, arousal: float) -> dict:
        """只推实时心境快照（不写记忆条目、不占 observe 配额）。"""
        return self._req("POST", "/v1/memory/mood",
                         {"user_id": self.user_id, "valence": float(valence),
                          "arousal": float(arousal)})

    def digest(self, max_items: int = 6) -> dict:
        return self._req("GET", "%s?max_items=%d" % (self._user_path("/digest"),
                                                     max(1, int(max_items))))

    def items(self, limit: int = 50) -> dict:
        return self._req("GET", "%s?limit=%d" % (self._user_path("/items"),
                                                 max(1, int(limit))))

    def forget(self) -> dict:
        return self._req("DELETE", self._user_path(""))


def client_from_cfg(cfg: dict, timeout: float = DEFAULT_TIMEOUT):
    """按配置构造客户端；**开关未开或地址/Key 不全 → 返回 None**（默认不发请求）。"""
    if not bool((cfg or {}).get("cloud_sync")):
        return None
    c = CloudMemoryClient((cfg or {}).get("platform_url") or "",
                          (cfg or {}).get("platform_key") or "",
                          (cfg or {}).get("cloud_user_id") or "", timeout=timeout)
    return c if c.configured() else None


# ---------------- 待补队列（开关开着但还没配全时的「自动补同步」） ----------------
def _load_pending(path: str) -> List[str]:
    if not path:
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = data.get("pending") or []
        if not isinstance(data, list):
            return []
        items = [str(x).strip() for x in data if str(x or "").strip()]
        return items[-PENDING_MAX:]
    except Exception:                              # noqa: BLE001 —— 文件不存在/损坏都当空
        return []


def _save_pending(path: str, items: List[str]) -> None:
    if not path:
        return
    clean = [str(x).strip() for x in (items or []) if str(x or "").strip()][-PENDING_MAX:]
    try:
        d = os.path.dirname(os.path.abspath(path))
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"pending": clean}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:                              # noqa: BLE001
        logging.debug("云同步待补队列写入失败（不影响本地对话）", exc_info=True)


def pending_count(path: str) -> int:
    with _PENDING_LOCK:
        return len(_load_pending(path))


def enqueue_pending(path: str, text: str, limit: int = PENDING_MAX) -> int:
    """把一条发言放进本机待补队列（有界：只留最近 limit 条），返回队列长度。"""
    t = str(text or "").strip()
    if not path:
        return 0
    with _PENDING_LOCK:
        items = _load_pending(path)
        if t:
            items.append(t)
        items = items[-max(1, int(limit)):]
        _save_pending(path, items)
        return len(items)


def flush_pending(cfg: dict, pending_path: str = "",
                  timeout: float = DEFAULT_TIMEOUT) -> Optional[Dict[str, int]]:
    """同步版：把待补队列按顺序补推到云端。

    返回 `{"sent", "failed", "remaining"}`；配置仍不齐/未开开关返回 None（不动队列）。
    遇到网络失败立即停手并保留失败及之后的条目（下次再补，不丢顺序）。
    """
    cli = client_from_cfg(cfg, timeout=timeout)
    if cli is None:
        return None
    with _PENDING_LOCK:
        items = _load_pending(pending_path)
        if not items:
            return {"sent": 0, "failed": 0, "remaining": 0}
        sent = 0
        fail_at = len(items)
        for i, t in enumerate(items):
            try:
                cli.observe(t)
                sent += 1
            except Exception:                      # noqa: BLE001
                fail_at = i
                break
        remaining = items[fail_at:]
        if sent:
            _save_pending(pending_path, remaining)
        return {"sent": sent, "failed": len(items) - sent, "remaining": len(remaining)}


def _local_tail(local_texts, limit: int) -> List[str]:
    out = [str(t).strip() for t in (local_texts or []) if str(t or "").strip()]
    return out[-max(1, int(limit)):]


def _dedupe_against_cloud(cli: "CloudMemoryClient", texts: List[str]) -> List[str]:
    """云端已有的文本（按次数）不重复补推；查不到就以「全推」保守处理。"""
    try:
        res = cli.items(limit=PENDING_MAX)
        cloud = [str(it.get("text") or "") for it in (res.get("items") or [])]
    except Exception:                              # noqa: BLE001
        return list(texts)
    have = Counter(cloud)
    out: List[str] = []
    for t in texts:
        if have.get(t, 0) > 0:
            have[t] -= 1
            continue
        out.append(t)
    return out


def resume_async(cfg: dict, pending_path: str = "", local_texts=None,
                 limit: int = PENDING_MAX, mood: Optional[Dict[str, float]] = None):
    """配置补全/开启云同步后的「自动补同步」（后台守护线程，best-effort）。

    做两件事：① 按顺序补推本机待补队列；② 把本地已有用户发言（V2 语音层记下的
    `_utterances`，取最近 limit 条）去重后补推，使开启云同步之前的记忆也能到云端。
    另外若给了 `mood`（当前实时心境），配全时顺手推一次心境快照（P1.4 同源）。
    开关没开 → 返回 None（什么都不做）；开关开着但配置仍不齐 → 把 local_texts
    也塞进待补队列（等下次配全再补），返回 None（心境不排队：补推时已过期）。
    """
    if not bool((cfg or {}).get("cloud_sync")):
        return None
    local = _local_tail(local_texts, limit)
    m = clean_mood(mood)
    cli = client_from_cfg(cfg)
    if cli is None:
        if pending_path:
            for t in local:
                enqueue_pending(pending_path, t, limit=limit)
        return None

    def _run() -> None:
        try:
            flush_pending(cfg, pending_path)
        except Exception:                          # noqa: BLE001
            logging.debug("云记忆待补队列补推失败（不影响本地对话）", exc_info=True)
        try:
            cli2 = client_from_cfg(cfg)
            if cli2 is None:
                return
            if m is not None:
                try:
                    cli2.set_mood(m["valence"], m["arousal"])
                except Exception:                  # noqa: BLE001 —— 心境 best-effort
                    logging.debug("云记忆心境同步失败（不影响本地对话）", exc_info=True)
            if not local:
                return
            todo = _dedupe_against_cloud(cli2, local)
            for i, t in enumerate(todo):
                try:
                    cli2.observe(t)
                except Exception:                  # noqa: BLE001
                    if pending_path:
                        for rest in todo[i:]:
                            enqueue_pending(pending_path, rest, limit=limit)
                    raise
        except Exception:                          # noqa: BLE001
            logging.debug("云记忆本地历史补推失败（不影响本地对话）", exc_info=True)

    th = threading.Thread(target=_run, daemon=True, name="pasm-cloud-resume")
    th.start()
    return th


def sync_text_async(cfg: dict, text: str, pending_path: str = "",
                    mood: Optional[Dict[str, float]] = None):
    """把一句用户发言 best-effort 推到云端（后台守护线程；失败只记日志）。

    带 `mood`（桌面实时心境）时随本次 observe 一起推 → 云端替身心境与桌面同源。
    返回线程对象供测试 join；开关未开 / 配置错时：开关开着但地址或 Key 还没配全
    → 先放进本机待补队列（`pending_path` 给了才存），配全后由 `resume_async` 补推；
    开关未开 / 空文本 → 返回 None（什么都不做）。
    """
    t = str(text or "").strip()
    if not t:
        return None
    cli = client_from_cfg(cfg)
    if cli is None:
        if pending_path and bool((cfg or {}).get("cloud_sync")):
            enqueue_pending(pending_path, t)
        return None

    def _run() -> None:
        try:
            cli.observe(t, mood=clean_mood(mood))
        except Exception:                           # noqa: BLE001
            logging.debug("云记忆同步失败（不影响本地对话）", exc_info=True)

    th = threading.Thread(target=_run, daemon=True, name="pasm-cloud-sync")
    th.start()
    return th
