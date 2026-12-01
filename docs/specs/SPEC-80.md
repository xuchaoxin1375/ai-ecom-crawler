---
title: 任务即规则 P0：当前运行主视图与构建状态
spec_id: SPEC-80
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-01
design_doc: ../80-任务即规则与运行工作流重设计.md
---

# SPEC-80 任务即规则 P0：当前运行主视图与构建状态

## 目标

先把任务、规则、构建和运行的用户可见语义讲清楚，不改数据归属：

- 任务树为任意任务显示构建中、构建失败和待激活，不再只对未配置规则的任务显示。
- 任务详情把“当前运行”和“历史运行”分开；当前运行是最近一次生产运行，当前有效结果继续按现有结果有效性判断。
- 构建进行中时，已有规则的任务不能启动新的采集运行；同一任务仍只能有一个活跃运行。
- 运行记录列表继续保持“一次执行”，不混入构建或对话。

本切片对应 [80](../80-任务即规则与运行工作流重设计.md) 的 P0；不迁移构建归属、不把规则版本改成任务级、不实现多轮对话。

## 非目标

- 不增加 `builds.origin_task_id`，不迁移站点级规则指针，不删除批次站点旧指针。
- 不实现 79 的多轮对话、回放分支和 turn 表。
- 不自动清理旧运行、不自动激活候选、不改变结果有效性和导出白名单。
- 不改变任务命名、业务预设或克隆语义。
- 不新增运行状态或任务状态。

## 验收条件

| 编号 | 场景 | 完成判据 |
| --- | --- | --- |
| AC-01 | 任务树构建状态 | 任意任务有活跃构建、失败构建或通过但未激活的候选时，树行显示“构建中、构建失败、待激活”并提供构建链接；未配置规则任务的现有文案不回退 |
| AC-02 | 当前运行与历史 | `GET /api/workbench/tasks/{node_id}` 返回 `current_run` 和 `current_result_run`；前者是最近一次生产运行，后者是当前导出／交付运行；旧字段保留 |
| AC-03 | 详情呈现 | 任务详情分区显示当前运行和历史运行；当前行有“当前”标记，历史行不冒充当前结果；当前运行失败时，旧的 `CURRENT` 结果仍可识别 |
| AC-04 | 启动保护 | 站点有活跃构建时，已有规则任务启动新运行返回明确 409；同一任务已有非终态运行仍被拒绝；当前运行不会重复 |
| AC-05 | 运行列表边界 | `/tasks` 只显示运行记录，不出现构建或对话行；现有任务列和结果有效性不变 |
| AC-06 | 兼容与回归 | 旧 API 字段和旧前端测试夹具仍可用；后端、前端、文档检查和 8765 走查通过 |
| AC-07 | 真实账本 | 使用现有真实任务验证：多运行任务区分当前／历史；有失败构建的已有规则任务显示构建失败；无规则任务仍显示接入状态；不创建新模型构建 |

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 任务详情读模型：`current_run`、`current_result_run`，保留旧字段 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py` |
| T-02 | 已有规则任务启动前检查活跃构建，返回结构化 409 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py` |
| T-03 | 任务树构建状态和启动保护 | OpenCode | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、`WorkbenchPage.test.tsx` |
| T-04 | 任务详情当前／历史分区和类型字段 | OpenCode | `app/frontend/src/lib/api.ts`、`WorkbenchTaskDetailPage.tsx`、`WorkbenchTaskDetailPage.test.tsx` |
| T-05 | 规格索引、交接和证据 | OpenCode | 本 spec、`docs/specs/README.md`、`docs/15-交接.md` |

共享文件只改上述声明路径；不修改 `builds.py`、规则迁移、79 对话和批次清理。

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen ruff check app
```

前端：

```powershell
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

8765 真实账本走查：

- `n-c999fd9681f6`：多次生产运行，验证当前／历史分区和导出结果。
- `n-62dad7956e09`：已有规则且有失败构建，验证树行构建失败和构建链接。
- `n-63a70a8d33b4`：无规则任务，验证现有待接入／构建失败文案不回退。
- `n-507798f2f734`：成功构建的独立任务，验证构建完成不误显示为失败。

本轮只用现有账本和现有构建，不调用模型、不创建新运行。需要真实新构建或多轮对话时另立切片和预算授权。

## 证据

- 后端 `api` 分组 251 项、`ruff check app` 通过；新增当前运行/当前结果分离和活跃构建启动保护测试。
- 前端 375 项测试、lint、typecheck、format:check、build 通过。
- 8765 真实账本只读走查：`n-7ea17323d336` 显示当前运行 `web-62d05ef69afc` 与历史运行 `web-0d7b9732fdc9`；`n-62dad7956e09` 已有规则且构建失败时树行显示“构建失败”；成功构建且候选已生效的站点不再误显示“待激活”；运行列表仍只有运行记录。
- 390 视口无页面级横向溢出，浏览器控制台无错误；本轮未创建构建、运行或调用模型。
- 项目方于 2026-12-01 验收通过，并选择随后进入 P1a；本轮因新增规则可见性需求，P1a 暂缓，先完成 SPEC-81。
- 截图和详细记录在仓库外 `C:\repos\ai-ecom-crawler-evidence\workbench\spec-80-current-run-20261201\`。
- 真实活跃构建期间的 UI 启动保护未走查，由后端测试覆盖；留待下次真实构建时补。

## 停止条件

- 需要修改数据表、迁移规则归属或批次指针：超出 P0，停止并另立 spec。
- 需要自动清理、自动激活或改变导出白名单：停止，先确认口径。
- 同一失败重复两次、真实走查发现任务树与 API 不一致、或并行改动冲突：停下报告。
