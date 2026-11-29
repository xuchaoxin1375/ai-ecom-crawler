---
title: 停止并重写单流程
spec_id: SPEC-65D
document_type: spec
status: verified
owner: OpenCode
updated: 2026-11-29
design_doc: ../65-采集中规则失效与重写链路设计.md
---

# SPEC-65D 停止并重写单流程

## 用户结果

运行中的任务发现规则失效时，操作者可以在运行详情用一次确认完成“取消运行 → 等取消完成 → 基于站点生效规则发起全量重写构建”。取消仍是终态，已产生的部分结果保留；重写构建仍需验证和人工激活，激活后再新建运行。旧运行、旧规则、旧构建和旧会话都保留。

本切片把现有的“取消运行”和“构建详情全量重写”两个动作串成一个可解释的确认流程，不改变取消、构建和激活的既有语义。

## 非目标

- 不做后端持久化编排任务；关闭页面或浏览器后不保证继续发起重写。
- 不自动激活候选、不自动创建新运行、不自动开始采集。
- 不改变取消语义、任务状态机、构建队列、站点忙碌门禁和激活门禁。
- 不支持市场或币种变更；重写仍要求同市场、同币种。
- 不做批量停止并重写、工作台任务菜单入口或其他页面入口；第一切片只在运行详情。
- 不把暂停当作取消，也不提供“暂停后直接修复”。

## 前置与现状

- 已有 `POST /api/tasks/{task_id}/cancel`、`GET /api/tasks/{task_id}`、`GET /api/builds?site_key=...` 和 `POST /api/builds/{build_id}/rewrite`。
- 取消请求返回 `202`，任务进入 `CANCELLING`，worker 异步进入 `CANCELLED`；已接纳的部分结果保留，旧运行可查看和导出。
- `rewrite` 要求源构建 `FINISHED`、站点没有活跃任务和活跃构建；沿用源构建的预算、存档和出口；市场和币种保持不变。
- 当前 UI 是两个动作：运行详情取消运行，构建详情再点“全量重写规则…”。
- 运行仍活跃时，构建管理器会以站点忙碌拒绝 repair／rebuild；因此重写只能在取消完成后发起。

## 推荐方案（第一切片）

前端编排现有 API，不新增后端任务表：

- 入口放在运行详情“更多”菜单：`停止并重写规则…`。仅当任务状态为 `QUEUED`、`RUNNING`、`PAUSING`、`PAUSED` 或 `CANCELLING` 时显示。
- 打开对话框时读取站点最近构建：`GET /api/builds?site_key=...&limit=20`。
  - 存在活跃构建时禁用确认，提示先结束构建。
  - 没有 `FINISHED` 构建时禁用确认，提示先完成一次构建。
  - 优先选择规则版本与站点生效版本一致的已结束构建；没有匹配时使用最近一个已结束构建，并在对话框中显示源构建版本。
- 确认框必须显示：运行 ID、站点、当前规则版本、源构建、取消是终态、部分结果保留、重写会重新分析站点、市场和币种不变、会产生模型费用、候选需要验证和人工激活、不会自动创建新运行。
- 确认后：
  - 若任务已在 `CANCELLING`，跳过取消请求，直接等待终态。
  - 否则调用 `POST /api/tasks/{task_id}/cancel`；`202` 后进入等待。
  - 每 1.5 秒读取任务状态，最多等待 60 秒；`CANCELLED` 或 `FINISHED` 视为可以重写。
  - 终态后调用 `POST /api/builds/{source_build_id}/rewrite`，请求带本次对话框生成的 `request_id`；`202` 后跳转新构建详情。
- 超时、取消失败或重写失败时保留对话框，显示具体原因和下一步；不自动降级到其它构建或其它规则。
- 重试复用同一个 `request_id`，避免重复创建重写构建。

```mermaid
sequenceDiagram
    participant U as 操作者
    participant UI as 运行详情
    participant API as 后端 API
    participant B as 构建服务

    U->>UI: 停止并重写规则…
    UI->>API: GET /api/builds?site_key=…
    API-->>UI: 最近构建
    UI->>U: 确认框（取消终态、部分结果、模型费用）
    U->>UI: 确认
    alt 任务未在取消中
        UI->>API: POST /api/tasks/{id}/cancel
        API-->>UI: 202 CANCELLING
    end
    loop 每 1.5 秒，最多 60 秒
        UI->>API: GET /api/tasks/{id}
        API-->>UI: state
    end
    alt CANCELLED 或 FINISHED
        UI->>API: POST /api/builds/{build_id}/rewrite
        API->>B: 新建 rebuild
        B-->>API: build_id QUEUED
        API-->>UI: 202 build
        UI->>U: 跳转构建详情
    else 超时或失败
        UI->>U: 显示原因，不创建构建
    end
```

## 已确认与假设

- 取消是终态且不可恢复；部分结果保留。
- 重写构建使用站点生效规则作为参考，源构建只提供预算、存档、出口和血缘；候选激活前旧规则继续生效。
- 任务在确认后自然结束（`FINISHED`）时，仍可继续发起重写；此时不需要再取消。
- 页面关闭或刷新会中断前端编排；用户需要到构建详情手动重写。第一切片接受这个限制，并在文档中写明。
- 重写构建创建失败时不自动改用其它构建，也不自动重试收费操作。

## 约束与 Oracle

- 取消必须先于重写；未到终态不得调用 `rewrite`。
- 不修改任务状态机、取消语义、构建队列和激活门禁。
- 不自动创建新运行；新规则激活后仍由用户显式开始采集。
- 市场和币种保持不变；出现变更请求时由现有 `409` 明确拒绝。
- 旧运行、旧规则、旧构建、旧候选、旧会话和部分结果不被删除或覆盖。
- Oracle 是任务状态、构建记录、请求顺序、错误响应和回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 运行详情的活跃运行显示“停止并重写规则…”，确认框可打开；站点有活跃构建或没有已结束构建时入口禁用并显示具体原因。 |
| AC-02 | MUST | 确认框说明取消是终态、部分结果保留、重写会重新分析站点、市场和币种不变、产生模型费用、候选需人工激活，且不会自动创建新运行。 |
| AC-03 | MUST | 确认后先调用取消，再轮询任务；只有 `CANCELLED` 或 `FINISHED` 后才调用 `rewrite`；调用顺序和请求参数有回归。 |
| AC-04 | MUST | 取消超时、取消失败、重写 `SITE_BUSY`／`BUILD_ACTIVE`／规则不可用时显示明确错误，不创建构建、不跳转、不自动重试收费操作。 |
| AC-05 | MUST | 重试复用同一 `request_id`；不产生重复构建；旧运行、旧规则和部分结果保留；不自动激活候选或创建新运行。 |
| AC-06 | MUST | 前端 lint／typecheck／test／format／build、后端受影响分组（如有）、文档链接和导出通过；8765 走查入口和确认框，未确认时不取消真实运行。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 设计确认 | OpenCode | 本 spec 和 `docs/65` | 生产代码 | — | 推荐默认和取舍获确认 | 文档审阅 | 本页 | IMPLEMENTED |
| T-02 运行详情入口与编排 | OpenCode | `app/frontend/src/features/tasks/TaskDetailPage.tsx`、`TaskDetailPage.test.tsx`、`stopRewrite.ts`、`stopRewrite.test.ts`、`app/frontend/src/lib/api.ts` | 后端状态机、构建队列、其它页面 | T-01 | 入口、确认框、取消等待、重写和错误边界通过 | 前端 lint／typecheck／test／format／build | `workbench/spec-65d-stop-rewrite-20261129/` | IMPLEMENTED |
| T-03 文档同步 | OpenCode | `docs/65`、`docs/55`、`docs/34`、`docs/specs/README.md`、`docs/15-交接.md` | 其他设计正文 | T-02 | 两段式现状、单流程边界和未实现项一致 | 文档链接与导出 | 同上 | IMPLEMENTED |
| T-04 真实入口走查 | OpenCode | 仅证据目录 | 真实运行取消、真实模型 | T-02 | 8765 入口和确认框可见；不点击确认 | 浏览器走查 | `T-04-dialog.png`、`T-04-report.md` | IMPLEMENTED |

## 共享文件

`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md`、`AGENTS.md` 只由协调者更新；本 spec 完成后由负责人回报状态、测试计数、8765 入口和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 活跃运行入口和阻塞原因 | `TaskDetailPage.tsx` | 组件测试 + 8765 | 入口和确认框截图；有构建/无构建/构建中测试 | PASS |
| AC-02 | 确认框风险文案 | `TaskDetailPage.tsx` | 组件测试 | `stops the run and starts a rewrite` | PASS |
| AC-03 | 取消先于重写 | `TaskDetailPage.tsx` | 请求顺序回归 | 同一测试断言 `["cancel","rewrite"]` | PASS |
| AC-04 | 失败和超时边界 | `stopRewrite.ts`、`TaskDetailPage.tsx` | 失败分支测试 | `stopRewrite.test.ts` 超时；重写失败保留对话框 | PASS |
| AC-05 | 幂等与不自动执行 | `TaskDetailPage.tsx`、`api.ts` | 重试和状态断言 | 同一 `request_id`；未自动激活或新建运行 | PASS |
| AC-06 | 仓库质量门禁 | 全部改动 | 测试、lint、typecheck、format、build、文档检查 | 前端 303 项、lint／typecheck／format／build、文档检查；8765 走查 | PASS |

## 实现与验证

2026-11-29 用户确认推荐默认后完成：

- 运行详情“更多”菜单新增“停止并重写规则…”，当前任务状态为 `QUEUED`、`RUNNING`、`PAUSING`、`PAUSED` 或 `CANCELLING` 时显示。
- 页面读取站点最近构建，区分活跃构建、无已结束构建和可用源构建；优先选择规则版本与站点生效版本一致的已结束构建。
- 确认框显示运行、规则版本、源构建、取消终态、部分结果保留、市场和币种不变、模型费用、人工激活和不自动创建新运行。
- 确认后按“取消 → 轮询到 `CANCELLED`／`FINISHED` → 重写”执行；取消竞态按 `409` 回读任务；超时 60 秒后停止并提示手动重写。
- 重试复用同一 `request_id`；失败时保留对话框和错误，不自动改用其它构建。
- `stopRewrite.ts` 提供可注入时钟和 sleep 的等待函数；`TaskDetailPage.test.tsx` 覆盖有构建、无构建、构建中、取消后重写和导航；`stopRewrite.test.ts` 覆盖立即终态、轮询和超时。
- 前端 303 项、lint、typecheck、format、build 通过；未修改后端，未调用模型。
- 8765 使用真实活跃运行 `web-b3817b78a895`（`bubutissus.fr`，规则 `2026.11.27-1`）打开入口和确认框；未点击确认、未取消运行、未创建构建。证据在仓库外 `workbench/spec-65d-stop-rewrite-20261129/`。
- 2026-11-29 用户验收通过，spec 状态改为 `verified`。

## 已确认决策

- 第一切片采用前端编排现有接口，不做后端持久化任务；页面关闭后不保证继续发起重写。
- 入口只在运行详情，工作台任务菜单留到有实际重复需求时再加。
- 确认后运行自然结束仍继续重写；取消和自然结束都保留部分结果。
- 没有已结束构建时禁用入口，并提示先完成一次构建。
- 等待取消上限 60 秒，超时后提示到构建详情手动重写。

## 停止条件

- 需要修改取消语义、任务状态机、构建队列或激活门禁：停止报告。
- 需要自动取消用户未确认的运行、自动激活候选或自动创建新运行：停止报告。
- 需要在新流程中支持市场／币种变更：拆到独立切片，不在本 spec 内扩大。
- 需要持久化后台编排、跨页面续跑或分布式任务表：另立设计，不静默扩展。
- 同一失败重复两次、并行改动冲突或构建服务不可用：停止报告。

## 变更记录

- 2026-11-29：创建草案。按设计页顺序，把“停止并重写”作为 `SPEC-65C` 之后的下一候选切片；第一切片建议前端编排现有取消与重写接口，待确认后实现。
- 2026-11-29：用户确认推荐默认；完成前端入口、构建来源选择、取消轮询、重写、失败边界、测试和 8765 走查。spec 改为 `implemented`，待用户验收。
- 2026-11-29：用户验收通过，spec 改为 `verified`；证据在仓库外 `workbench/spec-65d-stop-rewrite-20261129/`。
