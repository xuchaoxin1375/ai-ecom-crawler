---
title: 构建运行时基线与缺包信号
document_type: spec
status: implemented
updated: 2026-12-04
---

# 构建运行时基线与缺包信号

## 目标

让构建 Agent 默认使用共享 crawl 基线，而不是宿主 app 的 Python；把缺包和基线缺失变成效率报告里的待复核信号。真实构建中反复出现的 `bs4`、`cssselect`、`requests`、`yaml` 缺失应不再消耗模型轮次。

## 非目标

- 不向 `app/.venv` 增加采集依赖，不改变正式 worker 的运行时。
- 不自动安装未知包，不扩大依赖安装 allowlist。
- 不修改规则、brief 的业务范围或 `runtime.llm_calls=0`。
- 不为旧构建补写 `runtime.json`。

## 任务与边界

| 任务 | 执行者 | 允许修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 运行时解析 | OpenCode | `app/src/ecom_crawler/harness/runtime_env.py`（新）、`app/tests/test_runtime_env.py`（新）、`app/tests/run.py` | 现有 `scripts/setup_crawl_env.py` 和 `baseline.json` | 优先级、回退、路径和 payload 有单元测试 |
| T-02 构建接线 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/src/ecom_crawler/harness/provider.py`、`app/tests/test_builds.py`、`app/tests/test_harness.py`、`app/tests/test_build_check.py` | T-01 | 新构建有 `input/runtime.json`；AGENTS／brief 写明解释器；shell PATH 首位是构建 Python；`check_rule.py` 可重入 |
| T-03 效率信号 | OpenCode | `app/src/ecom_crawler/harness/efficiency.py`、`app/tests/test_efficiency.py`、`docs/96-Agent活动效率与引擎能力卡设计.md` | T-02 | schema 3；报告有 `runtime`；缺包和基线缺失各有信号 |
| T-04 文档与交接 | OpenCode | `docs/20-构建环境与依赖基线.md`、`docs/37-...`、`docs/94-...`、`docs/15-交接.md`、`docs/specs/README.md` | T-02、T-03 | 现行文档与测试结果一致 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | 构建 Python 优先级为显式覆盖 → `ECOM_BUILD_PYTHON` → 共享 crawl 基线 → 宿主 app Python；无效显式值或环境值报错，基线缺失时回退并记录错误。 |
| AC-02 | MUST | 新构建写入 `input/runtime.json`，包含来源、解释器、基线版本、包数、浏览器状态和错误；`work/AGENTS.md` 与 brief 写明构建 Python 和关键可用包。 |
| AC-03 | MUST | 构建 shell 的 `PATH` 首位是构建 Python 目录；`work/check_rule.py` 在裸 `python` 下会切换到构建 Python，缺少模块时给出明确错误而不是 traceback。 |
| AC-04 | MUST | 效率报告 schema 升到 3，新增 `runtime`；工具输出含 `No module named '...'` 时产生 `missing_dependency`；`runtime.json` 基线不可用时产生 `crawl_baseline_missing`。 |
| AC-05 | MUST | 不安装新包，不修改 `app/pyproject.toml`，不改变 `runtime.llm_calls=0`；现有构建、效率、harness 测试通过，文档检查和导出通过。 |

## 验证

- `python -m uv run --project app --extra dev --frozen ruff check app`：通过。
- `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q`：148 项通过（新增 7 项运行时测试）。
- `check_rule.py` 重入：在临时工作区分别用系统 Python 和空 `.venv` 运行，均切换回宿主解释器并返回 `OK`。
- 8765 重启后：旧构建 `build-6da867b17452` 报告 schema 3，`missing_dependency` 列出 `cssselect`、`yaml`、`requests`；`build-03030c69771a` 列出 `cssselect`、`bs4`、`yaml`。旧构建没有 `runtime.json`，`runtime.recorded=false`，不伪造基线。
- 真实模型构建未在接线后重跑；新建构建的 `runtime.json`、PATH 注入和 `crawl_baseline_missing` 仍以单元测试和临时工作区为准。
- `python scripts/check_docs_links.py --require-tracked`、`check_examples.py`、`export_docs.py` 及导出复核：通过。

## 风险与回滚

- 共享基线路径可能不存在：回退宿主 Python，报告产生 `crawl_baseline_missing`，不阻塞构建。
- PATH 注入可能影响 Agent 自带的 Python 命令：只把构建 Python 目录放在最前，不删除原 PATH；显式路径仍写在 AGENTS。
- `check_rule.py` 重入失败：打印目标解释器和错误，保留当前解释器继续尝试；测试覆盖系统 Python 和空 venv。
- 回滚：移除 `runtime_env.py`、构建接线、`runtime.json` 和两个信号；不迁移账本、规则或历史报告。
