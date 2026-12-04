---
title: Electron 核心壳与环境自检
spec_id: SPEC-102
document_type: spec
status: implemented
owner: OpenCode
design: ../102-Electron核心打包与环境部署设计.md
updated: 2026-12-04
---

# SPEC-102：Electron 核心壳与环境自检

## 目标

交付 Windows 便携版 Electron 核心壳：包含 Electron 运行时、前端构建、后端源码和环境清单；首次运行先做环境检查，必需项缺失时阻止启动并引导安装，可选项缺失时允许降级；检查通过后从托管虚拟环境启动 FastAPI，使用随机回环端口和访问密钥，登录后加载 `/workbench`。

本规格是 P1 切片，只验证“壳 + 检查 + 启动链 + runtime／browser 安装”。NSIS 安装包、代码签名、自动更新、技能同步和完整数据迁移向导另立后续规格；技能同步见 [SPEC-104](SPEC-104.md)，图标与未签名 NSIS 见 [SPEC-105](SPEC-105.md)，已有依赖扫描／系统浏览器／网络设置见 [SPEC-106](SPEC-106.md)。

## 非目标

- 不把 Python、Chromium、OpenCode 或模型 API Key 打进 Electron 核心包。
- 不实现静默提权、自动修改系统 PATH 或全局 Python 环境。
- 不实现 NSIS 安装包、代码签名、自动更新或 Windows 服务；NSIS 与图标由 [SPEC-105](SPEC-105.md) 单独承接。
- 不实现 Linux／macOS 安装包和完整跨平台验收。
- 不实现技能自动更新、完整数据迁移向导或 OpenCode 会话迁移。
- 不改变现有 Web／局域网入口、FastAPI API、任务账本、认证模型或前端页面。
- 不因为桌面壳而开放非回环地址。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 设计、ADR 与规格 | OpenCode | `docs/adr/0045-Electron桌面壳与环境自检.md`、`docs/102-Electron核心打包与环境部署设计.md`、`docs/specs/SPEC-102.md`、`docs/specs/README.md`、`docs/README.md`、`docs/94-部署与迁移指南.md` | 其他 ADR、业务口径、应用代码 | 方向确认 | 边界、检查项、目录、AC 和未决项可评审 |
| T-02 Electron 骨架与构建 | OpenCode | `desktop/package.json`、`desktop/package-lock.json`、`desktop/tsconfig*.json`、`desktop/electron-builder.yml`、`desktop/src/main/**`、`desktop/src/preload/**`、`desktop/src/setup/**`、`desktop/resources/**` | `app/` 生产代码、现有前端路由 | T-01 | 便携目录可启动；本地检查页不依赖 FastAPI；单实例锁生效 |
| T-03 环境检查模块 | OpenCode | `desktop/src/main/env/**`、`desktop/src/setup/**`、`desktop/tests/env/**` | 后端 API、安装脚本 | T-02 | 必需项缺失时阻断；可选项缺失时降级；结果可机读 |
| T-04 部署脚本 | OpenCode | `desktop/resources/setup/**`、`desktop/tests/setup/**`、`desktop/scripts/**` | 全局 Python、系统 PATH、用户数据 | T-02 | `check`／`install --profile runtime\|browser`／`repair` 可重复执行；校验失败停止；退出码稳定 |
| T-05 FastAPI 启停与登录 | OpenCode | `desktop/src/main/backend/**`、`desktop/src/main/session/**`、`desktop/tests/backend/**` | 现有认证接口、FastAPI 业务逻辑 | T-03、T-04 | 随机端口和密钥；健康检查；登录 Cookie；退出回收进程树 |
| T-06 测试与交付证据 | OpenCode | 本 spec、`desktop/tests/**`、`docs/94-部署与迁移指南.md`、`docs/15-交接.md` | 历史验收、真实任务数据 | T-02～T-05 | 单元／集成／Electron E2E 和 Windows 便携版走查通过；文档检查通过 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`）由协调者更新。本切片不启动真实模型构建，不修改正式账本，不创建真实采集运行。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | Electron 核心包包含 Electron 运行时、`frontend/dist`、后端源码、`pyproject.toml`、`uv.lock` 和环境清单；不包含 Python 解释器、Chromium、OpenCode 或模型密钥。 |
| AC-02 | MUST | 首次运行先显示本地环境检查页，且在 Python 和后端未安装时可正常打开；页面列出必需项、可选项、当前状态和修复入口。 |
| AC-03 | MUST | Python／uv／venv／后端依赖／前端产物／数据目录等必需项缺失时，不启动 FastAPI，显示缺失内容和影响；Chromium／OpenCode／技能等可选项缺失时允许启动并显示降级提示。 |
| AC-04 | MUST | 部署脚本支持 `check`、`install --profile runtime`、`install --profile browser`、`repair`、`--dry-run` 和 `--json`；重复执行不破坏已有环境；下载哈希不匹配时停止且保留旧版本；退出码区分成功、可预期失败和中断。 |
| AC-05 | MUST | Electron 从托管虚拟环境启动 FastAPI，绑定随机回环端口并使用随机访问密钥；通过现有 `/api/auth/login` 建立会话，加载 `/workbench`；不新增免认证接口。 |
| AC-06 | MUST | Electron 退出、崩溃或窗口关闭时优雅停止 FastAPI 并回收子进程树；不留下后端、浏览器或 worker 孤儿进程；后端异常退出时显示退出码和日志入口。 |
| AC-07 | MUST | Electron 使用单实例锁；重复启动聚焦已有窗口，不创建第二个后端；日志写入用户目录并对 token、Cookie 和模型密钥脱敏。 |
| AC-08 | MUST | 安装过程不静默提权、不修改系统 PATH、不写全局 Python 环境、不执行远程脚本；只写托管目录和用户选择的数据根。 |
| AC-09 | MUST | Windows 10／11 x64 便携目录可启动；至少验证检查页、必需项阻断、安装 runtime／browser、登录、工作台加载、历史任务只读和退出回收。 |
| AC-10 | MUST | 桌面单元／集成／Electron E2E 测试通过；文档链接、示例和导出检查通过；不在本切片调用真实模型或写入正式账本。 |

## 验证

桌面测试（具体命令在 T-02 写入 `desktop/package.json`，以下为预期入口）：

```powershell
cd desktop
npm ci
npm run typecheck
npm test
npm run build
npm run test:e2e
```

环境脚本：

```powershell
node resources/setup/cli.mjs check --json --home <临时目录>
node resources/setup/cli.mjs install --profile runtime --dry-run --home <临时目录>
node resources/setup/cli.mjs install --profile runtime --home <临时目录>
node resources/setup/cli.mjs install --profile browser --home <临时目录>
node resources/setup/cli.mjs repair --component venv --home <临时目录>
```

手工验收：

- 在 Windows 10／11 x64 干净用户目录解压便携版，确认检查页可打开。
- 删除或隐藏 Python／uv／venv，确认必需项阻断，且安装入口可运行。
- 只缺 Chromium 时确认工作台可启动，浏览器功能显示降级提示。
- 安装完成后启动工作台，验证随机端口、登录、任务列表、任务详情和历史导出。
- 关闭窗口后用任务管理器确认没有残留 Python、Chromium 或 worker 进程。
- 用同一账本路径启动第二个实例，确认聚焦已有窗口而不是创建第二个后端。

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

## 证据

- 设计：[Electron 核心打包与环境部署设计](../102-Electron核心打包与环境部署设计.md)。
- 决策：[ADR 0045：Electron 桌面壳与环境自检](../adr/0045-Electron桌面壳与环境自检.md)。
- 实现路径：`desktop/`，包含 Electron 主进程、preload、本地环境检查页、检查模块、部署脚本、资源清单和打包配置。
- 桌面测试：`npm run typecheck`、`npm test`（5 项）、`npm run build`、`npm run package:dir` 通过；`desktop/release/win-unpacked/AI Ecom Crawler.exe` 已生成。
- 环境安装冒烟（2026-12-04，临时托管目录）：uv 0.13.9 经 SHA256 校验安装；托管 Python 3.13.18；`uv sync --frozen` 安装 40 个包；`install --profile browser` 下载 Chrome for Testing 156.0.8078.4 和 headless shell；`repair --component venv` 通过；`--dry-run --json` 返回计划且退出 0。
- 环境检查：必需项通过、可选项缺失时 `ok=true`、`degraded=true`；缺少 venv 时阻止启动；`uv.lock` 变化时标记 `outdated`。单元测试覆盖上述分支。
- E2E（Electron + Playwright）：开发模式和 `release/win-unpacked` 打包版各通过“环境检查后启动工作台”；空托管目录通过“必需项未通过、启动按钮禁用”。打包版使用 `resources/backend/app`、`app.asar` 内 CLI 和随机回环端口，登录后 URL 为 `/workbench`。
- 未覆盖：干净 Windows 机器、真实浏览器采集任务、真实 AI 构建、代码签名、自动更新和卸载残留；技能同步和已有数据目录已由 [SPEC-104](SPEC-104.md) 补齐，蜘蛛图标与未签名 NSIS 已由 [SPEC-105](SPEC-105.md) 补齐。未调用真实模型，未写入正式账本。

## 风险与回滚

- 首次运行依赖网络；镜像、代理和下载失败必须有清晰提示，不能让用户误以为应用损坏。
- 托管 Python、Chromium 和 OpenCode 可能与核心包版本漂移；用清单、锁文件哈希和检查结果显式暴露，不静默使用不匹配版本。
- 后端源码随包分发是否符合最终闭源策略未定；如果不允许，后续改用 PyInstaller／Nuitka，但保留相同环境检查边界。
- 安装脚本需要下载和执行第三方二进制；必须固定版本、校验哈希、限制域名，并记录失败和回滚。
- 首版未签名，Windows SmartScreen 会提示；发布说明必须写明，不能把未签名安装包当作正式签名版本。
- 回滚：删除 `desktop/` 和新文档入口，继续使用现有本地 Web；托管目录和用户数据保持原样，不改 API、数据库或任务数据。
