---
title: 日常开发和 CI 统一使用 Python 3.13
spec_id: SPEC-153
document_type: spec
status: implemented
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-20
---

# SPEC-153 日常开发和 CI 统一使用 Python 3.13

按项目方决定，开发和 CI 只验证 Python 3.13.x，保留现有安装范围。省去每次后端改动的第二套依赖、Chromium、后端全量和 R06 执行。保持应用检查范围、失败规则与汇总门禁。安装下限、Ruff 兼容目标、锁文件、规则契约和历史实测记录不变。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 解释器选择与 CI | Codex | IMPLEMENTED | `app/.python-version`、`.github/workflows/app.yml`、`.github/workflows/docs.yml`、`scripts/test_app_ci.py` |
| T2 开发约定与验收 | Codex | IMPLEMENTED | `AGENTS.md`、`README.md`、`app/README.md`、`docs/20-构建环境与依赖基线.md`、`docs/21-开工前检查清单.md`、`docs/23-测试策略.md`、`docs/94-部署与迁移指南.md`、`docs/15-交接.md`、`docs/specs/README.md`、`docs/specs/SPEC-153.md` |

## 验收

- 开发环境与分流、后端、文档任务使用同一份 3.13 版本文件。验证稀疏检出含版本文件、分流脚本与测试。变更版本文件时触发应用与文档检查。
- 后端只运行一次 Ruff、Chromium、全量测试、R06。保留前端和汇总。包仍声明 `>=3.11`。无旧版日常回归要求，不承诺其他小版本逐次通过。
- 核对本地解析、定向测试、工作流静态检查、现行说明与文档检查。推送后按 SHA 检查实际选中任务和最终结论。

## 验证记录

2026-12-20，Windows，基线 `c0839ae`。上一次 [app #387](https://github.com/xuchaoxin1375/ai-ecom-crawler/actions/runs/50565073996) 中 Python 3.11 与 3.13 任务耗时分别为 114 秒和 129 秒。两者并行，取消 3.11 会省下一份执行资源，不能将 114 秒计作开发者等待时间的降幅。

- **版本选择**。临时目录模拟根项目和独立的 `app` 项目，uv 0.13.9 的 `--project app` 未读取根目录版本文件。改用 `app/.python-version`，通过 `uv python find --project app --offline -v` 确认读取 3.13。执行冻结同步后，应用解释器为 Python 3.13.13，`quick -q` 49 项通过。根项目和应用的 `requires-python`、`app/uv.lock` 仍为 `>=3.11`，Ruff 的 `py311` 目标不变。
- **检查范围**。临时 Git 仓库采用工作流实际的稀疏检出规则，确认脚本和版本文件可读，应用配置未被带入。分流测试 5 项通过，包含版本文件单独变化时执行 `all`。文档工作流的推送与 PR 均包含该输入。应用分流、后端和文档使用同一版本文件。
- **门禁**。actionlint 1.7.12 检查两个工作流通过。比对解析后的 YAML，后端分流条件、Ruff 起的各步骤、前端、汇总、文档检查主体均与基线一致。Ruff 检查 `scripts` 和 `app` 通过。按[交付门](../21-开工前检查清单.md#交付门)核对远端时，预期单个 `backend` 任务，并检查其中的完整后端与 R06 步骤。
