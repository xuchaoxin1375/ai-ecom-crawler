---
title: 通用人工采集 P0：列表行规则、静态样本点选、翻页试跑与导出
spec_id: SPEC-127B
document_type: spec
status: verified
owner: OpenCode
design: ../127-人工采集规则编辑器设计.md
adr: ../adr/0049-通用人工采集采用行规则与静态样本选取.md
updated: 2026-12-29
visual_review: 2026-12-29 已在 8765 实际入口完成 T-05 1280×800／390×844 走查及 AC-10 三案例真实站点走查并获用户验收；证据见仓库外 workbench/spec-127b-t05-ui-20261229/ 与 workbench/spec-127b-t06-ac10-20261229/
---

# SPEC-127B：通用人工采集 P0（列表行规则与闭环）

> **状态（2026-12-29，verified）**：用户前提与技能边界已按[通用人工采集用户前提与技能边界](../141-通用人工采集用户前提与技能边界.md)确认；阶段零四项推荐取舍已由用户确认，规格转入 `approved` 并认领 T-01。P0 取代 [SPEC-127](SPEC-127.md) 的详情页切片范围；既有 `manual-v0` 的草稿表、开关、revision 冲突与候选发布思路沿用并演进为 `manual-v1`，旧详情页试跑／页面点选范围作废。没有实际证据不得写成 `implemented` 或 `verified`。2026-12-29 T-01～T-06 已全部验收，SPEC-127B 状态为 `verified`。
>
> **2026-12-29 审查补充**：审查时的 `manual-v0` 草稿后端与静态原型已按后续实现和审查结论处理；审查结论与推进计划见[通用人工采集前端工作流审查与推进计划](../144-通用人工采集前端交互审查与推进计划.md)；本页补充 AC-08 与 AC-10 作为后续实现和端到端走查门槛。
>
> **2026-12-29 验收进展**：T-01～T-06 已全部验收，用户确认接受 case1 缺价警告由公开 Shopware 询价演示页补充验证；T-06 文档收口与 AC-10 三案例端到端走查（真实站点请求数 20／9／7、补充 1，总计 37，符合每例≤20 与总计≤60 的授权预算）已归档为验收证据，SPEC-127B 转 `verified`。

## 用户结果

本规格的操作者为**技术运营／维护者**（低代码采集规则配置者）：需具备业务字段与验收判断、列表／表格页心智、CSS／XPath 基本读写与试跑证据阅读能力；界面负责教会行边界、来源链与处理链、相对行作用域、翻页证据、候选与激活等可教学内容，不要求写代码、SQL、HTTP／代理／限流或部署细节。非技术采集运营继续走 AI 构建、运行结果与导出路径。完整边界见[通用人工采集用户前提与技能边界](../141-通用人工采集用户前提与技能边界.md)。

操作者在任务节点上打开“通用采集”，用一张可抓取的公开列表／表格样本页选出“一行”，为行内字段配置相对来源、来源回退与基础处理，在同屏结果表核对每一行、命中数和问题；验证下一页推进后保存候选版本，按现有激活门禁激活并启动正式运行，得到按自定义输出列导出的 CSV 或 JSON。未满足证据条件时界面明确阻断或警告，不用空表或旧结果冒充通过。商品规则、商品运行和商品导出保持原路径与原结果。

## 范围与非目标

范围（P0）：

- 单一任务入口节点的一个列表／表格页，一行一条记录；来源只支持行内 CSS／XPath 文本、HTML、属性与常量；字段来源链回退、字段处理链、类型解析（text／number／date／url／html）、键行去重与冲突告警。
- 翻页只支持可直接寻址的 `none`、`next_link`、`page_param`；使用任务节点入口作为正式运行首页，试跑只验证有限页数并区分自然结束与样本上限。
- 服务端抓取并净化的静态样本、受控 iframe 点选与命中高亮、服务端选择器校验；手工输入选择器和处理链是等价完整路径，不依赖点选脚本。
- 草稿 `manual-v1`（结构校验、revision、删除）、样本、试跑证据、发布候选版本（写入任务 `rule_id`、不自动激活）、现有激活门禁接入、正式运行（`manual` 任务类型）、通用记录保存、任务数据视图与 CSV／JSON 导出。
- 前端在现有应用壳和 `components/ui` 内落地编辑器入口、布局、结果表、检查与发布确认，支持失败与恢复状态。

非目标：

- 详情页单记录、列表发现→详情回填、多入口、`load_more`／`infinite_scroll`／点击翻页、虚拟列表。
- 多值字段、`list` 类型、字段引用／辅助标签、`json_ld`／`embedded_json` 通用字段、预设模板、商品 9 列模板、可交互浏览器会话与自动推断模型。
- 字段级 Python、HTTP 请求、运行期 AI、随机插入、脚本插件与自定义操作。
- 真实站点长期成功率、全站覆盖与性能目标；真实站点验证需单独授权并记录预算、出口与请求数。

## 设计说明与机制图

以 [127 设计](../127-人工采集规则编辑器设计.md)、[ADR 0049](../adr/0049-通用人工采集采用行规则与静态样本选取.md) 与[用户前提与技能边界](../141-通用人工采集用户前提与技能边界.md) 为准。关键决策：

- `manual-v1` 独立 schema，单一 manual 编译／求值层供选择器校验、页内试跑、翻页试跑和正式运行共用；复用既有提取器与 transforms，不走商品 `validate_product`。
- 候选版本写入任务现有 `rule_id`（`task-<node_id>`）账本；`source_build_id` 为空；发布只生成 `candidate`；激活复用现有任务规则门禁并要求试跑证据与任务目标指纹一致。
- 规则目标来自任务节点（入口、站点范围、国家／语言／市场、代理、限额）；样本与证据绑定任务目标指纹；样本文件在仓库外私有目录有界保存，不进入任务归档、日志或导出，不返回原响应头／Cookie／凭据。
- 正式运行复用任务状态机、租约、暂停／恢复／取消、预算、停止原因与强杀对账；逐页串行；每页记录与检查点在单一事务提交；通用记录写 `manual_records`，导出列由运行锁定版本的输出列决定；商品路径不动。

```mermaid
flowchart LR
  D[草稿 manual-v1] --> S[静态样本抓取与净化预览]
  S --> P[点选与选择器校验]
  P --> D
  D --> T[页内试跑 / 翻页试跑]
  T --> V[试跑证据<br/>revision · 文档摘要 · 目标指纹]
  V -->|通过且绑定一致| C[候选版本<br/>任务 rule_id · candidate]
  C --> A[现有激活门禁<br/>规则哈希 · 证据 · 目标]
  A --> R[manual 任务运行]
  R --> O[manual_records<br/>CSV / JSON 导出]
```

## 验收条件

| 编号 | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | 开关关闭时任务详情无“通用采集”入口，草稿／样本／试跑／发布 API 返回 404；开启后入口可见。只读客户端只能读，不能写入；既有商品规则加载、运行、激活、数据视图与导出结果不因新增分支改变。关闭开关不自动切换当前规则、不删除已发布候选与运行数据，已激活通用规则可继续运行与导出。 |
| AC-02 | MUST | `manual-v1` 结构校验在服务端执行：未知顶层键／字段类型／来源类型／算子、实验性算子、非法字段键或选择器、重复输出列名、超限（50 字段、10 来源／字段、20 处理／字段、文档 256 KiB 等）返回 422 且问题带字段路径；草稿允许未完成但不允许语法非法。草稿绑定同步任务 `rule_id` 与基线版本，支持列表、读取、整稿更新（revision 冲突 409 带当前 revision）、删除；草稿不进入规则版本列表、不影响当前规则。旧 `manual-v0` 草稿仅标记只读或提示重建，不静默改写；旧 `manual-` 候选不能被当成可激活候选。 |
| AC-03 | MUST | 行提取与字段求值按行隔离：`record.selector` 命中元素按文档顺序产出行；字段来源只在该行子树内求值，XPath 必须以 `.` 开头，CSS 相对行作用域；相邻行缺字段、顺序变化或换列时值不串行。来源按序回退，处理链拒绝或产生空值时继续下一来源；文本、HTML、属性与常量来源按既有提取语义工作。处理链只接受设计列出的既有算子；命中多个元素按文档顺序取第一并暴露匹配数。类型按 text／number／date／url／html 校验，URL 以当前页最终地址补全相对链接且仅接受 http(s)；类型不符记 `TYPE_MISMATCH` 并输出空值但保留原值证据，不丢弃整行。输出列顺序等于字段顺序，列名用字段 `output`（默认字段键，可中文且唯一）；必填字段全行缺失在发布时阻断，部分缺失仅警告；重复行仅在键与全部输出值都相同才合并并计数，同键异值保留并记 `KEY_CONFLICT`，键缺失记 `KEY_MISSING`。 |
| AC-04 | MUST | 样本抓取复用现有抓取与安全链路：只允许任务站点范围（含重定向最终地址），拒绝内网／非 http(s) 地址，按任务出口与限速抓取；默认静态引擎，可按文档 `fetch.engine` 用服务端 browser 引擎渲染静态快照；抓取失败、挑战、范围外、超时、类型不支持、超过大小上限返回结构化原因且保留旧样本并标旧样本。样本 HTML 存仓库外私有目录，按草稿隔离、有界保留、随草稿删除，不进任务归档、日志或导出。预览使用净化后的 HTML 在 `srcDoc` 沙箱（仅脚本、不允许同源）内渲染；不执行站内脚本、不跳转链接、不提交表单；点选脚本只做高亮、点击拦截与候选选择器上报，服务端用真实提取器复核选择器、命中行数、每行命中与样例值。手工选择器输入与校验等价可用；响应不泄露 Cookie、凭据或原始响应头。点选、抓取与校验不写任务、运行结果或 CSV。 |
| AC-05 | MUST | 试跑只接受已保存的草稿修订与草稿内样本：页内试跑不发站点请求，返回输出列、行（有界并标明上限）、匹配数、问题/阻断/警告与保存修订摘要；翻页试跑按 `advance` 实际请求后续页，受固定样本上限（初始不超过首页 ＋ 2 页、100 行、30 秒）、任务范围、限速与出口约束，逐次返回页面地址、新增／重复／冲突行数、下一页状态与停止原因，明确区分自然结束与样本上限，覆盖下一页不存在、URL 循环、连续无新增、范围外链接、HTTP／挑战失败。证据绑定 `draft_id`、revision、规范化文档摘要、编译版本、任务目标指纹（入口、站点范围、国家／语言／市场、抓取引擎／出口配置）与样本摘要，保存摘要与问题不保存整页 HTML；草稿修改、任务入口／范围／市场变化或样本变化后旧证据判定过期并不允许用于发布或激活；试跑不写任务、结果或 CSV；超时或上限返回结构化部分结果与原因，不把空结果当成功。 |
| AC-06 | MUST | 发布候选要求当前保存修订的可用试跑证据：无输出字段、任一字段无来源、零行、任一必填字段在所有试跑行缺失、无证据或证据过期时返回 `PUBLISH_BLOCKED` 并列出阻断；仅警告时允许发布并把警告写入版本说明。成功时在任务现有 `rule_id` 下生成 `candidate` 版本（`source_build_id` 为空，notes 记录草稿来源与警告），按 `rule_id + sha256` 去重或生成下一个 `YYYY.MM.DD-N`；不自动激活、不产生构建记录。激活沿用现有任务规则激活入口，要求规则哈希、试跑证据与任务当前目标指纹仍一致，失败返回可操作原因（如 `EVIDENCE_STALE`）；成功更新任务当前规则指针并保留审计；切回商品或另一版本继续走现有流程。 |
| AC-07 | MUST | 以通用规则启动任务时锁定规则版本、规则哈希、任务入口与输出列结构，运行类型为 `manual`；正式运行按 `record.selector` 与字段求值逐页串行采集并依 `advance` 推进，受任务限额与限速约束；任务启动、暂停、恢复、取消、租约、心跳、强杀对账、停止原因与部分成功语义沿用现有任务状态契约。每页记录与页检查点在单事务提交，崩溃重试、恢复或重复请求不产生重复记录也不丢已提交页；循环、无新增、范围外推进、预算耗尽、挑战或请求失败按契约停止并保留已提交记录。通用记录写 `manual_records`（运行、页序号、页地址、行序号、行键、最终值与问题），不写商品 `task_items` 形状；任务数据页按运行锁定输出列显示；CSV 以字段顺序和输出列名导出、UTF-8、复用 CSV 安全转义、空值为空单元格；JSON 输出对象数组、键为输出列名、数字为数值、缺失为 `null`；部分运行导出与摘要明确标记部分范围与停止原因；系统列不进入导出。旧商品任务、结果、默认导出与清理行为回归通过。 |
| AC-08 | MUST | 前端在现有应用壳与 `components/ui` 内落地：任务详情规则页签开关开启时显示“通用采集”入口，编辑器为任务级深链路由；桌面 1280×800 主规格有样本条、行／翻页／字段蓝图、当前字段来源链与处理链、静态样本预览与点选高亮、结果预览／检查／YAML 面板及发布确认弹窗。支持新建草稿／草稿列表／恢复已有草稿、空白草稿与空样本状态、样本抓取与失败重试、点选选行／选字段、手工编辑来源与处理链、翻页配置卡（`none`／`next_link`／`page_param`，选择器或参数与起始页、验证状态）、保存草稿与修订冲突（重载／另存新草稿）、旧结果标记、试跑与翻页验证、检查项定位字段、发布阻断与警告、候选激活深链、开关关闭与只读状态。没有当前字段时点选只提供新建字段动作；已有来源时明确提供替换首个来源与追加回退来源，不静默覆盖。试跑在草稿有未保存更改时先做带 revision 校验的保存并基于返回修订求值，冲突时停止并打开冲突处理；发布确认框不静默保存，修订不一致或旧证据直接阻断。键盘可完成主路径（Tab／方向键或按钮调整顺序、Esc 关闭、焦点归还）；选择器输入是点选的等价入口；空状态、选择器错误、处理链参数、试跑警告／阻断与翻页证据提供可操作的说明、样例与定位入口；窄屏按设计退化为页面滚动且无页面级横向溢出。不新增原生 `<table>`／`<select>`、不复制第二套表格或按钮外观、不新增设计系统或第三方依赖；`npm run verify` 通过，8765 实际入口走查记录截图、视口、状态与观察，滚动区末尾控件可达，不仅看首屏截图。 |
| AC-09 | MUST | 验证与文档门：新增后端测试覆盖 schema、行提取与相对作用域、处理链与类型、样本抓取与范围／失败／清理、选择器校验、试跑与证据失效、发布阻断／警告／去重、激活门禁、通用运行与分页停止、暂停／恢复／崩溃重算、通用记录与 CSV／JSON 导出、任务视图与清理；受影响分组（`manual`、`rule`、`runtime`、`api`、`build` 与新增前端测试分组按实现落位）通过，`ruff check app`、OpenAPI 快照通过；前端 `npm run verify` 通过；文档链接、示例与导出检查通过；8765 实际入口走查通过并记录证据路径；真实站点与模型支出不在默认验证范围。 |
| AC-10 | MUST | 基础采集任务端到端走查：在真实应用入口从任务节点的新建空白草稿开始完成三个基础案例：商品卡片列表（名称／链接／现价，排除推广卡，缺价警告，`next_link`）、表格行列表（真实 `<table>` 行，`page_param` 多页、重复行／键冲突与停止证据）、单页与失败恢复（`advance: none`、必填字段全缺失阻断、样本失败保留旧样本并重试／切换浏览器渲染）；每例走完发布候选、经深链激活、返回任务启动、查看部分结果并导出。记录入口、操作步骤、页面往返、等待点、阻断与恢复动作，附截图或可复跑证据；不得从预置草稿或静态原型直接开始，不得用直接改账本或手写规则 YAML 绕过界面，也不得用静态原型代替生产前端。三例全部通过且无必须离开编辑器配置翻页、无静默保存歧义、发布后激活与启动可定位，方可验收。 |

## 任务与边界

> 设计确认后再认领与拆派；一个任务只改声明路径，共享文件（`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md`）只由协调者更新。以下路径为实现落点的预计清单，可在认领时按代码现状细化，但不得越过对应边界。

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-00 设计收口与规格确认 | 协调者 | `docs/127-人工采集规则编辑器设计.md`、`docs/144-通用人工采集前端交互审查与推进计划.md`、本页及索引与交接页 | 实现代码与运行数据；不把用户未确认的设计写成已实现 | 无 | 2026-12-29 补充翻页配置、新建草稿／空状态、保存试跑、点选来源语义与 AC-10；用户确认四项推荐取舍，规格转 `approved` | 文档链接、示例与导出检查 | [审查与推进计划](../144-通用人工采集前端交互审查与推进计划.md) | VERIFIED（2026-12-29 用户确认） |
| T-01 manual-v1 schema、编译与求值 | OpenCode | `app/src/ecom_crawler/manual/schema.py`、新增 `manual/plan.py`／`manual/evaluate.py`、`app/tests/test_manual_schema.py`、`test_manual_evaluate.py`、`app/tests/run.py`（manual 分组登记） | 商品 schema 与 `validate_product`、商品运行路径；只复用 `executor/extract.py`／`executor/transforms.py` 既有语义，必要薄封装仅新增不改变旧行为 | T-00 | AC-02、AC-03、AC-05 服务端口径 | 新增 schema／求值测试与 `ruff` | [T-01 验证记录](#t-01-manual-v1-schema编译与求值) | VERIFIED（2026-12-29 用户验收） |
| T-02 样本、预览点选与选择器校验 | OpenCode | 新增 `manual/sampling.py`（或并入 `manual/service.py`）、`manual/service.py`（草稿迁移与样本入口）、`runtime/store_base.py`／`runtime/store.py`、`web/manual_api.py`、`web/schemas.py`、`web/app.py`（只读守卫放行 `selector-check`）、`app/schemas/openapi.json`、相关测试 | 不改现有抓取策略语义、出口与范围规则、任务归档；不保存 Cookie／凭据；不写商品运行结果 | T-01 | AC-04 | 样本范围／失败／清理、沙箱净化、选择器校验与不写任务测试 | [T-02 验证记录](#t-02-样本预览点选与选择器校验) | VERIFIED（2026-12-29 用户验收） |
| T-03 试跑、证据、发布与激活接入 | OpenCode | 新增 `manual/trials.py`、`manual/service.py`、`manual/sampling.py`（`validate_fetched_page`）、`runtime/store_base.py`／`runtime/store.py`／`runtime/store_rules.py`、`web/manual_api.py`、`web/schemas.py`、`web/workbench_api.py`、`web/app.py`（manual-v1 规则包与激活门禁接入）、`app/schemas/openapi.json`、`app/tests/test_manual_drafts.py`、`test_manual_trials.py`、`app/tests/run.py` | 商品候选发布与激活语义、构建记录、任务版本审计结构；不新增独立激活 API | T-01、T-02 | AC-05、AC-06 | 试跑／证据失效／发布阻断与去重／激活门禁测试，既有激活回归 | [T-03 验证记录](#t-03-试跑证据发布与激活接入) | VERIFIED（2026-12-29 用户验收） |
| T-04 manual 运行、通用记录与导出 | OpenCode | `runtime/models.py`、新增 `runtime/manual_runner.py`／`manual/export.py`、`runtime/worker.py` 分流入口、`runtime/store.py`／`store_base.py`／`store_cleanup.py`／`cleanup.py`、`web/tasks_api.py`、`web/task_views.py`、`web/workbench_api.py`／`workbench_views.py`（启动分流与预览）、`app/schemas/openapi.json`、`app/tests/test_manual_runtime.py`、`app/tests/run.py` | 商品运行管线既有语义、商品任务读模型与 CSV 列；不复制第二套任务状态机；不改变现有默认导出与清理语义 | T-01、T-03 | AC-07 | 运行与导出测试、暂停／恢复／崩溃重算、商品回归 | [T-04 验证记录](#t-04-manual-运行通用记录与导出) | VERIFIED（2026-12-29 用户验收） |
| T-05 前端编辑器与 8765 走查 | OpenCode | 新增 `app/frontend/src/features/manual/`、`src/lib/apiManual.ts` 与类型／调用；路由、任务规则／详情、工作台数据页与设置页入口；共享 `components/ui/DropdownMenu.tsx` 菜单滚动修复；对应测试 | 共享组件契约（复用 `components/ui`，不手写第二套表格／选择器／按钮）；不新增设计系统或第三方依赖；商品页面与任务树行为 | T-02、T-03 契约冻结后联调；可用 mock 先行，但交付前去 mock | AC-08 | `npm run verify`（130 文件 906 项）；8765 实际入口 1280×800 与 390×844 状态矩阵及滚动走查 | `workbench/spec-127b-t05-ui-20261229/walkthrough-report.md`（仓库外证据目录） | VERIFIED（2026-12-29 用户验收） |
| T-06 文档与索引收口 | 协调者 | `docs/127-人工采集规则编辑器设计.md`、`docs/adr/0049-…`、本 spec、`docs/specs/README.md`、`docs/README.md`、`docs/15-交接.md`、`docs/23-测试策略.md` 的测试分组说明（若切组分） | 不修改实现与商品文档正文；清理已废弃 139／140 及原型索引需保留变更记录 | T-01～T-05 实现记录 | 文档检查通过 | `python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py` 与导出校验 | [T-06 验证记录](#t-06-文档与索引收口及-ac-10-三案例端到端走查) | VERIFIED（2026-12-29 用户验收） |

## 接口与行为要点

- 草稿接口沿用现有 `/api/tasks/{node_id}/manual-drafts` 与 `/api/manual-drafts/{draft_id}` 路径；草稿正文 `document` 为 `manual-v1`，服务端写入 `rule_id`，客户端改 `rule_id` 被拒绝。
- 新增样本、选择器校验、试跑接口与错误码见 [设计文档](../127-人工采集规则编辑器设计.md) 的“接口与存储草案”；试跑为有界同步调用，响应包含与当前修订匹配的 `trial_id`、`document_sha256`、`issues`、`rows`、`checks` 与翻页摘要。旧响应、旧样本与旧修订的结果不得覆盖当前状态。
- 发布响应沿用去重语义（`deduped`）并返回 `rule_version`、`sha256`、`warnings`；阻断返回 `PUBLISH_BLOCKED` 和阻断／警告列表；激活沿用现有激活接口与错误处理，证据不匹配返回 `EVIDENCE_STALE`。
- 样本、试跑与运行记录均按草稿／运行归属校验；跨任务或跨草稿 ID 返回 404，不泄露资源存在性。

## 验证方式与证据

实现阶段按以下层次补证，不把未检查项写成通过：

- **后端**：为例行结构、行作用域提取、来源回退、处理链参数与拒绝行为、类型与 URL 补全、键去重／冲突、样本范围与净化、证据绑定与失效、发布阻断／去重、激活与回退、分页自然结束／循环／无进展／上限、任务暂停／恢复／取消／强杀重算、通用记录读写与 CSV／JSON 导出编写可独立运行的测试；受影响分组、`ruff check app`、OpenAPI 快照并列记录。真实站点与模型请求不在默认自动化内。
- **前端**：组件与交互测试覆盖点选上报、手工编辑等价路径、结果表状态、冲突与发布弹窗、旧结果标记、只读与关闭开关；`npm run verify` 通过；8765 实际入口按 1280×800、窄屏、滚动可达与状态矩阵留走查记录，截图放仓库外证据目录；只跑单测或静态截图不记验收通过。
- **文档**：链接、示例与导出校验；将新增文件纳入 git 后再跑 `--require-tracked`，避免未跟踪文件导致本地通过、CI 断链。

## 验证记录

### T-01 manual-v1 schema、编译与求值

2026-12-29，Windows，Python 3.13；未访问真实站点、未调用模型。实现落点：

- `app/src/ecom_crawler/manual/schema.py`：新增 `manual-v1` 校验与规范化（全部顶层／内部控制键、字段与来源类型、输出列唯一与长度、`key_fields`、`fetch`、`advance`、`output`、256 KiB 文档上限、发布级必填检查），保留 `manual-v0` 既有校验与加载分发以兼容已存旧草稿；新增 `empty_v1_document` 与 `load_yaml_document`。
- 新增 `app/src/ecom_crawler/manual/plan.py`：`compile_plan`／`compile_plan_yaml` 生成不可变 `ManualPlan`（字段与来源顺序、有效去重键默认取首个 `url` 字段否则全部字段、规范化 YAML 与 SHA-256、`COMPILER_VERSION`），提供 `page_param` 下一页 URL 改写。
- 新增 `app/src/ecom_crawler/manual/evaluate.py`：单一求值器复用 `HtmlPage`／`ScopedHtmlPage`／`scoped` 选择器语义与 `apply_transforms`，覆盖按行隔离、七种来源类型、来源回退、处理链拒绝／清空后回退、多匹配计数与 `MULTI_MATCH`、类型解析（text／number／date／url／html）与 `TYPE_MISMATCH` 原值证据、输出列顺序、键缺失 `KEY_MISSING`、同键异值 `KEY_CONFLICT` 保留、完全重复合并、必填字段全行缺失阻断／部分缺失警告、零行阻断、行数上限截断，以及 `none`／`next_link`／`page_param` 下一页解析。
- `app/tests/test_manual_schema.py`（35 项，含 schema、限额、非法选择器、发布级检查、旧 v0 兼容与计划编译）与新增 `app/tests/test_manual_evaluate.py`（26 项）；`app/tests/run.py` 将新模块登记进 `manual` 分组。

2026-12-29 用户确认验收 T-01，并确认继续 T-02。

| 范围 | 实测结果 |
| --- | --- |
| `manual` 分组 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py manual -q`：71 项通过（schema／plan 35、evaluate 26、既有 manual-v0 草稿 API 10） |
| 商品规则回归（复用提取器与 transforms） | `... python app/tests/run.py rules -q`：174 项通过 |
| 静态检查 | `python -m uv run --project app --extra dev --frozen --no-sync ruff check app`：通过 |
| 范围边界 | 仅新增／演进 manual schema、编译与求值及测试；未改商品 schema、`validate_product`、`executor/extract.py` 或 `executor/transforms.py`。既有 `manual-v0` 草稿服务、API 与 `manual-` 命名空间尚未切换为 `manual-v1`（按任务表归 T-02／T-03），因此 AC-02 的草稿 CRUD 切换与 AC-05 的证据持久化不在本次声明通过范围 |
| 后续动作 | 待用户验收 T-01；T-02（样本抓取、净化预览与选择器校验）尚未开始 |

### T-02 样本、预览点选与选择器校验

2026-12-29，Windows，Python 3.13；未访问真实站点、未调用模型。实现落点：

- `app/src/ecom_crawler/manual/sampling.py`：复用 `net_guard` 做公开 HTTP(S) 与任务站点范围校验（请求地址与重定向最终地址），经现有 `FetcherSession`／`ScraplingFetcher`（static）与 `BrowserFetcher`（browser）抓取样页并传递代理、限速、延迟与超时；挑战页、登录页、非 HTML、空响应、超大响应与传输异常映射为结构化 `SampleError`。样本文件写入数据目录 `manual_samples/` 私有相对路径（原子写、权限 0600、路径逃逸校验），不返回原始响应头、Cookie、内部路径或凭据。净化预览移除站点脚本、内嵌框架、表单动作、事件属性、危险 URL 与不安全 `data:` 内容，保留安全链接与图片，并注入 CSP、`base` 与 `no-referrer`。选择器校验复用 `parse_selector`／`select_elements`／`ScopedHtmlPage` 与真实提取器，支持行／字段、CSS／XPath（字段 XPath 必须相对）、属性、命中数与样例预览，返回 `NO_ROWS`／`NO_MATCH`／`ATTRIBUTE_MISSING`／`EMPTY_VALUE`／`MULTI_MATCH` 诊断及截断标记；目标指纹对代理地址只保存哈希。
- `app/src/ecom_crawler/manual/service.py`：新草稿使用 `manual-v1` 空结构与任务现有 `rule_id`；旧 `manual-v0` 草稿只读标注 `legacy`／`read_only`，更新与发布返回 `LEGACY_DRAFT_READ_ONLY`；删除草稿清理样本记录与私有文件。样本入口支持创建、列表、预览与失败保留旧样本（失败详情附 `previous_sample` 并标 `stale`）；任务目标变化使旧样本过期；每草稿仅保留最近 5 个样本并删除淘汰文件；样本并发用信号量限制（默认 2，超限 `SAMPLE_BUSY` 429）；任务节点的代理、限速和延迟配置传入抓取。发布仍只做 `manual-v1` schema 级候选检查，试跑证据、阻断／警告与激活接入归 T-03。
- `app/src/ecom_crawler/runtime/store_base.py`／`runtime/store.py`：新增 `manual_samples` 表与创建、读取、列表、陈旧标记、保留裁剪、随草稿删除方法；`delete_manual_draft` 同事务删除该草稿样本行。
- `app/src/ecom_crawler/web/manual_api.py`、`web/schemas.py`、`web/app.py`、`app/schemas/openapi.json`：新增样本列表／创建／读取与选择器校验路由和请求模型；只读客户端可调用不写账本的 `selector-check`（全局只读守卫放行），样本创建仍返回 `READ_ONLY`；功能开关关闭时所有人工采集接口返回 404；OpenAPI 快照已重新生成。
- `app/tests/test_manual_samples.py`（20 项）与 `app/tests/test_manual_drafts.py`（11 项）：覆盖范围拒绝、重定向越界、挑战／登录／非 HTML／超大／空响应／传输失败、旧样本保留与失效、私有文件与删除清理、保留 5 个裁剪、目标变化过期、行／字段／XPath／属性选择器校验与截断、只读与关闭开关、并发忙、legacy 草稿只读、草稿 v1 绑定任务 `rule_id`、revision 冲突与发布去重，以及只读不写任务／结果／样本。

2026-12-29 用户确认验收 T-02，并确认继续 T-03。

| 范围 | 实测结果 |
| --- | --- |
| `manual` 分组 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py manual -q`：92 项通过（schema／plan 35、evaluate 26、drafts 11、samples 20） |
| 相关 API 回归 | `... python app/tests/run.py api -k test_web -q`：96 项通过（含 `test_web` 与相关代理路由测试） |
| 账本迁移回归 | `... python app/tests/run.py runtime -k test_store_migrations -q`：12 项通过 |
| 静态检查与快照 | `ruff check app` 通过；`python -m uv run --project app --extra dev --frozen --no-sync python app/tools/export_openapi.py` 已更新 `app/schemas/openapi.json`，`test_openapi_exposes_feedback_contract` 通过 |
| 范围边界 | 未执行真实站点抓取（浏览器／静态引擎均以本地替身或单测验证）；试跑证据、发布阻断／警告与激活接入尚未实现（T-03）；未改商品运行路径、任务状态机或结果导出 |
| 后续动作 | 2026-12-29 用户验收 T-02，并确认继续 T-03（试跑、证据、发布与激活接入） |

### T-03 试跑证据、发布与激活接入

2026-12-29，Windows，Python 3.13；未访问真实站点、未调用模型。实现落点：

- 新增 `app/src/ecom_crawler/manual/trials.py`：页内试跑与翻页试跑共用 `evaluate_page`；翻页试跑通过回调复用样本抓取链路，固定样本上限为首页加最多 2 页（共 3 页）、100 行、30 秒，逐页返回 `pages` 与 `advance.transitions`（页面地址、匹配数、新增／重复／冲突行数、下一页地址与原因）。自然结束（`advance_none`、`no_next_link`、`invalid_next_link`、`url_loop`、`no_new_rows`、`empty_page`）与样本上限（`page_limit`、`row_limit`、`time_limit`，记警告 `ADVANCE_SAMPLE_LIMIT`）分开报告；范围外、挑战／登录、抓取失败、类型不支持与超大页面记阻断 `ADVANCE_FAILED` 并保留已得行；首页无下一页记 `SINGLE_PAGE_RESULT` 警告，非法下一页链接记 `NEXT_LINK_INVALID` 警告，行截断记 `TRIAL_ROW_LIMIT` 警告。响应包含输出列、字段、有界行（`row_index`、`page_index`、单元格状态与匹配数）、`matched`、`duplicates`、`conflicts`、`issues`、`blockers`、`warnings`、`checks` 与 `passed`；跨页按 `key_fields` 与全部输出列去重，同键异值保留并标 `KEY_CONFLICT`。另提供 `manual_rule_schema_version` 与 `validate_manual_rule_package` 供激活前核对 `manual-v1` 规则包哈希。
- `app/src/ecom_crawler/manual/sampling.py` 新增 `ValidatedFetchPage` 与 `validate_fetched_page`，统一样本与翻页请求的范围及重定向最终地址、HTTP 状态、挑战／登录、空响应、类型、大小上限检查；`manual/service.py` 的样本持久化与试跑翻页回调共用该校验，并继续传递任务代理、限速、延迟与超时。
- `app/src/ecom_crawler/manual/service.py`：`create_trial` 校验已保存修订（不一致返回 409 `TRIAL_STALE` 并带 `current_revision`）与草稿内样本归属／过期／文件摘要；页内试跑不发站点请求，翻页试跑按需请求后续页。证据持久化绑定 `draft_id`、`revision`、规范化 `document_sha256`、`compiler_version`、`target_fingerprint`（入口、站点范围、国家／语言／市场、类别、引擎与代理哈希）、`sample_id`、`sample_sha256`、`engine` 与样本最终地址；`summary_json` 只保存摘要、行与问题，不保存整页 HTML。`_trial_stale_reasons` 在草稿修改／删除、任务入口／范围／国家／语言／市场／出口配置变化、样本记录或文件变化、编译版本变化时判定过期。发布 `publish_draft` 在 schema 检查后要求最新试跑证据可用：无证据记 `TRIAL_REQUIRED`，过期记 `TRIAL_STALE`，零行记 `ZERO_ROWS`／`NO_ROWS`，必填字段全行缺失、翻页未验证或试跑阻断项进入阻断列表；仅警告时允许发布并把警告摘要写入版本说明。候选写入任务现有 `rule_id`（`status=candidate`、`source_build_id` 为空、`package_sha256=digest`），按 `rule_id + sha256` 去重或生成下一个 `YYYY.MM.DD-N`，回填证据的发布版本与规则哈希，不自动激活、不产生构建记录。`activation_check` 识别 manual-v1 候选或已绑定证据并校验规则哈希、草稿／样本新鲜度、任务当前目标指纹、试跑通过状态与翻页验证；不通过返回 `EVIDENCE_STALE` 及可操作原因，旧 `manual-v0` 候选不可激活。
- `app/src/ecom_crawler/runtime/store_base.py`／`runtime/store.py`／`runtime/store_rules.py`：新增 `manual_trials` 表（含 `trial_id`、`draft_id`、`node_id`、`rule_id`、`revision`、`document_sha256`、`compiler_version`、`target_fingerprint`、`sample_id`、`sample_sha256`、`engine`、`verify_advance`、`passed`、`summary_json`、`created_at` 与发布回填的 `published_rule_version`／`published_rule_sha256`／`published_at`）及创建、读取、按草稿列表／最新查询、按已发布规则查询、绑定方法；删除草稿清理未发布证据并保留已发布证据，规则版本清理同步清理绑定证据。
- `app/src/ecom_crawler/web/manual_api.py`、`web/schemas.py`、`web/app.py`、`web/workbench_api.py`、`app/schemas/openapi.json`：新增 `POST /api/manual-drafts/{draft_id}/trials`（201，`{revision, sample_id, verify_advance?}`）；只读客户端与关闭开关仍拒绝写入，错误映射 `TRIAL_STALE`／`SAMPLE_EXPIRED`／`LEGACY_DRAFT_READ_ONLY`／`VALIDATION_ERROR`。发布 `PUBLISH_BLOCKED` 详情同时返回 `issues`／`blockers`／`warnings`。现有任务规则激活入口接入 `manual_activation_validation`，不新增独立激活 API；`require_file_hash` 对 manual-v1 规则文件使用包校验，商品规则与构建验证路径保持不变；成功激活沿用既有任务规则指针更新与审计。OpenAPI 快照已重新生成。
- `app/tests/test_manual_trials.py`（20 项）与 `app/tests/test_manual_drafts.py`（11 项）：覆盖页内试跑行／单元格／问题／检查、零行与必填全缺失阻断、`next_link` 自然结束与推进记录、首页无下一页单页警告与非法链接、未验证翻页阻断发布、`page_param` 无新增／URL 循环／空页、页数／行数／时间上限、范围外与 HTTP／挑战失败部分结果、跨页重复／冲突计数、规则包校验、证据不写任务且不含整页 HTML、请求校验与访问门禁、翻页复用抓取链路与引擎、发布阻断／仅警告允许／去重与版本说明、证据失效与零行／必填阻断、删除草稿清理未发布证据并保留已发布证据、样本上限警告允许发布、旧 `manual-v0` 候选不可激活、手动候选激活门禁与目标／样本／规则文件变化失效，以及既有草稿 publish 流程在补齐证据后的回归。

| 范围 | 实测结果 |
| --- | --- |
| `manual` 分组 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py manual -q`：112 项通过（schema／plan 35、evaluate 26、drafts 11、samples 20、trials 20） |
| 相关 API 回归 | `... python app/tests/run.py api -k test_web -k test_workbench. -k test_feedback. -k test_proxy_monitor. -k test_preferences. -q`：251 项通过（`test_workbench` 125、`test_web` 75、`test_proxy_monitor` 14、`test_feedback` 7、`test_preferences` 15、proxy 相关 15） |
| 规则与账本回归 | `... python app/tests/run.py rules -q`：174 项通过；`... python app/tests/run.py runtime -k test_store_migrations -q`：12 项通过 |
| 静态检查与快照 | `ruff check app` 通过；`python -m uv run --project app --extra dev --frozen --no-sync python app/tools/export_openapi.py` 已更新 `app/schemas/openapi.json`；`test_openapi_exposes_feedback_contract` 通过 |
| 文档检查 | 文档链接与示例检查通过；`python scripts/export_docs.py` 与 `python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip` 通过（导出 354 个文件） |
| 范围边界 | 未执行真实站点抓取或真实浏览器验证（静态／浏览器路径与翻页请求均以本地替身或单测验证）；T-04 `manual` 运行／通用记录／导出、T-05 生产前端与 8765 走查、T-06 文档收口尚未开始；AC-10 基础任务端到端走查未执行 |
| 后续动作 | 2026-12-29 用户验收 T-03，并确认继续 T-04（manual 运行、通用记录与导出） |

2026-12-29 用户确认验收 T-03，并确认继续 T-04（manual 运行、通用记录与导出）。

### T-04 manual 运行、通用记录与导出

2026-12-29，Windows，Python 3.13；未访问真实站点或真实浏览器、未调用模型。实现落点：

- `runtime/models.py`／`runtime/store_base.py`：`TASK_TYPES` 新增 `manual`；新增 `manual_records` 表（运行、页序号、页地址、请求地址、HTTP 状态、行序号、行键 JSON、值 JSON、问题 JSON、键哈希、输出哈希与 `(task_id, page_index, row_index)` 唯一约束），并纳入内容重置表。
- 新增 `manual/export.py`：从编译计划生成输出列快照（列顺序、字段键／输出列／类型／必填、键字段、格式、编译器版本与文档摘要）；按锁定快照渲染 `records.csv`（UTF-8、输出列名、`csv_safe` 转义、缺失为空单元格）、`records.json`（对象数组、键为输出列名、数字保持数值、缺失为 `null`）与 `task-result.json`（含 `partial_scope`、停止原因／详情／代码与计数）；供运行结束、失败／取消恢复与 Web 导出共用。
- 新增 `runtime/manual_runner.py`：`validate_manual_task_rule` 校验 `manual-v1` 规则文件、任务规则哈希／包哈希与启动时锁定的输出列／字段快照；`build_manual_task` 构建 `manual` 任务快照；`ManualFetchRule` 以既有 worker 抓取工厂提供 `static`／`browser` 引擎、任务代理、限速与重试；`ManualTaskRunner` 复用统一求值器逐页串行抓取与求值，跨页按键与全部输出值去重、同键异值保留并写 `KEY_CONFLICT`、缺键写 `KEY_MISSING`。每页把记录、既有行冲突更新、计数与检查点在单一 SQLite 事务提交（`store.commit_manual_page` 校验租约与任务状态，并替换同页旧行保证重放幂等）。
- 运行停止与恢复：自然结束（`advance_none`、`no_next_link`、`invalid_next_link`、`url_loop`、`no_new_rows`、`empty_page`）以 `NATURAL_END` + `stop_detail_code` 记录；首页零行、范围外推进、抓取失败、挑战／登录、页面过大或类型不符按 `OTHER`／`ACCESS_DENIED` 停止并保留已提交记录；`max_urls`／`max_products`／`max_seconds`／`max_requests` 预算耗尽以 `BUDGET_EXHAUSTED` 停止；暂停在当前请求结束后提交当前页再进入 `PAUSED`，恢复从检查点继续；取消保留已提交页并进入 `CANCELLED`；租约过期由既有 `settle_expired_tasks` 退回 `QUEUED` 后从检查点重放。`publish_stopped_manual_task` 为失败／取消恢复写出通用结果与导出文件。
- `runtime/worker.py`：`manual` 任务与 `manual-v1` 规则在启动校验前分流到 `ManualTaskRunner`，复用浏览器并发槽、限速、租约与资源清理；`_publish_stopped_task` 对 `manual` 任务写出通用结果文件，不写商品 `task_items` 或商品 CSV。
- `web/workbench_views.py`／`web/workbench_api.py`：启动预览识别 `manual-v1` 规则并展示锁定列与浏览器需要；`manual` 任务固定按正式全量运行启动（任务入口、正式限额、`run_scope=full`、`task_type=manual`、锁定输出列快照）；拒绝 `sample_url`／`seed_urls`；规则文件／包哈希与历史规则确认沿用既有门禁。
- `web/tasks_api.py`／`web/task_views.py`：`GET /api/tasks/{task_id}/csv` 对 `manual` 任务按锁定输出列返回记录并支持通用搜索；`GET /api/tasks/{task_id}/download/{csv,json,summary}` 返回通用 CSV／JSON／运行摘要（新增 `json` 类型，商品任务请求 `json` 返回 `DATA_NOT_AVAILABLE`）；`GET /api/tasks/{task_id}/export` 压缩包含 `records.csv`、`records.json`、`task-result.json` 与 `export.json`，部分／取消运行在清单与摘要中标记 `partial_scope` 与停止原因；`manual` 任务列表读模型按 `records`／`pages`／`matched`／`duplicates`／`conflicts` 计数，商品结果有效性路径保持不变。
- 清理：`store.purge_run` 删除该运行的 `manual_records`；`mark_task_components` 在清理结果类组件时删除记录并标记；`cleanup.py` 将 `records.csv`／`records.json` 纳入结果文件分类与组件目标。
- `app/tests/test_manual_runtime.py`（12 项）：覆盖 `next_link` 完整运行与 CSV／JSON／ZIP／数据预览导出、`page_param` 保留查询参数及跨页重复／冲突／缺键与空页自然结束、四种自然结束、范围外／挑战／HTTP 失败／首页零行的部分与失败语义、预算限额、暂停／恢复检查点、租约过期崩溃重放、取消与取消恢复导出、页提交幂等与输出快照锁定、非法规则 `PLAN_ERROR` 停止输出、清理与彻底删除、工作台启动预览／启动／worker 执行／默认导出链路。

| 范围 | 实测结果 |
| --- | --- |
| `manual` 分组 | `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py manual -q`：124 项通过（schema／plan 35、evaluate 26、drafts 11、samples 20、trials 20、runtime 12） |
| 商品规则回归 | `... python app/tests/run.py rules -q`：174 项通过 |
| 运行时回归 | `... python app/tests/run.py runtime -q`：192 项通过（含迁移、租约、控制流、CLI 与执行） |
| 相关 API 回归 | `... python app/tests/run.py api -k test_web -k test_workbench. -k test_feedback. -k test_proxy_monitor. -k test_preferences. -q`：251 项通过；`... api -k test_openapi_exposes_feedback_contract -q`：1 项通过 |
| 静态检查与快照 | `python -m uv run --project app --extra dev --frozen --no-sync ruff check app` 通过；`python app/tools/export_openapi.py` 已更新 `app/schemas/openapi.json`（下载类型新增 `json`） |
| 范围边界 | 未执行真实站点抓取或真实浏览器验证（静态引擎与浏览器选择均以替身或单测验证）；T-05 生产前端／8765 走查、T-06 文档收口与 AC-10 三案例端到端走查尚未开始；本任务不改变商品运行与默认导出列 |
| 后续动作 | 2026-12-29 用户确认验收 T-04；T-05 按用户决定暂不继续 |

2026-12-29 用户确认验收 T-04（`manual` 运行、通用记录与 CSV／JSON 导出）。

### T-05 前端编辑器与 8765 走查

2026-12-29，Windows，Node.js 24；未访问真实站点、未调用模型。实现落点：

- `app/frontend/src/features/manual/`：新增编辑器页面与面板（`ManualEditorPage`、`ManualEditor`、`ManualBlueprint`、`ManualFieldPanel`、`ManualPreview`、`ManualPickMenu`、`ManualSampleBar`、`ManualResultsPanel`、`ManualPublishDialog`、`ManualConflictDialog`、`ManualDraftPanel`、`ManualCollectorSettingsCard`、`ManualRecordsPreview`）及 `manualDocument.ts`、`manualTransforms.ts`、`manualPicker.ts`、`manualUi.ts`；复用 `components/ui` 的 Button、Input、Select、DataTable、SplitPane、Tabs、Dialog 等原语，未新增原生 `<table>`／`<select>`、第二套表格或按钮外观、设计系统或第三方依赖。
- `app/frontend/src/lib/apiManual.ts` 及 `api.ts` 导出：设置、草稿 CRUD、样本、选择器校验、试跑与发布客户端，覆盖功能关闭、旧草稿只读、修订冲突、只读服务与 blocked／warning 响应。
- 路由与入口：`app/router.tsx` 注册 `/tasks/:nodeId/manual/:draftId`，`app/pageTitle.ts` 增加“通用采集”；`WorkbenchTaskRulesTab` 接入草稿面板、手工候选待确认卡片、候选源码查看、候选激活与“返回任务启动”链接；`WorkbenchTaskDetailPage` 支持 `?rule_version=...` 与 `?start=1`（启动弹窗由 URL 状态派生打开，点击链接就地打开且不自动启动）；`CollectionSettingsPage` 的“采集计划”页接入开关。
- 运行结果支持：`TaskDetailPage`、`WorkbenchTaskDataTab` 对 `manual` 任务使用 `ManualRecordsPreview`（按运行锁定输出列显示通用记录，支持搜索与分页）；`RunDownloadActions` 为 manual 提供 CSV／JSON／摘要下载，不提供 JSONL；`task.ts`／`taskResults.ts` 增加 manual 类型标签与结果清理判定。
- 走查中修复：`SplitPane` 主区固定高度下的三栏子项高度约束与字段面板内部滚动；`ManualBlueprint` 蓝图列自身纵向滚动与字段列表最小高度；共享 `components/ui/DropdownMenu.tsx` 菜单按可用高度限高并纵向滚动；`?start=1` 同路由搜索参数变化时就地打开启动弹窗。
- 测试：新增／扩展 `ManualEditorPage.test.tsx`、`ManualDraftPanel.test.tsx`、`ManualCandidateActivation.test.tsx`、`manualDocument.test.ts`、`manualPicker.test.ts`，并补 `WorkbenchTaskDetailPage.test.tsx`、`TaskDetailPage.test.tsx`、`RunDownloadActions.test.tsx`、`SettingsPages.test.tsx`。

| 范围 | 实测结果 |
| --- | --- |
| 前端全量门禁 | `cd app/frontend && npm run verify`：130 个测试文件、906 项测试通过；`eslint`、`tsc --noEmit`、`design:check`（10 处原生 table/select 均在基线内，无新增例外）、`format:check`、`vite build` 通过 |
| 8765 状态矩阵与 1280×800 走查 | 开关关闭／开启与刷新持久化、规则页签入口隐藏与空状态、新建空白草稿、恢复已保存草稿、样本预览与 iframe 点选行／字段、来源替换与追加、处理链非法参数就地标红并阻止保存、`next_link` 未验证阻断、旧结果标记、发布阻断与警告、必填字段部分缺失警告与定位、规则 YAML、发布确认与去重、候选激活深链、返回启动弹窗（不自动启动）、样本失败保留旧样本、修订冲突重载均通过；主区三栏与结果面板滚动区末尾控件可达 |
| 8765 窄屏走查 | 390×844 页内页签正常；样本预览、字段蓝图、当前字段与结果区无页面级横向溢出（实测 `docScrollWidth=375 ≤ docClientWidth=390`），可滚动至页面末尾与试跑控件 |
| 仓库外走查证据 | `workbench/spec-127b-t05-ui-20261229/walkthrough-report.md`、各阶段 `phase*-log.json` 与 43 张 PNG 截图（含状态截图与布局探针）；样本为写入开发账本 `manual_samples/` 的本地合成 fixture，未请求真实站点 |
| 范围边界 | 未访问真实站点、未调用模型；只读服务模式、旧 `manual-v0` 草稿页与冲突“另存为新草稿”等由前端自动化测试覆盖；8765 运行可写开发实例，未切换只读模式。T-06 文档收口与 AC-10 三案例端到端走查尚未开始（AC-10 后续需从空白草稿使用真实公开站点走完并附真实样本／运行证据） |
| 后续动作 | 2026-12-29 用户确认验收 T-05；下一步为 T-06 文档收口与 AC-10 端到端案例走查（需另行确认站点与预算） |

2026-12-29 用户确认验收 T-05（前端编辑器与 8765 走查）。

2026-12-29 用户确认验收 T-06（文档收口与 AC-10 三案例走查），接受 case1 缺价警告由公开 Shopware 询价演示页补充验证；SPEC-127B 转 `verified`。

### T-06 文档与索引收口及 AC-10 三案例端到端走查

2026-12-29，Windows；8765 开发实例与仓库外 dev 账本；未调用模型。真实站点访问经用户授权：由执行者按预算自选公开站点并留档，每案例 ≤20 次页面请求、总计 ≤60 次、单页超时 30 秒；浏览器渲染仅用于失败恢复案例且 ≤2 次渲染页面请求，直连优先、必要时使用本机 `127.0.0.1:7897` 代理。实际页面请求共 37 次（case1 20、case2 9、case3 7、补充真实缺价页 1），未超出总预算。三例任务节点、草稿、候选与运行均通过 8765 产品界面创建与操作，未直接改账本或手写规则 YAML。

实现与文档落点：

- 文档状态收口：`docs/127`、`docs/adr/0049`（Proposed → Accepted，记录实施状态）、`docs/144`、`docs/README.md`、`docs/specs/README.md`、`docs/15-交接.md` 与本页；`docs/23` 的 `manual` 分组说明已与 `app/tests/run.py` 对齐，无需切组；评审用静态原型路径从 `docs/README.md` 更新为生产实现位置并保留移除记录；历史 139／140 提案不作为实现依据的说明保留。
- 证据目录（仓库外）：`workbench/spec-127b-t06-ac10-20261229/`，含 `walkthrough-report.md`、`requests.jsonl`（37 条请求预算台账）、三案例 `case*/steps.jsonl`／`run-log.json`、截图与 `downloads/`，以及补充真实验证 `case1-supplement/`。

三案例与补充真实现场结果：

| 案例 | 任务节点／草稿／候选／运行 | 实测结果 |
| --- | --- | --- |
| 案例一 商品卡片列表（`next_link`） | `n-2bd63d6c1655`／`md-3b5456c8d3ae4ddb`／`2026.12.29-1`／`web-scrapingcourse.com-20261229-014355-9599f5` | 入口 `https://www.scrapingcourse.com/ecommerce/`（US/en，静态演示商店，任务代理 `127.0.0.1:7897`）。从新建空白草稿抓取样本（直连首次 502 失败后经任务代理成功）；行选择器 `ul.products > li.product` 命中 16 行，改为 `ul.products > li.product:not([class*="promotions"])` 排除 3 张 promotions 推广分类卡后命中 13 行；名称／链接／现价三字段来源校验 13/13，现价用 `regex_replace [^0-9.] → 空` 转数字；`next_link` 选择器 `a.next.page-numbers`。页内试跑阻断 `ADVANCE_NOT_VERIFIED`、发布确认禁用；验证翻页请求第 2 页（+11）与第 3 页（+13）共 37 行，停止原因 `page_limit`，仅警告 `ADVANCE_SAMPLE_LIMIT`；发布候选、经深链激活、返回启动、正式运行（`max_urls=1`）采集 13 行，`FINISHED/PARTIAL`、停止原因 `BUDGET_EXHAUSTED`（`max_urls` 1/1）；通用记录预览、CSV（13 行，列 `名称/链接/现价`，现价数值 69.0 等）／JSON（数值类型）／运行摘要下载并核验。**边界**：该页 16 张卡片均有价格，真实数据未出现缺价行，案例一本身未产生 `REQUIRED_FIELD_MISSING` 部分缺价警告。 |
| 案例一缺价警告补充真实验证（非独立案例） | `n-412162043d9f`／`md-89bcf8925c9f41ab`／未发布运行 | 公开 Shopware 询价演示页 `https://sw6plugindemo.bui-demo.com/en/Price-on-request/`（任务国家 DE、语言 en，任务代理 `127.0.0.1:7897`；仅 1 次样本抓取）。行选择器 `.product-box` 命中 5 行；名称／链接／现价来源 5/5，现价对 `Price on request` 使用 `reject_if` 后，试跑 5 行中 3 行缺价，产生 `REQUIRED_FIELD_MISSING` 警告 `missing=3/5`（与 3 条 `TRANSFORM_REJECTED`），无阻断，发布确认框可打开且确认按钮可用、警告写入版本说明。 |
| 案例二 表格行列表（`page_param`） | `n-f7fefc957f09`／`md-39a71cfeb73b44fd`／`2026.12.29-1`／`web-scrapethissite.com-20261229-013643-9db6d5` | 入口 `https://www.scrapethissite.com/pages/forms/`（US/en，真实 `<table>`；直连探测超时后使用任务代理 `127.0.0.1:7897`）。`table.table tr.team` 命中 25 行/页；`page_param` 参数 `page_num`、起始页 1。r2（字段年份/胜场/负场，去重键年份）验证翻页 3 页 75 行，重复 5、键冲突 70、停止原因 `page_limit` 警告 `ADVANCE_SAMPLE_LIMIT`；r3 加入队伍并移至首列、去重键队伍，验证翻页 3 页 75 行、重复 0、键冲突 71、无阻断后发布。深链激活、返回启动、正式运行（`max_urls=2`）采集 2 页 50 行，`FINISHED/PARTIAL`、停止原因 `BUDGET_EXHAUSTED`（`max_urls` 2/2），摘要记录冲突 49；CSV（50 行，列 `队伍/年份/胜场/负场`）／JSON（年份等数值）／摘要／ZIP 下载核验。 |
| 案例三 单页与失败恢复（`advance:none`） | `n-f6da4ce58530`／`md-fe9a9c8f2e214377`／`2026.12.29-1`／`web-atelier-leonie.fr-20261229-014048-c4c9ba` | 入口 `https://atelier-leonie.fr/product-category/tissus/les-tisses-legers/popeline/`（FR/fr，静态，直连）。`li.product` 命中 35 行；字段名称（正则去除标题内联 `€/m`）、链接（URL）、现价。先用错误现价选择器 `.product-price` 校验 0/35，试跑产生 `REQUIRED_FIELD_MISSING` 全 35 行阻断（`passed=false`），发布确认禁用；检查页“定位字段”选中现价后修正为 `.price`，校验 35/35，试跑通过。样本地址改为同域不存在路径触发 `SAMPLE_FETCH_FAILED`（HTTP 404），旧样本保留并标记“旧样本”；恢复原地址后静态重试成功，切换浏览器渲染再次成功（201，约 10.1 秒，记录浏览器页面渲染 1 次），再切回静态完成最终样本；试跑 `advance:none`、`natural_end=true`、`stop_reason=advance_none`。发布、深链激活、返回启动、正式运行（`max_urls=1`）完成 35 行，`FINISHED/COMPLETED`、`NATURAL_END`（`advance_none`）、非部分结果；CSV／JSON／摘要／ZIP 下载核验（标题去除 `€/m`、URL 与价格均保留）。 |

| 范围 | 实测结果 |
| --- | --- |
| 请求预算 | `requests.jsonl` 记录 37 次真实站点页面请求：case1 探测 15 + 应用 5（含 1 次直连样本失败）；case2 探测 2 + 应用 7；case3 探测 1 + 应用 6（含 1 次浏览器渲染页面）；补充缺价页 1。每案例 ≤20、总计 ≤60 均满足；浏览器渲染仅 1 次页面请求（≤2） |
| 导出与结果核验 | 三例均从通用记录预览读取并下载 CSV／JSON／运行摘要／ZIP；CSV UTF-8、列顺序与规则一致、数字 JSON 保持数值、缺失为空；case1 `BUDGET_EXHAUSTED`（`max_urls` 1/1）partial=true、case2 `BUDGET_EXHAUSTED`（`max_urls` 2/2）partial=true、case3 `NATURAL_END`（`advance_none`）partial=false |
| 界面与操作约束 | 三例均从 8765 任务规则页“新建草稿”进入编辑器，样本抓取、选择器校验、字段/来源/处理链、翻页配置、保存、试跑/验证翻页、发布确认、深链激活、返回启动（不自动启动）、启动运行与导出均走真实入口；未离开编辑器配置翻页，无静默保存歧义；发布后激活与启动可定位；未调用模型，未访问真实站点以外的目标 |
| 已知边界与缺口 | case1 真实页面缺价警告缺失，由补充真实验证覆盖（Shopware 演示页 5 张卡中 3 张 `Price on request` 触发部分缺价警告）；主案例一运行仅 1 页 13 行为预算内部分结果（`max_urls=1`），翻页证据由验证翻页覆盖 3 页；case1 直连样本首次失败（502，约 20 秒）后使用任务代理，case2 直连探测超时后使用代理；case1 预览 iframe 中外部字体加载产生 7 条浏览器控制台 CORS 资源错误（沙箱 `origin=null`，不影响页面与数据；应用自身无 page error） |
| 文档门禁 | `python scripts/check_docs_links.py --require-tracked`：342 个文件、3,705 条链接通过；`python scripts/check_examples.py`：通过；`python scripts/export_docs.py` 导出 354 个文件并通过 `--check` 复核；`ruff check app` 通过；`manual` 分组 124 项通过；前端 `npm run verify`（130 文件 906 项）沿用 T-05 同代码通过记录，本轮仅文档变更 |
| 后续动作 | 2026-12-29 用户验收 T-06，接受 case1 缺价警告由公开 Shopware 询价演示页补充验证；SPEC-127B 转 `verified`。真实站点结果只代表 2026-12-29 的页面状态与单次样本走查，不代表全站或长期成功率 |

## 停止条件

- 实现时发现必须改变任务状态机、激活语义或商品结果形状才能接入 manual-v1：停下报告影响面，先更新 ADR 或另立规格，不在本切片扩公共管线。
- 发现 `manual-v1` 的子集必须新增解析器／处理算子才能表达列表行闭环，或需要在正式运行期调用模型／脚本：停下，回到设计确认后再扩范围。
- 样本／试跑必须引入实时浏览器会话或大量新表格／前端组件才能走通代表路径：停下确认，不先写临时绕行实现。
- 旧 `manual-v0` 草稿迁移需要静默重写内容，或旧候选激活需要在任务 `rule_id` 之外另立活跃指针：停下报告。
- 同一失败重复出现两次未定位根因：停下记录复现与受影响入口，不叠加修补。

## 回退

- 关闭 `manual_collector_enabled` 隐藏入口并拒绝草稿／样本／试跑／发布写入；已发布候选、激活指针、通用记录与历史导出保留，可在重新开启后继续查看或按现有规则切换流程回退到商品版本。
- 代码按提交回退 manual 编译／运行、任务类型分支、前端入口与文档；商品路径除分流判断外无行为改动，以既有商品测试复核。新增表保留为空或按清理流程处理，不修改既有商品表结构。
