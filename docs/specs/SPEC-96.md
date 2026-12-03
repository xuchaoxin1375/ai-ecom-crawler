---
title: 引擎能力卡与构建活动效率报告（P0）
spec_id: SPEC-96
document_type: spec
status: verified
owner: OpenCode
design: ../96-Agent活动效率与引擎能力卡设计.md
updated: 2026-12-03
---

# SPEC-96：引擎能力卡与构建活动效率报告（P0）

> **状态（2026-12-03）**：P0 已实现并由项目方验收通过，本切片收口。P1 趋势对照、P2 模型复盘不在本 spec，另立后续规格。

## 目标

让构建 Agent 在写规则前拿到一份短小、版本化、来源可追溯的引擎能力卡；在构建结束后生成不调用模型的活动效率报告，列出工具失败、修复轮次、预算、验证和缺失能力卡等待复核信号，供人工或开发 Agent 定位“引擎能力、简报／skill、工具／验证、模型／站点”中的问题。

## 非目标

- 不自动修改 brief、skill、代码、规则或测试。
- 不在正式采集 worker 内调用模型；不改变 `runtime.llm_calls=0`。
- 不重写 `trace.json`、`agent-activity.jsonl` 或历史构建工作区。
- 不把完整工具输出、reasoning、整页 HTML、Cookie 或凭据写入报告。
- 不新增运行时发现来源或改变规则 schema。
- 不把单次构建报告当作系统缺陷结论或提效证明。
- 不实现 P1 趋势图和 P2 模型复盘。

## 已确认决策（2026-12-03）

| 决策 | 本 spec 采用 | 备选 |
| --- | --- | --- |
| 能力卡位置 | `docs/engine/engine-capabilities.md` | 放进 `docs/37` 章节 |
| 能力卡注入 | 宿主复制到 `input/engine-capabilities.md`，`build-task.json` 记录版本／哈希 | 只让构建 Agent 读仓库 |
| 能力卡缺失 | 构建继续，记录 warning；不伪造能力 | 拒绝启动构建 |
| 报告触发 | 构建终态自动生成，失败不影响构建 | 只在 API 请求时计算 |
| 报告存储 | 构建工作区 `out/evidence/agent-efficiency.json`／`.md` | 独立长期目录 |
| P0 界面 | 只读 API MUST；构建详情折叠卡 SHOULD | 只做 sidecar |
| Scrapling skill | 仓库 `AGENTS.md` 显式路由；构建记录 skills 可用性 | 每次构建强制加载 |
| 信号阈值 | 固定默认值，写入报告版本 | 页面可配置 |

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 能力卡 | OpenCode | `docs/engine/engine-capabilities.md`（新）、`scripts/check_engine_capabilities.py`（新）、`docs/96-Agent活动效率与引擎能力卡设计.md`、本 spec | 运行时能力、规则 schema | 设计评审 | 能力卡必备章节、版本、来源链接和大小检查通过 |
| T-02 能力卡注入 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py`、`app/tests/test_harness.py` | 构建状态机、权限、规则加载 | T-01 | 新构建工作区有 `input/engine-capabilities.md`，`build-task.json` 有版本／哈希；旧构建不补写 |
| T-03 效率报告 | OpenCode | `app/src/ecom_crawler/harness/efficiency.py`（新）、`app/src/ecom_crawler/builds.py`、`app/tests/test_efficiency.py`（新）、`app/tests/test_builds.py`、`app/tests/run.py` | 运行 worker、任务账本、规则 schema | T-02 | 终态生成 JSON／MD；计数与 trace 一致；旧构建可返回部分报告或不可用 |
| T-04 API 与界面 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/frontend/src/lib/api.ts`、`app/frontend/src/features/builds/` 相关组件、对应测试、`app/schemas/openapi.json` | 构建状态机、运行详情 | T-03 | `GET /api/builds/{id}/efficiency` 返回报告；构建详情折叠卡显示摘要和信号；旧构建/无 trace 空态明确 |
| T-05 Scrapling 路由与文档 | OpenCode | `AGENTS.md`、`docs/37-构建Agent-Harness集成与使用说明.md`、`docs/30-经验教训.md`、本 spec、`docs/specs/README.md`、`docs/README.md` | 第三方 skill 正文 | T-01 | 开发 Agent 显式路由到 `scrapling-official`；构建 skills 清单和报告记录可用性 |
| T-06 验证与文档 | OpenCode | 本 spec、`docs/15-交接.md`、`app/README.md`、`app/schemas/openapi.json`、相关测试 | 历史验收、真实构建数据 | T-01～T-05 | 后端 `api`／`build`、`ruff`、前端全量、文档和 OpenAPI 通过；用现有 trace 走查；不调用模型 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实构建、不调用模型、不改真实采集数据；验证使用现有构建 trace 和合成 fixture。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `docs/engine/engine-capabilities.md` 存在，含版本、更新时间、发现／推进／获取／提取校验／输出停止／已知缺口／参考章节和来源链接；大小不超过 8 KB；`scripts/check_engine_capabilities.py` 通过。 |
| AC-02 | MUST | 新构建工作区包含 `input/engine-capabilities.md`；`input/build-task.json` 记录能力卡版本、`sha256`、源路径和注入时间；`build-notes.md` 要求并记录实际版本；旧构建不补写，缺失时构建可继续并记录 warning。 |
| AC-03 | MUST | 构建终态生成 `out/evidence/agent-efficiency.json` 和 `.md`；JSON 至少含 schema 版本、build_id、时间、模型、能力卡、工具计数／失败率／按工具分布、修复轮次、validation、预算、信号、限制；Markdown 与 JSON 同源。 |
| AC-04 | MUST | 报告指标与 `trace.json`／validation 一致；工具失败同时考虑 `status` 和非零 `exit`；信号包括 `trace_missing`、`engine_card_missing`、`engine_card_stale`、`no_rule_output`、`failed_tools`、`self_check_failed`、`late_rule_output`、`auto_repair_used`、`validation_failed`、`budget_exhausted`、`scrapling_skill_unavailable` 中适用的项；每项带证据引用；不得含 reasoning、完整工具输出、HTML、Cookie 或凭据；报告大小有上限。 |
| AC-05 | MUST | `GET /api/builds/{build_id}/efficiency` 返回报告；不存在时按需计算；旧构建缺 trace／字段时返回部分报告或 `available=false` 和原因，不伪造零值。 |
| AC-06 | SHOULD | 构建详情增加只读“效率观察”折叠卡，显示摘要、信号和指标；不新增顶级页签；旧构建空态明确。 |
| AC-07 | MUST | 仓库 `AGENTS.md` 显式路由 `scrapling-official`；开发 Agent 可加载；构建 skills 清单和报告记录 `scrapling-official` 可用性；第三方 skill 正文不改写、不复制进仓库。 |
| AC-08 | MUST | 本切片不调用模型，构建报告 `llm_calls=0`；不改变任务状态、规则、候选、运行结果或 `task-result.json`。 |
| AC-09 | MUST | 后端 `api`／`build` 分组、`ruff`、前端全量测试／lint／typecheck／format／build、文档链接／示例／导出和 OpenAPI 快照通过；用现有构建 trace 走查并记录证据。 |

## 接口草案

`GET /api/builds/{build_id}/efficiency`：

```json
{
  "schema_version": 2,
  "build_id": "build-...",
  "available": true,
  "generated_at": "2026-12-03T12:00:00Z",
  "generated_by": "host",
  "llm_calls": 0,
  "engine_capabilities": {
    "version": "2026.12.03-2",
    "sha256": "...",
    "injected": true
  },
  "tools": {
    "total": 42,
    "failed": 3,
    "nonzero_exit": 2,
    "failure_rate": 0.071,
    "by_tool": {"shell": 18, "read": 12, "edit": 5},
    "slowest": [{"tool": "shell", "duration_ms": 12000, "trace_index": 17}]
  },
  "timing": {"time_to_rule_ms": 91000},
  "repairs": {"rounds": 1, "limit": 1},
  "validation": {"status": "FAILED", "reasons": ["selector_not_found"]},
  "budget": {"used_ratio": 0.82, "exhausted": false},
  "signals": [
    {
      "code": "failed_tools",
      "severity": "review",
      "summary": "3 次工具失败，集中在 shell",
      "evidence": {"trace_indexes": [4, 9, 17]}
    }
  ],
  "limitations": ["reasoning not retained"]
}
```

约定：

- `available=false` 用于工作区已清理、trace 缺失且无法按需计算；此时不返回伪造的完整指标。
- 旧构建没有能力卡字段时 `engine_capabilities.injected=false`，并产生 `engine_card_missing`。
- 信号只表示“值得复核”，不是缺陷结论；`severity` 为 `info`、`review`、`high`。
- `trace_indexes` 指向 `trace.json` 的 `tools[]` 顺序；不包含工具输入或输出正文。
- `llm_calls` 固定为 0；报告不进入规则包或任务结果。

## 前端展示

构建详情增加折叠卡“效率观察”：

| 区域 | 内容 |
| --- | --- |
| 摘要 | 工具总数／失败数、修复轮次、validation 状态、能力卡版本 |
| 信号 | code、severity、一句话摘要、trace 链接 |
| 指标 | 失败率、按工具分布、首次规则耗时、预算使用率、tokens／cost |
| 限制 | 旧构建、reasoning 未保留、报告不可用 |

不新增顶级页签；窄屏无页面级横向溢出；长内容折叠或独立滚动。

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app python app/tools/export_openapi.py
python scripts/check_engine_capabilities.py
```

前端：

```powershell
cd app/frontend
npm test
npm run lint
npm run typecheck
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

真实入口：

- 用现有构建 trace（如 `build-9ab87f718a95` 或当前可用构建）验证报告生成；不启动真实模型构建。
- 验证 `GET /api/builds/{build_id}/efficiency` 的完整、部分和不可用三种状态。
- 构建详情折叠卡在 1280／390 走查；无页面级横向溢出，控制台无项目错误。
- 不调用模型，不修改规则、任务状态或真实运行数据。

## 证据

实现状态：`verified`（2026-12-03），项目方验收通过，本切片收口。

| AC | 状态 | 证据 |
| --- | --- | --- |
| AC-01 | PASS | `docs/engine/engine-capabilities.md` 5490 字节；`python scripts/check_engine_capabilities.py` 通过；版本、章节、来源链接和 8 KB 限制检查覆盖。 |
| AC-02 | PASS | `test_build_injects_engine_capabilities` 验证 `input/engine-capabilities.md`、`build-task.json` 版本／sha256 和 `work/AGENTS.md` 读取要求；旧构建不补写；报告显示 `engine_card_missing`。 |
| AC-03 | PASS | `test_efficiency` 4 项覆盖报告结构、信号、Markdown 和缺失 trace；`test_task_onboarding_creates_mapped_run_and_rule` 验证构建终态生成报告文件。 |
| AC-04 | PASS | 报告只保留计数、工具名、索引和有界原因；`test_markdown_does_not_include_tool_inputs_or_outputs` 确认不复制输入／输出；信号与 trace 计数一致。 |
| AC-05 | PASS | `test_efficiency_report_api_reads_build_trace` 验证 `GET /api/builds/{id}/efficiency`；旧构建 `build-ae66e15f6d8b` 返回 `engine_card_missing` 和不可伪造的能力卡字段。 |
| AC-06 | PASS | 8765 构建详情 `build-ae66e15f6d8b` 走查“效率观察”折叠卡、指标和信号；1280／390 无横向滚动，控制台无项目错误。 |
| AC-07 | PASS | `AGENTS.md` 已路由 `scrapling-official`；`docs/37` 列出构建 skills 和 `input/engine-capabilities.md`；构建报告记录 skills 可用性；第三方 skill 未改写。 |
| AC-08 | PASS | 报告 `llm_calls=0`；未调用模型；未改规则、任务状态或 `task-result.json`。 |
| AC-09 | PASS | 后端 `build` 141 项、`api` 226 项、`ruff` 通过；前端 76 个测试文件 462 项、lint／typecheck／format／build 通过；OpenAPI 快照已重生成；文档检查通过。 |

实际走查：

- 现有构建 `build-ae66e15f6d8b` 的 API 报告显示 57 次工具调用、0 失败、0 修复、validation PASSED、首次规则 366 秒、时长预算 38.5%，并产生 `engine_card_missing` 待复核信号；这是旧构建没有能力卡注入的预期结果。
- 真实重建 `build-03030c69771a`（`commandcode/deepseek-v4.1-flash#high`，600 秒上限）确认能力卡已注入且版本为 `2026.12.03-2`；83 次工具、11 次非零退出，报告产生 `failed_tools`、`self_check_failed`、`late_rule_output`、`budget_exhausted`，构建在 601 秒以预算失败结束，未激活候选。该结果证明报告能暴露“自检失败但工具 status 为 completed”和“规则出现太晚”，不证明能力卡提升了成功率。
- 8765 构建详情折叠卡在 1280／390 可展开、刷新；显示“建议，未验证”边界，没有自动修改入口。
- 补充修正：工具失败改为合并 status 与非零 `exit`；报告 schema 升到 2，增加 `nonzero_exit`、`self_check_failed`、`late_rule_output`。
- 报告与截图证据在仓库外 `workbench/spec-96-efficiency-20261203/`（`build-ae66e15f6d8b-efficiency.json`、真实重建 API 响应、1280／390 截图）。

补充修正（2026-12-03）：

- 能力卡补入 `http_json`，版本升到 `2026.12.03-2`；检查脚本增加发现、推进和 fetch 能力关键词，防止再次漏项。
- 效率报告增加 `engine_card_stale`：构建时能力卡版本与当前能力卡不一致时提示复核，并返回 `current_version`。
- `work/AGENTS.md` 增加“引擎事实／任务／工作区／通用 skill”的优先级和冲突处理；明确通用 skill 与本文件或 brief 冲突时以本文件和 brief 为准。
- `work/AGENTS.md` 的“workspace is headless”改为“终端工作区无头；浏览器窗口是否可见由简报许可决定”，避免与有头协助矛盾。

## 风险与回滚

- 能力卡可能过期：版本、来源链接、检查脚本和 P1 过期提示；不自动生成完整承诺。
- 报告可能被误读为缺陷判决：信号文案和 UI 明确“待复核”，不自动改任何东西。
- 单次构建过拟合：至少同站点或同类两次对照后才确认改进；P1 再做趋势。
- 报告泄露：只保留计数、工具名、索引和有界摘要；沿用 trace 脱敏；不读 reasoning 正文。
- Scrapling skill 版本漂移：记录 skills 清单和 `SKILL.md` 哈希；不阻塞构建，不把上游行为当本项目保证。
- 回滚：移除能力卡注入、报告生成、API 和 UI 即可；不迁移账本、不改规则或历史结果。

## 验收关注

- 是否接受 `docs/engine/engine-capabilities.md` 作为能力卡位置。
- 是否接受宿主复制能力卡到 `input/`，而不是让构建 Agent 读整仓。
- 是否接受 P0 只做只读 API，构建详情折叠卡作为 SHOULD。
- 是否接受“能力卡缺失时构建继续，但记录 warning”，而不是拒绝启动。
- 是否接受报告跟随构建工作区清理，不长期独立保存。
- 是否接受开发 Agent 显式路由 `scrapling-official`，构建 Agent 按需加载而非强制每次加载。
