---
title: 规格索引与并行边界
document_type: spec-index
status: active
updated: 2026-12-21
---

# 规格索引与并行边界

本页是切片级规格的唯一索引，服务于多 agent 并行和交接。它不替代设计文档、ADR 或验收证据：设计文档写“怎么做”，ADR 写“为什么这样定”，spec 写“用户看到什么、怎样算完成、谁可以改哪里、证据在哪”。

## 使用方式

- 新 agent 先读 [`docs/15-交接.md`](../15-交接.md)，再读本页；只认领状态为 `approved` 或 `in-progress` 的 spec。`implemented` 项等待验收，已由对应负责人回报；`verified` 项已收口，见[已完成规格](#已完成规格)。
- 一个 spec 对应一个可验证切片；一个 agent 同一时间只做一个任务。任务边界写在 spec 的“任务与边界”表。
- 只允许修改 spec 声明的路径；共享文件（`docs/15-交接.md`、本页、`docs/README.md`、`AGENTS.md`）只由协调者更新。agent 完成自己的 spec 状态和证据后，把结果回报给协调者。
- 规格、AC、测试或输入变化后，旧证据失效；重新验证前不得把状态写成 `verified`。
- 小修（L0/L1）可以只写轻量任务卡：范围、完成判据、验证命令、证据、阻塞；功能或跨边界改动（L2+）用完整 spec。
- 并行写代码优先用 worktree 隔离；spec 只约束“该改哪里、算完成”，不解决同一文件的合并冲突。

## 状态

| 层 | 状态 | 含义 |
| --- | --- | --- |
| spec | `draft` | 目标和 AC 还在写，未获准实现 |
| spec | `approved` | 用户已确认范围，可以开始实现 |
| spec | `in-progress` | 有 agent 正在做，任务表里有负责人 |
| spec | `implemented` | 实现完成，等待验证或验收 |
| spec | `verified` | AC 有实际证据，用户验收通过 |
| spec | `archived` | 已收口，不再修改；历史证据保留 |
| task | `PLANNED` / `IN_PROGRESS` / `IMPLEMENTED` / `VERIFIED` / `BLOCKED` / `FAILED` | 任务状态；不能从任务状态推导 spec 状态 |

## 工作台反馈进度

[P1 派发与验收](../137-工作台采集进度与操作反馈改进计划.md)已记录 A 至 E 的验收结论。[SPEC-161](SPEC-161.md#验证记录)与 [SPEC-162](SPEC-162.md#验证记录)均已验收；当前没有待认领项。

## 规则引擎后续工作

[规则引擎修复与实用能力排期](../19-采集规则与任务运行时.md#规则引擎修复顺序)维护后续顺序。

## 已确认待实现规格

仅列 `approved`：范围已由项目方确认，等待认领或排在当前切片之后。

| 规格 | 标题 | 状态 | 设计文档 | 说明 |
| --- | --- | --- | --- | --- |
| 暂无 | — | — | — | — |

## 活跃规格

仅列 `in-progress` 与 `implemented`（待验收）的规格。

| 规格 | 标题 | 状态 | 负责人 | 设计文档 | 允许修改 | 下一动作 | 证据 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [SPEC-174](SPEC-174.md) | JSON-LD 商品主体与报价绑定 | implemented | Codex | [规则运行时](../19-采集规则与任务运行时.md) | 见任务与边界 | 规则和运行时本地回归已复跑，待真实站点验收 | [验证记录](SPEC-174.md#验证记录) |
| [SPEC-169](SPEC-169.md) | GitHub Actions 改为按需运行 | implemented | Codex | [测试策略](../23-测试策略.md#ci-与失败政策) | 见任务与边界 | 本地验证已完成，待按推送 SHA 核对远端触发记录 | [验证记录](SPEC-169.md#验证记录) |
| [SPEC-158](SPEC-158.md) | P0 采集执行与写入基线测量 | implemented | OpenCode | [136](../136-生产性能改进计划.md) | 见任务与边界 | 7 场景自检通过，`pause100` 距验收要求尚缺两轮 | [执行记录](SPEC-158.md#验证记录) |
| [SPEC-157](SPEC-157.md) | 生产性能计划与开发经验整理 | implemented | Codex | [性能计划](../136-生产性能改进计划.md) | 见任务与边界 | 四条入口已验证，文档待验收 | [执行记录](SPEC-157.md#验证记录) |
| [SPEC-156](SPEC-156.md) | 可写 Web 服务的 SQLite WAL 连接生命周期 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 5 项新回归和全量通过，待验收 | [执行记录](SPEC-156.md#验证记录) |
| [SPEC-155](SPEC-155.md) | Web、构建与运行配置的账本夹具提速 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 构建和运行配置采用新夹具，Web 保留原状，待验收 | [执行记录](SPEC-155.md#验证记录) |
| [SPEC-154](SPEC-154.md) | 生产账本连接生命周期对照 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 串行与并发对照、备份和强杀恢复通过，待验收 | [执行记录](SPEC-154.md#验证记录) |
| [SPEC-153](SPEC-153.md) | 日常开发和 CI 统一使用 Python 3.13 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 单版本配置与定向检查完成，待验收 | [执行记录](SPEC-153.md#验证记录) |
| [SPEC-152](SPEC-152.md) | 工作台 API 测试的账本初始化与连接开销 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 108 项通过，已核对隔离和异常回收，待验收 | [执行记录](SPEC-152.md#验证记录) |
| [SPEC-151](SPEC-151.md) | 后端分片耗时表复测与取舍 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 三轮对照后采用新表，待验收 | [执行记录](SPEC-151.md#验证记录) |
| [SPEC-150](SPEC-150.md) | 后端 CI 并行准备 Chromium | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 16 组失败与顺序模拟、app #384 通过，待验收 | [执行记录](SPEC-150.md#验证记录) |
| [SPEC-149](SPEC-149.md) | 适配器超时、构建预算和租约测试提速 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 定向 114 项与两项反向验证完成，待验收 | [执行记录](SPEC-149.md#验证记录) |
| [SPEC-148](SPEC-148.md) | 应用 CI 按变更分流与跨目录输入覆盖 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 分流回归与汇总状态组合通过，待验收 | [执行记录](SPEC-148.md#验证记录) |
| [SPEC-147](SPEC-147.md) | 测试反馈成本与性能优化治理 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 项目与三个 skill 已更新，待验收 | [执行记录](SPEC-147.md#验证记录) |
| [SPEC-146](SPEC-146.md) | 无状态路由对照与 Web 测试初始化优化 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | Web 70 项串行和并行通过，待验收 | [执行记录](SPEC-146.md#验证记录) |
| [SPEC-144](SPEC-144.md) | 降低单次 FastAPI 应用创建耗时 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 两版 Python 契约一致，后端 1,218 项通过，待验收 | [执行记录](SPEC-144.md#验证记录) |
| [SPEC-143](SPEC-143.md) | 浏览器测试按需探测与列表交互等待优化 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 浏览器 26 项、后端 1,213 项通过，待验收 | [执行记录](SPEC-143.md#验证记录) |
| [SPEC-142](SPEC-142.md) | SQLite 账本初始化单事务与工作台测试提速 | implemented | Codex | [ADR 0003](../adr/0003-任务运行时与并行模型.md) | 见任务与边界 | 回滚、兼容性与后端 1,213 项通过，待验收 | [执行记录](SPEC-142.md#验证记录) |
| [SPEC-141](SPEC-141.md) | 后端分片缺失耗时估算与配平实测 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 1,209 项三轮对照通过，待验收 | [执行记录](SPEC-141.md#验证记录) |
| [SPEC-140](SPEC-140.md) | 本地 fork 测试夹具完整读取请求体 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 分段请求及串行 1,204 项通过，待验收 | [执行记录](SPEC-140.md#验证记录) |
| [SPEC-139](SPEC-139.md) | 后端分组和筛选结果按需并行 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 工作台 108 项和并行全量 1,204 项通过，待验收 | [执行记录](SPEC-139.md#验证记录) |
| [SPEC-138](SPEC-138.md) | 后端分片成本复核与测试等待优化 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 代理夹具通过，分片已回算，保留原权重，待验收 | [执行记录](SPEC-138.md#验证记录) |
| [SPEC-137](SPEC-137.md) | 工作台测试拆分与夹具精简 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 71 项页面场景、108 项后端模块回归通过，待验收 | [执行记录](SPEC-137.md#验证记录) |
| [SPEC-136](SPEC-136.md) | 测试反馈提速与构建技能扫描优化 | implemented | Codex | [23](../23-测试策略.md) | 见任务与边界 | 首批本地回归通过，待验收。全量提速待复测 | [执行记录](SPEC-136.md#回退与证据) |
| [SPEC-130](SPEC-130.md) | 监视模块（占用与运行开销） | implemented | OpenCode | [130](../130-监视模块设计.md) | 按本 spec 任务表；待项目方验收 | 监视后端抽离至 `web/monitor.py`、前端三页签组件拆分与口径／失败态收口完成（2026-12-16）；待项目方验收 | 后端 `test_monitor` 17 项、`test_web` 68 项、`test_feedback` 7 项、`runtime` 孤儿 4 项与 ruff 通过（`api` 全组仅既有订阅夹具时间失败）；前端 verify 117 文件 778 项；8765 三页签几何 PASS 与清理预览走查，证据在仓库外 `workbench/monitor-20261216/` |
| [SPEC-127](SPEC-127.md) | 通用人工采集 P0：字段蓝图、草稿试跑与候选版本 | in-progress | OpenCode | [127](../127-人工采集规则编辑器设计.md) | 按本 spec 任务表；v2 原型已验收（2026-12-09） | T-01、T-02 已实现（schema 校验 + 草稿存储/API/发布）；下一步 T-03 试跑生产实现，T-04/T-05 后续 | `test_manual_schema` 18 项、`test_manual_drafts` 10 项、后端 `api` 451 项、ruff 通过，OpenAPI 快照已更新；探针结论见 `experiments/manual-engine-probes/` |
| [SPEC-126](SPEC-126.md) | 构建 Agent 集中控制 | implemented | OpenCode | [126](../126-构建Agent集中控制设计.md) | 按本 spec 任务表；待项目方验收 | 行内暂停／继续／取消、批量控制、`/api/builds/bulk/control` 与页眉构建胶囊已完成 | 后端 `build` 200 项（含 3 项新增）、ruff；前端 110 文件 711 项、verify；8765 走查待补 |
| [SPEC-125](SPEC-125.md) | 构建记录列表与批量删除 | implemented | OpenCode | [125](../125-构建记录列表与批量删除设计.md) | 按本 spec 任务表；待项目方验收 | 选择列、批量条中的删除、预检与批量删除、`data_cleanups` 审计已完成；与 SPEC-126 共用选择列 | 后端 `api` 442 项、删除专项 11 项、ruff／OpenAPI；前端删除相关 8 项、verify；8765 预检与临时 8898 删除 |
| [SPEC-123](SPEC-123.md) | 规则版本删除与批量删除 | implemented | OpenCode | [123](../123-规则版本删除与批量管理设计.md) | 按本 spec 任务表；待项目方验收 | 单版本删除、表格／卡片多选、批量预检与清理、可选关联运行彻底删除、子版本血缘降为警告已完成 | 后端 `api` 278 项、ruff／OpenAPI；前端 93 文件 620 项、lint／typecheck／design:check／format:check／build；8765 `n-ff444e03c9a6` 1280／390 走查 |
| [SPEC-122](SPEC-122.md) | 页眉状态按空间收纳 | implemented | OpenCode | [122](../122-页眉状态按空间收纳设计.md) | 按本 spec 任务表；待项目方验收 | 动态收纳、更多菜单、移除面包屑、39 宽度走查已完成 | 前端 93 文件 618 项、verify；8765 320–1600 走查 |
| [SPEC-121](SPEC-121.md) | 工作台任务树 A 稿落地 | implemented | OpenCode | [121](../121-工作台任务树A稿落地设计.md) | 按本 spec 任务表；待项目方验收 | 状态优先行、标准／紧凑视图、目录聚合、右键分组和 320px 默认宽度已完成 | 前端 91 文件 601 项、lint／typecheck／design:check／format／build；8765 1440／390／320 走查；证据在仓库外 `workbench/tree-a-20261206/` |
| [SPEC-116F](SPEC-116F.md) | 工作台首屏与大任务树加载 | implemented | Codex | [116](../116-实时状态刷新与轮询分层设计.md) | 本地实现与自验完成 | 实际并发写入下的加载与刷新延迟待测 | 前端 608、后端 `api` 273、`runtime` 131、Chromium、8765 和同账本对照 |
| [SPEC-116E](SPEC-116E.md) | 工作台按可见任务更新进度 | implemented | Codex | [116](../116-实时状态刷新与轮询分层设计.md) | 本地实现与自验完成 | 树加载随后由 SPEC-116F 优化 | 前端 608、后端 `api` 272、Chromium、8765 和 300 节点复测 |
| [SPEC-116D](SPEC-116D.md) | 工作台批量读模型与规模复测 | implemented | Codex | [116](../116-实时状态刷新与轮询分层设计.md) | 本地实现与自验完成 | 数百节点优先限制可见读范围 | 后端 `api` 272、`runtime` 131、Chromium、8765 和 60／300 节点对照 |
| [SPEC-116C](SPEC-116C.md) | 工作台状态与数据刷新一致性 | implemented | Codex | [116](../116-实时状态刷新与轮询分层设计.md) | 本地实现与自验完成 | 工作台级 SSE 按需复评 | 前端 606、后端 `api` 270、`build` 197、Chromium 外部启动和 8765 走查 |
| [SPEC-112](SPEC-112.md) | CSV 预览搜索与 URL 采集核查 | implemented | OpenCode | [112](../112-CSV预览搜索与URL采集核查设计.md) | 按 spec 任务表；待项目方验收 | 后端 `api` 251 项、前端 513 项（2 worker）、8765 `web-5cc7728f2978` 搜索／URL 核查／390 走查 | 仓库外 `workbench/spec-112-csv-search-20261205/` |
| [SPEC-BUILD-TOOLS](SPEC-BUILD-TOOLS.md) | 构建工作区 probe 工具与时间线即时高亮 | implemented | OpenCode | [108](../108-构建工作区常用动作与时间线即时高亮设计.md) | 按 spec 任务表 | 已合入主工作区；真实构建 `build-15f4fec19f1f` 通过，待 8765 验收 | 后端 `build` 168 项、前端 502 项、真实构建 437 秒、本机 HTTP fixture 和组件测试 |
| [SPEC-109](SPEC-109.md) | 站点地图压缩与浏览器文档读取加固 | implemented | OpenCode | [109](../109-站点地图压缩与浏览器文档读取加固设计.md) | 按 spec 任务表 | 已实现；待项目方验收 | 后端 `all` 835 项、`runtime` 131 项、`browser` 26 项、前端 503 项、`ruff`；新增截断／超大 gzip 和 browser 文档 request 用例 |
| [SPEC-110](SPEC-110.md) | 构建工作区站点地图探测工具 | implemented | OpenCode | [110](../110-构建工作区站点地图探测工具设计.md) | 按 spec 任务表 | 已实现；待项目方验收 | 后端 `all` 838 项、`build` 171 项、前端 503 项、`ruff`；Modellbahn gzip 子图 28,070 loc、pattern 16,170 匹配 |
| [SPEC-97](SPEC-97.md) | 构建运行时基线与缺包信号 | implemented | OpenCode | [20](../20-构建环境与依赖基线.md)、[96](../96-Agent活动效率与引擎能力卡设计.md) | 按 spec 任务表 | 待用户验收；构建 Python 接线、`runtime.json`、缺包信号已完成 | 后端 `build` 148 项、临时工作区重入验证；真实构建待补 |
| [SPEC-98](SPEC-98.md) | Agent 时间线视觉证据与累计耗时 | implemented | OpenCode | [98](../98-Agent时间线视觉证据与累计耗时设计.md) | 按 spec 任务表 | 视觉证据“对话卡片下方 + 默认展开”已验收（2026-12-04）；其余 AC 待整体验收 | 后端 `build` 150 项、`api` 226 项、前端 503 项、8765 `build-6da867b17452` 走查 |
| [SPEC-102](SPEC-102.md) | Electron 核心壳与环境自检 | implemented | OpenCode | [102](../102-Electron核心打包与环境部署设计.md) | 按 spec 任务表 | 待用户验收；P1 便携版壳、环境检查、runtime／browser 部署脚本和 sidecar 启动链已完成 | 桌面 5 项单测、3 项 Electron E2E、打包版与真实 runtime／browser 安装冒烟 |
| [SPEC-104](SPEC-104.md) | Electron 环境扩展：技能同步、OpenCode 引导与数据导入 | implemented | OpenCode | [102](../102-Electron核心打包与环境部署设计.md) | 按 spec 任务表 | 待用户验收；技能同步、OpenCode 引导和已有数据目录确认已完成 | 技能归档 SHA256、47 个 SKILL.md、错误哈希回滚、数据目录 3 项单测、桌面 10 项测试和 4 项 E2E；技能目录保留 LICENSE |
| [SPEC-105](SPEC-105.md) | Electron 应用图标与未签名 NSIS 安装包 | implemented | OpenCode | [102](../102-Electron核心打包与环境部署设计.md) | 按 spec 任务表 | 待用户验收；蜘蛛图标、窗口图标和未签名 NSIS 已完成；本机安装、静默安装和卸载实测（17:06 构建），18:05 重建版未复测安装链 | 图标 16–256、exe 250,842,112 字节、安装器 123,602,564 字节、10 项单测、4 项 E2E |
| [SPEC-106](SPEC-106.md) | Electron 依赖扫描与位置选择 | implemented | OpenCode | [105](../105-依赖扫描与位置选择设计.md) | 按 spec 任务表 | 本轮桌面单测 15 项、浏览器配置 9 项和源码版 E2E 3 项通过；托管启动、技能同步和打包版 E2E 待补 | [证据](SPEC-106.md#证据) |
| [SPEC-83](SPEC-83.md) | Agent 对话时间线与输入提示词 | implemented | OpenCode | [83](../83-Agent对话时间线与输入提示词设计.md) | 按 spec 任务表 | 待用户验收；提示词、ANSI 清理、全部展开、Streamdown、继续先 202、当前轮计时和经典/新版切换已实现 | `workbench/agent-conversation-20261202/` |
| [SPEC-HARNESS-01](SPEC-HARNESS-01.md) | Harness 中立层 P0：descriptor、capabilities 与会话链接 | implemented | OpenCode | [ADR 0037](../adr/0037-构建Harness中立层与CLI接入.md) | 按 spec 任务表 | 待用户验收；OpenCode 仍为默认，pi／CLI 未接入 | `workbench/harness-p0-20261202/` |
| [SPEC-81](SPEC-81.md) | 规则源码与空采集任务模板可见 | implemented | OpenCode | [80](../80-任务即规则与运行工作流重设计.md) | 按 spec 任务表 | 待用户验收；当前／候选规则源码、空模板和 CodeViewer 复用已实现；查看器内核已由 SPEC-82 替换 | `workbench/spec-81-rule-source-20261201/` |
| [SPEC-65E](SPEC-65E.md) | 结果有效性与默认导出白名单 | implemented | OpenCode | [55](../55-数据清理与规则变更设计.md) | 按 spec 任务表 | 待用户验收；T-01～T-04 已实现 | `workbench/spec-65e-result-validity-20261129/` |
| [SPEC-69](SPEC-69.md) | 构建期资源直读与出口选择 | implemented | OpenCode | [69](../69-构建期资源直读与出口选择设计.md) | 按 spec 任务表 | 待用户验收；T3 真实出口验证待授权 | `workbench/spec-69-egress-20261130/` |
| [SPEC-71](SPEC-71.md) | 运行详情信息架构重组 | implemented | OpenCode | [71](../71-详情页信息架构重设计.md) | 按 spec 任务表；已实现待用户验收 | 待用户验收；规则版本入口已在运行页内打开抽屉 | 前端 353 项、lint／typecheck／format／build；8765 只读走查 `web-882df4d8a213`；证据见 spec 变更记录（仓库外 `workbench/spec-71-run-detail-20261130/`） |
| [SPEC-BRAND-QUALITY](SPEC-BRAND-QUALITY.md) | 品牌值质量检查 | implemented | OpenCode | [02](../02-数据标准与导出.md) | 按 spec 任务表；待真实入口验证 | AC-04 真实 8765 质量视图走查待补 | 后端定向 7 项、前端全量 288 项与 lint／typecheck／format／build 通过；见 spec 验证记录 |

## 已完成规格

列 `verified` 规格和验收日期；证据明细保留在 spec 和仓库外证据库。

| 规格 | 标题 | 状态 | 验收日期 | 设计文档 | 证据 |
| --- | --- | --- | --- | --- | --- |
| [SPEC-179](SPEC-179.md) | 构建与运行的目标市场与语言快照 | verified | 2026-12-21 | [33](../33-用户工作流与前端信息架构.md) | 有效目标解析、构建目标快照冻结、启动／激活／复跑市场币种语言校验、运行结果与 `language_check` 快照一致；基线定向复现后全部通过；`api` 539 项、`build` 234 项、`runtime` 184 项、前端 verify 125 文件 874 项、ruff、文档与 8765 走查通过；项目方验收通过。见[验证记录](SPEC-179.md#验证记录) |
| [SPEC-171](SPEC-171.md) | P2 从浏览器启动到首件入账的耗时拆分 | verified | 2026-12-21 | [136](../136-生产性能改进计划.md) | 八组首件耗时对照复核通过，静态探测保留为后续候选。见[验证记录](SPEC-171.md#验证记录) |
| [SPEC-170](SPEC-170.md) | P2 单次 Chromium 启动就绪探测 | verified | 2026-12-21 | [136](../136-生产性能改进计划.md) | 七组对照及两条故障记录复核通过，保留生产探测。见[验证记录](SPEC-170.md#验证记录) |
| [SPEC-168](SPEC-168.md) | P2 浏览器复用收益归因与隔离复核 | verified | 2026-12-21 | [136](../136-生产性能改进计划.md) | 25 轮收益对照及两条缓存和回收探针复核通过。见[验证记录](SPEC-168.md#验证记录) |
| [SPEC-167](SPEC-167.md) | P2 异步浏览器 actor 复用与隔离回收 | verified | 2026-12-21 | [136](../136-生产性能改进计划.md) | 6 轮原实验与 SPEC-168 隔离补证复核通过，结果限于顺序原型。见[验证记录](SPEC-167.md#验证记录) |
| [SPEC-166](SPEC-166.md) | P2 浏览器冷启动与退出成本拆分 | verified | 2026-12-21 | [136](../136-生产性能改进计划.md) | 两批 25 轮复核通过，保留阶段耗时和候选收益的单机边界。见[验证记录](SPEC-166.md#验证记录) |
| [SPEC-165](SPEC-165.md) | P2 可判定完成页面的等待对照 | verified | 2026-12-21 | [136](../136-生产性能改进计划.md) | 原始 55 轮复核通过，保留固定默认并记录完成标志反例。见[验证记录](SPEC-165.md#验证记录) |
| [SPEC-164](SPEC-164.md) | P2 浏览器列表固定等待对照 | verified | 2026-12-21 | [136](../136-生产性能改进计划.md) | 原始 26 轮复核通过，分批追加漏采，拒绝候选。见[验证记录](SPEC-164.md#验证记录) |
| [SPEC-159](SPEC-159.md) | 工作台采集进度与操作反馈派发准备 | verified | 2026-12-21 | [137](../137-工作台采集进度与操作反馈改进计划.md) | A–E 派发边界、入口和验收方法复核通过，前端 874 项和文档检查通过。见[验证记录](SPEC-159.md#验证记录) |
| [SPEC-145](SPEC-145.md) | 代理健康检查测试隔离连接等待 | verified | 2026-12-21 | [23](../23-测试策略.md) | 定向 34 项、Ruff 和文档检查通过。见[验证记录](SPEC-145.md#验证记录) |
| [SPEC-177](SPEC-177.md) | 首次接入自动采集沿用任务限额与浏览器许可 | verified | 2026-12-21 | [93](../93-接入构建可见浏览器协助设计.md) | 本地验收通过。自动采集沿用限额与有头许可，补齐请求的完整运行限额快照。定向用例先失败后通过，构建 234 项通过。见[验证记录](SPEC-177.md#验证记录) |
| [SPEC-178](SPEC-178.md) | 任务默认导出遵守当前数据契约 | verified | 2026-12-21 | [117](../117-任务即规则与任务数据简化设计.md) | 本地验收通过。默认导出与任务当前数据同源。回归覆盖树菜单，Chromium 三个视口核对页头／数据页签、ZIP 来源运行、警告与 CSV。见[验证记录](SPEC-178.md#验证记录) |
| [SPEC-173](SPEC-173.md) | 有下一页的重复商品页继续发现 | verified | 2026-12-21 | [分页策略](../22-网址发现与分页策略.md) | 本地验收通过。HTML 和 JSON 的显式分页跨过重复及过滤页，核对请求顺序、唯一商品集合和停止原因。运行时 184 项、发现投影 5 项通过。见[验证记录](SPEC-173.md#验证记录) |
| [SPEC-175](SPEC-175.md) | 单页商品规则试跑与字段诊断 | verified | 2026-12-21 | [规则运行时](../19-采集规则与任务运行时.md) | 本地验收通过。离线单页 CLI 核对诊断、HTML／gzip、只读边界和取值预览。CLI 定向 5 项、规则组 149 项通过。见[验证记录](SPEC-175.md#验证记录) |
| [SPEC-176](SPEC-176.md) | 工作台使用任务归档试跑商品规则 | verified | 2026-12-21 | [规则运行时](../19-采集规则与任务运行时.md) | 归档归属及规则版本核对、字段取值与离线报告一致；API 527 项、前端 521 项、三个视口的合成归档浏览器验证通过，项目方确认提交。见[验证记录](SPEC-176.md#验证记录) |
| [SPEC-172](SPEC-172.md) | 任务规则修复、激活与复跑闭环 | verified | 2026-12-21 | [117](../117-任务即规则与任务数据简化设计.md) | 任务规则激活事务推进关联反馈、复跑绑定原任务当前规则并保留定向／样本范围、采用校验任务当前规则、候选继续修复按构建回归基线激活并保留反馈；后端 `api` 521 项、`build` 224 项、前端 verify 125 文件 865 项、ruff、文档与 8765 复核通过；项目方验收通过 |
| [SPEC-162](SPEC-162.md) | Worker 完成线程先回收再领取 | verified | 2026-12-20 | [137](../137-工作台采集进度与操作反馈改进计划.md) | 回收移到容量与领取前；单槽位完成→领取中位 1002.8→507.9 毫秒，完成→首件提交 1294.3→778.7 毫秒；新确定性回归修复前失败修复后通过，`runtime` 169 项、`ruff`、8765 重启健康与只读页面通过 |
| [SPEC-163](SPEC-163.md) | P1 持续采集进度与 CPU | verified | 2026-12-21 | [137](../137-工作台采集进度与操作反馈改进计划.md) | 原始样本复算 225 件／档，P95 973.8／2365.9 毫秒，取消与导出一致。见[验证记录](SPEC-163.md#验证记录) |
| [SPEC-160](SPEC-160.md) | 工作台操作与进度复核返工 | verified | 2026-12-21 | [137](../137-工作台采集进度与操作反馈改进计划.md) | 复核八项浏览器场景、三种视口、六项性能场景与当前回归。见[验证记录](SPEC-160.md#验证记录) |
| [SPEC-161](SPEC-161.md) | P1 托管长任务性能与交接补证 | verified | 2026-12-20 | [137](../137-工作台采集进度与操作反馈改进计划.md) | 2000 件双任务、10 rps 四轮交错、每状态 20 次暂停/恢复；前台点击反馈/回执/暂停/继续/选中进度/其他进度目标通过，隐藏零请求，吞吐 9.2–9.5 件/秒、SQLite busy 0，暂停检查点、取消与自然完成集合和导出一致；单槽位交接定位 1002.8 毫秒两段构成；未改生产代码 |
| [SPEC-159A](SPEC-159A.md) | P1-A 操作回执与失败反馈 | verified | 2026-12-20 | [137](../137-工作台采集进度与操作反馈改进计划.md) | [验证记录](SPEC-159A.md#验证记录)。操作回执与状态核对，后续乱序与 504 处理见 [160](SPEC-160.md) |
| [SPEC-159B](SPEC-159B.md) | P1-B 工作台共享采集进度 | verified | 2026-12-20 | [137](../137-工作台采集进度与操作反馈改进计划.md) | [验证记录](SPEC-159B.md#验证记录)。统一树、最近运行和摘要的进度，后续复核见 [160](SPEC-160.md) |
| [SPEC-159C](SPEC-159C.md) | P1-C 分层刷新与延迟复测 | verified | 2026-12-20 | [137](../137-工作台采集进度与操作反馈改进计划.md) | [验证记录](SPEC-159C.md#验证记录)。分层轮询，控制操作和持续采集数据见 [161](SPEC-161.md) 与 [163](SPEC-163.md) |
| [SPEC-159D](SPEC-159D.md) | P1-D 托管 Worker 领取等待评估 | verified | 2026-12-20 | [137](../137-工作台采集进度与操作反馈改进计划.md) | [验证记录](SPEC-159D.md#验证记录)。暂缓提交后唤醒，单槽位交接改进见 [162](SPEC-162.md) |
| [SPEC-159E](SPEC-159E.md) | P1-E 共享 SSE 采用条件与对照 | verified | 2026-12-20 | [137](../137-工作台采集进度与操作反馈改进计划.md) | [验证记录](SPEC-159E.md#验证记录)。暂缓工作台级 SSE，多页重复开销或时延需求变化时复核 |
| [SPEC-134](SPEC-134.md) | Webshare 离线实例恢复与配置目标保护 | verified | 2026-12-17 | [132](../132-代理健康检查与mihomo启动设计.md) | 后端 `api -k proxy` 156 项与 `ruff` 通过；8765 实际启动 `mihomo/webshare` 后 `17406` 返回 204／200，暂停运行恢复为 `RUNNING` 并持续成功；证据见 spec 验证记录 |
| [SPEC-133](SPEC-133.md) | 运行分析控制面板按 web-chart-design 参考稿还原 | verified | 2026-12-16 | [59](../59-任务运行分析Tab设计.md) | 前端 `npm run verify` 全门通过（118 文件 792 项、lint／typecheck／design:check／format:check／build）；8765 实际入口整次运行/分图/弹层/桶宽/滚轮/框选/暗色/抽屉走查与几何 1280×900、390×844、320×800 PASS（overflow=-15px），控制台 0 错误；证据在仓库外 `workbench/run-analysis-webchart-20261216/` |
| [SPEC-132](SPEC-132.md) | 代理健康检查与 mihomo 启动 | verified | 2026-12-16 | [132](../132-代理健康检查与mihomo启动设计.md) | 后端 `test_proxy_health` 13 项、`test_run_config` 23 项、`runtime` 134 项、`ruff`、OpenAPI 快照；前端定向 40 项、全量 780 项通过（4 项并行 TaskDetailPage 失败）；8765 真实启动 `spider_lb_ch`（17211 出口 204）与暂停任务 409 弹窗；临时 8899 预览启动复验；几何 PASS；证据在仓库外 `workbench/proxy-health-20261216/` |
| [SPEC-129](SPEC-129.md) | 运行日志代理出口字段 | verified | 2026-12-09 | [88](../88-运行日志请求结果与阅读交互设计.md)、[64](../64-请求日志与任务明细收敛设计.md)、[59](../59-任务运行分析Tab设计.md) | 后端定向 39 项、`ruff`、前端 verify 113 文件 755 项通过；8765 走查两处日志列（旧记录未知） |
| [SPEC-131](SPEC-131.md) | 运行分析主图参考稿式重做（A 稿落地） | verified | 2026-12-09 | [59](../59-任务运行分析Tab设计.md) | 前端定向 35 项、lint/typecheck/design:check/format:check 通过；5175 与 8765 走查轴对应/分图/滑条/滚轮/跨天标签/日期区间；构建通过（主包 459.85 kB）；全量 770 项中 1 项并行 monitor 稿失败与本任务无关 |
| [SPEC-128](SPEC-128.md) | 编解码工作台（面板内原生页面） | verified | 2026-12-09 | [128](../128-编解码工作台设计.md) | 前端 113 文件 751 项（2 workers）、codec 32 项、页眉主题与动效 4 项、lint／typecheck／design:check／format／build 通过；8765 走查自动识别／Base64／哈希／错误态／全局主题／说明弹窗／HTML 预览页签与大尺寸放大弹窗，几何 PASS、控制台 0 错误 |
| [SPEC-124](SPEC-124.md) | 代理监控与出口控制 | verified | 2026-12-08 | [124](../124-代理监控与出口控制设计.md) | 见 spec 验证记录与视觉验收记录（2026-12-07～2026-12-08 代理页重构、请求日志、批量选择与面板；1280／390／320 视觉验收 PASS） |
| [SPEC-118](SPEC-118.md) | 全局命令面板 | verified | 2026-12-06 | [118](../118-命令面板设计.md) | 前端 90 文件 582 项、lint／typecheck／format／build；8765 1280／390／320 与临时 8896 退出登录走查；证据在仓库外 `workbench/command-palette-20261205/` |
| [SPEC-119](SPEC-119.md) | 规则版本页签与版本切换 | verified | 2026-12-06 | [119](../119-规则版本选择与任务数据维护设计.md) | 后端 `api` 267 项、ruff／OpenAPI；前端 90 文件 584 项、lint／typecheck／format／build；8765 `n-ff444e03c9a6` 1280／390 走查 |
| [SPEC-119B](SPEC-119B.md) | 按历史规则启动与任务详情数据维护 | verified | 2026-12-06 | [119](../119-规则版本选择与任务数据维护设计.md) | 后端 `api` 268 项、ruff／OpenAPI；前端 90 文件 582 项、lint／typecheck／format／design:check／build；8765 版本行启动预览、数据维护与 390／320 走查 |
| [SPEC-120](SPEC-120.md) | 前端开发契约与原生控件门禁 | verified | 2026-12-06 | [120](../120-前端开发契约.md) | `design:check` 13 个原生控件在 10 个文件内通过；临时 `<table>` 探针按预期失败；1280 表头 40px／14px 实测；390／320 无页面级横向溢出 |
| [SPEC-117A](SPEC-117A.md) | 任务规则用户层简化 | verified | 2026-12-05 | [117](../117-任务即规则与任务数据简化设计.md) | 后端 `api` 264、`build` 196、`runtime` 131、前端 549、ruff／OpenAPI；8765 规则抽屉与 390 走查 |
| [SPEC-117B](SPEC-117B.md) | 任务数据归属与当前数据集 | verified | 2026-12-05 | [117](../117-任务即规则与任务数据简化设计.md) | 后端 `api` 264、`build` 196、`runtime` 131、前端 549、ruff／OpenAPI；8765 `web-5cc7728f2978` 6,518 条数据走查 |
| [SPEC-116B](SPEC-116B.md) | 实时状态刷新与轮询分层（切片二） | verified | 2026-12-05 | [116](../116-实时状态刷新与轮询分层设计.md) | 后端 `api` 257、`build` 196、前端 546、8765 工作台与任务详情 |
| [SPEC-116](SPEC-116.md) | 实时状态刷新与轮询分层（切片一） | verified | 2026-12-05 | [116](../116-实时状态刷新与轮询分层设计.md) | 前端 87 文件 541 项、lint／typecheck／format／build；8765 终态、视觉证据和 390 走查；空闲 12 秒抓包 |
| [SPEC-108](SPEC-108.md) | 运行日志与启动诊断 | verified | 2026-12-04 | [107](../107-运行日志与启动诊断设计.md) | 后端 `all` 823 项、`api` 246 项、`build` 153 项、前端 501 项、8765 与临时启动失败演练 |
| [SPEC-111](SPEC-111.md) | 构建期 stealth 站点地图探测 | verified | 2026-12-04 | [111](../111-构建期stealth站点地图探测设计.md) | 后端 `all` 841 项、`build` 174 项、前端 503 项、`ruff`；本地 Scrapling 和真实 Edge + 代理复核 |
| [SPEC-99](SPEC-99.md) | Agent 时间线专注模式 | verified | 2026-12-04 | [99](../99-Agent时间线专注模式设计.md) | 前端 476 项、8765 1280／390 与任务详情走查 |
| [SPEC-100](SPEC-100.md) | Agent 时间线输入指令折叠与中文回复 | verified | 2026-12-04 | [100](../100-Agent时间线输入指令折叠与中文回复设计.md) | 后端 `build` 151 项、前端 476 项、8765 指令卡走查 |
| [SPEC-101](SPEC-101.md) | Agent 时间线代码块分级与语法高亮 | verified | 2026-12-04 | [101](../101-Agent时间线代码块分级与语法高亮设计.md) | 前端 483 项、8765 `build-6da867b17452` 与受控围栏走查 |
| [SPEC-103](SPEC-103.md) | Agent 时间线工具调用摘要与详细等级 | verified | 2026-12-04 | [103](../103-Agent时间线工具调用摘要与详细等级设计.md) | 前端 494 项、8765 `build-6da867b17452` 三档与悬停走查 |
| [SPEC-107](SPEC-107.md) | 配置偏好导出与导入 | verified | 2026-12-04 | [106](../106-配置偏好导出与导入设计.md) | 后端 `all` 810 项、`api` 241 项（偏好 15 项）、前端 499 项、8765 导出走查、临时账本 8891 导入 |
| [SPEC-92](SPEC-92.md) | 任务树运行子行移除与跨模式续采禁用 | verified | 2026-12-03 | [92](../92-任务树与运行模式边界设计.md) | 后端 221 项、前端 445 项、8765 跨模式运行配置 |
| [SPEC-93](SPEC-93.md) | 可见浏览器协助（构建与采集） | verified | 2026-12-03 | [93](../93-接入构建可见浏览器协助设计.md) | 后端 `api` 225 项、`build` 133 项、`runtime` 124 项、前端 449 项、8765 走查 |
| [SPEC-95](SPEC-95.md) | 采集路径展示（P0） | verified | 2026-12-03 | [95](../95-采集路径与运行复盘设计.md) | 后端 `api` 226 项、`runtime` 127 项、前端 459 项、8765 listing 与合成 sitemap 走查 |
| [SPEC-96](SPEC-96.md) | 引擎能力卡与构建活动效率报告（P0） | verified | 2026-12-03 | [96](../96-Agent活动效率与引擎能力卡设计.md) | 后端 `build` 141 项、`api` 226 项、前端 462 项、8765 `build-ae66e15f6d8b` 与真实 `build-03030c69771a` 走查 |
| [SPEC-90](SPEC-90.md) | 前端路径式路由切换 | verified | 2026-12-03 | [ADR 0041](../adr/0041-前端路由切换为路径式.md) | `workbench` 现行入口与 spec 证据段 |
| [SPEC-91](SPEC-91.md) | 运行详情下载菜单与数据目录打开 | verified | 2026-12-03 | [91](../91-运行详情下载菜单设计.md) | `web-d8ac108a2eed` 只读走查；项目方 2026-12-03 验收通过（见 spec 验收记录） |
| [SPEC-89](SPEC-89.md) | 页眉运行时间与资源历史 | verified | 2026-12-03 | [89](../89-页眉运行时间与资源历史设计.md) | 会话截图与 `/api/system/metrics` |
| [SPEC-88](SPEC-88.md) | 运行日志请求结果与阅读交互 | verified | 2026-12-02 | [88](../88-运行日志请求结果与阅读交互设计.md) | `workbench/log-reading-20261202/` |
| [SPEC-87](SPEC-87.md) | Agent 时间线写入代码视图与滚动修复 | verified | 2026-12-02 | [87](../87-Agent时间线写入代码视图设计.md) | `workbench/timeline-diff-20261202/` |
| [SPEC-85](SPEC-85.md) | Agent 时间线新版转正 | verified | 2026-12-02 | [85](../85-Agent时间线新版转正设计.md) | `workbench/timeline-promote-20261202/` |
| [SPEC-84](SPEC-84.md) | Agent 时间线 Diff 与 Thinking 展示 | verified | 2026-12-02 | [84](../84-Agent时间线Diff与Thinking展示设计.md) | `workbench/timeline-diff-20261202/` |
| [SPEC-82](SPEC-82.md) | 只读源码查看器切换 CodeMirror 6 | verified | 2026-12-01 | [81](../81-源码工作区设计参考.md) | `workbench/spec-82-code-viewer-20261201/` |
| [SPEC-80](SPEC-80.md) | 任务即规则 P0：当前运行主视图与构建状态 | verified | 2026-12-01 | [80](../80-任务即规则与运行工作流重设计.md) | `workbench/spec-80-current-run-20261201/` |
| [SPEC-77](SPEC-77.md) | 构建 Agent 入环自检与样本内容审计 | verified | 2026-12-01 | [77](../77-构建Agent自检与样本审计设计.md) | 见 spec 证据段 |
| [SPEC-78](SPEC-78.md) | 构建预算与会话延续 | verified | 2026-12-01 | [78](../78-构建预算与会话延续设计.md) | 见 spec 证据段 |
| [SPEC-76](SPEC-76.md) | 构建视觉证据与启动预览 | verified | 2026-12-01 | [76](../76-构建视觉证据与启动预览设计.md) | 见 spec 证据段；新构建视觉证据待验证 |
| [SPEC-75](SPEC-75.md) | 新站任务创建与 Agent 活动时间线 | verified | 2026-12-01 | [75](../75-新站任务与Agent活动时间线设计.md) | 见 spec 证据段 |
| [SPEC-74](SPEC-74.md) | 数据清理组件与套餐 | verified | 2026-12-01 | [74](../74-数据清理组件与套餐设计.md) | `workbench/spec-74-cleanup-components-20261130/` |
| [SPEC-82A](SPEC-82A.md) | 任务自带规则 P1a：任务独占规则与构建归属 | verified | 2026-12-01 | [82](../82-任务自带规则P1a设计.md) | `workbench/p1a-task-rules-20261201/` |
| [SPEC-73](SPEC-73.md) | 运行归属与虚拟运行子行 | verified | 2026-11-30 | [73](../73-任务运行归属与规则所有权设计.md) | `workbench/spec-73-run-ownership-20261130/` |
| [SPEC-72](SPEC-72.md) | Agent 运行记录整页重排与批量管理 | verified | 2026-11-30 | [72](../72-Agent运行记录与批量管理设计.md) | `workbench/spec-72-agent-runs-20261130/` |
| [SPEC-68A](SPEC-68A.md) | 删除面板与回收站 | verified | 2026-11-30 | [68](../68-批量清理与回收站设计.md) | `workbench/spec-68a-trash-20261130/` |
| [SPEC-68B](SPEC-68B.md) | 批量清理与任务树选择 | verified | 2026-11-30 | [68](../68-批量清理与回收站设计.md) | `workbench/spec-68b-batch-20261130/` |
| [SPEC-67](SPEC-67.md) | 原网页预览与加载策略 | verified | 2026-11-29 | [67](../67-原网页预览与加载策略设计.md) | `workbench/page-preview-20261129/` |
| [SPEC-66B](SPEC-66B.md) | 任务详情路由与运行历史 | verified | 2026-11-29 | [66](../66-任务运行与规则版本模型设计.md) | `workbench/spec-66b-task-detail-20261129/` |
| [SPEC-66A](SPEC-66A.md) | 批次启动按任务绑定与旧任务物化 | verified | 2026-11-29 | [66](../66-任务运行与规则版本模型设计.md) | `workbench/spec-66a-batch-binding-20261129/` |
| [SPEC-66](SPEC-66.md) | 任务独立、版本可见性与单任务导出 | verified | 2026-11-29 | [66](../66-任务运行与规则版本模型设计.md) | `workbench/spec-66-task-independent-20261129/` |
| [SPEC-65D](SPEC-65D.md) | 停止并重写单流程 | verified | 2026-11-29 | [65](../65-采集中规则失效与重写链路设计.md) | `workbench/spec-65d-stop-rewrite-20261129/` |
| [SPEC-65C](SPEC-65C.md) | fork/move 旧会话复用 | verified | 2026-11-29 | [65](../65-采集中规则失效与重写链路设计.md) | `workbench/spec-65c-fork-20261129/` |
| [SPEC-55](SPEC-55.md) | 目录子树分级清理 | verified | 2026-11-29 | [55](../55-数据清理与规则变更设计.md) | `workbench/group-cleanup-20261129/` |
| [SPEC-P0-2](SPEC-P0-2.md) | 扩大试点前的恢复与容量证据 | verified | 2026-11-29 | [45](../45-批次采集与交付改进计划.md) | `workbench/p0-2-recovery-capacity-20261129/` |
| [SPEC-P0-1](SPEC-P0-1.md) | 构建取消竞态回归 | verified | 2026-11-29 | [63](../63-任务与构建重试入口设计.md)、[41](../41-构建详情与全局导航改版设计.md) | `workbench/p0-1-build-cancel-race-20261129/` |
| [SPEC-64](SPEC-64.md) | 请求日志与任务明细收敛 | verified | 2026-11-29 | [64](../64-请求日志与任务明细收敛设计.md) | `workbench/request-log-20261129/` |
| [SPEC-65](SPEC-65.md) | 规则全量重写第一切片 | verified | 2026-11-29 | [65](../65-采集中规则失效与重写链路设计.md) | `workbench/spec-65-rebuild-20261129/` |
| [SPEC-65A](SPEC-65A.md) | 基于失败候选继续修复 | verified | 2026-11-29 | [65](../65-采集中规则失效与重写链路设计.md) | `workbench/spec-65a-candidate-repair-20261129/` |
| [SPEC-65B](SPEC-65B.md) | 旧构建上下文回放 | verified | 2026-11-29 | [65](../65-采集中规则失效与重写链路设计.md) | `workbench/spec-65b-session-reuse-20261129/` |
| [SPEC-64-FILTER](SPEC-64-FILTER.md) | 请求日志高级筛选 | verified | 2026-11-29 | [64](../64-请求日志与任务明细收敛设计.md) | 后端定向 19 项、前端回归与 8765 筛选走查；见 spec 变更记录（2026-11-29 用户验收） |

## 编号与放置

- 功能切片优先用 `SPEC-<设计文档号>`，例如 `SPEC-64`；跨文档或验证型切片用 `SPEC-<短名>`，例如 `SPEC-P0-1`。编号一旦使用不复用。
- spec 文件放在本目录，一页一个；设计文档仍放在 `docs/`，spec 只链接，不复制设计正文。
- 完成后保留 spec 文件，状态改为 `verified` 或 `archived`；`verified` 移入[已完成规格](#已完成规格)并写明验收日期，历史验收细节放 [`docs/15-交接-归档.md`](../15-交接-归档.md)，不在本页堆长文。

## 检查

- 规格、AC、任务和 RTM 的完整性先由人工评审；自动化检查脚本在试点后再决定是否加入 `scripts/` 和 CI。
- 文档链接和导出仍按 [`docs/23-测试策略.md`](../23-测试策略.md) 的命令检查。
