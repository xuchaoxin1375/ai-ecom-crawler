---
title: 前端开发契约与原生控件门禁
spec_id: SPEC-120
document_type: spec
status: implemented
owner: OpenCode
design: ../120-前端开发契约.md
updated: 2026-12-06
---

# SPEC-120：前端开发契约与原生控件门禁

> **状态（2026-12-06）**：契约、检查脚本和规则版本表迁移已实现，等待项目方验收。本切片不批量重写现存例外，只阻止新增原生控件继续扩散。

## 目标

- 给 `app/frontend` 建立一份可执行的开发契约，明确新页面和新板块必须复用哪些组件与外观。
- 把“新增原生 `<table>`／`<select>`”从口头约定变成 `npm run verify` 会失败的门禁。
- 把规则版本表从手写表头迁到共享 `DataTable`，用实际页面验证契约不是只写文档。
- 现存例外显式登记，保留迁移方向，不把历史实现当默认模板。

## 非目标

- 不在本切片批量迁移回收站、运行分析、日志和 CSV 预览的全部原生控件。
- 不新增前端依赖、不改后端接口、规则 schema、运行状态机和采集流程。
- 不在本切片评估或引入新的第三方 UI 库；后续按契约演进流程给出推荐、取舍和用户确认，不把“默认复用”写成禁止演进。
- 不替代 `frontend-design`／`frontend-qa` 的通用方法；本契约只记录项目落地选择和门禁。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 完成判据 |
| --- | --- | --- | --- | --- |
| T-01 契约文档 | OpenCode | `docs/120-前端开发契约.md`、`docs/README.md`、`docs/35-前端设计系统与视觉方向.md`、`docs/specs/README.md` | 业务口径、状态契约 | 组件选择表、控件/表格/令牌规则、例外流程和检查入口可读可查 |
| T-02 门禁脚本 | OpenCode | `app/frontend/scripts/check-design-contract.mjs`、`app/frontend/design-contract-baseline.json`、`app/frontend/package.json` | 现有页面功能 | `npm run design:check` 通过；新增原生 table/select 或增加数量时失败；`verify` 包含该检查 |
| T-03 规则版本表迁移 | OpenCode | `app/frontend/src/features/workbench/WorkbenchTaskRulesTab.tsx`、`WorkbenchTaskDetailPage.test.tsx` | 后端接口、卡片视图数据 | 表格使用 `DataTable` 的 40px 标准表头和共享排序；卡片保留独立排序控件；操作按钮有可见外观 |
| T-04 入口同步 | OpenCode | `app/frontend/README.md`、`AGENTS.md` | 其他仓库规则 | 新 agent 在前端开工前能看到契约和检查命令 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新；本切片只改与本契约直接相关的条目。

## 行为

### 契约

- 新页面或新板块先从组件选择表选 `DataTable`、`Button`、`Select`、`TableViewToggle`、`ConfirmActionDialog` 等共享组件。
- 同一行控件同高同字号；排序字段和方向分开并共享分组，不把字段×方向做成长下拉框。
- 主阅读路径动作必须有边框、底色或图标；ghost 只用于重复、低风险的辅助动作。
- 表格、按钮、选择器和对话框不得在 `features` 复制第二套外观。

### 门禁

`npm run design:check` 扫描 `app/frontend/src/features/**/*.tsx`（不含 `.test.tsx`）：

- 统计原生 `<table>` 和 `<select>`。
- 文件、模式、数量必须与 `design-contract-baseline.json` 完全对应；新增文件、数量增加或例外缺少原因/复审条件时失败。
- 例外消失时提示收缩基线，不允许保留过期条目。
- `npm run verify` 在 lint、typecheck 之后执行该检查；GitHub Actions 的前端工作流也在 typecheck 后单独执行 `npm run design:check`。

### 规则版本表

- 表格改用 `DataTable`，使用标准表头（40px、14px/500、surface 底）、共享排序状态、列宽偏好和 sticky 操作列。
- 卡片视图继续使用字段选择器和方向按钮；两者同高并共享分组边框。
- “查看源码”使用带 `FileCode2` 图标和边框的 `secondary` 按钮；当前版本不显示“设为当前”，状态“当前”只在徽标出现一次。

## AC

| 编号 | 场景 | 判据 |
| --- | --- | --- |
| AC-01 | 契约存在 | `docs/120` 包含组件选择表、控件/表格/令牌规则、例外流程和检查命令 |
| AC-02 | 当前基线 | `npm run design:check` 通过，现存例外全部有原因和复审条件 |
| AC-03 | 新增原生表格 | 新增一个含 `<table>` 的 feature 文件或增加既有文件数量时检查失败 |
| AC-04 | 新增原生选择器 | 新增 `<select>` 时检查失败；改用 `Select` 或登记例外 |
| AC-05 | CI 入口 | `npm run verify` 和 `.github/workflows/app.yml` 都执行 `design:check`，失败时整体失败 |
| AC-06 | 表格迁移 | 规则版本表使用 `DataTable`；表头 40px、14px/500；表头底边与首行顶边衔接 |
| AC-07 | 控件外观 | 卡片排序字段和方向同高同组；查看源码为带图标和边框的按钮；当前状态不重复 |
| AC-08 | 入口同步 | 前端 README、根 AGENTS 和文档索引都链接到契约 |
| AC-09 | 证据 | `npm run design:check`、探针失败、`npm run verify`、1280/390/320 走查和文档检查通过 |
| AC-10 | 契约可演进 | 契约包含扩展组件、新设计系统和第三方库的评估流程；高风险变更要求先说明推荐、替代方案、成本和退出条件并征得用户确认 |
| AC-11 | 默认复用不等于禁止演进 | 文档明确低／中／高风险分级；低风险可直接记录，中风险补设计说明，高风险走确认和契约更新，不以“规范没写”拒绝合理演进 |

## 验证

实际执行（2026-12-06）：

- `node scripts/check-design-contract.mjs` 通过：features 中 13 个原生 table/select，分布在 10 个文件，均在基线内。
- 临时新增 `src/features/__contract_probe.tsx` 含 `<table>`，检查按预期失败并提示改用共享组件；探针已删除。
- 规则版本表迁移 `DataTable` 后，1280 表头实测 40px、14px/500、surface 底，表头底边与首行顶边均为 539.66px；1280 页面宽度 1280、内容滚动宽度 1265，无页面级横向溢出。
- 390 卡片排序组 40px，字段选择器和方向按钮内高各 38px；390／320 页面滚动宽度分别为 390／320，无页面级横向溢出；390 切换表格时表格在容器内横向滚动（772／356），页面本身不溢出。
- 查看源码按钮桌面 32px、触屏 40px，带边框和图标；当前徽标只出现一次。
- `npm run verify` 通过：lint、typecheck、`design:check`、90 个测试文件 584 项、format:check 和 build 全部通过。
- 契约已写入“契约演进与第三方组件”流程：低风险直接记录，中风险补设计说明，高风险先给推荐与取舍并征得用户确认，再更新契约和适配层。
- 待执行文档链接检查、导出复核和最终 8765 截图归档；证据补齐后再更新本段。

未执行：

- 未批量迁移现存 13 处例外；未执行真实设备、真实 Safari 和读屏矩阵。

## 风险与回退

- 门禁只覆盖原生 `<table>` 和 `<select>`，不能自动判断所有“看起来像按钮”的自造控件；仍需按契约和评审清单检查。
- 基线例外可能被误当成永久许可；每条都写复审条件，触碰对应文件时优先迁移。
- 若检查脚本误报，先修正基线或组件选择，不在 CI 中跳过；回退时保留契约文档和基线，避免重新回到口头约定。

## 关联文档

- [前端开发契约](../120-前端开发契约.md)
- [前端设计系统与 v2 视觉方向](../35-前端设计系统与视觉方向.md)
- [D08 前端设计包与评审](../28-D08前端设计包.md)
- [规则版本选择与任务数据维护设计](../119-规则版本选择与任务数据维护设计.md)
