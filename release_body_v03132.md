# PASM Studio v0.31.32 · 更省 token 的上下文 + 可选云同步（☁ 账号）

这一版做了两件对日常使用最实在的事：**让 V2 引擎的历史压缩真正省 token**，以及**给桌面加了一个默认关闭、本地优先的可选「云同步记忆」**。

## 核心变化

- **V2 上下文压缩 2.0（更省 token）**：近原文封顶（单条 700 字头尾截断、总量 2200 字）+ min-cost 守卫（V2 永不比 V1 贵）；实测比旧版省 **33.5% ~ 90.8%** 上下文 token，真实问答 A/B 准确率持平。
- **☁ 账号页（可选云同步，默认关、本地优先）**：设置里新增「☁ 账号」页，填平台地址 + API Key，可「测试连接」；不开开关不发任何请求。
- **自动补同步**：开关开着但地址/Key 还没配全时，发言先存本机 `cloud_pending.json`（最多 200 条），配全保存后后台按序补推，并把本地已有原话去重补推。
- **实时心境同源**：开云同步时，随发言同步把当前心境（valence/arousal）一并推给云端，30 分钟内的云端记忆替身用心境真值；过期 / 未推则按记忆条目计算。
- **构建与依赖**：`desktop/pasm2_voice.py` 转发到 PyPI `pasm2.voice`（构建环境需 `pasm2>=2.0.1`）；构建清单已登记 `cloud_memory`。

## 下载与安装

- **GitHub / GitCode**：下载 `PASMStudio-Setup-0.31.32.exe`（单文件整包，约 201.8 MB）。
- **Gitee**：下载 `PASMStudio-Setup-0.31.32-gitee.exe` 以及 `-1.bin` / `-2.bin` / `-3.bin` 共 4 个文件到**同一目录**，运行 `.exe` 即可（Inno 自动找同卷，无需手动合并）。
- 系统要求：Windows 10/11 x64。安装版数据在 `%APPDATA%\PASMStudio`（卸载不删）。

## 校验

`PASMStudio-Setup-0.31.32.exe` SHA-256：
`8dcdd32107e788bbcf4486227a60a361994c66ac612615191f082da03b448da4`

- 冻结依赖契约 `verify_v0322_frozen_deps.py`：33 项断言全绿（PYZ 收录 openai / httpx / httpcore / anyio / aiohttp / pydantic / numpy / PySide6 / pasm2*）。
- 不假装成功契约 `verify_v0322_no_fake_success.py`：62 项断言全绿。
- 冻结版真启动冒烟：进程存活 30s、崩溃特征 0、隔离数据目录 9 个文件落盘。
- 回归：`pytest tests/`、版本闸门、分叉检查通过。

## 已知边界

- 云同步**默认关闭**；开启后只推送用户发言文本与心境快照，不含模型 Key。
- 云端替身的心境只在快照 30 分钟内与桌面同源；超时回退到基于记忆条目的心境。
- 云端平台为单节点 SQLite 服务，公网部署与在线支付尚未接入（手工开通额度包）。
- 构建源：`E:\AI\pasm\code\PASM` 主仓 `desktop/`，与 `pasm-qclaw/desktop/` 逐字节同源。
