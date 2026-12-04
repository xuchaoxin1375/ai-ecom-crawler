---
title: Electron 环境扩展：技能同步、OpenCode 引导与数据导入
spec_id: SPEC-104
document_type: spec
status: implemented
owner: OpenCode
design: ../102-Electron核心打包与环境部署设计.md
updated: 2026-12-04
---

# SPEC-104：Electron 环境扩展

## 目标

在 P1 的 Electron 壳和环境检查基础上，补齐三个可交付能力：

- 从固定的 GitHub 提交归档同步构建技能，校验归档 SHA256，并写入托管目录和环境清单；Gitee 仅用于浏览和 clone，不作为归档源。
- OpenCode 缺失时给出明确的安装／配置引导和官方入口，不自动下载或保存模型凭据。
- 选择已有数据目录时识别 `tasks.db`／`rules/`／`out/`，经用户确认后直接使用，不移动、不覆盖原数据。

## 非目标

- 不自动下载或安装 OpenCode；版本与下载源仍需按官方发布核实。
- 不复制或迁移大体量运行数据；本切片只支持“原地使用已有数据目录”，复制迁移仍按部署指南人工执行。
- 不实现 NSIS、签名、自动更新；NSIS 由 [SPEC-105](SPEC-105.md) 单独承接。
- 不实现技能增量更新、回滚 UI 或子模块自动拉取；技能归档中的空子模块会保留并在结果中说明。
- 不调用真实模型，不写入正式账本。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 规格与索引 | OpenCode | `docs/specs/SPEC-104.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md` | 其他设计、业务口径 | P1 | 目标、AC、边界可评审 |
| T-02 技能锁与同步 | OpenCode | `desktop/resources/setup/skills.lock.json`、`desktop/src/setup/cli.ts`、`desktop/src/shared/**`、`desktop/tests/**` | 技能仓库正文、构建 Agent 代码 | T-01 | 固定提交归档可下载、校验、解压和原子安装；哈希错误停止 |
| T-03 桌面入口与清单 | OpenCode | `desktop/src/main/main.ts`、`desktop/src/preload/preload.ts`、`desktop/src/setup/**`、`desktop/package.json` | 后端 API、现有前端页面 | T-02 | 检查页显示技能状态并可触发同步；OpenCode 说明入口可用 |
| T-04 数据目录导入 | OpenCode | `desktop/src/main/main.ts`、`desktop/src/setup/**`、`desktop/tests/**` | 后端账本结构、规则迁移 | T-01 | 识别已有数据目录并确认；不移动或覆盖源数据 |
| T-05 验证与交接 | OpenCode | 本 spec、`desktop/e2e/**`、`docs/94-部署与迁移指南.md`、`docs/15-交接.md` | 历史验收 | T-02～T-04 | 单测、E2E、技能同步冒烟和文档检查通过 |

共享文件由协调者更新；本切片不改后端采集、构建或规则执行代码。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `skills.lock.json` 固定来源、提交、归档 URL 和 SHA256；`skills sync` 下载后校验哈希，失败时不覆盖已有技能。 |
| AC-02 | MUST | 技能同步只安装归档中的 `skills/` 内容到托管目录，原子替换，写入环境清单的 source／ref／sha256；归档中的空子模块在结果中说明。 |
| AC-03 | MUST | Electron 检查页显示技能状态，提供“同步技能”入口；同步期间显示进度，完成后重新检查并更新降级提示。 |
| AC-04 | MUST | sidecar 启动时把托管技能目录通过 `ECOM_BUILD_SKILLS_DIR` 传给后端；不修改现有全局技能目录。 |
| AC-05 | MUST | OpenCode 缺失时检查页显示“已有规则可运行、AI 构建不可用”，提供官方文档入口；不自动下载、不读取或保存模型密钥。 |
| AC-06 | MUST | 选择已有数据目录时识别 `tasks.db`，提示“直接使用、不移动不覆盖”；确认后切换数据根并重新检查。选择无账本目录时按新目录处理。 |
| AC-07 | MUST | 取消选择、目录不可读或已有数据确认失败时不修改当前数据根，不写入源目录。 |
| AC-08 | MUST | 桌面单测、Electron E2E、typecheck／build／package:dir、文档链接／示例／导出通过；不调用真实模型或正式账本。 |

## 验证

```powershell
cd desktop
npm run typecheck
npm test
npm run build
node dist/setup/cli.js skills sync --dry-run --home <临时目录>
node dist/setup/cli.js skills sync --home <临时目录>
npm run test:e2e
```

技能同步冒烟应验证：

- 固定归档 SHA256 与 `skills.lock.json` 一致。
- 同步后 `home/skills` 至少包含一个 `SKILL.md`。
- 故意写入错误哈希时命令失败，旧 `home/skills` 不变。
- `ECOM_BUILD_SKILLS_DIR` 在 sidecar 启动环境中指向 `home/skills`。

数据目录验收应验证：

- 选择含 `tasks.db` 的目录出现确认提示，确认后数据根切换，源目录文件不变化。
- 选择无 `tasks.db` 的目录不出现覆盖提示。
- 取消确认后当前数据根保持原值。

## 证据

- 技能锁：GitHub 提交 `97dd3617e50c918fae74e799f635d5cab6371b03`，归档 SHA256 `280d355ba176f8b88100a3ebaebbc28a7927390b1652fd3ef7c25bbc30b84db8`；默认 `gh-proxy.com` 镜像，失败回退 GitHub 原站。Gitee 归档匿名下载返回登录页，因此不使用 Gitee 归档。
- 技能同步冒烟（2026-12-04，临时托管目录）：下载、SHA256 校验、解压和原子安装通过，安装 47 个 `SKILL.md`，顶层 49 个条目（含 `LICENSE` 和空子模块 `codex-model-config`）；日志已提示空子模块。
- 错误哈希冒烟：将锁文件 SHA256 改为 `deadbeef` 后命令退出 2，旧技能目录前后均为 48 个条目，未被覆盖。
- 数据目录：`inspectDataRoot` 覆盖已有 `tasks.db`、无账本目录和不可读目录三种单元测试；选择已有账本时由 Electron 原生对话框确认，取消不修改当前数据根。原生对话框未自动化点击。
- 桌面测试：3 个测试文件、10 项通过；`npm run typecheck`、`npm run build`、`npm run package:dir` 通过；Electron E2E 4 项通过（开发版启动、检查页技能同步 UI、打包版启动、缺运行环境阻断）。技能同步 UI 用例实际下载并安装固定归档，耗时约 45 秒。
- `ECOM_BUILD_SKILLS_DIR` 在 sidecar 启动环境中指向托管技能目录；未在真实构建中观察技能加载结果。
- 未覆盖：OpenCode 官方文档按钮的桌面点击走查（按钮和 IPC 已实现）、真实技能在 AI 构建中的使用、原生数据目录确认对话框的自动化、真实浏览器采集和模型调用。未写入正式账本。

## 风险与回滚

- 技能归档来自第三方仓库，必须固定提交和哈希；归档下载失败或校验失败时保留旧技能。
- 技能子模块在归档中可能为空；不自动执行子模块，不把空目录当作可用技能。
- OpenCode 版本和安装方式可能变化，首版只提供引导，不承诺自动安装。
- 已有数据目录可能被本地 Web 服务占用；切换前提示停止原服务，避免两个进程写同一 SQLite。
- 回滚：删除新增的技能同步和数据目录确认逻辑即可恢复 P1 行为；已同步技能目录可单独删除，不影响账本。
