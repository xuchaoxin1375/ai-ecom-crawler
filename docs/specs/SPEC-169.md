---
title: GitHub Actions 改为按需运行
spec_id: SPEC-169
document_type: spec
status: implemented
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-21
---

# SPEC-169 GitHub Actions 改为按需运行

日常提交在本地按改动范围验证。大版本发布前手动运行应用、文档和桌面壳完整工作流。其他远端检查由负责人按需发起。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 触发条件与工作流简化 | Codex | IMPLEMENTED | `.github/workflows/app.yml`、`.github/workflows/docs.yml`、`.github/workflows/desktop.yml`、`scripts/app_ci.py`、`scripts/test_app_ci.py` |
| T2 更新提交、发布和交接说明 | Codex | IMPLEMENTED | 本页、`AGENTS.md`、`README.md`、`app/README.md`、`docs/15-交接.md`、`docs/21-开工前检查清单.md`、`docs/23-测试策略.md`、`docs/specs/README.md`、`docs/specs/SPEC-148.md` |

## 验收

- 三个工作流仅接受 `workflow_dispatch`。应用每次手动运行均执行 Python 3.13 后端、R06 及完整前端检查，两项任务结果都成功时 `app-checks` 才通过。文档和桌面壳保留原检查内容。
- 本地校验工作流语法、引用、任务选择和汇总结果。推送后核对相同提交未产生自动运行。大版本发布时核对手动工作流对应的提交和结果。
- 命令、测试策略与交接同步，发布前检查失败、跳过和缺席时有明确处置。日常按累计改动范围选本地测试。回退时可还原本提交。

## 验证记录

2026-12-21 在 `main` 核对 GitHub 分支与规则接口，当前没有分支保护或适用规则。`actionlint` 1.7.12 通过。解析 YAML 核对三个事件、权限和四个测试任务的步骤。`app-checks` 的 shell 断言测试覆盖成功、失败、取消、跳过的 16 种组合，只有两项均成功时通过。仓库脚本 Ruff、文档链接、示例、导出及产物复核通过。远端使用手动入口，发布前在待发布提交上执行。

本轮验收尝试查询远端 `fa54f0a` 的运行记录，GitHub CLI 缺少登录凭据。相同 SHA 未触发自动运行的证据仍待补。
