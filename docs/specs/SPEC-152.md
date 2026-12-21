---
title: 工作台 API 测试的账本初始化与连接开销
spec_id: SPEC-152
document_type: spec
status: implemented
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-20
---

# SPEC-152 工作台 API 测试的账本初始化与连接开销

[上轮采样](SPEC-151.md) 中工作台 108 项累计 38.24 秒。在工作台 API 夹具内分别评估独立空账本快照、单用例空闲连接及组合。按含准备与回收的模块用时决定取舍。保留真实 HTTP 测试客户端、路由、独立应用和 SQLite 读写，不更改生产配置、事务、测试入口、分组和 CI。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 对照与夹具 | Codex | IMPLEMENTED | `app/tests/test_workbench.py` |
| T2 验证与交接 | Codex | IMPLEMENTED | `docs/specs/SPEC-152.md`、`docs/specs/README.md`、`docs/15-交接.md` |

## 验收

- 以 `d9f1340` 为基线。观察建库、应用创建、首次请求和工作台整组耗时。先用相同小组选出值得验证的方案，再对照完整模块。无稳定收益或隔离退化时放弃。
- 保留全部用例和断言，非 API 场景不增加数据库或应用准备。每例独立目录、应用、客户端和账本。快照只复用不可变内容。空闲连接不持有事务，不替代业务连接，结束时先关连接再删目录。
- 核对初始数据、跨连接提交可见、用例之间不串数据、第二应用读取同一账本、正常和异常退出清理。定向运行工作台模块、静态及文档检查，按推送范围核对 CI。

## 验证记录

2026-12-20，Windows，Python 3.13.13。采用组合方案。每个测试进程第一次用到工作台 API 时，用 `TaskStore` 和 `backup_ledger` 生成一份 315,392 字节的不可变空账本。新用例写入自己的目录，已有文件保留。应用创建后才打开该用例的空闲连接，读取 WAL 模式，不开启事务。清理按注册逆序执行。

### 夹具取舍

同一进程用 `unittest.TestSuite` 依次选取 `WorkbenchApiTests` 的八个方法（以下名称加 `test_` 前缀）。包装原方法记录耗时，每轮快照从空缓存开始。先按表格顺序，再逆序执行。单位为秒。

| 方案 | 正序 | 逆序 |
| --- | ---: | ---: |
| 原实现 | 2.621 | 2.761 |
| 只用快照 | 2.402 | 2.451 |
| 只保留空闲连接 | 1.942 | 2.207 |
| 两者结合 | 1.975 | 2.053 |

选取 `start_rejects_changed_rule_file_hash_before_enqueue`、`duplicate_site_is_an_independent_task`、`workbench_state_revalidates_cached_response_after_same_second_change`、`delete_task_definition_without_purge_keeps_runs`、`cleanup_components_results_only_blocks_continue`、`feedback_rerun_keeps_workbench_ownership`、`workbench_task_export_partial_active_run` 和 `cleanup_group_blocks_when_any_run_is_active`。

空闲连接节省了更多请求时间。快照主要节省建表成本，首次使用仍需建模板，单独跑一例时未必更快。另在原实现和落地方案上包装 `TaskStore._connect`，记录每次退出后 `tasks.db-wal` 是否存在。两组均完成 431 次业务连接，旧夹具每次关闭后文件都消失，新夹具 399 次保留、32 次消失。文件存在性只能反映生命周期，未直接测量磁盘写入量。

### 整组与隔离

两个独立进程分别用 `unittest.defaultTestLoader.loadTestsFromModule` 加载工作台模块，计时覆盖首次模板、每例准备、运行和回收。对 `TaskStore._init_schema`、`create_app` 与 `TestClient.request` 包装计时，每个客户端第一次请求单列。前后分别运行一次，均通过 108 项且无跳过。创建应用已包含账本初始化，两行不能相加。

| 观察项 | 原夹具 | 新夹具 |
| --- | ---: | ---: |
| 模块总计（秒） | 36.848 | 27.136 |
| 初始化账本累计（秒） | 2.708 | 0.261 |
| 103 次应用创建累计（秒） | 15.225 | 12.753 |
| 103 次首次请求累计（秒） | 1.954 | 1.543 |
| 481 次后续请求累计（秒） | 13.177 | 8.562 |
| 后续请求中位数（毫秒） | 17.64 | 9.32 |

- 108 个测试方法名称和语法树一致。模板创建 1 次，复用 101 次。单独执行结果缓存和继续资格两个场景，均未创建应用或模板。存储层四项保持原夹具。
- 原版新建库和两个快照副本的逻辑导出一致，版本均为 1，日志为 WAL，完整性均为 `ok`。一端通过 API 新建分组后，同库的第二个应用读到数据，另一个用例的账本与 Cookie 不变。两条空闲连接均无活动事务，独立连接能立即获取写锁，回滚后执行 `wal_checkpoint(TRUNCATE)` 得到 `(0, 0, 0)`，重开账本仍可读到分组。
- 正常完成和写入后故意抛出异常两种情况下均确认空闲连接已关闭，临时目录已删除。涉及最后一个连接关闭、数据库迁移或冷启动的测试应继续使用独立的新库，不套用本夹具。
- Python 3.11 运行 `api -k test_workbench. --jobs 4 -q`，27／26／26／29 项全部通过，runner 报告 9.19 秒。Ruff 通过。此次只修改独立工作台测试，未调整生产连接、分片表和 CI。串行节省 9.712 秒，不能直接推算全量并行收益。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。工作台 API 并行 125 项与后端全量 1,289 项通过。独立账本副本互不串写，重复准备保留已有数据，写锁和检查点成功。待按提交核对远端 CI。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
