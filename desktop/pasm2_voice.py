"""pasm2_voice —— 桌面端 V2 认知引擎的「感知 + 自然表达」层（实验，v0.31.13）。

为什么需要它（2026-09-29 复盘发现的三个真实缺口）
--------------------------------------------------
1. **引擎学不到对话**：`_grow()` 只喂 GridWorld 的随机观测，用户说的话从没进过
   认知引擎 → V2 的上下文预测在真实对话里"没料可预测"。
2. **V2 不参与回复**：回复要么走 LLM，要么走 `offline_brain.py` 的关键词预设句表
   （`MOOD`/`ASK`/`TRAITS` 固定答句 + `if any(w in text ...)` 分支）。
3. **从不睡眠**：桌面从不调引擎的 `sleep()` → 符号化/记忆图巩固/DMN 永不运行。

本模块把这三条补上，原则是**"状态驱动，而不是问答表"**：
- `TextEncoder`：中文（字 + 双字组，去停用词）+ 英文词的**特征哈希**编码。
  同一句话必得同一向量；措辞相近的句子会自然靠拢（参数经实验标定，见
  `CONV_ENGINE_KW` 注释），因此"同一个话题被反复提起"能聚成同一象量。
- `Pasm2Voice.perceive()`：把用户这一句真正喂进认知引擎（`observe` + `tell`
  外部指称），让预测器/记忆图/符号化在真实对话中积累。
- `Pasm2Voice.digest()`：读出引擎**当前真有的**认知状态（情绪/躯体标记、
  预测分布、记忆图联想、自传体情节、符号、双系统慢思）。**引擎没有的一律
  None，绝不编造**。
- `Pasm2Voice.compose()`：**无 LLM** 时的自然表达 —— 由上面的状态决定"说什么、
  用什么语气"，句式池按状态加权抽样并做近期去重，因此同一句输入不会每次
  回一模一样的句子。内容只引用引擎里真有的词与经历（`known_terms()` 白名单）；
  三角校验不过就**如实说拿不准**。

能力边界（诚实申报，别吹）
--------------------------
V2 的"上下文预测"是**象量序列**层面的条件分布（符号化之前），不是语言模型：
它不会百科问答，也不能凭空生成任意自然语言。它能做到的是——**记得住、串得起
关联、有真实情绪、会如实说不知道**。所以无 LLM 档的定位是"一个记得你的本地
伙伴"，而非"小百科"。要知识广度仍需 LLM；本层的作用是**让 LLM 那个档也更懂你**，
以及**在没有 LLM 时也不至于退化成关键词答句表**。
"""
from __future__ import annotations

import hashlib
import os
import random
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

__all__ = ["TextEncoder", "SemanticTextEncoder", "make_encoder",
           "Pasm2Voice", "CONV_ENGINE_KW", "CONV_LATENT_DIM"]

#: 对话感知专用的引擎参数（**只影响桌面 V2 会话**，内核 brainwide profile 不变）。
#:
#: 为什么需要：内核默认 `entity_latent_dim=8 / create_threshold=0.72` 是按
#: "随机初始化潜空间 + 余弦" 标定的；而**文本特征哈希余弦的尺度低得多**
#: （相近句 ~0.3-0.9，无关句 ~0.03-0.4）。直接套用会让每句话都变成新象量，
#: 记忆与预测都长不出来。2026-09-29 实验标定（8 话题 × 4 种说法，见
#: docs/pasm2/V2-EXPRESSION.md）：潜维 128 + 阈值 0.22 时类间均值 ≈ 0.05，
#: 同话题**词面重合够多**的句子（同句 / 加语气词 / 换同义说法）能聚成一类；
#: 潜维 8/16/32/64 的哈希碰撞太多（无关句被误并成同一概念）。
#:
#: ⚠️ 诚实边界：这是**词面**模型，没有真嵌入。字面毫无交集的两句同话题话
#: （如「猫很黏人」vs「我家猫咪很可爱」）**分不到一类** —— 这是固有上限，
#: 需真嵌入模型才能解决，留给 V2.x。因此表达层**不依赖聚类完美**：它同时用
#: 用户原话、记忆图邻居、自传体情节、情绪与预测多路证据，聚类略糙只表现为
#: "某个概念积累得慢一点"，不会让回复崩坏。
#:
#: ⚠️ 2026-11-24 聚类死锁修复（P0，用户拍板 A；B 已回滚）：brainwide profile
#: 强制开启的 pattern_separation 把本档标定架空——sep_new 要求桶 sample_count≥10
#: 才允许归桶，而归桶是 count 唯一增长途径（冷启动 count=1）→ 每句强制新建桶
#: （实测 32 句 32 桶、sleep 合并需 sim≥0.92 永不触发）。
#: 曾尝试核心修 sep_new 门槛（B 方案），但与 stage3「模糊区+样本少→新建」语义
#: 正面冲突（stage3 17 项中 1 项失败）→ 已回滚，核心 pasm2/ 保持原样、零侵入。
#: 最终落地 A：桌面 bridge 构造 Pasm2Voice 时**显式** disable_pattern_separation=True，
#:   关 registry.use_pattern_separation（文本嵌入同话题 sim 0.48~0.69 达不到 merge
#:   线 0.92，未成熟期分离仍会从第 3 句起分裂话题桶；实测 16 桶/纯度 0.28）。
#:   **默认参数保持 False**——bench/LoCoMo 评测依赖 sep 开时的细粒度分桶，实测
#:   默认关会让语义档检索 30.45%→2.86%（十倍崩盘），不能污染评测口径。
#: 真嵌入可选注入（`PASM_ENTITY_ENCODER=semantic`）但**勿沿用 0.22 阈值**——
#: 语义无关句余弦 0.23~0.56 全高于它，会灾难误聚（1 桶吞全部话题）；
#: 若启用需联动重标定（≈0.5，见 analysis/PASM-深挖-桌面聚类死锁与语义档真实收益-2026-11-24.md）。
CONV_LATENT_DIM = 128
CONV_ENGINE_KW: Dict[str, Any] = {
    "entity_latent_dim": CONV_LATENT_DIM,
    "entity_create_threshold": 0.22,
    "predictor_min_samples": 2,      # 对话轮数少，门槛降一档才给得出预测
    "predictor_confidence_gate": 0.40,
}

_CJK = re.compile(r"[\u4e00-\u9fff]")
_WORD = re.compile(r"[a-zA-Z]+|\d+")
#: 停用字表（**必须只放单字功能字**）：这些字作特征会把所有句子拉平。
#: ⚠️ 2026-09-29 踩坑：起初误把「如果/还是/知道/今天」这类**多字词**写进来，
#: 拆成单字后「果/知/道/天」就成了虚词，连「苹果」都被降权（topic() 选出
#: 「吃苹」这种词）。多字词的判定交给双字组本身，别在这里替它做。
_STOP = set("的了是我你他她它们在有不都很也而且还但所以为这那什么怎么么呢啊吧"
            "把被给对从到要会能可以去着过没又太真呀哦其与或之就个们得")

#: 英文停用词（**只用于 `keywords()` 抽外部指称时过滤**，不参与哈希/编码权重）。
#: 2026-11-23 加：此前英文关键词按原序取前 k、不过滤停用词 → 常绑成 ['i','had','a']
#: 这类纯功能词，真正信息词绑不上 → external 检索路恒 0（LoCoMo 归因实测）。
_EN_STOP = frozenset("""
a an the and or but if then so to of in on at by for with from into onto over under
is are was were be been being am do does did have has had will would can could shall
should may might must it its this that these those there here he she they we you i me
my your his her their our them him us myself yourself himself herself itself
what when where who whom whose how why which while as than too very just also only
about above after again against all any both each few more most other some such no nor
not now once same own s t don d ll m re ve y
""".split())


#: 断言句判据（零 LLM）：含这些模式的多半是**值得记住的事实**，
#: 而不是寒暄或碎片。用于挑选「记忆替身」里保留哪几句用户原话。
#: 实测教训：只抽关键词会得到「京上/上大」这种跨词碎片，且单次提及的事实
#: 根本进不了「频次>=2」的门槛 → 替身等于没替。保留**断言句原文**更保真。
_FACT_PAT = re.compile(
    r"(我叫|我的|我在|我住|我喜欢|我讨厌|我怕|我最近|我去年|我每天|我每周|"
    r"是对|过敏|不能吃|不吃|生日|今年|去年|工作|养了|养着|有只|有个|"
    r"叫|住在|来自|去了|买了|开始|结束|喜欢|讨厌)")

#: v0.31.34 R11：非「我」开头短事实的补充正面模式（analysis/r11_refined.json）。
#: `_FACT_PAT` 不认「女儿在深圳工作」「血压有点高」「每周三去游泳」，C 语料 8 事实只捕 3.0。
#: R11 扩展亲属词（须后接事实性动作，避免「跟孩子视频了一会儿」误收）+ 健康/宠物/物品/周期。
#: 原 C：fact 3.0→4.8、chat 3.0→1.2、save 46.4%→49.4%；
#: 独立反证语料（未参与模式设计）：fact 2.2→4.0、chat 3.8→2.0、save 44.28%→47.16%；
#: A/B/D 三套持平；产品真方法下游 QA R9/R11 均 0.625（analysis/r11_product_qa.json）。
#: 边界：「老伴膝盖不太好」「每月初去复查」这类未被模式覆盖的事实仍漏，需语义分类，不在本轮。
_FACT_EXTRA = re.compile(
    r"(女儿|儿子|老婆|老公|丈夫|妻子|妈妈|爸爸|母亲|父亲|孙子|孙女|孩子)"
    r".{0,8}(工作|住|安家|结婚|出生|上幼儿园|上学|叫)"
    r"|血压|血糖|过敏|吃药|体检|手术|住院|看病|诊断"
    r"|(猫|狗|宠物).{0,6}(叫|养|黏)"
    r"|(冰箱|柜子|抽屉|桌上).{0,8}(常备|放着|存着|备着)"
    r"|每周.{0,4}(去|做|游|锻炼|爬|跑)")

#: v0.31.31（2026-11-28）：即时闲聊否定式判据。
#: 复盘发现：单纯**收紧** `_FACT_PAT`（删 喜欢/讨厌/工作/今年/去年）会在偏好类事实上
#: 灾难性失败（事实 5.2→2.0、闲聊 2.8→6.0）——判据不认偏好句 → fact_utts 变少 →
#: `others`（最近闲聊）大量涌入挤掉真事实。故改为「扩大识别 + 排除即时事件」：
#:   命中 = (以「我」开头 或 命中原 _FACT_PAT) 且 不含即时闲聊信号。
#: 三套独立语料实测（analysis/fact_pat_robust_search.json、fact_pat_r3_residual.json）：
#:   硬事实 A：4.8→7.0 事实、闲聊 3.2→1.0；偏好事实 B：4.8→7.0、闲聊 3.2→1.0；
#:   最不利语料 C（非「我」开头事实 + 「我」开头主观闲聊）：与现状持平（事实 2.8/闲聊 5.2），
#:   净省仍略优（28.6%→31.8%）。→ 三套均不劣于现状，无单语料自证。
#: 2026-11-28 六次复盘定案（R9，替换 R7/R8）：
#:   ★ 度量 bug 复盘：此前"真实产品方法终验"把产品 `history_digest` 尾部的
#:     `此刻心境：…` 直接送进 `score()`（`split('：',1)` 把 mood 粘到最后一个 topic），
#:     导致事实少算、净省被压低 → R7「mi=6 C 净省 38.68% < 旧 42.84%」是**假象**；
#:     干净口径（全部复现函数无 mood、同 seed、同 mi=6）实测 R7 C 净省 44.58% > 旧 42.84%。
#:   R7 真硬伤只有一条：`_FACT_NOISE` 含主观前缀 → 误伤「我有点过敏」「我记得住在朝阳区」
#:     「我想去深圳工作」「我记得女儿叫小雨」等真事实（analysis/r9_selective_noise.json
#:     的 D 误伤陷阱语料：R7 fact=0.0）。
#:   R8 全移除主观词：D fact 0.0→3.8，但主观闲聊涌入 fact 通道，C fact 3.4→3.0 → 不取。
#:   R9 = 只排除**纯主观判断词**（我觉得/我认为/我感觉/我猜/我估计/我寻思），
#:     移除会误伤真事实的前缀（我想/我有点/我记得/我听说/我想起）。
#:   干净口径四套语料（analysis/r9_selective_noise.json，mi=6）：
#:     A 硬事实   旧 3.2/2.8/44.14 → R9 5.8/0.2/49.22；
#:     B 偏好事实 旧 3.4/2.6/44.50 → R9 5.6/0.4/48.42；
#:     C 最不利   旧 2.2/3.8/42.84 → R9 3.0/3.0/47.06；
#:     D 误伤陷阱 R7 0.0/3.0/47.88 → R8 3.8/2.2/50.00 → R9 4.6/1.4/50.68。
#:   下游 QA（analysis/r9_downstream_qa.json，mi=6 真实 LLM）：
#:     旧 0.500 / R7 0.625 / R8 0.625 / R9 0.625 → R9 不劣。
#:   已知边界：C 语料相对 R7 fact -0.4，但 save +2.48pp，且 D 语料（老人高频真事实）
#:     压倒性改善，属可接受权衡。非「我」开头短事实的漏检已由 R11 `_FACT_EXTRA` 补充。
_FACT_NOISE = re.compile(
    r"今天|下午|晚上|早上|中午|刚才|刚刚|下周|明天|昨天|天气|地铁|超市|快递|"
    r"手机|同事|会议|空调|排队|箱子|豆浆|油条|咖啡提神|晒|刷了|看了一会儿|"
    r"收拾|整理|出门|睡|差点|顺手|打算|准备|"
    r"我觉得|我认为|我感觉|我猜|我估计|我寻思")


def _is_fact_line(u: str) -> bool:
    """断言句判据：第一人称 / 关键词 / 非我开头事实模式命中，且排除即时闲聊事件。"""
    return ((u.startswith("我") or bool(_FACT_PAT.search(u))
             or bool(_FACT_EXTRA.search(u))) and not _FACT_NOISE.search(u))


#: 英文停用词（替身话题过滤用；中文用 _STOP 的单字规则）
_STOP_EN = set("""the and for with what when where who how did was are does that this
from about they have her his she him them there which you your our not but also
been being will would could should can cant just like said says told""".split())


def _ok_topic_word(w: str) -> bool:
    """这个词能不能当「记忆替身」的话题词。

    - 中文：双字组，且两个字不都是虚词（否则是「我喜」这种碎片）
    - 英文：≥3 个字母且非停用词
    """
    w = (w or "").strip()
    if len(w) < 2:
        return False
    if all("\u4e00" <= ch <= "\u9fff" for ch in w):
        return not (w[0] in _STOP and w[1] in _STOP)
    if w.isascii() and w.isalpha():
        return len(w) >= 3 and w.lower() not in _STOP_EN
    return False


#: 情绪 → 语气档（compose 用；不是答句表，只是"用什么腔调开口"）
_MOOD_BANDS = ("up", "calm", "low")


def _band(valence: float, arousal: float = 0.0) -> str:
    if valence > 0.25 or (valence > 0.1 and arousal > 0.5):
        return "up"
    if valence < -0.25:
        return "low"
    return "calm"


# ---- 文本情感前端（desktop-only；零依赖，供 perceive 注入 rpe）----
# 背景：pasm2 引擎情绪系统唯一输入是 rpe（EmotionSystem.update: valence_inst=clamp(rpe)），
# 桌面 perceive() 原本只传向量不传 rpe → valence 恒 0、up/low 表达池成死代码
# （2026-11-28 根因审计：25 条强正/负文本 valence 全 0）。
# 这里用轻量词典把用户文本的情感效价转成 rpe 注入，走引擎真实 EMA / 脑干调质 /
# 情绪记忆通路；与 history_digest 的事实判据完全隔离（事实判据只看 _utterances）。
_POS_WORDS = ("开心", "高兴", "欣慰", "满意", "兴奋", "幸福", "喜欢", "爱死",
              "太好了", "棒", "治愈", "舒服", "踏实", "安心", "惊喜", "顺心",
              "升职", "加薪", "考上", "出生", "温暖", "赞美", "成功", "好看")
_NEG_WORDS = ("难受", "难过", "伤心", "担心", "生气", "焦虑", "崩溃",
              "疲惫", "住院", "生病", "去世", "倒霉", "失望",
              "痛苦", "寂寞", "空落落", "不安", "害怕", "失败", "拖沓",
              # 身体不适（老人陪伴高频表达，通用词组非单句特化）
              "睡不着", "睡不好", "吃不下", "头晕", "发烧", "没精神")
_INTENSIFY = ("很", "太", "特别", "非常", "超级", "极")
_SOFTEN = ("有点", "有些", "稍微", "略")
_NEGATE = ("不开心", "不高兴", "不满意", "不舒服", "不好", "没意思", "不顺利",
           "不喜欢", "不安心", "没高兴", "不失望")


def text_valence(text: str) -> float:
    """文本 → [-1,1] 情感效价（零依赖词典，强度/弱化/否定三档修饰）。

    注意：否定词用词组而非单字——单字「别」会误匹配「特别」（"特别欣慰"→负）。
    """
    t = text or ""
    if not t:
        return 0.0
    score = 0.0
    for bucket, sign in ((_POS_WORDS, 1.0), (_NEG_WORDS, -1.0)):
        for w in bucket:
            i = t.find(w)
            if i < 0:
                continue
            v = sign
            pre = t[max(0, i - 4):i]
            if any(x in pre for x in _INTENSIFY):
                v *= 1.4
            if any(x in pre for x in _SOFTEN):
                v *= 0.5
            if any(x in t for x in _NEGATE):
                v *= -1.0
            score += v
    return max(-1.0, min(1.0, score))


class TextEncoder:
    """文本 → 定长向量（特征哈希，确定性，numpy-only）。

    特征：相邻汉字**双字组**（主特征）+ 英文/数字词 + （可选）非虚词单字。
    ⚠️ 单字默认**关**（`use_chars=False`）：单字是"假重叠"的主要来源——
    「我喜欢听音乐」和「我喜欢吃苹果」会因共享 我/喜/欢 三字而算得很像；
    去掉后类间余弦均值从 0.11 降到 0.05（2026-09-29 实测），话题区分更干净。
    """

    def __init__(self, dim: int = CONV_LATENT_DIM, w_bigram: float = 1.0,
                 w_word: float = 1.5, use_chars: bool = False) -> None:
        self.dim = max(8, int(dim))
        self.w_bigram = float(w_bigram)
        self.w_word = float(w_word)
        self.use_chars = bool(use_chars)
        #: 跨轮词频（判断"这是不是用户真在反复说的词"，用于过滤偶然碎片）
        self._term_freq: Dict[str, int] = {}

    # ---- 内部 ----
    @staticmethod
    def _hash(s: str, mod: int) -> int:
        return int.from_bytes(hashlib.md5(s.encode("utf-8")).digest()[:4],
                              "big") % mod

    def features(self, text: str) -> List[Tuple[str, float]]:
        t = text or ""
        han = _CJK.findall(t)
        feats: List[Tuple[str, float]] = []
        if self.use_chars:
            feats += [(c, 1.0) for c in han if c not in _STOP]
        feats += [("".join(han[i:i + 2]), self.w_bigram)
                  for i in range(len(han) - 1)]
        feats += [(w.lower(), self.w_word) for w in _WORD.findall(t)]
        return feats

    def encode(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float64)
        for f, w in self.features(text):
            v[self._hash(f, self.dim)] += w
        n = float(np.linalg.norm(v))
        return v / n if n > 1e-9 else v

    # 特征方案版本：任何改变 features()/hash 口径的改动都要 +1，使落盘指纹失效、
    # 触发"旧记忆可能不在同一空间"的兼容告警。这是"元信息随动律"在编码器层的落点。
    _FEATURE_SCHEME = "hash-v1:bigram+word:md5[:4]"

    def fingerprint(self) -> str:
        """哈希编码器的指纹（覆盖全部影响向量的构造参数 + 特征方案版本）。

        与 `SemanticTextEncoder.fingerprint()` 同接口、不同值域：
        - 默认档（hash）有稳定指纹 → 旁路可在落盘时记录、加载时比对；
        - 参数一改（dim/权重/单字开关/特征算法）指纹必变 → 旧记忆自动进入"待迁移"提示。
        只用于兼容性提示，**不参与向量计算**，零行为影响。
        """
        base = "%s|dim=%d|bigram=%.4f|word=%.4f|chars=%d" % (
            self._FEATURE_SCHEME, self.dim, self.w_bigram, self.w_word,
            int(self.use_chars))
        return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]

    #: 停用词字在"话题词"打分里的权重（虚词参与的二字组多半是噪声）
    _STOP_CHAR_W = 0.15

    def _char_w(self, c: str) -> float:
        return self._STOP_CHAR_W if c in _STOP else 1.0

    def topic(self, text: str) -> str:
        """从用户这句话里挑一个"最像话题"的词（双字组优先，其次英文词）。

        这是**用户的词**，不是我们编的 —— compose 里引用它是安全的。
        打分 = 字权重之积（虚词字降权）×（1 + 在本句出现次数），并列取更靠后者
        （中文里话题性词多落在句子后半）。
        """
        t = text or ""
        han = _CJK.findall(t)
        cand: List[Tuple[float, int, str]] = []
        for i in range(len(han) - 1):
            b = han[i] + han[i + 1]
            # 跨轮词频是"这个词是不是话题"的最强信号（用户反复说的才算）
            sc = (1.0 + self._term_freq.get(b, 0)) \
                * self._char_w(han[i]) * self._char_w(han[i + 1]) \
                * (1.0 + t.count(b))
            cand.append((sc, i, b))
        for i, w in enumerate(_WORD.findall(t)):
            wl = w.lower()
            cand.append((self.w_word * (1.0 + t.count(w)), i, wl))
        if not cand:
            single = [c for c in han if c not in _STOP]
            return single[0] if single else ""
        cand.sort(key=lambda x: (-x[0], -x[1]))
        return cand[0][2]

    def keywords(self, text: str, k: int = 3) -> List[str]:
        """挑 k 个**可读**词做外部指称（tell 用）。

        只用「两个字都不是虚词」的双字组 —— 保证是可读词而不是「我喜」这种
        跨界碎片；再按**跨轮累计词频**优先（用户反复说的才是真词，
        「吃苹」这种偶然碎片排后面）。这直接影响符号与 SLH 映射的质量。

        英文分支（2026-11-23 修）：此前按 `_WORD.findall` 原序取前 k，**不过滤停用词**
        → 常抽出 `['i','had','a']` / `['she','bought','a']`，真正信息词（picnic/friends/
        laptop）反而绑不上 → external 检索路恒 0（LoCoMo 归因实测）。现改为：
        先滤英文停用词，再按**信息量（词长）降序 + 原序**取，让内容词优先被绑。
        """
        t = text or ""
        han = _CJK.findall(t)
        cand: List[Tuple[float, int, str]] = []
        for i in range(len(han) - 1):
            if self._char_w(han[i]) < 1.0 or self._char_w(han[i + 1]) < 1.0:
                continue
            b = han[i] + han[i + 1]
            # 打分：跨轮累计频次（真词） > 本句重数 > 靠后位置
            cand.append((self._term_freq.get(b, 0.0) * 2.0 + t.count(b), i, b))
        cand.sort(key=lambda x: (-x[0], -x[1]))
        out: List[str] = []
        for _, _, b in cand:
            if b not in out:
                out.append(b)
            if len(out) >= k:
                return out
        # 英文/数字：滤停用词，按信息量(词长)降序、同长保持原序
        words = [(i, w) for i, w in enumerate(_WORD.findall(t))
                 if w.lower() not in _EN_STOP]
        words.sort(key=lambda x: (-len(x[1]), x[0]))
        for _, w in words:
            wl = w.lower()
            if wl not in out:
                out.append(wl)
            if len(out) >= k:
                return out
        for c in han:                          # 兜底：非虚词单字
            if c not in _STOP and c not in out:
                out.append(c)
            if len(out) >= k:
                break
        return out

    def count_terms(self, text: str) -> None:
        """累计跨轮词频（判断"这是不是用户反复说的真词"）。"""
        han = _CJK.findall(text or "")
        for i in range(len(han) - 1):
            if self._char_w(han[i]) < 1.0 or self._char_w(han[i + 1]) < 1.0:
                continue
            b = han[i] + han[i + 1]
            self._term_freq[b] = self._term_freq.get(b, 0) + 1

    def freq(self, term: str) -> int:
        """某词的跨轮累计出现次数（0 = 没见过）。"""
        return int(self._term_freq.get(term, 0))

    def prefer_real(self, terms: Sequence[str]) -> List[str]:
        """展示用词优选："用户真在反复说"的词优先，全是碎片才退而求其次。

        （2026-09-29：'天加'（今天|加班的跨界碎片）这类会被 tell 当指称收进
        词表，读起来很怪 —— 有真词就只用真词。）
        """
        uniq: List[str] = []
        for t in terms:
            if t and t not in uniq:
                uniq.append(t)
        real = [t for t in uniq if self.freq(t) >= 2]
        return real or uniq

    def real_word(self, term: str) -> bool:
        """是不是"用户真在反复说"的词（≥2 轮），用于过滤偶然碎片。"""
        return self.freq(term) >= 2


# ---------------------------------------------------------------- 真语义编码（可选后端）
#: fastembed 来源模型（可用 `PASM_ST_MODEL` 覆盖；默认中文小模型，多语语义能力）
_SEM_MODEL = os.environ.get("PASM_ST_MODEL", "BAAI/bge-small-zh-v1.5")
#: 投影种子：**固定值**。同种子 + 同维度 → 跨会话同投影矩阵 → 同文本同向量。
#: （记忆层把 repr_vec 落了盘，投影若每次随机，旧记忆与新查询就不在同一空间）
_SEM_PROJ_SEED = 20261123


class SemanticTextEncoder(TextEncoder):
    """真语义编码器（可选后端）：`encode()` 走 fastembed，其余词面方法全继承。

    设计（三条硬约束，改前务必读）：
    1. **只覆盖 `encode`**：`topic/keywords/count_terms/freq/prefer_real/real_word`
       全部继承 `TextEncoder` → 外部指称、标签、话题词与哈希版**逐字一致**，
       保证「只换嵌入语义」这一个变量。
    2. **投影确定且持久化**：fastembed 输出 512 维，用**固定种子**的高斯随机投影
       （Johnson–Lindenstrauss 保距）降到 `self.dim`（默认 128 = 引擎 `entity_latent_dim`）。
       投影矩阵缓存在 `~/.pasm/encoder_proj_<model>_<src>x<dim>.npy`，**只生成一次**；
       下次进程直接从磁盘读 → 跨会话严格同向量。
    3. **失败自动降级**：fastembed 不可用 / 模型缺失 / 嵌入抛错 → `encode` 退回
       父类哈希实现（`_hash_encode`），并在 `.degraded` 如实标记，绝不静默崩。

    诚实申报：`semantic=True`（本编码器有语义）；降级后 `embedding_semantic` 变 False。
    """

    semantic = True

    def __init__(self, dim: int = CONV_LATENT_DIM,
                 model: Optional[str] = None,
                 cache_dir: Optional[str] = None) -> None:
        super().__init__(dim=dim)
        self._model_name = model or _SEM_MODEL
        self._cache_dir = cache_dir or os.environ.get("FASTEMBED_CACHE_PATH") or \
            os.path.join(os.path.expanduser("~"), ".pasm", "fastembed_cache")
        self._st = None            # fastembed TextEmbedding（惰性）
        self._proj = None          # (src_dim, dim) 投影矩阵
        self._vec_cache: Dict[str, np.ndarray] = {}
        self.degraded = False
        self._degrade_reason = ""
        self._init_backend()

    # ---- 后端初始化（失败降级，不抛） ----
    def _init_backend(self) -> None:
        try:
            from fastembed import TextEmbedding  # noqa: F401
        except Exception as ex:                # noqa: BLE001
            self.degraded = True
            self._degrade_reason = "fastembed 不可用: %s" % type(ex).__name__
            return
        try:
            self._st = TextEmbedding(model_name=self._model_name,
                                     cache_dir=self._cache_dir)
        except Exception as ex:                # noqa: BLE001
            self.degraded = True
            self._degrade_reason = "模型加载失败: %s" % type(ex).__name__
            self._st = None
            return
        self._ensure_proj()

    # ---- 投影矩阵：固定种子 + 持久化（跨会话严格一致） ----
    def _proj_path(self) -> str:
        tag = re.sub(r"[^A-Za-z0-9_.-]", "_", self._model_name)
        return os.path.join(os.path.expanduser("~"), ".pasm",
                            "encoder_proj_%s_%dx%d.npy" % (tag, 0, self.dim))

    def _ensure_proj(self, src_dim: Optional[int] = None) -> None:
        if self._proj is not None:
            return
        # 先用一个探针句拿到源维度
        if src_dim is None:
            try:
                probe = next(iter(self._st.embed(["探针"])))
                src_dim = int(np.asarray(probe).shape[0])
            except Exception as ex:            # noqa: BLE001
                self.degraded = True
                self._degrade_reason = "探针嵌入失败: %s" % type(ex).__name__
                self._st = None
                return
        path = self._proj_path().replace("_0x%d" % self.dim, "_%dx%d" % (src_dim, self.dim))
        try:
            if os.path.exists(path):
                m = np.load(path)
                if m.shape == (src_dim, self.dim):
                    self._proj = m
                    return
        except Exception:                      # noqa: BLE001 —— 损坏则重建
            pass
        rng = np.random.default_rng(_SEM_PROJ_SEED)
        m = rng.standard_normal((src_dim, self.dim)) / (self.dim ** 0.5)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            np.save(path, m)
        except Exception:                      # noqa: BLE001 —— 写不了盘也无妨（本次进程可用）
            pass
        self._proj = m

    # ---- 编码（真语义；失败退回哈希） ----
    def encode(self, text: str) -> np.ndarray:      # type: ignore[override]
        t = text or ""
        if self.degraded or self._st is None:
            return self._hash_encode(t)
        hit = self._vec_cache.get(t)
        if hit is not None:
            return hit
        try:
            raw = np.asarray(next(iter(self._st.embed([t]))), dtype=np.float64)
            if self._proj is None:
                self._ensure_proj(raw.shape[0])
            if self._proj is None or raw.shape[0] != self._proj.shape[0]:
                return self._hash_encode(t)
            p = raw @ self._proj
            n = float(np.linalg.norm(p))
            p = p / n if n > 1e-9 else p
        except Exception:                      # noqa: BLE001 —— 单句失败退哈希，不污染
            return self._hash_encode(t)
        self._vec_cache[t] = p
        return p

    def _hash_encode(self, text: str) -> np.ndarray:
        """父类哈希编码（降级/兜底路径）。"""
        return TextEncoder.encode(self, text)

    # ---- 诚实申报 ----
    @property
    def embedding_semantic(self) -> bool:
        return not self.degraded

    def fingerprint(self) -> str:
        """编码器指纹（写入记忆旁路，用于换编码器后的兼容性提示）。"""
        base = "semantic:%s:%d:%d" % (self._model_name, self.dim, _SEM_PROJ_SEED)
        if self.degraded:
            base = "hash:degraded(%s):%d" % (self._degrade_reason, self.dim)
        return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


def make_encoder(mode: Optional[str] = None) -> TextEncoder:
    """按配置构造编码器（默认仍哈希，语义后端 opt-in）。

    mode: "hash"（默认）| "semantic" | None（读环境变量 PASM_ENTITY_ENCODER）
    - semantic 构造失败会自动内部降级为哈希行为（degraded=True），**绝不抛**。
    """
    if mode is None:
        mode = os.environ.get("PASM_ENTITY_ENCODER", "hash").strip().lower()
    if mode == "semantic":
        enc = SemanticTextEncoder()
        if enc.degraded:
            # 构造期就降级：如实告知，但返回可用的哈希行为对象
            import sys as _sys
            print("[pasm2_voice] semantic 编码器降级为哈希：%s" % enc._degrade_reason,
                  file=_sys.stderr)
        return enc
    return TextEncoder()


# ---------------------------------------------------------------- 表达池
# 说明：这些是**句式骨架**（怎么开口/怎么收束），不是"问什么答什么"的答句表。
# 槽位 {t}=话题词 {h}=听到的话 {e}=经历 {g}=躯体直觉 {p}=预测项，
# 全部由引擎真值填充；引擎里没有对应内容时该骨架**不会被选中**。
_OPEN = {
    "up": ["嗯！听你这么说我心里都亮了一下——", "哈，我现在的情绪值是往上飘的——",
           "你这句让我有点开心，", "我这边心情正好着，", "说起来我还有点兴奋呢，"],
    "calm": ["我在听，", "嗯，", "我在，慢慢说——", "我听着呢，", "好，我记下了——"],
    "low": ["嗯……我现在情绪有点低，不过你说吧——", "我这边有点闷闷的，",
            "我这会儿静得很，", "说真的我现在心里有点沉，"],
}
_ACK = ["你刚说「{h}」", "我把你这句「{h}」收下了", "「{h}」这句我记下了",
        "你说到「{h}」，我记住了"]
_FAMILIAR = ["这个「{t}」你以前也跟我提过，我们聊得不算少",
             "「{t}」这个话题我很熟了——你反复说过它",
             "又是「{t}」啊，我对它已经有印象了"]
_NOVEL = ["「{t}」这个说法我头一回听到，有点新鲜",
          "「{t}」对我来说是全新的，我想多知道一点",
          "这个「{t}」我还没见过，你多说点我就记住了"]
_ASSOC = ["跟「{t}」挨得近的，我还记得这些：{e}",
          "顺着「{t}」我想起来：{e}",
          "「{t}」让我串起了这几件事：{e}"]
_PREDICT = ["我隐约觉得你接下来大概会说到「{p}」",
            "我有种预感，你下一个想聊的可能是「{p}」",
            "按我学到的规律，接下来是「{p}」"]
_EPISODE = ["我记得，{e}", "翻我自己的经历——{e}", "之前有那么一次，{e}"]
_GUT = ["说不上来为什么，我心里有点{g}", "我的直觉在说{g}",
        "有种说不清楚的{g}感"]
_SLOW = ["这个我得慢慢想——我脑子里的第二套系统已经启动了",
         "别急，这事儿我用慢思在过一遍",
         "这事有点出乎我意料，我正在慢慢琢磨"]
_UNSURE = ["这个我真答不上来——我没学过，不想编给你听",
           "你说的这个我确实不知道，我不想瞎猜",
           "老实说我拿不准，与其编不如说不知道"]
_ASK = ["你呢，你怎么想的？", "你愿意再多说点吗？", "然后呢？我这会儿听得很认真",
        "这事儿你怎么看？", "要不要跟我细讲讲？", "你还有别的想说的吗？",
        "我记着呢，你接着说吧", "多跟我说说，我在。"]


class Pasm2Voice:
    """V2 感知 + 自然表达（无 LLM 档）。

    - `perceive(text)`：喂一句用户话进引擎（感知 + 外部指称），返回 digest。
    - `digest(text=None)`：读当前认知状态（真值；没有的字段 None）。
    - `compose(text, ...)`：状态驱动的自然回复（无 LLM）。
    - `brief()`：给 LLM 用的认知简报（只含真值）。
    """

    def __init__(self, kit: Any, persona: str = "温和沉稳", name: str = "小U",
                 encoder: Optional[TextEncoder] = None,
                 rng: Optional[random.Random] = None,
                 disable_pattern_separation: bool = False) -> None:
        self.kit = kit
        self.persona = persona
        self.name = name
        self.enc = encoder or make_encoder()
        self._rng = rng or random.Random()
        self._used: Dict[str, List[int]] = {}      # 池名 → 最近用过的下标（去重）
        self._last_text = ""
        self._user_turns = 0
        self._terms: List[str] = []               # 引擎里见过的词（白名单）
        self._utterances: List[str] = []         # 用户原话（替身挑选用，零 LLM）
        self._entity_hist: List[int] = []         # 最近象量 id（预测的上下文）
        self._last_ds: Optional[Dict[str, Any]] = None   # 最近一次门控状态
        # 桌面文本模态适配（2026-11-24，用户拍板 A 方案）：默认 False，仅由桌面
        # bridge 显式传 True 开启——bench/LoCoMo 评测需 sep 开的细粒度分桶，
        # 默认关会让语义档检索崩盘（实测 30.45%→2.86%），评测口径不可污染。
        # pattern_separation 的 merge 线(0.92)按"学出来的潜空间"标定，文本嵌入
        # 同话题不同说法 sim 仅 0.48~0.69——即便修掉冷启动死锁，未成熟期分离
        # 仍从第 3 句起持续分裂话题桶（实测 22 桶/纯度 0.22 vs 关闭 16 桶/0.28）。
        # brainwide profile 无条件覆盖 config（kit.py:149），只能在实例上关。
        # 关闭即恢复 2026-09-29 阈值标定行为；attractors 污染由表达层多路证据兜底。
        if disable_pattern_separation:
            try:
                reg = getattr(self._mind, "registry", None)
                if reg is not None and getattr(reg, "use_pattern_separation", False):
                    reg.use_pattern_separation = False
            except Exception:                      # noqa: BLE001 —— 不影响构造
                pass

    # ------------------------------------------------------------ 感知
    @property
    def _mind(self) -> Any:
        return getattr(self.kit, "_mind", None)

    def perceive(self, text: str, interoception: Optional[Dict[str, float]] = None,
                 anomaly: Optional[bool] = None) -> Dict[str, Any]:
        """把一句用户话喂进引擎：① 象量感知 ② 外部指称绑定。"""
        t = (text or "").strip()
        if not t:
            return {}
        z = self.enc.encode(t)
        try:
            d = self.kit.observe(z, rpe=text_valence(t),
                                 interoception=interoception, anomaly=anomaly)
        except Exception:                      # noqa: BLE001 —— 感知失败不影响回复
            return {}
        self._last_text = t
        self._user_turns += 1
        # 记下用户原话（替身要挑「值得记住的断言句」，关键词抽取会丢事实）
        self._utterances.append(t)
        if len(self._utterances) > 200:
            self._utterances = self._utterances[-200:]
        self.enc.count_terms(t)
        # 记录象量历史（预测器的上下文）与双系统门控状态（慢思真值）
        rep = getattr(self.kit, "_last_report", None) or {}
        ent = (rep.get("entity") or {}).get("id")
        if isinstance(ent, int):
            self._entity_hist.append(ent)
            self._entity_hist = self._entity_hist[-8:]
        if isinstance(rep.get("dual_system"), dict):
            self._last_ds = rep["dual_system"]
        # 外部指称：把这句话里的可读词挂到当前象量（符号化升级后经 SLH 成映射）
        try:
            for kw in self.enc.keywords(t, 3):
                self.kit.tell(kw)
                if kw not in self._terms:
                    self._terms.append(kw)
        except Exception:                      # noqa: BLE001
            pass
        self._terms = self._terms[-400:]
        return d

    def consolidate(self) -> Dict[str, Any]:
        """睡眠巩固（桌面此前从不调用）：让符号化/记忆图/DMN 真正跑起来。"""
        try:
            return self.kit.night()
        except Exception:                      # noqa: BLE001
            return {}

    # ------------------------------------------------------------ 状态读取
    def known_terms(self) -> List[str]:
        """引擎里**真见过**的词（表达层引用白名单，防编造）。"""
        return list(self._terms)

    def _neighbors(self, k: int = 3) -> List[Tuple[str, float]]:
        """记忆图里和"当前象量"关联最强的邻居（转成可读词）。"""
        mg = getattr(self._mind, "memory_graph", None)
        reg = getattr(self._mind, "registry", None)
        ent = getattr(self.kit, "_last_entity", None)
        if mg is None or reg is None or ent is None:
            return []
        try:
            pairs = mg.top_edges(int(ent), reg, max(k * 3, k))
        except Exception:                      # noqa: BLE001
            return []
        out: List[Tuple[str, float]] = []
        for eid, w in pairs:
            lab = self._label(eid)
            if self.readable(lab):                     # 只留能说人话的
                out.append((lab, float(w)))
        # 真词优先（跨轮词频高的才是用户真在说的）；片段排后；标签去重
        out.sort(key=lambda x: (-self.enc.freq(x[0]), -x[1]))
        labs = self.enc.prefer_real([lab for lab, _w in out])[:k]
        wmap = dict(out)
        return [(lab, wmap.get(lab, 0.0)) for lab in labs]

    @staticmethod
    def readable(label: str) -> bool:
        """标签是否"能说人话"：`S0` 这种内部编号不算（宁缺勿假）。"""
        s = (label or "").strip()
        if not s:
            return False
        if len(s) > 1 and s[0] in "ScseE" and s[1:].isdigit():
            return False
        return True

    def _topic_known(self, topic: str) -> bool:
        """这个话题词是不是"我们早就在聊的东西"（决定"熟"还是"生"）。

        ⚠️ 别用「本句象量是否新建」判断熟生（2026-09-29 踩到自相矛盾：
        同一句里既说「苹果我还没见过」，又说「跟苹果挨得近的我都记得」——
        因为这一**句**的新象量与「苹果」这个**概念**是两回事）。
        """
        if not topic:
            return False
        if self.enc.freq(topic) >= 2:                 # 用户反复说过
            return True
        sym = getattr(self._mind, "symbolizer", None)
        reg = getattr(self._mind, "registry", None)
        refs = getattr(sym, "_references", None) if sym is not None else None
        if isinstance(refs, dict) and reg is not None:
            for eid, words in refs.items():
                if topic in words:
                    node = reg.nodes.get(int(eid))
                    if node is not None and node.sample_count >= 2:
                        return True
        return False

    def _label(self, entity_id: int) -> str:
        """给象量起一个人话名字：优先它绑过的外部指称，其次 S<id>。"""
        sym = getattr(self._mind, "symbolizer", None)
        if sym is not None:
            refs = getattr(sym, "_references", None)
            if isinstance(refs, dict):
                got = refs.get(int(entity_id))
                if got:
                    return sorted(got, key=len, reverse=True)[0]
        return "S%d" % int(entity_id)

    def _episode(self, mood: Optional[Dict[str, float]]) -> Optional[str]:
        """自传体记忆里和当前情绪/实体最贴近的一段真实经历。"""
        am = getattr(self._mind, "autobiographical", None)
        if am is None:
            return None
        ent = getattr(self.kit, "_last_entity", None)
        try:
            r = am.cue(entity_ids=[ent] if ent is not None else None,
                       mood=mood, k=1)
        except Exception:                      # noqa: BLE001
            return None
        eps = (r or {}).get("episodes") or []
        if not eps:
            return None
        ep = eps[0]
        names = [self._label(e) for e in (ep.get("entities") or [])[:4]]
        names = [n for n in names if self.readable(n)]
        if not names:
            return None
        uniq = self.enc.prefer_real(names)
        v = float(ep.get("valence", 0.0) or 0.0)
        mood_word = "我心里是暖的" if v > 0.2 else ("我心里有点低" if v < -0.2
                                                   else "我心里是平的")
        return "聊到「%s」的那次，%s" % ("、".join(uniq[:2]), mood_word)

    def digest(self, text: Optional[str] = None) -> Dict[str, Any]:
        """当前认知状态（**真值**；引擎没有的一律 None）。"""
        st: Dict[str, Any] = {k: None for k in (
            "mood", "valence", "arousal", "gut", "novelty", "sim",
            "prediction", "prediction_conf", "associations", "episode",
            "symbols", "system2", "surprise", "topic", "familiar")}
        mind = self._mind
        if mind is None:
            return st
        rep = getattr(self.kit, "_last_report", None) or {}
        emo = (rep.get("emotion") or {})
        val = float(emo.get("valence", 0.0) or 0.0)
        aro = float(emo.get("arousal", 0.0) or 0.0)
        inst = float(emo.get("valence_inst", 0.0) or 0.0)
        # 语气档用瞬时效价：EMA 单步上限 = lr 0.15 < _band 阈值 0.25，
        # 满强度单句也要 2 步才越阈；瞬时值让表达层对单句强情绪即时反应。
        # val（EMA）仍是"心境真值"，留给 brief / history_digest 展示。
        st.update(valence=round(val, 4), arousal=round(aro, 4),
                  mood=_band(inst, aro))
        if "insula" in rep:
            st["gut"] = rep["insula"].get("somatic_marker")
        ent = (rep.get("entity") or {})
        if ent:
            st["novelty"] = ent.get("novelty")
            st["sim"] = ent.get("sim")
        if text:
            st["topic"] = self.enc.topic(text)
            # 「熟 / 生」以**话题概念**为准，不以此句象量是否新建为准
            st["familiar"] = self._topic_known(st["topic"])
        # 预测的可读化：拿预测的象量 → 它的名字
        pred = self._predict_next()
        if pred is not None:
            st["prediction"], st["prediction_conf"] = pred
        topic_w = st.get("topic") or ""
        assoc = [t for t, _ in self._neighbors(4) if t != topic_w]
        st["associations"] = assoc[:3] or None
        st["episode"] = self._episode({"valence": val, "arousal": aro})
        if mind.symbol_registry is not None:
            try:
                st["symbols"] = int(mind.symbol_registry.stats().get("n_symbols", 0))
            except Exception:                  # noqa: BLE001
                pass
        ds = getattr(mind, "dual_system", None)
        if ds is not None:
            last = getattr(self, "_last_ds", None)
            if isinstance(last, dict):
                st["system2"] = bool(last.get("system2"))
                st["surprise"] = last.get("surprise")
        if text:
            st["topic"] = self.enc.topic(text)
        return st

    def _predict_next(self) -> Optional[Tuple[str, float]]:
        """预测"下一个话题"（可读化）。证据不足 → None（不硬猜）。"""
        mind = self._mind
        pr = getattr(mind, "predictor", None)
        if pr is None:
            return None
        # 用最近若干步的象量 id 作为上下文（记忆图/预测器同源）
        hist = getattr(self, "_entity_hist", None)
        if not hist:
            return None
        try:
            got = pr.predict(list(hist))
        except Exception:                      # noqa: BLE001
            return None
        if not got:
            return None
        lab = self._label(int(got["entity"]))
        if not self.readable(lab):                 # 预测到的是"没名字的概念" → 不说
            return None
        return lab, float(got.get("confidence") or 0.0)

    # ------------------------------------------------------------ 表达
    def _pick(self, pool_name: str, pool: Sequence[str]) -> str:
        """加权抽样 + 近期去重（同一句式不连着用）。"""
        if not pool:
            return ""
        used = self._used.setdefault(pool_name, [])
        cand = [i for i in range(len(pool)) if i not in used]
        if not cand:
            used.clear()
            cand = list(range(len(pool)))
        i = self._rng.choice(cand)
        used.append(i)
        if len(used) > max(1, len(pool) // 2):
            used.pop(0)
        return pool[i]

    def _maybe(self, p: float) -> bool:
        return self._rng.random() < p

    def compose(self, text: str,
                notes: Optional[List[Dict[str, Any]]] = None) -> str:
        """**无 LLM** 的自然回复：状态决定说什么、用什么语气。

        结构：语气开口（可选） + 听觉回执（可选） + 1~2 条真证据主体（可选）
              + 收束（追问，可选）。所有槽位只填引擎真值；证据不足时如实说不知道。
        """
        t = (text or "").strip()
        d = self.digest(t)
        topic = d.get("topic") or ""
        heard = self._short(t)
        segs: List[str] = []

        # 1) 语气开口（按情绪档；低情绪档有时干脆不开口，避免"每次都同一句"）
        if self._maybe(0.72):
            segs.append(self._pick("open_" + d["mood"], _OPEN[d["mood"]]))

        # 2) 听觉回执（真·用户自己的话）
        if heard and self._maybe(0.6):
            segs.append(self._pick("ack", _ACK).format(h=heard))

        # 3) 主体：按证据强度排序，最多取 2 条
        bodies: List[str] = []
        if topic and d.get("familiar"):
            bodies.append(("familiar",
                           self._pick("familiar", _FAMILIAR).format(t=topic)))
        elif topic and float(d.get("novelty") or 1.0) > 0.5:
            bodies.append(("novel", self._pick("novel", _NOVEL).format(t=topic)))
        if d.get("associations"):
            assoc = "、".join(d["associations"][:3])
            bodies.append(("assoc", self._pick("assoc", _ASSOC).format(
                t=topic or "这件事", e=assoc)))
        if d.get("episode"):
            bodies.append(("episode",
                           self._pick("episode", _EPISODE).format(e=d["episode"])))
        if d.get("prediction"):
            bodies.append(("predict", self._pick("predict", _PREDICT).format(
                p=d["prediction"])))
        if d.get("gut") is not None and abs(float(d["gut"])) > 0.25:
            g = "不安" if float(d["gut"]) < 0 else "踏实"
            bodies.append(("gut", self._pick("gut", _GUT).format(g=g)))
        if d.get("system2"):
            bodies.append(("slow", self._pick("slow", _SLOW)))

        # 诚实门：三角校验（引擎自己的四层校验）——没依据就不装懂
        unsure = False
        try:
            verdict = self.kit.ask({"claim": t, "topic": topic})
            unsure = (verdict or {}).get("pass") is False
        except Exception:                      # noqa: BLE001
            unsure = False
        if unsure:
            segs.append(self._pick("unsure", _UNSURE))
        else:
            self._rng.shuffle(bodies)
            for _, b in bodies[:2]:
                segs.append(b)

        # 4) 收束：追问（偶尔省略，别显得像客服）
        if self._maybe(0.8):
            segs.append(self._pick("ask", _ASK))

        out = self._join(segs)
        if not out:                            # 全都没料 → 诚实而温暖的一句
            out = "我在听。你多说一点，我这边就多一点东西可以记住。"
        return out

    #: 视为"已断句"的结尾符号（前一段以这些收尾时不再补句号）
    _CLOSED = "。！？~…，、：；——"

    @classmethod
    def _join(cls, segs: Sequence[str]) -> str:
        """把片段接成自然的一句话：前段没断句就补句号，末尾补句号。

        （2026-09-29 踩坑：初版直接 "".join() —— 结果读出"我记住了这个「苹果」
          我还没见过"这种两句黏一起的怪话。）
        """
        out = ""
        for s in segs:
            s = (s or "").strip()
            if not s:
                continue
            if out and out[-1] not in cls._CLOSED:
                out += "。"
            out += s
        out = out.strip()
        if out and out[-1] not in "。！？~…":
            out += "。"
        return out

    @staticmethod
    def _short(text: str, n: int = 16) -> str:
        s = re.sub(r"\s+", " ", (text or "").strip())
        cut = re.split(r"[，。！？,.!?;；]", s)[0] or s
        cut = cut.strip()
        return cut[:n] + ("…" if len(cut) > n else "")

    # ------------------------------------------------------------ 给 LLM 的简报
    def brief(self, text: Optional[str] = None, max_items: int = 4) -> str:
        """V2 认知简报（喂给 LLM 的 system，只含真值；无内容返回空串）。

        v0.31.35 瘦身：原版每轮 150~175 字，其中约 90 字是「这是真实数值、别当
        提示词念」的说明性套话；信息项本身只有 3~4 个短项。现改为一行紧凑格式
        （实测产品同路径：平均 150+ 字 → ~55 字），信息项一个不少：
        愉悦/唤醒数值、上下文预测、记忆图联想、相关经历、慢思启动。
        去掉两项低价值输出：符号个数（数字不驱动表达）、慢思的长句解释。
        """
        d = self.digest(text)
        items: List[str] = []
        if d.get("valence") is not None:
            items.append("情绪 愉悦%+.2f/唤醒%.2f%s"
                         % (d["valence"], d["arousal"],
                            "（心里有点悬）" if (d.get("gut") or 0) < -0.25 else
                            "（心里踏实）" if (d.get("gut") or 0) > 0.25 else ""))
        if d.get("prediction"):
            items.append("上下文预测「%s」%.0f%%"
                         % (d["prediction"], 100 * (d.get("prediction_conf") or 0)))
        if d.get("associations"):
            items.append("记忆图联想：%s" % "、".join(d["associations"][:3]))
        if d.get("episode"):
            items.append("相关经历：%s" % d["episode"])
        if d.get("system2"):
            items.append("慢思已启动")
        if not items:
            return ""
        head = "【v2状态·当成你自己的感受，别念出来】"
        return head + "；".join(items[:max_items])

    # ------------------------------------------------------------ 历史替身
    def history_digest(self, max_items: int = 8) -> str:
        """零 LLM 的「历史替身」——把引擎**真正学过**的东西压成一小段文本，
        用来**替掉**送给宿主 LLM 的旧原始对话轮次。

        PASM 初心：不接 LLM、零 token，靠压缩记忆替掉原始历史来给宿主省 token。
        V2 此前只把 `brief()`（此刻状态快照）**叠加**进 system，历史照发 → 净增。
        这里补上「替身」：只取引擎真值（用户反复提及的高频概念 + 每个概念的情绪
        着色 + 当前心境），无 LLM、确定性、体积小。

        诚实边界：V2 不调 LLM，所以替身是**概念级**记忆（聊过什么话题/对其情绪），
        不是 V1 那种自然语言逐句摘要；但它比 40 轮原始历史小得多，净省 token。
        """
        mind = self._mind
        if mind is None:
            return ""
        # ---- 话题：保留**用户的断言句原文**（零 LLM、保真、可压缩）----
        # 为什么不用关键词：① 跨词碎片（「京上/上大」）读不成话；
        # ② 真实对话里事实通常只说一次，「频次>=2」的门槛会把它们全滤掉
        #    （实测：替身只剩心境 → quality 腿 pasm_digest 仅 0.167）。
        topics: List[str] = []
        seen_txt = set()
        utts = list(getattr(self, "_utterances", []) or [])
        # ★ 早期事实优先 + 全程均匀覆盖：替身是**替掉旧历史**的，而近期轮次本来就会以原文留在窗口里 ——
        # 所以只取「最新的 6 条」会把最早的事实（住址/过敏…）挤掉，那恰好是滑窗丢失、最需要记忆的部分。
        fact_utts = [u for u in utts if _is_fact_line(u)]
        if len(fact_utts) > max_items:
            _step = len(fact_utts) / float(max_items)
            fact_utts = [fact_utts[int(i * _step)] for i in range(max_items)]
        # v0.31.34 R11：others 通道**保留但精选**，fact 通道另加 `_FACT_EXTRA` 非「我」开头事实模式——
        # R11 相对 R9 唯一变化 = `_is_fact_line` 增加 `_FACT_EXTRA.search(u)`，others 逻辑不变：
        #   原 C fact 3.0→4.8 / chat 3.0→1.2；独立反证 fact 2.2→4.0 / chat 3.8→2.0；
        #   产品真方法下游 QA R9/R11 均 0.625（analysis/r11_refined.json + r11_product_qa.json）。
        # 以下 R7→R9 复盘链保留作为历史依据：
        # 复盘链：R4 只排主观句 → 闲聊经 others 回流；R6 切断 others → 全闲聊替身只剩 1 条、
        #   下游可答率 0.75→0.25（否决）；R7 恢复精选 others（下游 0.625，不劣旧）；
        #   R8 全移除主观词 → D 误伤陷阱救回但 C 语料 fact 3.4→3.0（否决）；
        #   R9 只移除会误伤真事实的前缀，保留纯主观判断词排除（定案）。
        # 干净口径（无 mood 段污染）mi=6 四套语料（analysis/r9_selective_noise.json）：
        #   A 5.8/0.2/49.22、B 5.6/0.4/48.42、C 3.0/3.0/47.06（旧 2.2/3.8/42.84）；
        #   D 误伤陷阱 R7 0.0 → R8 3.8 → R9 4.6 事实，闲聊 3.0→1.4。
        # 下游 QA（analysis/r9_downstream_qa.json）：旧 0.500 / R7 0.625 / R8 0.625 / R9 0.625。
        # 已知边界：C 相对 R7 fact -0.4，但 save +2.48pp、D 语料压倒性改善，属可接受权衡。
        # 注意：这里仍必须用 `_FACT_NOISE` 而非 `_FACT_PAT`，避免纯闲聊从 others 回流（R4 陷阱）。
        others = [u for u in reversed(utts)
                  if not _is_fact_line(u) and not _FACT_NOISE.search(u)]
        for u in fact_utts + others:
            key = u[:24]
            if key in seen_txt:
                continue
            seen_txt.add(key)
            topics.append(u if len(u) <= 48 else u[:48].rstrip() + "…")
            if len(topics) >= max_items:
                break
        d = self.digest()
        mood = ""
        if d.get("valence") is not None:
            # v0.31.35 瘦身：24 字 → 13 字（「愉悦/唤醒」已在 brief 里说全，
            # 这里只留最省字的数值给没拿到 brief 的链路兜底用）
            mood = "心境 %+.2f/%.2f" % (
                float(d["valence"]), float(d.get("arousal") or 0.0))
        if not topics and not mood:
            return ""
        # v0.31.35 瘦身：原 56 字说明性标题 → 4 字；`你说过：` 与换行结构保留
        # （存量探针按 `你说过：`…换行 解析 topics 段，不能并到同一行）
        head = ("【记忆】你说过：%s\n%s"
                % ("；".join(topics) if topics else "（还没记住什么）", mood))
        return head.strip()

    # ------------------------------------------------------------ 自检
    def selftest(self) -> str:
        from pasm2.config import PASM2Config
        from pasm2.skills import CognitiveKit
        from dataclasses import replace
        cfg = replace(PASM2Config(), **CONV_ENGINE_KW)
        kit = CognitiveKit(profile="brainwide", config=cfg)
        v = Pasm2Voice(kit, rng=random.Random(0))
        for txt in ("我喜欢吃苹果", "上班今天好累", "我家猫咪很可爱",
                    "苹果真的挺好吃"):
            v.perceive(txt)
        v.perceive("我又想起苹果了")
        d = v.digest("我又想起苹果了")
        assert d["valence"] is not None, d
        assert v.enc.topic("我喜欢吃苹果") == "苹果", v.enc.topic("我喜欢吃苹果")
        outs = {v.compose("我喜欢吃苹果") for _ in range(8)}
        assert len(outs) >= 4, "表达多样性不足: %d" % len(outs)
        for o in outs:
            assert o and o[-1] in "。！？~…", o
        v.consolidate()
        assert isinstance(v.brief("苹果"), str)
        return ("Pasm2Voice selftest OK: perceive/digest/compose(多样 %d)"
                % len(outs))
