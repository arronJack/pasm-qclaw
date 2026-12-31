# 桌面 0.31.33 构建手册 · 助理形象商业化设定 v2

> 通用步骤、环境要求、排错表与回滚策略**完全沿用 [`BUILD-0.31.32.md`](BUILD-0.31.32.md)**（构建 venv `.buildvenv_0322`、
> Inno 参数、MSYS_NO_PATHCONV 坑、Gitee/GitCode/GitHub 三端上传要点都一致），本文件只记 0.31.33 的差异与进度勾选。

## 一、0.31.33 相对 0.31.32 的变更（release body 素材）

| # | 变更 | 位置 |
|---|---|---|
| 1 | **专业模式（默认开）**：自主动作只从安静向白名单选（think/nod/stretch/point/arms），绝不飞天或变身；三道闸（采样白名单 → 行为守卫 → 形象层拒绝） | `desktop/pet_behavior.py`（`PRO_HOBBY`）、`desktop/pasm_pet.py`、`desktop/pet_avatar.py` |
| 2 | **动作幅度**滑块（默认 0.70）：总控自主动作时长 × 幅度、间隔 ÷ 幅度 | `desktop/pet_tuning.py`（`pro_mode` / `action_scale`）、`desktop/pasm_pet.py` |
| 3 | **形象主题**：专业蓝（默认）/ 暗夜 / 经典全息；头饰默认关、全息天线默认开 | `desktop/pet_tuning.py`（`THEMES`）、`desktop/pet_avatar.py` |
| 4 | **设置页**：「🧍 小人」→「🖼 助理形象」；专业模式开关 + 主题按钮行 + 陪伴模式折叠区（专业模式下置灰） | `desktop/pasm_companion.py` |
| 5 | 评审与完整方案文档 | `docs/CHARACTER_PRO_SPEC.md` |

完整文案在 `CHANGELOG.md`（两仓）的「0.31.33（2027-01-01）」段与 `pasm-qclaw/release_body_v03133.md`。

## 二、8 步出包（全程在主仓根执行；命令把 0.31.32 换成 0.31.33 即可）

```bat
:: 步骤 1 升版本号（4 处：appinfo ×2、check_versions ×2）—— 本版已由脚本 .tmp_bump_03133.py 完成
:: 步骤 2 PyInstaller
E:\AI\pasm\code\.buildvenv_0322\Scripts\python.exe -m PyInstaller --noconfirm ^
  --distpath dist_v0.31.33 --workpath build_v0.31.33 PASMStudio.spec
:: 步骤 3a Inno 单文件
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.33 ^
  /DSrcDir=..\dist_v0.31.33\PASMStudio desktop\installer.iss
:: 步骤 3b Gitee 分卷
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=0.31.33 ^
  /DSrcDir=..\dist_v0.31.33\PASMStudio /DGiteeSplit=1 ^
  /DOutBase=PASMStudio-Setup-0.31.33-gitee desktop\installer.iss
copy installer\PASMStudio-Setup-0.31.33* ..\pasm-qclaw\installer\
:: 步骤 4 冒烟（Git Bash 下）
python desktop_verify/verify_v0322_frozen_deps.py --check-venv
python desktop_verify/verify_v0322_frozen_deps.py --dist dist_v0.31.33/PASMStudio
python desktop_verify/verify_v0322_no_fake_success.py
:: 步骤 5 回归
python tools/run_tests.py --fast
python tools/check_versions.py --pypi
:: 步骤 6 三端 Release：Gitee 4 件（先 release 后逐个 attach，注意 1 GB 配额）；
::   GitCode upload_url→PUT；GitHub 用 python tools/github_release_upload.py --version 0.31.33
:: 步骤 7 latest.json 已切 0.31.33（本版发布前已由脚本完成）
:: 步骤 8 提交 / tag v0.31.33 / 推三端
```

## 三、发布前逐项打勾

- [x] 步骤 1 四处版本号已改（appinfo ×2、check_versions ×2）+ latest.json + 两仓 CHANGELOG + 6 README 生态索引 + release_body_v03133.md
- [x] 步骤 2 `dist_v0.31.33\PASMStudio\PASMStudio.exe` 生成（5m32s；文件版本 0.31.33.0）
- [x] 步骤 3 单文件 201,752,635 字节（177s）+ 分卷 4 件（178s），已复制到 `pasm-qclaw\installer\`
- [x] 步骤 4 冒烟：版本属性 0.31.33.0 / frozen deps --check-venv 25 绿 + --dist 33 绿 / no_fake 62 绿 / 真启动存活 35s、崩溃特征 0
- [ ] 步骤 5 `run_tests.py --fast` 绿、`check_versions.py --pypi` = `VERSION_GATE_PASS`
- [ ] 步骤 6 三端 Release：Gitee 4 件 + GitCode 1 件 + GitHub 1 件，核对大小
- [ ] 步骤 8 两仓提交、tag `v0.31.33`、三端推送完成；线上 `latest.json` 版本 = 0.31.33

## 四、相关文件（增量）

| 文件 | 作用 |
|---|---|
| `docs/CHARACTER_PRO_SPEC.md` | 0.31.33 形象设定评审与方案（两仓同源） |
| `pasm-qclaw/release_body_v03133.md` | 发布说明（SHA-256 构建后回填） |
| `desktop_verify/verify_v0322_frozen_deps.py` | 冻结版依赖契约（版本无关，`--dist` 参数化） |
| `tools/github_release_upload.py` | GitHub 上传（令牌体检 fail-fast，`--dry-run` 预演） |
