---
title: 规则源码与空采集任务模板可见
spec_id: SPEC-81
document_type: spec
status: verified
owner: OpenCode
updated: 2026-12-21
design_doc: ../80-任务即规则与运行工作流重设计.md
---

# SPEC-81 规则源码与空采集任务模板可见

> **2026-12-01 后续切片**：[SPEC-82](SPEC-82.md) 已将 `CodeViewer` 内核从 Prism 逐行高亮切换为按需加载的 CodeMirror 6。本 spec 的 AC-04 和证据保留当时实现的历史口径；当前查看器行为以 SPEC-82 和[源码工作区设计参考](../81-源码工作区设计参考.md)为准。

## 目标

让用户能直接看到任务和构建产出的规则源码，而不是只看到版本号和验证摘要：

- 新建但没有规则的任务显示一份“空采集任务模板”，带任务站点、市场、入口和核心字段占位。
- 已有当前规则的任务显示当前规则 YAML，带版本、哈希和只读说明。
- 构建详情显示本次候选规则源码；没有候选时明确说明，不伪造。
- 复用现有 Prism 和 `JsonCodeViewer` 的代码展示能力，抽成通用 `CodeViewer`，同时服务 JSON 属性预览和 YAML 规则源码。

本切片只做“看见”和“只读展示”，不做应用内编辑、不改变构建归属（P1a 随后）、不改规则 schema。

## 非目标

- 不提供应用内 YAML 编辑器、保存或校验；编辑仍走 Agent 构建或多轮对话。
- 不把规则正文写入运行账本或导出 CSV。
- 不改变规则激活、候选、任务版本和结果有效性口径。
- 不增加构建归属任务（P1a）、空模板生成构建或业务预设。

## 验收条件

| 编号 | 场景 | 完成判据 |
| --- | --- | --- |
| AC-01 | 空任务模板 | 新建无规则任务后，任务详情显示空采集模板；包含站点、入口、市场、语言、发现、核心字段和审计占位，并明确“不可直接运行，接入构建后填写” |
| AC-02 | 当前规则源码 | 有当前规则的任务可查看 YAML 源码、版本、哈希和只读标识；文件缺失或哈希不一致有明确提示，不回退成空模板 |
| AC-03 | 构建候选源码 | 构建详情可查看本次候选／已安装规则的 YAML；候选未生成、构建进行中或没有文件时显示具体原因 |
| AC-04 | 组件复用 | `CodeViewer` 为通用代码查看器，`JsonCodeViewer` 和规则源码共用；YAML 使用 Prism 高亮，保留复制、换行、行号和键盘滚动 |
| AC-05 | 安全与边界 | 规则文件读取限制在 rules 目录内，拒绝路径穿越、超大文件和不可读内容；响应不包含 Cookie、密钥或整页 HTML |
| AC-06 | 回归与真实案例 | 后端和前端测试、lint／typecheck／format／build、文档检查通过；8765 用现有 bennytex 当前规则、build-a6d 候选和 skatepro 空任务走查 1280／390 |

## 任务与边界

| 任务 | 内容 | 负责人 | 允许修改 |
| --- | --- | --- | --- |
| T-01 | 新增任务规则源码 / 空模板 API，规则版本源码 API，路径与大小保护 | OpenCode | `app/src/ecom_crawler/web/app.py` |
| T-02 | 后端测试：空模板、当前规则、候选源码、缺失和路径穿越 | OpenCode | `app/tests/test_workbench.py`、`app/tests/test_rule_lifecycle.py` |
| T-03 | 通用 `CodeViewer`，`JsonCodeViewer` 改为复用；YAML Prism | OpenCode | `app/frontend/src/components/ui/CodeViewer.tsx`、`JsonCodeViewer.tsx`、对应测试 |
| T-04 | `RuleSourceViewer` 组件和 API 类型／客户端 | OpenCode | `app/frontend/src/features/rules/RuleSourceViewer.tsx`、`app/frontend/src/lib/api.ts` |
| T-05 | 任务详情空模板／当前规则源码 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskDetailPage.tsx`、测试 |
| T-06 | 构建详情候选规则源码 | OpenCode | `app/frontend/src/features/builds/BuildDetailPage.tsx`、测试 |
| T-07 | spec 索引、交接和证据 | OpenCode | 本 spec、`docs/specs/README.md`、`docs/15-交接.md` |

不修改 `builds.py` 的归属字段、规则迁移、批次指针或 79 对话逻辑。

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

8765 真实账本：

- `n-62dad7956e09`：当前规则 `bennytex-fr-build@2026.11.23-2` 的 YAML。
- `build-a6d03ac1a6c1`：候选／已安装规则 `skatepro-es-build@2026.11.30-1`。
- `n-63a70a8d33b4` 或新建无规则任务：空采集任务模板。
- 1280／390 布局、复制、换行、键盘滚动和控制台错误。

不调用模型、不创建构建或运行。

## 证据

- 后端 `api` 分组 256 项、`ruff check app` 通过；新增当前规则源码、空模板、缺失文件、规则版本源码和路径穿越测试。
- 前端 383 项测试、lint、typecheck、format:check、build 通过；`RuleSourceViewer.test.tsx`、`WorkbenchTaskDetailPage.test.tsx`、`BuildDetailPage.test.tsx` 覆盖当前规则、空模板、缺失文件和候选源码。
- 8765 真实账本走查：bennytex 当前规则源码、demo.com 空采集任务模板、build-a6d 构建规则源码；1280 和 390 无页面级横向溢出，控制台无错误；未创建构建、运行或调用模型。
- 截图和详细记录在仓库外 `/path/to/ai-ecom-crawler-evidence/workbench/spec-81-rule-source-20261201/`。
- 并行清理组件改动已收口；上一轮临时阻断的 `WorkbenchCleanupDialog`／`TrashPage` 测试在全量复跑中通过，不再作为阻塞。

## 停止条件

- 需要规则编辑、保存或执行空模板：超出本切片，另立设计。
- 需要改规则路径、归属或构建记录：先回到 P1a。
- 读取规则文件需要越出 rules 目录、放宽大小限制或返回整页内容：停止并报告。
- 同一失败重复两次或并行改动冲突：停下报告。

## 本地验收复核

2026-12-21，基线 `2000207`。复用原 8765 运行的源码截图，在隔离服务以 1280／390 复验任务当前 YAML、空任务模板、构建候选 YAML、版本和哈希。按现行 CodeMirror 6 规则验证只读标记和键盘不能修改源码。API 补测文件哈希不一致、超出 512 KiB、非 UTF-8 和文件缺失，分别得到当前源码哈希告警、413、422、404。未执行真实构建。

浏览器截图与复跑日志见仓库外 `workbench/spec-workbench-acceptance-20261221/`。
