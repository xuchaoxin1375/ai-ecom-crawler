---
title: 测试反馈成本与性能优化治理
spec_id: SPEC-147
document_type: spec
status: verified
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-21
---

# SPEC-147 测试反馈成本与性能优化治理

承接 [SPEC-136](SPEC-136.md) 到 [SPEC-146](SPEC-146.md) 的测量和反例。帮助开发者判断什么时候重跑、先优化哪项等待、怎样确认优化有效。复用现有命令和报告，不新增必跑步骤、计时阈值或遥测，不改变测试覆盖、运行器与 CI。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 项目指导与交接 | Codex | VERIFIED | `AGENTS.md`、`docs/21-开工前检查清单.md`、`docs/23-测试策略.md`、`docs/15-交接.md`、`docs/specs/README.md`、`docs/specs/SPEC-147.md` |
| T2 通用指导 | Codex | VERIFIED | 独立 skills 真源的 `skills/web-app-testing/SKILL.md`、`skills/web-app-testing/references/environment-and-maintenance.md`、`skills/swe-gov/SKILL.md`、`skills/swe-gov/references/maintenance-and-feedback.md`、`skills/repo-gov/SKILL.md` |

## 验收

- 在项目入口能找到反馈目标、选择范围、复用和失效条件。开发者可根据单次反馈、累计阻塞、覆盖与资源回收决定是否继续优化。
- 项目案例有原始记录。通用指导覆盖测试设计、工程取舍和仓库检查去重，保留原有职责与触发描述，不携带项目专值。
- 走查局部修复、共享改动、空筛选、成本转移、快照隔离及嵌套脚本。项目检查文档链接、示例和导出包，skills 检查结构、引用与本机链接。

## 验证记录

2026-12-20，项目基线 `32056a5`。项目规则见[如何减少重复等待](../23-测试策略.md#如何减少重复等待)和[优化取舍](../23-测试策略.md#怎样判断测试优化值得做)。以下走查用于检查指导能否给出明确决策，不代表重新测量了应用性能。

| 场景 | 走查与结果 |
| --- | --- |
| 局部修复与空筛选 | 调用后端 `load_suite`，`api` 下按 `test_startup_reads_one_settings_snapshot_per_app` 命中 1 项，按 `test_web.` 命中 70 项，不存在的名称被拒绝。只做发现，不记作执行通过。 |
| 共享改动与 CI | 共享测试基础设施变更仍按项目规定补完整回归。反查 `.github/workflows/app.yml` 的路径与输入，发现样例、探测脚本及 Node 版本文件单独变化时没有触发应用检查。已在[测试策略](../23-测试策略.md#ci-与失败政策)标明现状，工作流未改。 |
| 脚本嵌套 | 解析前端 `package.json`，`build` 和 `verify` 各调用一次类型检查和打包。CI 分步执行时最后运行 `bundle`，同步修正文档中的步骤名。 |
| 成本转移与隔离 | 按 [SPEC-146](SPEC-146.md#验证记录) 对照首响应总耗时和两份账本写入结果。保留原路由，采用不可变模板和独立副本。 |
| 通用指导 | skills 真源提交 `3226602`。测试设计、治理取舍和 CI 去重分别落在三个 skill 中。核对触发描述未变，55 个 skill 结构、1,572 条链接及全量本机链接复核通过。未独立评测新会话的执行效果。 |

文档按[仓库校验命令](../23-测试策略.md#环境与命令)检查。仅变更指导，不重跑应用测试。下一步建议先按实际依赖补齐应用 CI 触发范围，再验证前后端分流能否缩短等待并保留必需结果。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。按当前测试策略核对局部筛选、共享变更和重复检查取舍。空筛选命令退出 2，工作台隔离与前端单次类型检查均有实际复验。独立 skills 真源提交 `3226602` 可查，三个 skill 的结构与本机安装链接通过，真源仓库内部链接 1,586 条通过。当前远端触发按 [SPEC-169](SPEC-169.md) 的手动策略。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
