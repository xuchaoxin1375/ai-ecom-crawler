---
title: 构建 Agent 入环自检与样本内容审计
spec_id: SPEC-77
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-01
design_doc: ../77-构建Agent自检与样本审计设计.md
---

# SPEC-77 构建 Agent 入环自检与样本内容审计

## 目标

让构建 Agent 在返回前用与宿主一致的静态检查发现规则 schema、选择器、描述块覆盖和视觉证据问题，避免把唯一的自动修复轮耗在可在回合内发现的问题上。

## 非目标

- 不改变宿主最终校验、修复轮上限、规则激活、采集运行状态机和导出契约。
- 不在模型运行中注入消息或强制中断。
- 不把视觉证据升级为硬门禁。
- 不新增网络请求预算；样本审计只读工作区文件。
- 不在本轮调用真实模型或创建真实构建。

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 自检模块：schema／选择器、样本描述块审计、视觉证据 | OpenCode | `app/src/ecom_crawler/build_check.py`、`app/tests/test_build_check.py` |
| T-02 | CLI `preflight --workspace`／`--samples` 与退出码 | OpenCode | `app/src/ecom_crawler/cli.py` |
| T-03 | 工作区生成 `check_rule.py`；简报、AGENTS、修复提示 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` |
| T-04 | 设计、spec、交接和待办文档 | OpenCode | `docs/77`、本 spec、`docs/75`、`docs/15`、`docs/30`、`docs/README.md`、`docs/specs/README.md` |

共享文件由协调者更新；本切片不改运行状态机和导出契约。

## 验收条件

- AC-01：新建、修复和重做构建的 `work/` 都生成 `check_rule.py` 和 `samples/` 目录。
- AC-02：自检使用宿主同一 `preflight_rule`；`preset` 带 `label` 等 schema 错误返回非零并打印原始错误。
- AC-03：自检对 `work/samples/*.html` 执行与宿主相同的提取和描述块审计；声明了 `audit.blocks` 但没有样本时返回错误；块未合并时返回错误并列出样本与块名。
- AC-04：视觉证据缺失时只记警告并列出缺项；`capture.blocker` 仍按宿主兼容规则识别。
- AC-05：构建简报给出 `preset` 只含 `preset`／`transforms` 和 `audit.blocks` mapping 示例；简报、AGENTS、修复提示都要求保存样本并在返回前运行 `python check_rule.py`。
- AC-06：`preflight --workspace` 非 JSON 输出显示样本数、块缺口和视觉状态，错误时退出码 1；`--json` 输出仍是单个可解析对象。
- AC-07：新增测试、`build` 分组、`ruff` 和文档检查通过；真实 `build-1618837b5850` 的已保存商品页可复现缺块。

## 验证

```powershell
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app --extra dev --frozen --no-sync python -m unittest tests.test_build_check -v
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen --no-sync python -m unittest tests.test_rule_preflight tests.test_cli -v
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

## 证据

- 新增 `test_build_check`：7 项通过，覆盖 `preset` schema 错误、缺块、无样本、CLI 退出码、URL sidecar 和生成脚本的实际执行。
- `build` 分组 165 项通过；`test_rule_preflight` 与 `test_cli` 32 项通过；`ruff check app` 通过。
- 真实证据复现：把 `build-1618837b5850` 的 3 个已保存商品页复制到临时 `work/samples/`，`preflight --workspace` 返回 1，并报 `prod1.html ... declared block(s) not merged into description_html: specifications`；另外两项核心字段正常，视觉证据列为 5 项缺失警告。
- 生成脚本：在临时 `BuildWorkspace` 中由宿主解释器执行 `python work/check_rule.py`，返回 0 且输出 `samples: 1 audited`、`OK`。
- 文档：链接、示例、导出和导出复核见本轮交付记录；未调用真实模型，未创建构建或运行。

2026-12-01 项目方确认接受本地证据，状态改为 `verified`。本次验收不包含真实模型构建，真实构建效果和耗时收益待后续预算授权。

## 变更记录

- 2026-12-01：实现自检模块、CLI workspace 模式、工作区生成脚本和指导更新；真实 1618 样本复现缺块；完成后端和文档检查，状态改为 `implemented`，等待用户验收。
- 2026-12-01：项目方接受本地证据，状态改为 `verified`。

## 停止条件

- 需要改变修复轮上限、运行状态机、导出格式或规则激活门禁：停下报告。
- 需要真实模型、构建或运行：停下并申请预算。
- 同一失败重复两次、并行改动冲突或范围扩大：停下报告。
