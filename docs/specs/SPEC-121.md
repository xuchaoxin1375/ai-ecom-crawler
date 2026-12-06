---
title: 工作台任务树 A 稿落地
spec_id: SPEC-121
document_type: spec
status: implemented
owner: OpenCode
design: ../121-工作台任务树A稿落地设计.md
updated: 2026-12-06
---

# SPEC-121：工作台任务树 A 稿落地

## 目标

把 A 稿「状态优先清单」落到生产任务树：重排任务行信息层级，提供标准／紧凑双视图，目录聚合运行与需关注数量，右键菜单按运行、编辑、数据分组，默认树宽调整为 320px。

## 非目标

- 不改变任务、运行、规则、构建、反馈、清理和导出语义。
- 不新增接口；目录聚合、状态推导以及进度计数复用现有树数据和共享读模型。
- 不增加“全部／进行中／需关注／构建”筛选。
- 不重做右侧最近运行、运行日志和窄屏抽屉结构。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 完成判据 |
| --- | --- | --- | --- |
| T-01 状态推导 | OpenCode | `app/frontend/src/features/workbench/workbenchTreeStatus.tsx`、对应测试 | 状态优先级、异常标签、数据量口径和构建门禁有单测 |
| T-02 行渲染 | OpenCode | `app/frontend/src/features/workbench/WorkbenchPage.tsx`、`workbenchTreeView.ts` | 标准／紧凑两档、目录聚合、行提示、双视图持久化 |
| T-03 菜单分组 | OpenCode | `WorkbenchPage.tsx`、`WorkbenchContextMenu.tsx` | 任务和目录菜单按组显示，禁用条件与现有语义一致 |
| T-04 共享视图切换 | OpenCode | `app/frontend/src/components/ui/TableViewToggle.tsx` | 支持图标、无文字标签和 `sm` 尺寸，既有调用不变 |
| T-05 树进度计数 | OpenCode | `app/src/ecom_crawler/web/app.py` 的 `_workbench_task_brief`、`app/tests/test_workbench.py` | 任务计数稀疏时树仍返回可计算百分比的计数，有回归用例 |
| T-06 文档与验收 | OpenCode | 本 spec、`docs/121`、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md` | 文档链接、测试结果和 8765 走查一致 |

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 任务行按状态、名称、域名、异常、数据量的优先级排列；320px 下当前站点名不被快速动作挤压。 |
| AC-02 | MUST | 标准视图显示域名、异常短标签、数据量或失败原因、状态词和百分比；紧凑视图单行显示图标、名称、状态词和靠右数据量。 |
| AC-03 | MUST | 视图切换按浏览器记忆，默认标准；切换不改变选中、多选、拖拽和菜单。 |
| AC-04 | MUST | 目录行显示子树任务数、运行中数和需关注数；折叠时仍显示。 |
| AC-05 | MUST | 任务菜单分运行／编辑／数据，目录菜单分新建／查看／编辑／数据；只读、运行中、无运行等禁用条件与现有行为一致。 |
| AC-06 | MUST | 默认树宽 320px，最小 240px；已有保存宽度优先；刷新与折叠全部收进更多菜单。 |
| AC-07 | MUST | 状态图标配可见文字，颜色只作辅助；快速动作在悬停、聚焦或选中时出现，触屏常驻。 |
| AC-08 | MUST | 前端 `lint`、`typecheck`、`design:check`、`test`、`format:check`、`build` 通过。 |
| AC-09 | MUST | 8765 实际入口在 1440、1280、390、320 走查双视图、菜单、搜索和多选；无页面级横向溢出、控制台 0 项目错误。 |
| AC-10 | MUST | 运行有可比较的已处理／总数时，树行显示状态词、百分比和行底进度线；任务 `counters` 只有 `run_seconds` 等稀疏字段时，树计数仍回退明细表补全，且与最近运行列表口径一致。 |

## 验证

- 前端：91 个测试文件、601 项在 `--maxWorkers=2` 下通过；默认并行跑时 `BuildDetailPage` 和 `WorkbenchTaskDetailPage` 各有一项既有用例因等待元素超时偶发失败，单独复跑通过，与本切片无关，另行排查。`lint`、`typecheck`、`design:check`、`format:check`、`build` 通过。
- 后端：`api` 分组 270 项通过（新增树进度计数回归用例），`ruff` 通过。
- 8765 实际入口：1440／1280／390／320 标准与紧凑视图、右键菜单、搜索命中域名、多选纸条；无页面级横向溢出，控制台 0 项目错误。暂停运行 `web-78d8e8aa7d71` 显示“2,064 / 6,620 已暂停 31%”和行底进度线，与最近运行表 31% 一致。
- 结构与密度对照静态参考稿 `draft-a.html` 逐项量取后对齐：行高 47／29、紧凑 27／25、名称起点 42px、状态右缘 7px、操作区 44px。
- 证据截图在仓库外 `workbench/tree-a-20261206/`。

## 风险与回滚

- 模式与运行次数移入提示和菜单，需要产品确认可接受的信息密度降级。
- 目录需关注数由前端推导，状态口径变化时需同步。
- 树计数改走共享读模型会增加一次明细表聚合；8765 实测树接口平均约 65 ms，任务量显著增长时再评估缓存。
- 回滚：恢复旧行渲染、280px 默认宽度和扁平菜单；树计数退回直接返回 `task.counters` 会重新出现“只有状态词、没有进度”，不建议单独回滚该项。
