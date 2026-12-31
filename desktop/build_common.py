# -*- coding: utf-8 -*-
"""构建参数的**单一真相源** —— Windows 的 `PASMStudio.spec` 与 Linux/macOS 的
CLI 构建脚本（`build_linux.sh` / `build_macos.sh`）共用这一份。

⚠️ 本文件是**唯一真相源**：`PASMStudio.spec`（Windows）import 它，
`build_linux.sh` / `build_macos.sh` 用 `python3 desktop/build_common.py cli` 取命令行参数。
**加新模块请改这里**，不要再往 spec 里堆参数——那正是当初漂移出问题的原因。

为什么要单独抽出来
------------------
2026-09-20 实测：spec 与裸 CLI 是两条独立维护的参数路径，CLI 那条**漏了**：
  · `datas` 里的 `desktop/skills`（技能库资源）
  · 115 个**懒加载** hiddenimports（`executors` / `media_job` / `agent_tools` /
    `platform_ops` / `cog` / `pet3d.*` / `workflow_engine` …）
  · `collect_all('playwright')`（浏览器自动化驱动，含 node.exe ~88MB）
后果：Linux/macOS 包在冻结版里这些能力**静默失效** —— 而冻结冒烟**照样 PASS**
（懒加载的模块不 import 就不报错）。两条路必然漂移，所以合成一份。

`HIDDEN_IMPORTS` 的分组含义（按加进来的批次）
--------------------------------------------
（历史上每组都对应一次"功能没反应"的排障；名字按原顺序保留）
  门面/工具 · 符号与世界模型（facts/worldmodel，动态 `__import__`）·
  引擎接口（`pasm.engine_api`、`pasm.cognitive.*`）·
  第三方接入（connector_*，全部函数内懒加载）·
  3D 小人（pet3d.*）、附件/权限/转场/语音唤醒/迁移 ·
  能力注册表与自主 Tick（capability/autopilot/context_assembly）·
  工作流与广告设计（workflow_engine/ad_design，彼此函数内互引）·
  工作根与产物分类（workspace）· 框架/收单/MCP（scaffold/payment/mcp_bridge）·
  媒体（planner/videoeng）· 界面（effect_view + PySide6 QtWebEngine/Quick/Qml）

用法
----
    # spec 里
    from build_common import HIDDEN_IMPORTS, DATAS, EXCLUDES, playwright_parts

    # shell 脚本里
    EXTRA="$(python3 desktop/build_common.py cli)"
    python3 -m PyInstaller --noconfirm ... desktop/pasm_main.py $EXTRA
"""
from __future__ import annotations

import os
import sys

#: 需要**显式声明**的模块。几乎都是**函数内懒加载** —— 静态分析看不见，
#: 不声明就会在 frozen 版里 `ModuleNotFoundError`，且常被 try/except 吞掉，
#: 表现为"功能没反应"。**新增桌面模块请加到这里。**
HIDDEN_IMPORTS = [
    'PySide6.QtNetwork',  # 0.31.20 单实例唤醒用的 QLocalServer
    'executors',
    'media_job',
    'kb_bridge',
    'domain_advisor_bridge',      # v0.31.11 领域顾问桥（懒加载，静态分析不可见）
    # ★ 0.31.18：P0-P2 十项能力模块（全部函数内延迟导入 → 静态分析不可见）。
    #   漏一个的后果都是"功能静默消失、一个字不报错"：
    #   devloop=分步生成/工具循环、model_route=重活升级云端、repomap=项目地图、
    #   toolperm=工具权限门、subagents=并行子智能体、failbook=已知坑、
    #   trace=诊断包、office_edit=办公产物就地改。
    'single_instance',  # 0.31.20 单实例+唤醒
    'power',            # 0.31.20 定时关机/重启（真执行）
    'devloop',
    'model_route',
    'repomap',
    'toolperm',
    'subagents',
    'failbook',
    'trace',
    'office_edit',
    # pasm_da（PyPI: pasm-domain-advisor，可选依赖）：函数内 import，
    # 必须显式声明；构建 venv 未装时 PyInstaller 只警告不失败（桥会降级）。
    'pasm_da',
    'pasm_da.engine',
    'pasm_da.gate',
    'pasm_da.domain_profile',
    'pasm_da.llm_client',
    'pasm_da.profiles',
    'pasm_da.profiles.douyin_pet_store',
    'pasm_da.profiles.cross_border_ecom',
    'pasm_da.profiles.food_business_license',
    'msg_source',
    'asr',
    'updater',
    'qt_compat',
    'pasm_light',
    'pasm2_bridge',        # v2.0 桥（v0.31.12 起 pasm2 随包分发，设置项可启用）
    'pasm2_voice',         # v2.0 表达/感知层（v0.31.13 起；桥内 try 导入，必须显式声明）
    'cloud_memory',        # P1 账号接入：可选云同步客户端（纯标准库，pasm_companion try 导入）
    'non_resistance',      # 非抵抗性对齐闸薄适配层（模块内延迟 import pasm2.safety）
    'agent_tools',
    'knowledge',
    'growth',
    'offline_brain',
    'cog',
    'memory_layers',
    'todo',
    'pet_avatar',
    'skillstore',
    'llm_gateway',
    # ★ v0.31.22 修复：openai 云端 SDK 必须显式声明。
    #   真机事故：0.31.22 装好后日志刷 `RuntimeError: openai 库未安装`
    #   （llm_gateway.client_for 里 `from openai import OpenAI` 直接失败）
    #   → 云端模型完全调不起来，所有开发任务报"没有可用模型"。
    #   根因：llm_gateway 对 openai 是**延迟导入**（try/except 包裹），
    #   PyInstaller 静态分析看不见 → 不声明就静默不进包。
    #   依赖链一起声明，避免只进 openai 缺 httpx/httpcore/distro/tqdm。
    'openai',
    'httpx',
    'httpcore',
    'anyio',
    'sniffio',
    'distro',
    'tqdm',
    # 这三个实测已进包（靠 collect_all('pasm'/'playwright' 与静态分析），
    # 但**没有显式声明** → 一旦 import 路径变化就会静默掉出去。
    # 守卫 verify_v0322_frozen_deps.py 会把"未显式声明"判红，故显式列出。
    'pydantic',
    'numpy',
    'PySide6',
    'creators',
    'audio',
    'sysops',
    'cando',
    'platform_ops',
    'accent',
    'persona_style',
    'worklog',
    'symbolic',
    'memrouter',
    'memvec',
    'workctx',
    'facts',
    'worldmodel',
    'engine_factory',
    'browser_agent',
    'live_data',
    'scheduler',
    'connector_mail',
    'connector_calendar',
    'remote_bridge',
    'self_evolve',
    'connector_hub',
    'connector_feishu',
    'connector_discord',
    'connector_wechat',
    'connector_webhook',
    'connector_http',
    'wsclient',
    'pasm.engine_api',
    'pasm.cognitive.agent_team',
    'pasm.cognitive.mathlab',
    'pasm.cognitive.cog',
    'pasm.cognitive.memory_layers',
    'pasm.cognitive.percept',
    'pasm.cognitive.quantum',
    'pasm.cognitive.selfheal',
    'pasm.cognitive.coder',
    'pasm.cognitive.symbolic',
    'pasm.cognitive.memrouter',
    'pasm.cognitive.memvec',
    'pasm.cognitive.learning',
    'pasm.cognitive.workctx',
    'pasm.cognitive.facts',
    'pasm.cognitive.worldmodel',
    'pasm.cognitive.ir',
    'pasm.cognitive.irextract',
    'pasm.cognitive.operators',
    'pasm.cognitive.planning',
    'pasm.cognitive.verifier',
    'attachments',
    'permission',
    'transition',
    'wakeword',
    'option_prompt',
    'process_narration',
    'repo_metrics',
    'self_verify',
    'migrate',
    'autostart',
    'docsuite',
    'logsetup',
    'pet3d',
    'pet3d.glconst',
    'pet3d.m4',
    'pet3d.mesh',
    'pet3d.mat',
    'pet3d.rig',
    'pet3d.anim',
    'pet3d.renderer',
    'pet3d.scene',
    'edge_tts',
    'edge_tts.communicate',
    'aiohttp',
    'workflow_engine',
    'ad_design',
    # v0.31.27 电商套件：四个模块都是**函数内懒加载**，不登记就会在
    # frozen 版静默失效（点「🛒 电商」什么也不发生，一个字不报错）
    'ecom',
    'ecom_render',
    # 专业去底（numpy + QImage）与主图视频（ffmpeg 编排）
    'imgmatte',
    'imgai',          # v0.31.31 AI 商品图精修（去手/换底/换场景）
    'ecom_video',
    'capability',
    'capability_bus',
    'autopilot',
    'context_assembly',
    'ui_tech',
    'pet_tuning',
    'workspace',
    'pasm.cognitive.workspace',
    'scaffold',
    'payment',
    'mcp_bridge',
    'planner',
    'videoeng',
    'pasm_pet',
    'pet_behavior',
    'agent_team',
    'coder',
    'selfheal',
    'effect_view',
    'PySide6.QtWebEngineWidgets',
    'PySide6.QtWebEngineCore',
    'PySide6.QtWebEngineQuick',
    'PySide6.QtQuick',
    'PySide6.QtQuickWidgets',
    'PySide6.QtQml',
    'PySide6.QtWebChannel',
    # v0.31.2：场景导入（读 scenarios/*.json → 人格 + 知识）。
    # ⚠️ 必须登记：pasm_companion 里是**函数内延迟导入**（省启动时间），
    #    PyInstaller 静态分析看不见 → frozen 版会静默丢掉整个「📦 场景」页。
    'scenario',
    'bench',            # 0.31.19 能力基准（有快速指令入口）
    'conncheck',        # 0.31.19 外部链路体检（有快速指令入口）
    # ★ v2.x 语义档编码器依赖（2026-11-25）：SemanticTextEncoder 在
    #   pasm2_voice.py 里是**函数内延迟导入** fastembed，静态分析看不见 →
    #   不声明会让 frozen 版语义档静默降级为 hash（不报错、能力没了）。
    #   模型缓存走 ~/.pasm/fastembed_cache 用户目录（182M，不进包、按需下载），
    #   这里只需让 Python 包能 import；缺模型时编码器自身优雅降级、不崩。
    'fastembed',
    'onnxruntime',
]

#: 要一起打进包的**资源目录**：(源路径, 包内路径)
DATAS = [
    ("desktop/assets", "assets"),
    ("desktop/skills", "skills"),
]

#: 明确排除完整引擎及其 torch 依赖链（防打包机装了 torch 时误打进 ~1GB 依赖）
#: ⚠ `numpy` **不在此列** —— `pasm/cognitive/mathlab.py`（数学脑）自己用它，
#:   排掉会让"表格分析"能力在产物里直接消失（详见 v0.30.8 的取证）。
PASM_HEAVY = [
    'pasm.agent',
    'pasm.config',
    'pasm.envs',
    'pasm.modules',
    'pasm.training',
    'pasm.narrator',
    'pasm.memory_tag',
    'pasm.cli',
    'pasm.__main__',
    'torch',
]

#: ⚠️ `pasm2` **不在排除清单里**（v0.31.12 起随包分发）。
#: 早期实验期曾刻意排除它（随 exe 旁路放置），现在设置界面有「实验：启用 V2 认知引擎」
#: 勾选框，**必须打进包**用户才能开箱启用 —— 见 cli_args() 里的 `--collect-all pasm2`。
EXCLUDES = ["matplotlib", "pytest", "uvicorn", "fastapi"] + PASM_HEAVY

#: UPX 会损坏的可执行文件（压了之后进程起不来，且往往**只表现为功能静默失效**）
UPX_EXCLUDE = ["playwright/driver/node.exe", "QtWebEngineProcess.exe"]


def playwright_parts():
    """尝试收集 playwright（含驱动）。构建机没装就返回空 —— 不算失败。

    返回 (datas, binaries, hiddenimports, upx_exclude)。
    """
    try:
        from PyInstaller.utils.hooks import collect_all
    except Exception:
        return [], [], [], []
    try:
        d, b, h = collect_all("playwright")
        return d, b, h, list(UPX_EXCLUDE)
    except Exception:
        return [], [], [], []


def _repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def sync_version_info() -> str:
    """★ 0.31.16：把 `desktop/version_info.txt` 的版本号与 `appinfo.APP_VERSION` 对齐。

    为什么要有：`--version-file` 只读不写，历次发版靠"记得手改" —— 0.31.16 打包时
    该文件**还停在 0.31.14.0**，于是 exe 文件属性与杀软启发式看到的都是旧版本号
    （用户装的最新版、属性里却写着旧版，很像"没更新成功"）。改成构建时现读现写，
    让"版本号只有一个真相源"这条规则真正落地。

    返回 version_info.txt 路径（读不到 appinfo 就保持原样，不阻断构建）。
    """
    import re
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "version_info.txt")
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_pasm_appinfo", os.path.join(here, "appinfo.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ver = str(getattr(mod, "APP_VERSION", "")).strip()
    except Exception as ex:            # 构建环境异常不该阻断打包
        print("[build_common] 读不到 appinfo.APP_VERSION（%s）→ version_info 保持原样"
              % type(ex).__name__, file=sys.stderr)
        return path
    if not ver:
        return path
    nums = [int(x) for x in re.findall(r"\d+", ver)[:4]]
    while len(nums) < 4:
        nums.append(0)
    tup = ", ".join(str(x) for x in nums)
    try:
        src = open(path, encoding="utf-8").read()
    except Exception:
        return path
    src = re.sub(r"filevers=\([^)]*\)", "filevers=(%s)" % tup, src)
    src = re.sub(r"prodvers=\([^)]*\)", "prodvers=(%s)" % tup, src)
    src = re.sub(r"StringStruct\('FileVersion', '[^']*'\)",
                 "StringStruct('FileVersion', '%s.0')" % ver, src)
    src = re.sub(r"StringStruct\('ProductVersion', '[^']*'\)",
                 "StringStruct('ProductVersion', '%s.0')" % ver, src)
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(src)
        # ⚠️ 必须走 **stderr**：`build_common.py lines` 的 stdout 会被 CI 脚本
        #    `mapfile -t EXTRA < <(...)` 逐行当成 pyinstaller 参数读走 ——
        #    0.31.16 实测把这句打到 stdout，Linux/macOS 构建直接报
        #    `Script file '[build_common] version_info.txt 已对齐 ...' does not exist`
        #    并失败（Windows 走 spec 不受影响，所以只挂在两个非 Windows job 上）。
        print("[build_common] version_info.txt 已对齐 APP_VERSION=%s" % ver,
              file=sys.stderr)
    except Exception as ex:
        print("[build_common] version_info.txt 写入失败：%s" % ex, file=sys.stderr)
    return path


def cli_args() -> list:
    """把上面这些参数转成 PyInstaller **命令行**参数（供 shell 脚本用）。"""
    sync_version_info()                # ★ 0.31.16：版本号现读现写，杜绝 exe 属性漂移
    # ⚠️ 必须是命令行的 `--paths`（不是 spec 字段名 `--pathex`）。
    #    Linux/macOS 通过 `build_common.py lines` 把这些参数直接喂给 pyinstaller 命令行，
    #    `--pathex` 不是合法命令行参数 → pyinstaller 直接报 unrecognized arguments。
    args = ["--paths", _repo_root()]
    for m in EXCLUDES:
        args += ["--exclude-module", m]
    # ⚠️ `--hidden-import` 在 PyInstaller 里是 `action='append'`，**不按逗号拆分** ——
    #    写成 `--hidden-import a,b,c` 会被当成**一个**叫 "a,b,c" 的模块，
    #    于是所有名字**一个都没进包**，而构建照样成功（静默失效）。
    #    必须每个模块一个参数。
    for m in HIDDEN_IMPORTS:
        args += ["--hidden-import", m]
    sep = ";" if os.name == "nt" else ":"          # --add-data 分隔符按平台
    for src, dst in DATAS:
        args.append("--add-data=%s%s%s" % (src, sep, dst))
    try:
        import playwright  # noqa: F401
    except Exception:
        print("[build_common] 未安装 playwright → 跳过（浏览器能力届时优雅提示）",
              file=sys.stderr)
    else:
        args += ["--collect-all", "playwright"]
    # ★ v0.31.12：V2 认知引擎随包（设置项勾选即可用，用户无需自行装包）。
    #   构建 venv 必须装了 pasm2（`pip install pasm2`）；没装就**明确告警**——
    #   否则会打出一个「设置里勾了却永远回退原引擎」的包（静默失效，最难查）。
    try:
        import pasm2  # noqa: F401
    except Exception:
        print("[build_common] !! 构建环境未安装 pasm2 → V2 引擎将无法随包分发；"
              "请先 pip install pasm2", file=sys.stderr)
    else:
        args += ["--collect-all", "pasm2"]
    for f in UPX_EXCLUDE:
        args += ["--upx-exclude", f]
    # ★ 防杀软误报（2026-09-28）：① 彻底关 UPX —— 加壳是木马高发特征，
    #   压缩省的空间远不值误报风险（--upx-exclude 保留仅为兼容旧 spec）。
    #   ② 注入 VERSIONINFO —— 公司名/产品名/版本全空的 exe 是启发式引擎
    #   的头号怀疑对象（实测 0.31.9 主 exe 三个字段全空）。
    args.append("--noupx")
    args.append("--version-file")
    args.append(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "version_info.txt"))
    return args


def main() -> int:
    what = sys.argv[1] if len(sys.argv) > 1 else "cli"
    if what == "cli":
        print(" ".join('"%s"' % a if " " in a else a for a in cli_args()))
        return 0
    if what == "lines":
        # 每行一个参数 —— 给 shell 用 `mapfile -t EXTRA < <(...)` 接收，
        # 比 cli 更适合有空格/特殊字符的路径（不用 eval）。
        for a in cli_args():
            print(a)
        return 0
    if what == "json":
        import json
        print(json.dumps({"hiddenimports": HIDDEN_IMPORTS, "datas": DATAS,
                          "excludes": EXCLUDES, "upx_exclude": UPX_EXCLUDE},
                         ensure_ascii=False, indent=2))
        return 0
    print("用法: build_common.py [cli|lines|json]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
