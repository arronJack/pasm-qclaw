# PASM Studio 0.31.32 · 安装包构建步骤（内置于 0.31.32 桌面目录）

> **状态（2026-12-31）**：0.31.32 **已构建并发布**——`PASMStudio-Setup-0.31.32.exe`（201.8 MB）+ Gitee 分卷 4 件，
> `APP_VERSION=0.31.32`、`pasm-qclaw/latest.json` 已切到 `v0.31.32`（GitHub Release 因本机令牌 401 暂缺，其余两端口已传）。
> 本文保留为**可复现的构建 / 发布手册**（下次发版改版本号照做）；出问题看 §五，要撤看 §四。

---

## 一、构建机要求（缺一不可）

| 项 | 要求 | 怎么确认 |
|---|---|---|
| 系统 | Windows 10/11 x64 | — |
| Python | **3.12 / 3.13 均可**；本机用**官方构建 venv** `E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe`（Python 3.13.14） | `E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe --version` |
| 构建依赖 | `PySide6-Addons`（**不能只装 Essentials**，否则拿不到 QtWebEngine 绑定、静默降级）、`pyinstaller`、`pillow`、`pasm2>=2.0.1`、**`httpx` + `httpcore`**（openai 冻结契约，PYZ 校验要求） | 见下方 + `python tools\release.py doctor` |
| 打包器 | Inno Setup 6（`ISCC.exe`） | `"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /?` |
| 磁盘 | ≥ 6 GB 可用（`dist_v*/`、`build_v*/` 各约 0.5–1 GB） | — |

优先用**已就绪的官方构建 venv**（`.buildvenv_0322`）；新建 venv 时 3.12 / 3.13 均可，但依赖必须装齐：

```bat
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -m pip install -r desktop\requirements.txt pyinstaller pillow "pasm2>=2.0.1" httpx httpcore
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -c "import PySide6, pasm2, PyInstaller, httpx, httpcore; print(PySide6.__version__, pasm2.__version__, PyInstaller.__version__)"
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -c "import PySide6.QtWebEngineWidgets; print('QtWebEngine OK')"
```

最后一行必须打印 `QtWebEngine OK`（报错 = 装的是 Essentials）。
`pasm2` 也必须能导入：`PASMStudio.spec` 里的 `collect_all('pasm2')` 没装会直接抛错（不产出残缺包）。

> 先跑一次体检：`python tools\release.py doctor`（在开发主仓）—— 依次探测「官方构建 venv」与当前解释器：
> PyInstaller / PySide6(+QtWebEngine) / pillow / pasm2>=2.0.1 / httpx+httpcore / ISCC，只读不装；全齐 = `DOCTOR_PASS`。

**本机实测（2026-12-31）**：
- **官方构建 venv** `E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe`（Python 3.13.14）已装 PyInstaller 6.22.3、
  PySide6-Addons 6.11.2（QtWebEngine OK）、pillow 12.3.0、pasm2 2.0.1、openai 3.24.0 + httpx 0.28.1 + httpcore 1.0.9 → **可出包**（`DOCTOR_PASS`）。
- **不要用** `workbuddy\binaries\python\envs\pasm-build` / `pasm-gui` 打正式包：它们有 PyInstaller + PySide6，但装的是 openai 3.14（走 `httpx2`）
  且**没有 `httpx`/`httpcore`** → `verify_v0322_frozen_deps` 的 PYZ 契约 FAIL（实测踩过，已弃用并重打）。
- 系统 `C:\Python312` 与默认 `python`（3.13.14）都没有 PyInstaller / PySide6；`workbuddy\envs\default\Scripts\pyinstaller.exe` 只是**残壳**（包已卸）。
- Inno Setup 6 已装。**0.31.32 已在本机构建**：`dist_v0.31.32`（735 MB onedir）+ `installer\PASMStudio-Setup-0.31.32.exe`（201.8 MB）+ `-gitee` 分卷 4 件。

---

## 二、0.31.32 相对 0.31.31 的变更（release body 素材）

| # | 变更 | 位置 |
|---|---|---|
| 1 | **V2 上下文压缩 2.0**：单条 700 字头尾截断 / 总 2200 字 + min-cost 守卫（V2 永不比 V1 贵）；实测省 33.5%–90.8%，A/B 准确率持平 | `pasm2` 2.0.1 + 桌面 V2 桥 |
| 2 | **☁ 账号页**（设置内，可选云同步，**默认关、本地优先**）：平台地址 / API Key / 开关 / 测试连接 / 本机用户标识 | `desktop/cloud_memory.py`、`desktop/pasm_companion.py` |
| 3 | **自动补同步**：开关开着但地址/Key 未配全 → 发言存本机 `cloud_pending.json`（上限 200）→ 配全保存后按序补推 + 本地历史去重补推 | `desktop/cloud_memory.py` |
| 4 | **实时心境同源**：随 `observe` 带 `mood`（valence/arousal），云端 30 分钟内用这份快照 | `desktop/cloud_memory.py` |
| 5 | **pasm2 门面**：`desktop/pasm2_voice.py` 转发到 `pasm2.voice`；`build_common.py` 构建期校验可导入 | `desktop/pasm2_voice.py` |
| 6 | 构建清单登记 `cloud_memory` | `desktop/build_common.py` |

完整文案在 `CHANGELOG.md` 的「0.31.32（2026-12-31）」段。

---

## 三、8 步出包（全程在仓库根执行）

> 开发主仓：`E:\AI\pasm\code\PASM`（`PASMStudio.spec` 的 `pathex` 写死这个路径）；
> 发行仓：`E:\AI\pasm\code\pasm-qclaw`（`desktop/` 与主仓逐字节一致）。
> **换机器**：把两份 `PASMStudio.spec` 的 `pathex=['E:/AI/pasm/code/PASM']` 改成实际路径，否则 `collect_all('pasm')` 失败/漏模块。

### 步骤 0 · 基线（1 分钟）
```bat
git status --short            :: 只允许 analysis/ 等历史暂存，desktop/ server/ 不应有未提交改动
git log --oneline -1          :: 记下提交号，写进 release body
findstr APP_VERSION desktop\appinfo.py
findstr version ..\pasm-qclaw\latest.json   :: 均应仍为 0.31.31
```

### 步骤 1 · 升版本号（4 处，`latest.json` 留到步骤 7）
1. `desktop/appinfo.py` → `APP_VERSION = "0.31.32"`
2. `pasm-qclaw/desktop/appinfo.py` → 同上（逐字节同步）
3. `tools/check_versions.py` 的 `("pasm-qclaw", "0.31.31")` → `"0.31.32"`
4. `tools/check_versions.py` 的 `for needle in (..., "0.31.31", ...)` → `"0.31.32"`

`PASMStudio.spec` 调 `build_common.sync_version_info()` 现读现写 `desktop/version_info.txt`，exe 属性自动跟。
> 中间态会红（appinfo 已是 0.31.32、latest.json 还是 0.31.31）—— 这是预期的，步骤 7 后必须复原 `VERSION_GATE_PASS`。
> **注意**：从 Git Bash 调 ISCC 时要加 `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`，否则 `/D...` 参数会被路径转换、报 `You may not specify more than one script filename`；用 cmd.exe 则无此问题。

### 步骤 2 · PyInstaller 打包（约 5–15 分钟）
```bat
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -m PyInstaller --noconfirm ^
  --distpath dist_v0.31.32 --workpath build_v0.31.32 PASMStudio.spec
```
- **不要加 `--clean`**（本机删除守卫会拦）；用全新的 `dist_v0.31.32` / `build_v0.31.32` 即可。
- **不要用 `desktop\build_windows.bat`**（v0.2.x 时代旧写法，缺 `HIDDEN_IMPORTS`，会出"能启动但功能静默缺失"的包）。
- 预期产物：`dist_v0.31.32\PASMStudio\PASMStudio.exe`（onedir，约 200 MB）。
- 新增桌面模块必须同时登记 `desktop/build_common.py` 的 `HIDDEN_IMPORTS` 与 spec 的 `hiddenimports`，否则 frozen 版 `ModuleNotFoundError` 会被 try/except 吞掉。

### 步骤 3 · Inno Setup 打安装包
```bat
:: 3a 单文件整包（GitHub / 本地安装）
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.32 ^
  /DSrcDir=..\dist_v0.31.32\PASMStudio desktop\installer.iss
::    -> installer\PASMStudio-Setup-0.31.32.exe

:: 3b Gitee 分卷版（单附件硬上限 100MB；DiskSliceSize=99000000 固定）
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.32 ^
  /DSrcDir=..\dist_v0.31.32\PASMStudio /DGiteeSplit=1 ^
  /DOutBase=PASMStudio-Setup-0.31.32-gitee desktop\installer.iss
::    -> installer\PASMStudio-Setup-0.31.32-gitee.exe + -gitee-1/2/3.bin（共 4 个文件）
```
可选的代码签名：有证书才做（`/DSignToolName=signtool` 或 `/S"signtool=..."`），没有就跳过。
```bat
copy installer\PASMStudio-Setup-0.31.32* ..\pasm-qclaw\installer\
```
（`installer/` 已 gitignore，不进 git；`tools/publish_release.py` 默认会在这里找包。）

### 步骤 4 · 构建后冒烟（装机前必过）
| 检查 | 做法 | 通过标准 |
|---|---|---|
| 版本属性 | 右键 exe → 属性 → 详细信息 | 文件版本 `0.31.32.0` |
| 启动 | 双击 `dist_v0.31.32\PASMStudio\PASMStudio.exe` | 主窗正常、无闪退 |
| 冻结依赖契约 | `python desktop_verify\verify_v0322_frozen_deps.py --check-venv`；再加 `--dist dist_v0.31.32\PASMStudio` | 全 `[OK]`，无 `[FAIL]` |
| 不假装成功契约 | `python desktop_verify\verify_v0322_no_fake_success.py` | 全过 |
| 新功能可见 | 设置 →「☁ 账号」页在；地址/Key 可「测试连接」；V2 开关可用 | 都在 |
| 数据保留 | 安装 → 卸载 → 重装 | `%APPDATA%\PASMStudio` 未被删 |

### 步骤 5 · 回归与闸门
```bat
python tools\run_tests.py
python tools\check_versions.py --pypi
```
- 步骤 7 之前版本项会红（预期中间态）；**其余项必须全绿**（pytest 35 项、分叉检查、`REPO_GATE_PASS`），有红先修。
- `--pypi` 核对 8 个公开包本地版本 = PyPI 最新（`pasm2` 应为 2.0.1）。

### 步骤 6 · 上传三端 Release（**先传包，后改通道**）
| 平台 | 建 Release | 上传附件 | 传什么 |
|---|---|---|---|
| **GitHub** `arronJack/pasm-qclaw` | `POST /repos/arronJack/pasm-qclaw/releases`（`tag_name`/`name`/`body`/`target_commitish=master`） | `POST uploads.github.com/repos/arronJack/pasm-qclaw/releases/:id/assets?name=X`，**裸 binary**（curl `--data-binary @file` 在 Windows 会被误解析 → 用 Python urllib/Node） | 单文件 `PASMStudio-Setup-0.31.32.exe` |
| **Gitee** `arronzheng/pasm-qclaw` | `POST /repos/arronzheng/pasm-qclaw/releases`，**必须带 `target_commitish`** | `POST /repos/:id/attach_files`，**multipart/form-data，字段名 `file`** | **4 个分卷**（`-gitee.exe` + 3 个 `.bin`）逐个 attach 到同一 release |
| **GitCode** `arronzheng/pasm-qclaw` | `POST api.gitcode.com/api/v5/repos/arronzheng/pasm-qclaw/releases`，`PRIVATE-TOKEN` 头，**必填 `name`**、`release_status:"latest"`；无 `id`，按 tag 定位 | **预签名两步**：`GET .../releases/:tag/upload_url?file_name=X` → 取 `{url, headers}` → 对 url 发 **PUT**（POST 静默失败） | 单文件 `PASMStudio-Setup-0.31.32.exe` |

Release `body` **只放 markdown 正文**（误传请求 JSON 会把 JSON 原文显示出来）。说明文件放
`pasm-qclaw/release_body_v03132.md`（参考 `release_body_v03131.md`）：0.31.32 CHANGELOG + 下载/安装/校验/已知边界。

现成脚本的边界（`tools/publish_release.py`）：只覆盖 **Gitee + GitHub**，不管 GitCode；Gitee 侧只传 `--exe` 指定的**单个文件**。
所以：
```bat
python tools\publish_release.py --ver 0.31.32 --dry-run ^
  --title-gitee "v0.31.32 · V2 省 token + 可选云同步" --title-github "v0.31.32 · V2 context 2.0 + optional cloud sync" ^
  --body-file ..\pasm-qclaw\release_body_v03132.md
```
- Gitee 用 `--exe ..\pasm-qclaw\installer\PASMStudio-Setup-0.31.32-gitee.exe`，建完再手工把 3 个 `.bin` 以 multipart 字段 `file` attach 到同一 release；**绝不把整包传给 Gitee**（>100MB 必失败）。
- 传完逐个平台核对附件数：Gitee 4 / GitHub 1 / GitCode 1，及文件大小。

### 步骤 7 · 切更新通道（**安装包已上传之后**）
1. `pasm-qclaw/latest.json`：`version=0.31.32`；`download_url=https://gitee.com/arronzheng/pasm-qclaw/releases/tag/v0.31.32`；`notes` 写摘要；`published_at` 写实际时间（`+08:00`）；`min_update_from` 保持 `0.20.0`。
2. 确认 `desktop/appinfo.py` 与 `pasm-qclaw/desktop/appinfo.py` 都是 `0.31.32`。
3. 索引与文案（`check_versions.py` 逐项核）：`check_versions.py` 两处硬编码；6 个 README 生态索引里 `pasm-qclaw` 行；
   `pasm-qclaw/docs/pasm_ecosystem.md`、`PASM-Lite/docs/pasm_ecosystem.md` 的 `0.31.31` → `0.31.32`；
   `pasm-qclaw/CHANGELOG.md` 去掉「（未发布）」并写日期；`pasm-qclaw/README.md`「最新」段。
4. 复跑：`C:\Python312\python.exe tools\check_versions.py --pypi` → 必须 `VERSION_GATE_PASS`；`tools\run_tests.py --fast` → `ALL_GREEN`。

### 步骤 8 · 提交 / tag / 推三端
```bat
:: 主仓
git add desktop\appinfo.py tools\check_versions.py CHANGELOG.md docs\ README.md
git commit -m "release(desktop): 0.31.32 版本号 + 发布文档"
git push github HEAD:master & git push gitcode HEAD:master & git push origin HEAD:master
git tag v0.31.32 & git push github v0.31.32 & git push gitcode v0.31.32 & git push origin v0.31.32

:: 发行仓
cd ..\pasm-qclaw
git add desktop\appinfo.py latest.json CHANGELOG.md README.md docs\pasm_ecosystem.md release_body_v03132.md
git commit -m "release: v0.31.32 · V2 省 token + 可选云同步"
git push github HEAD:master & git push gitcode HEAD:master & git push origin HEAD:master
git tag v0.31.32 & git push github v0.31.32 & git push gitcode v0.31.32 & git push origin v0.31.32
```
推送后核对：`https://gitee.com/arronzheng/pasm-qclaw/raw/master/latest.json` 的 `version` = `0.31.32`；
三端可见性：`PASM` 私有、`pasm-qclaw` 公开。

---

## 四、回滚 / 撤包

| 场景 | 做法 |
|---|---|
| 包有问题，还没改 `latest.json` | 什么都不用做：通道仍指 0.31.31，用户收不到 0.31.32 |
| 已改 `latest.json` 要停推 | 把 `latest.json` 改回 0.31.31（version/download_url/notes/published_at）并推送；已升级用户不会被"降级通知"（只认更大版本号） |
| 已升级用户要修 | 发 `0.31.33` 向前修复；必要时把该 Release 标 prerelease/撤附件，同时 `latest.json` 改回 |
| 某平台附件残缺 | 只补传缺的文件，不改 `latest.json`（通道只看版本号） |

---

## 五、排错

| 现象 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: PySide6` / 打包后白窗 | 解释器里没装 Addons（只有 Essentials 或裸环境） | 用 `.buildvenv_0322\Scripts\python.exe` 或重装 `-r desktop\requirements.txt`；验证 `import PySide6.QtWebEngineWidgets` |
| `pyinstaller` 报 `No module named PyInstaller` | 只有残壳入口点（default venv），包其实没装 | 改用 `.buildvenv_0322\Scripts\python.exe -m PyInstaller`；清残壳见 §六 |
| `verify_v0322_frozen_deps --dist` 报找不到 `PYZ-00.pyz` | PyInstaller 6 onedir 把 PYZ 打进 exe，dist 下无独立文件 | 校验脚本已回退读同源 `build_v*/PASMStudio/PYZ-00.pyz`；确认 build 目录与 dist 同版本 |
| 用 pasm-build / pasm-gui 打包后 frozen 契约报 PYZ 缺 `httpx`/`httpcore` | 那两个 venv 的 openai 3.14 走 httpx2 且未装 httpx/httpcore | 改用 `.buildvenv_0322` 重打（本机已按此修复） |
| ISCC 报 `You may not specify more than one script filename` | 在 Git Bash 里 `/D...` 被 MSYS 路径转换 | 加 `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`，或换 cmd.exe |
| `collect_all('pasm2')` 报错 / 包内 V2 不可用 | 构建环境没装 `pasm2>=2.0.1` | `pip install "pasm2>=2.0.1"` 后重打 |
| `--clean` 被拦 / 删目录报错 | 本机删除守卫 | 换全新的 `dist_v*` / `build_v*` 目录名，别用 `--clean` |
| `collect_all('pasm')` 断言失败 | `pathex` 写死旧路径 | 改两份 `PASMStudio.spec` 的 `pathex` 为实际仓库根 |
| `iscc` 不是内部或外部命令 | 没在 PATH | 用绝对路径 `"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"` |
| Gitee 报附件过大/失败 | 单附件 >100MB | 用 `-gitee` 4 个分卷，勿传整包 |
| Gitee 建 release 400 | 缺 `target_commitish` | 请求体补 `"target_commitish":"master"` |
| GitCode "成功"但页面没附件 | 普通 POST 静默失败 | 必须 `upload_url` → **PUT** |
| Release 页面显示整段 JSON | `body` 传了请求 JSON | 只传 markdown；Gitee 若要 PATCH 修还必须带 `tag_name` |
| 版本闸门红「桌面版本不一致」 | appinfo 改了、latest.json 没改（或反之） | 步骤 7 前的预期中间态；发完一次改齐 |

---

## 六、发布前逐项打勾

- [x] 步骤 0 基线干净（2026-12-31 构建于主仓 `69f5fec` 之后工作区）
- [x] 步骤 1 四处版本号已改（appinfo ×2、check_versions ×2）
- [x] 步骤 2 `dist_v0.31.32\PASMStudio\PASMStudio.exe` 生成（4m33s，无 `collect_all` 报错）
- [x] 步骤 3 单文件 1 个（201.8 MB）+ `-gitee` 分卷 4 个，已复制到 `pasm-qclaw\installer\`
- [x] 步骤 4 冒烟：版本属性 0.31.32.0 / frozen deps 33 项全绿 / no_fake 62 项全绿 / `FROZEN_SMOKE_PASS`（存活 30s、崩溃特征 0、落盘 9 文件）
- [x] 步骤 5 `run_tests.py` 绿
- [x] 步骤 6 三端 Release：**Gitee 4 件 + GitCode 1 件 + GitHub 1 件全部已传并核对大小**
      （GitHub 于 2026-12-31 23:5x 用 `python tools/github_release_upload.py --version 0.31.32`
      补传：release id 505545297，`PASMStudio-Setup-0.31.32.exe` 201,762,124 字节，`GITHUB_UPLOAD: OK`）
- [x] 步骤 7 `latest.json` 已改且 `check_versions.py --pypi` = `VERSION_GATE_PASS`
- [x] 步骤 8 两仓提交、tag、三端推送完成；线上 `latest.json` 版本 = 0.31.32

> 清 `pyinstaller.exe` 残壳（workbuddy default venv，包已卸）：删 `C:\Users\xiaozhi\.workbuddy\binaries\python\envs\default\Scripts\` 下的
> `pyinstaller.exe` 与 `pyi-*.exe` 6 个孤儿入口即可（不动其它 venv：`pasm-build` / `pasm-gui` / `.buildvenv_0322` 里的是真安装）。

---

## 七、相关文件

| 文件 | 作用 |
|---|---|
| `PASMStudio.spec` | Windows PyInstaller 参数（`pathex` / `collect_all('pasm')` / `collect_all('pasm2')` / `sync_version_info()`） |
| `desktop/build_common.py` | 打包参数唯一真相源（`HIDDEN_IMPORTS` / `DATAS` / `EXCLUDES`） |
| `desktop/installer.iss` | Inno 脚本（`/DAppVersion` `/DSrcDir` `/DGiteeSplit` `/DOutBase` `/DSignToolName`） |
| `desktop/appinfo.py` | `APP_VERSION`（唯一版本源）与 `APP_LATEST_URL` |
| `pasm-qclaw/latest.json` | 线上更新通道（**最后改**） |
| `tools/check_versions.py` | 版本一致性闸门（含两处硬编码） |
| `tools/publish_release.py` | Gitee+GitHub 建 Release 传附件（不含 GitCode；Gitee 分卷要补传 3 个 `.bin`） |
| `tools/github_release_upload.py` | GitHub 补传单文件（令牌体检 → 复用/建 Release → 上传 → 复核，`--dry-run` 可预演） |
| `tools/release.py` | `doctor`（体检）· `plan desktop --ver X`（打印清单）· `check` · `wheel pasm2` |
| `desktop_verify/verify_v0322_frozen_deps.py` | 冻结版依赖契约（`--check-venv` / `--dist DIR`） |
| `desktop_verify/verify_v0322_no_fake_success.py` | 模型不可用不许假成功契约 |
