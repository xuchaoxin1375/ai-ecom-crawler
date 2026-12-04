---
title: Electron 应用图标与未签名 NSIS 安装包
spec_id: SPEC-105
document_type: spec
status: implemented
owner: OpenCode
design: ../102-Electron核心打包与环境部署设计.md
updated: 2026-12-04
---

# SPEC-105：Electron 应用图标与未签名 NSIS 安装包

## 目标

为 Windows Electron 桌面壳提供可识别的蜘蛛／蛛网应用图标，并把现有便携目录扩展为按当前用户安装的未签名 NSIS 安装包。窗口、任务栏、便携版可执行文件和安装器共用同一图标；不改动后端业务、环境检查、sidecar 启动和用户数据。

## 非目标

- 不实现代码签名、SmartScreen 信誉、自动更新或增量更新。
- 不在本切片覆盖图形安装向导逐页、升级、干净机器安装和代码签名验收；本机安装、静默安装和卸载作为验证补充。
- 不把 Pillow 加入后端运行依赖；图标只在构建期生成。
- 不实现 Linux／macOS 安装包。
- 不改变现有 Web／局域网入口、FastAPI API、任务账本、认证模型或前端页面。
- 不自动下载 OpenCode、技能或模型凭据。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 图标生成 | OpenCode | `desktop/scripts/generate_icon.py`、`desktop/build/icon.png`、`desktop/build/icon.ico`、`desktop/resources/icon.png`、`desktop/package.json` | `app/` 生产代码、`app/pyproject.toml`、`app/uv.lock` | 现有 Electron 壳 | 蜘蛛／蛛网图标可重复生成；PNG 与多尺寸 ICO 存在 |
| T-02 窗口与打包配置 | OpenCode | `desktop/src/main/main.ts`、`desktop/electron-builder.yml` | 环境检查逻辑、sidecar、用户数据 | T-01 | 两个 BrowserWindow 使用应用图标；exe 与安装器使用同一 ICO |
| T-03 文档与证据 | OpenCode | `desktop/README.md`、`docs/specs/SPEC-105.md`、`docs/specs/README.md`、`docs/README.md`、`docs/94-部署与迁移指南.md`、`docs/102-Electron核心打包与环境部署设计.md`、`docs/adr/0045-Electron桌面壳与环境自检.md`、`docs/21-开工前检查清单.md`、`docs/15-交接.md`、`docs/specs/SPEC-102.md` | 历史验收、业务口径、正式账本 | T-01、T-02 | 打包命令、产物、未签名限制和未覆盖项可追溯 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`docs/21-开工前检查清单.md`）由协调者更新。本切片不启动真实模型构建，不修改正式账本，不创建真实采集运行。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 图标呈现蜘蛛与蛛网，深色圆角背景，透明外边距；提供 512×512 PNG 和多尺寸 Windows ICO。 |
| AC-02 | MUST | Electron 两个 BrowserWindow 显式使用应用图标；便携版 exe 和 NSIS 安装器嵌入同一图标。 |
| AC-03 | MUST | `npm run package:dir` 和 `npm run package:win` 可重复执行；NSIS 安装包按当前用户安装，不自动提权。 |
| AC-04 | MUST | 未签名安装包不伪装成已签名发布；README 和部署文档明确 SmartScreen 提示、签名和自动更新未实现。 |
| AC-05 | MUST | 不修改后端 API、环境检查、sidecar、用户数据或运行依赖；桌面单测、类型检查、构建和 E2E 通过。 |
| AC-06 | MUST | 文档不再保留“NSIS 完全未实现”的旧结论；本机安装、静默安装和卸载已实测，图形向导、升级、干净机器和签名等未覆盖项明确标注。 |

## 验证

```powershell
cd desktop
npm run generate:icon
npm run typecheck
npm test
npm run package:dir
$env:ELECTRON_MIRROR = "https://npmmirror.com/mirrors/electron/"
$env:ELECTRON_BUILDER_BINARIES_MIRROR = "https://npmmirror.com/mirrors/electron-builder-binaries/"
npm run package:win
```

```powershell
$env:ECOM_E2E_HOME = "C:\path\to\desktop-home"
$env:ECOM_E2E_PACKAGED = "C:\path\to\desktop\release\win-unpacked\AI Ecom Crawler.exe"
$env:ECOM_E2E_SKILLS = "1"
npx playwright test
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

## 证据

- 图标脚本：`desktop/scripts/generate_icon.py`，PEP 723 声明 Pillow；`npm run generate:icon` 生成 `desktop/build/icon.png`、`desktop/build/icon.ico` 和 `desktop/resources/icon.png`。ICO 包含 16／24／32／48／64／128／256 七种尺寸。
- 图标视觉：蜘蛛身体和八条腿经过 Catmull-Rom 平滑，腿部和关节为圆角；蛛网使用低透明度青色八边形环和辐条。16／24 像素下仍可识别主体。
- 窗口图标：`desktop/src/main/main.ts` 的环境检查窗口和工作台窗口都设置 `icon: windowIconPath()`；开发版读取 `resources/icon.png`，打包版读取 `resources/icon.png`。
- 打包：`npm run package:dir` 通过；`npm run package:win` 通过，生成 `desktop/release/win-unpacked/AI Ecom Crawler.exe`（250,842,112 字节）和 `desktop/release/AI Ecom Crawler-Setup-0.1.0-x64.exe`（123,602,564 字节，SHA256 `CA26157B094D671FCA5C6F11A0E837AA3935E527866C878AD5AE4AA8A33FD5CD`），以及 `.blockmap`；打包资源中的技能锁为 `edd7410`。
- 图标嵌入：用 `System.Drawing.Icon.ExtractAssociatedIcon` 提取便携版 exe 和安装器图标，均显示蜘蛛／蛛网图案；预览只写入仓库外临时目录。
- 测试：`npm run typecheck` 通过；`npm test` 3 个测试文件、10 项通过；Electron E2E 4 项通过（开发版启动、检查页技能同步、打包版启动、缺运行环境阻断）。
- 本机安装实测（2026-12-04，使用 17:06 构建的安装包，SHA256 `08A8F1A5154EC57013596E6474E9EE61BE8CFBF98D1A1F1C2FF7C7B96DBDECD7`）：`/S`、`/S /currentuser` 安装、启动环境检查、手动选择 `app\.venv`、重启持久化、启动工作台、关闭回收 sidecar 和卸载通过，卸载保留 `%LOCALAPPDATA%\ai-ecom-crawler` 数据与 `%APPDATA%\ai-ecom-crawler-desktop` 配置。首次 `/S` 在存在既有 per-machine 注册时装到 Program Files，清理后不可复现。18:05 重建版未复测安装链。
- 未覆盖：图形安装向导逐页、安装目录选择、升级、干净 Windows 机器、SmartScreen 实际提示、任务栏／Alt+Tab 图标视觉走查、代码签名和自动更新。未调用真实模型，未写入正式账本。

## 风险与回滚

- 未签名安装包会触发 Windows SmartScreen；发布说明必须写明，不能当作签名版本分发。
- 图标是生成的二进制资源；修改图形后必须运行 `npm run generate:icon`，不直接手改 ICO。
- NSIS 安装器按当前用户安装，不自动提权；清理环境后的 `/S` 与 `/S /currentuser` 已按用户目录验证，企业环境的分发策略尚未验证。
- 回滚：移除 `build/icon.*`、`resources/icon.png`、图标配置和 NSIS 配置，继续使用便携目录；不改 API、数据库、用户数据或环境脚本。
