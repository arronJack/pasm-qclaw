# PASM Studio（桌面）· 产品说明与打包

> 面向开发者：PASM 私库内的 `desktop/` 是 **PASM Studio** 桌面产品的完整源码，
> 公开发行镜像在 Gitee 仓库 `arronzheng/pasm-qclaw`（同样代码 + Releases 安装包）。
> 约定：引擎/桌面改动**先改本仓库**，再同步 qclaw 镜像；分发的是编译后产物，源码留在私有仓库。

## 产品是什么

**PASM Studio · 界面与自主能力版 v0.23.0** —— Windows 桌面 AI 伙伴（桌面小人 + 聊天窗）：

- **双脑结构**：语言脑（DeepSeek / 任意 OpenAI 兼容 / 本地 Ollama）负责"说"；
  PASM 认知脑（情绪 / 性格 / 发育 / 分层记忆）负责"怎么想、记得你"。
- **会干活的助手**：读文件 / 读文件夹 / 打开应用 / 打开聊天里的路径 / 写并运行脚本 /
  生成 PPT·Word·Excel / 全栈项目开发（Python·JS·HTML·Go·Java·Node）/ 上网自学。
- **会成长**：情绪随相处变化、性格随经历漂移、发育阶段婴儿期→成年期（聊天窗与桌面小人一致）。
- **v0.16 新形态**：聊天/干活模式分栏（聊天永不自动开工）；多行大输入框 + 大模型切换；
  左侧会话列表（实时落盘，聊天永不丢）；技能系统（可增删技能、自动检索调用）；
  桌面小人情绪状态机 + 7 套性格 + 性别；自动上网学默认开 + 学后自测。
- **v0.16.5 资料库/学习链路**：学到=原文入库（要点不卡学习）；资料库双击读全文、
  书架整本阅读、关键词过滤；自动化动态只记真实结果；工种分栏按文档/创作分组归位；
  语音兜底改系统自带引擎（离线可发声）；改名实时同步；导航可回对话。
- **v0.16.6 语音/工作台/输入精修**：edge 秒级网络预检防 DNS 挂死（连不上约 0.2s 判定即落
  系统语音）；工种栏去组标题直接排按钮；工作台分类胶囊右上角 ✕ 删除 + 磁盘对账；
  输入框圆角 14px + `/` 弹出指令/工种/技能快选窗。
- **v0.16.7 语音出声/删除修复/Markdown**：System.Speech 声线选择花括号转义修复（此前从未
  执行、总用系统默认声线读中文无声）——本机验证选中 Microsoft Huihui(zh-CN) 朗读成功；
  voice.log 诊断日志 + 设置页「🔔 系统音」测试；工作台/会话右键 QMenu 导入修复（此前
  一点右键即 NameError 弹不出菜单）；条目删除按类型二选一（仅删记录保留文件 / 连文件删）
  并二次确认；资料库阅读器与聊天 Markdown 结构化渲染。
- **环境要求（v0.16 起）**：Windows 10/11 x64 · Python 3.10+（构建用 3.13）·
  PySide6（Qt6）单后端——不再兼容 Win7/8，不再回落 PyQt5。

## 关键代码（v0.16.7）

| 模块 | 作用 |
|---|---|
| `cog.py` | 会话级认知状态机：开口前产出"意图/姿态/温度/检索词"（核心镜像 `pasm/cognitive/cog.py`） |
| `memory_layers.py` | 分层记忆：工作/情景/程序，自动归档自动召回（核心镜像 `pasm/cognitive/memory_layers.py`） |
| `pasm_light.py` | 无 torch 时与七层引擎同接口的轻量认知体（核心镜像 `pasm/light.py`） |
| `pasm_companion.py` | 主聊天窗：意图识别 → 认知皮层 → LLM/本地脑 → 工具执行 → 复盘记忆 |
| `agent_tools.py` | 工具集：路径解析/读文件夹/打开应用/脚本沙箱/联网学习/文件生成 |
| `pasm_main.py` | 产品启动器（桌面小人 + 自动开窗 + crash.log；Win10 起步检查）；**打包入口** |
| `pasm_pet.py` | 桌面小人本体 + 持续学习 + 打盹/复习/自动上网 |
| `skillstore.py` | 技能库：内置（`skills/`，随包分发）+ 用户技能（`%APPDATA%\PASMStudio\skills`）；list/search/add/remove |
| `skills/*.md` | 内置技能规程示例：视频脚本创作 / 营销文案 / 漫剧一条龙 |
| `qt_compat.py` | Qt 命名层（v0.16 起 PySide6 单后端，不再双后端回落） |

> 注意：`pasm_desktop.py` 为早期游戏脚手架，勿作入口；PyInstaller spec 指向 `pasm_main.py`。

## 打包流程（Windows · 0.31.32）

> **0.31.32 已发布（2026-12-31）**：`APP_VERSION=0.31.32`，`PASMStudio-Setup-0.31.32.exe`（201.8 MB）+ Gitee 分卷 4 件，`latest.json` 已切。
> **完整 8 步（含三端上传差异、切通道顺序、回滚、排错、验收勾选）见 [`BUILD-0.31.32.md`](BUILD-0.31.32.md)。**
> 先体检：`python tools\release.py doctor`（探测官方构建 venv `E:\AI\pasm\code\.buildvenv_0322` 与当前解释器；缺项打印 `[MISSING]` 与安装命令，全齐 = `DOCTOR_PASS`）。

```bat
:: 0) 构建环境：官方构建 venv E:\AI\pasm\code\.buildvenv_0322（Python 3.13.14 + PySide6-Addons 6.11.2 + PyInstaller 6.22.3 + pillow + pasm2 2.0.1 + httpx/httpcore + Inno Setup 6）
::    新 venv 一次性安装：<py> -m pip install -r desktop\requirements.txt pyinstaller pillow "pasm2>=2.0.1" httpx httpcore
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -c "import PySide6.QtWebEngineWidgets; print('QtWebEngine OK')"

:: 1) PyInstaller（全新 dist_v/build_v 目录；不要 --clean；不要用 build_windows.bat）
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -m PyInstaller --noconfirm ^
  --distpath dist_v0.31.32 --workpath build_v0.31.32 PASMStudio.spec
::    -> dist_v0.31.32\PASMStudio\PASMStudio.exe（onedir，约 200MB）

:: 2) Inno Setup 6：单文件整包（GitHub）+ 分卷（Gitee，4 个文件）
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.32 ^
  /DSrcDir=..\dist_v0.31.32\PASMStudio desktop\installer.iss
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.32 ^
  /DSrcDir=..\dist_v0.31.32\PASMStudio /DGiteeSplit=1 ^
  /DOutBase=PASMStudio-Setup-0.31.32-gitee desktop\installer.iss
::    -> installer\PASMStudio-Setup-0.31.32.exe 与 -gitee.exe + -gitee-1/2/3.bin

:: 3) 上传三端 Release 之后，最后才改 ..\pasm-qclaw\latest.json（顺序反了更新通道会指向空包）
```

- **唯一版本源**：`appinfo.py` 的 `APP_VERSION`（`PASMStudio.spec` 构建时现读现写 `version_info.txt`）。
  跨平台脚本默认值：`desktop/build_linux.sh` / `desktop/build_macos.sh` 的 `APP_VERSION="${APP_VERSION:-x.y.z}"`。
- **不要** `--clean`（本机删除守卫会拦）；**不要** `desktop/build_windows.bat`（旧 CLI 写法，缺 `HIDDEN_IMPORTS`）。
- 新增桌面模块必须登记 `desktop/build_common.py` 的 `HIDDEN_IMPORTS`（并同步 spec），否则 frozen 版会静默缺功能。
- 本机现状（2026-12-31 实测）：官方构建 venv `.buildvenv_0322`（Python 3.13.14）依赖齐全、`doctor` = DOCTOR_PASS；
  `pasm-build` / `pasm-gui` 虽有 PyInstaller + PySide6，但缺 `httpx`/`httpcore`（openai 3.14 走 httpx2）→ **不要用来打正式包**；
  系统 `C:\Python312` 与默认 python 无 PyInstaller / PySide6；`workbuddy` default venv 的 `Scripts\pyinstaller.exe` 只是残壳。

> ⚠️ **升级通道的 `latest.json` 不在本仓**，而在**公开发行仓 `pasm-qclaw` 的根目录**
> （`desktop/appinfo.py` 的 `APP_LATEST_URL` 指过去，客户端只读那一份）。
> 本仓 `desktop/latest.json` 已于 **v0.31.2 删除** —— 它是手工维护的残留，
> 没有任何代码读写它，于是长期停在 v0.27.8 而无人察觉；留着只会误导。
> 发版时要更新的是**发行仓**的 `latest.json`，顺序见下方「同步约定」第 ③ 步。

## 运行与数据

- 安装版数据在 `%APPDATA%\PASMStudio`（卸载不删）：`pet_state.json`（成长存档）、
  `config.json`、`notes.json`/`prefs.json`（记忆）、`episodic.json`/`procedural.json`/
  `working.json`（分层记忆）、`crash.log`。
- 开发模式用环境变量 `PASM_STUDIO_DIR=<目录>` 隔离数据。
- 未捕获异常由启动器写入 `%APPDATA%\PASMStudio\crash.log` 并弹窗提示。

## 引擎可选化（重要架构决策）

完整引擎 `pasm.agent` 依赖 torch（~100MB）。策略：`pasm_companion.py` 顶部条件导入——
`import pasm.agent` 失败时自动回退 `pasm_light.PASMAgent`（纯 Python，接口一致，
snapshot 字段齐全）。`PASMStudio.spec` 显式排除 torch/numpy/引擎子模块，
安装包约 55MB（vs 带 torch 的 143MB）；开发环境装了 torch 仍走完整引擎。

## 同步约定（开发主仓 ↔ 公开发行仓）

```
E:/AI/pasm/code/PASM/          开发主仓（私有）：pasm/（引擎+认知层）+ desktop/ + tools/ + docs/
   └─ desktop/cog.py          ↔ pasm/cognitive/cog.py           薄壳同源（sys.modules 别名）
   └─ desktop/memory_layers.py ↔ pasm/cognitive/memory_layers.py
   └─ desktop/pasm_light.py    ↔ pasm/light.py
   └─ desktop/build_common.py  = 打包参数**单一真相源**（Windows/Linux/macOS 三方共用）
E:/AI/pasm/code/pasm-qclaw/    公开发行仓（Gitee + GitCode + GitHub 三端）：
                               desktop/      与主仓**逐字节同源**
                               latest.json   **升级通道真身**（在仓库根目录）
                               README / CHANGELOG / Release 安装包
```

改动 `desktop/` 或认知层之后：

① **认知层**改动：`desktop/<同名>.py` 必须是**薄壳**
   （`sys.modules[__name__] = 实现`，绝不用属性拷贝），跑 `python tools/check_core_fork.py`；
② **桌面代码**改动：`desktop/` 下**所有**文件复制到发行仓 `pasm-qclaw/desktop/`，
   再跑 `python tools/desktop_verify/verify_repo_sync_v0312.py` —— 它**逐字节**比对两份
   `desktop/`、反查发行仓有没有私自改动，并**用子进程真起一次窗口**验证同步过去那份能用；
③ **版本与文档**：改 `APP_VERSION`（唯一版本源）→ 更新**发行仓**根目录的
   `latest.json` / `README.md` / `CHANGELOG.md`（升级弹窗展示的是 `latest.json` 的 `notes`）；
④ **打包发版**：PyInstaller（全新 `dist_v<版本>` 目录）→ Inno（单文件整包 +
   `/DGiteeSplit=1` 分卷）→ `tools/publish_release_multi.py` 发三端 Release
   → `tools/clean_old_releases.py` 只留最新版安装包。

> 历史提醒：旧文档里的 `E:/AI/PASM`（"权威私库"）与 `E:/AI/pasm_qclaw_release`（"发行镜像仓"）
> **都已不存在**。`E:/AI/PASM` 与 `E:/AI/pasm` 是同一个目录、且只是**生态根**（不是 git 仓）；
> 发行仓就叫 `pasm-qclaw`，与开发主仓同在 `E:/AI/pasm/code/` 下。

> 开源策略（2026-09）：pasm-qclaw 开发主仓计划后续开源供共同研究；
> PASM（完整引擎 + 认知皮层）暂不开源，等进一步优化扩展后再定。
