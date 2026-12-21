---
title: Electron 依赖扫描与位置选择
spec_id: SPEC-106
document_type: spec
status: implemented
owner: OpenCode
design: ../105-依赖扫描与位置选择设计.md
updated: 2026-12-04
---

# SPEC-106：Electron 依赖扫描与位置选择

## 目标

让 Electron 检查页复用本机已有的 Python／虚拟环境、技能、浏览器和 OpenCode，并允许手动选择这些位置。检查结果记录实际使用的路径和来源；启动 FastAPI 时使用同一套解析结果，不再只认托管目录。

本规格是 SPEC-102／SPEC-104 的环境扩展。它不改变安装脚本写入托管目录的语义，也不修改外部目录。

## 非目标

- 不扫描整个磁盘，不按任意文件名猜测依赖。
- 不自动安装 OpenCode、模型 provider 或技能。
- 不复制、移动、覆盖或删除外部 venv、技能和浏览器目录。
- 不把外部 venv 的锁文件哈希写成已验证。
- 不改变 FastAPI API、任务账本、规则运行时或前端业务页面。
- 不实现 Linux／macOS 安装包。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 资源发现与检查 | OpenCode | `desktop/src/shared/env/resources.ts`、`desktop/src/shared/env/check.ts`、`desktop/src/shared/env/check.test.ts`、`desktop/src/shared/types.ts` | `app/` 业务代码、环境安装语义 | 设计确认 | 典型目录可扫描；外部 venv 导入校验；结果含 resolved |
| T-02 主进程与配置 | OpenCode | `desktop/src/main/main.ts`、`desktop/src/main/sidecar.ts`、`desktop/src/shared/desktop-api.ts`、`desktop/src/preload/preload.ts`、`app/src/ecom_crawler/runtime/browser.py`、`app/tests/test_browser.py` | FastAPI API、数据账本 | T-01 | 手动位置和网络设置持久化；sidecar 使用 resolved Python／技能／浏览器；系统浏览器可作为默认 |
| T-03 CLI 参数与下载环境 | OpenCode | `desktop/src/setup/cli.ts` | 安装到托管目录的默认行为 | T-01 | `check`／安装支持 `--python`、`--venv`、`--skills-dir`、`--browser-dir`、`--browser-executable`、`--opencode`、`--proxy`、`--browser-download-host` |
| T-04 检查页 | OpenCode | `desktop/src/setup/setup.ts`、`desktop/src/setup/index.html`、`desktop/src/setup/styles.css`、`desktop/e2e/setup.spec.ts` | 工作台业务页面 | T-02 | 显示路径／来源；选择目录／系统浏览器和恢复自动检测可用；代理与浏览器下载源可保存 |
| T-05 验证与文档 | OpenCode | 本 spec、`desktop/README.md`、`docs/105-依赖扫描与位置选择设计.md`、`docs/102-Electron核心打包与环境部署设计.md`、`docs/94-部署与迁移指南.md`、`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md` | 历史验收、正式账本 | T-01～T-04 | 单测、E2E、CLI 实测、打包和文档检查通过 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`）由协调者更新。本切片不启动真实模型构建，不写入正式账本。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 托管目录为空时，能自动发现 `app/.venv`（或仓库根 `.venv`）并验证后端导入；不需要重新安装 Python 即可通过必需项。 |
| AC-02 | MUST | 能自动发现常见技能目录（OpenCode／Claude／Agents／Codex 全局目录或项目 `skills`）、`ms-playwright` 浏览器和 PATH 中的 OpenCode；检查页显示实际路径。 |
| AC-03 | MUST | 检查页可手动选择虚拟环境目录、技能目录、浏览器目录和 OpenCode 可执行文件；选择写入 `desktop-config.json`，重启后仍生效。 |
| AC-04 | MUST | 手动选择的路径无效时不被静默替换；显示具体失败原因，并允许恢复自动检测或重新选择。 |
| AC-05 | MUST | sidecar 使用 resolved Python；技能目录通过 `ECOM_BUILD_SKILLS_DIR` 传递；已有浏览器目录通过 `PLAYWRIGHT_BROWSERS_PATH` 传递；系统浏览器通过 `ECOM_BROWSER_EXECUTABLE`／`SCRAPLING_EXECUTABLE_PATH` 传递。 |
| AC-06 | MUST | 点击“安装运行环境”“同步技能”“安装浏览器”仍只写托管目录，并清除对应手动位置，避免安装完成后继续使用旧外部路径。 |
| AC-07 | MUST | 不修改外部 venv、技能和浏览器目录；不把外部 venv 锁文件状态标成已验证。 |
| AC-08 | MUST | 支持选择系统 Chrome／Edge 可执行文件；应用运行和 Scrapling 配置能通过环境变量默认使用该浏览器，规则显式配置仍优先。 |
| AC-09 | MUST | 检查页可保存网络代理，安装和下载子进程使用该代理；代理不写入系统或全局包管理器配置，日志不打印认证信息。 |
| AC-10 | MUST | 检查页可保存浏览器下载源（`PLAYWRIGHT_DOWNLOAD_HOST`）；留空使用官方源；下载失败不删除已有浏览器。 |
| AC-11 | MUST | 桌面单测、类型检查、构建、Electron E2E、CLI 空托管目录实测和文档检查通过。 |

## 验证

```powershell
cd desktop
npm run typecheck
npm test
npm run build
```

空托管目录检查（使用本机已有 `app/.venv`、全局技能和 `ms-playwright`）：

```powershell
$home = Join-Path $env:TEMP "ecom-desktop-external-check"
node dist/setup/cli.js check --home $home --data-root "$home/data" --backend "/path/to/ai-ecom-crawler/app" --json
```

Electron E2E：

```powershell
$env:ECOM_E2E_HOME = "/path/to/desktop-home"
$env:ECOM_E2E_PACKAGED = "/path/to/release/win-unpacked/AI Ecom Crawler.exe"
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

- 自动复用 CLI（2026-12-04，空托管目录）：`check` 返回 `ok=true`、`degraded=false`；使用 `app/.venv/Scripts/python.exe`（Python 3.13.13，`source=auto`）、独立 Skill 仓库的 `skills/` 目录（示例 `/path/to/skills-for-developer/skills`，48 个 `SKILL.md`）、`%LOCALAPPDATA%\ms-playwright` 和 npm 全局 `opencode.cmd`。
- 手动覆盖 CLI：`--python`／`--skills-dir`／`--browser-executable` 的选择在 `resolved` 中标记为 `override`；系统 Chrome 可执行文件被识别为 `browserExecutable`，不依赖 Patchright 下载。
- 桌面测试：`npm run typecheck` 通过；`npm test` 4 个测试文件、15 项通过（新增外部 venv、全局技能／Playwright 缓存、显式覆盖、系统浏览器和网络设置）；`npm run build` 通过。
- 浏览器配置：`app/tests/run.py browser -k BrowserConfigTests` 9 项通过，覆盖 `ECOM_BROWSER_EXECUTABLE` 和规则显式 `executable_path` 优先级；`ruff check` 通过。
- Electron E2E：6 项（托管环境启动、空托管目录复用 `app/.venv`、代理与浏览器下载源保存、技能同步、打包版启动、无 Python 环境阻断）通过；自动复用用例断言检查页显示 `app/.venv` 路径且启动按钮可用，网络设置用例读取 `desktop-config.json` 验证地址补全为 http／https。
- 浏览器下载源：`PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright` 的 Playwright dry-run 显示 cft 156.0.8078.4／159.0.8154.6 下载路径；这两个 `chrome-win64.zip` 的 HEAD 返回 200。代理地址和下载源参数已接入 CLI／安装子进程，未用真实代理做完整下载。
- 安装版本机实测（2026-12-04）：检查页手动选择 `app\.venv` 后显示“环境已就绪”，重启后仍保留；`desktop-config.json` 写入 `pythonPath`／`venvRoot`；启动工作台使用随机端口，`/api/health` 和 `/api/system/metrics` 返回 200，控制台无项目错误；关闭窗口后 Electron 与 sidecar 退出。
- 未覆盖：通过代理真实下载、系统 Chrome／Edge 的真实页面采集、已有 Playwright／Patchright 缓存与 Patchright revision 的实际兼容性。未写入正式账本，未调用真实模型。

2026-12-21 在 `fa54f0a` 复核。桌面类型检查与单测 15 项、浏览器配置 9 项通过。首次复跑时，“无 Python 阻止启动”读到了开发机保存的解释器位置，未能模拟缺失环境。两个相关用例改用临时配置文件，缺失场景还隔离自动探测路径并直接断言 Python 缺失。源码版 E2E 3 项通过，托管环境启动、技能同步和打包版启动因未配置对应验收输入而跳过，AC-11 仍待补证。

## 风险与回滚

- 外部 venv 可能与 `uv.lock` 漂移；用导入检查和“未记录锁文件哈希”提示暴露，不冒充已验证。
- 自动扫描只覆盖固定候选，不会发现任意自定义目录；用户可通过手动选择补充。
- 外部路径被删除或权限变化时，检查失败并提示重新选择；不自动删除或重建。
- 回滚：移除 `resources` 配置和依赖位置面板，恢复只检查托管目录；外部目录和用户数据不受影响。
