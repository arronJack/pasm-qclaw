# 桌面 0.31.34 构建手册 · 发送失效修复：三道防御

> 通用步骤、环境要求、排错表与回滚策略**完全沿用 [`BUILD-0.31.32.md`](BUILD-0.31.32.md)**（构建 venv
> `.buildvenv_0322`、Inno 参数、MSYS_NO_PATHCONV 坑、三端上传要点都一致），本文件只记 0.31.34 的差异与进度勾选。

## 一、0.31.34 相对 0.31.33 的变更（release body 素材）

| # | 变更 | 位置 |
|---|---|---|
| 1 | **带电切换保护**：设置保存（引擎实验档/人设/接入配置）前若有在途回合，先按「⏹ 停止」同一通道全部取消 + 系统提示，再热切换（根因修复「发送没反应只能重启」） | `desktop/pasm_companion.py` `_settings()` |
| 2 | **chat 回合看门狗**：kind=chat 超 420s 自动 cancel + 出回合表 + 界面恢复；agent/dev 长任务不受管 | `desktop/pasm_companion.py` `_tick_status()` |
| 3 | **发送链路留痕**：`send()` 读取输入框异常必落 `pasm.log`，不再静默吞槽 | `desktop/pasm_companion.py` `send()` |
| 4 | **卫生同步**：镜像无用 import 清理（renderer/connector，对齐主仓 lint 批次） | `desktop/pet3d/renderer.py`、`desktop/connector_webhook.py` |

根因复盘（2027-01-01 23:27~23:34）：设置保存热替换 `self.agent` 无保护 → 在途回合挂住 →
busy 永久 True → 发送键永久「思考中…」且输入框禁用，日志无痕。真机证据在 pasm.log 与
PASM 仓 `.workbuddy/memory/2027-01-01.md`。完整文案见 `pasm-qclaw/release_body_v03134.md` 与两仓 CHANGELOG。

## 二、8 步出包（全程在主仓根执行；命令把 0.31.33 换成 0.31.34 即可）

```bat
:: 步骤 1 升版本号（4 处：appinfo ×2、check_versions ×2）+ latest.json 留到步骤 7
:: 步骤 2 PyInstaller
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -m PyInstaller --noconfirm ^
  --distpath dist_v0.31.34 --workpath build_v0.31.34 PASMStudio.spec
:: 步骤 3a Inno 单文件
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.34 ^
  /DSrcDir=..\dist_v0.31.34\PASMStudio desktop\installer.iss
:: 步骤 3b Gitee 分卷
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.34 ^
  /DSrcDir=..\dist_v0.31.34\PASMStudio /DGiteeSplit=1 ^
  /DOutBase=PASMStudio-Setup-0.31.34-gitee desktop\installer.iss
copy installer\PASMStudio-Setup-0.31.34* ..\pasm-qclaw\installer\
:: 步骤 4 冒烟（Git Bash 下）
python desktop_verify/verify_v0322_frozen_deps.py --check-venv
python desktop_verify/verify_v0322_frozen_deps.py --dist dist_v0.31.34/PASMStudio
python desktop_verify/verify_v0322_no_fake_success.py
:: 步骤 5 回归
python tools/run_tests.py --fast
python tools/check_versions.py --pypi
:: 步骤 6 三端 Release：Gitee 4 件（先 release 后逐个 attach，注意 1 GB 配额）；
::   GitCode upload_url→PUT；GitHub 用 python tools/github_release_upload.py --version 0.31.34
:: 步骤 7 latest.json 切 0.31.34
:: 步骤 8 提交 / tag v0.31.34 / 推三端
```

> **360 坑（2027-01-01 实测）**：本机安装 0.31.33 时 MoveFile 错误 5 反复失败，
> 根因是 360 安全卫士 DLL 劫持防护扣住新写入的 VCRUNTIME140.dll；360 主程序完全退出
> 后安装即成功。**发布后提醒用户**：360 信任区加白 `C:\Users\xiaozhi\AppData\Local\Programs\PASMStudio`。

## 三、发布前逐项打勾

- [x] 步骤 1 四处版本号已改（appinfo ×2、check_versions ×2）+ 两仓 CHANGELOG + 2 README + release_body_v03134.md
- [x] desktop 两仓同步：pasm_companion.py（qclaw→PASM 热修复）+ renderer/connector/version_info（PASM→qclaw lint 对齐）
- [x] 步骤 2 `dist_v0.31.34\PASMStudio\PASMStudio.exe` 生成（0.31.33 用时 5m32s）
- [x] 步骤 3 单文件 + Gitee 分卷 4 件，复制到 `pasm-qclaw\installer\`
- [x] 步骤 4 冒烟：版本属性 0.31.34.0 / frozen deps / no_fake / 真启动存活
- [x] 步骤 5 `run_tests.py --fast` 绿、`check_versions.py --pypi` = `VERSION_GATE_PASS`
- [x] 步骤 7 `latest.json` 版本 = 0.31.34（本机安装后回填 VERSION_GATE_PASS）
- [ ] 步骤 8 两仓提交、tag `v0.31.34`、三端推送完成
- [ ] 步骤 6 三端 Release 上传（按需，见 0.31.32 手册 §六）

## 四、相关文件（增量）

| 文件 | 作用 |
|---|---|
| `pasm-qclaw/release_body_v03134.md` | 发布说明（SHA-256 构建后回填） |
| `desktop_verify/verify_v0322_frozen_deps.py` | 冻结版依赖契约（版本无关，`--dist` 参数化） |
| `tools/github_release_upload.py` | GitHub 上传（令牌体检 fail-fast，`--dry-run` 预演） |
