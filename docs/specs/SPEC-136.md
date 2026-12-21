---
title: 测试反馈提速与构建技能扫描优化
spec_id: SPEC-136
document_type: spec
status: verified
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-21
---

# SPEC-136 测试反馈提速与构建技能扫描优化

## 目标与基线

开发者在编辑期间能快速定位相关测试，整组重构完成后按风险验证一次。实际构建也应避免进入无需读取的目录。执行规则统一维护在[测试策略](../23-测试策略.md)，本页跟踪实施顺序和证据。

Windows、Python 3.13、Node 24、提交 `331b07b` 的单轮基线为后端 1,195 项 93.15 秒（四进程），前端 792 项 19.20 秒，工作台页面单文件 71 项 12.30 秒，单独类型检查 8.70 秒。后端 26 个模块共 280 项未入日常分组，618 项缺少逐例估时。前期实验中提前过滤将本机 128 项技能清单扫描从约 1.8 秒降至 0.03 秒，但全量墙钟波动至 104.95 秒。模块累计耗时和整套等待时间分开看。

## 首批范围与验收

本次沿用现有 Python 标准库、unittest、FastAPI、Vitest 和 Vite，无新增技术层、接口、权限或存储格式。保留生产技能来源、单独构建的类型检查、测试隔离、完整发现、失败及跳过检查、浏览器回收和现有 CI 矩阵。无需改动用户界面、启动服务或访问真实站点。

| AC | 可观察结果 | 验证方式 |
| --- | --- | --- |
| AC-01 | 每个发现的后端模块都有日常入口，原组不缩水。文档示例能选到用例，空筛选仍失败 | 分组覆盖回归、定向命令、全量发现 |
| AC-02 | 普通构建测试只看合成技能目录。生产仍按既有顺序合并去重，递归前排除隐藏目录与 node_modules，保留根目录 Markdown、排序、摘要、缺失及不可读处理 | 合成目录、遍历观测、宿主来源和清单回归，复测四条构建用例 |
| AC-03 | Web 测试仅在使用默认客户端时创建该应用，每例仍独立使用临时账本 | 创建次数检查和 Web 模块回归 |
| AC-04 | 本地 verify 和 CI 前端各只执行一次类型检查，单独 build 仍先检查再打包 | 检查脚本调用链，运行 verify 和独立构建 |
| AC-05 | 开发、任务收口和 CI 的执行时机一致，失效证据不可复用，重型页面支持按用例筛选 | 核对入口、文档四项检查、同一版后端 all 和前端 verify |

## 任务与边界

协调者按表顺序处理，任务通过后再更新证据。首批只认领下表范围。

| 任务 | 优先级及 AC | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- | --- |
| T1 计划与验证策略 | P0 AC-05 | Codex | VERIFIED | `docs/specs/SPEC-136.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/23-测试策略.md`、`docs/35-前端设计系统与视觉方向.md`、`AGENTS.md`、`app/README.md` |
| T2 前端检查去重 | P0 AC-04 | Codex | VERIFIED | `app/frontend/package.json`、`app/frontend/README.md`、`.github/workflows/app.yml` |
| T3 构建隔离与生产扫描 | P0 AC-02 | Codex | VERIFIED | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` |
| T4 测试选取与按需初始化 | P1 AC-01、03 | Codex | VERIFIED | `app/tests/run.py`、`app/tests/test_test_runner.py`、`app/tests/test_web.py` |

## 后续计划

1. **P1 工作台**。按页面模型、树菜单、最近运行列分离纯逻辑和组件测试，保留跨组件交互、失败与恢复场景。比较同一行为集合的单文件与全量时间。
2. **P1 API**。继续测量路由注册和夹具成本。先下沉不依赖 HTTP 的分支，保留认证、中间件、真实 SQLite、应用启停用例。禁止通过共享可变应用状态换速度。
3. **P1 分片校准**。重型测试稳定后，按[串行录制命令](../23-测试策略.md#后端测试怎么跑)刷新逐例基准。对同一快照与用例集合交错测量至少三轮，比较中位数、最慢分片、跳过数和进程残留，再决定是否调整权重。全量 60–90 秒是探索目标。
4. **P2 CI 分流**。先核对前后端、Schema、原型与共享配置的依赖及必需检查，再试行路径选择。未知影响与跨层改动执行完整门禁。

## 回退与证据

分组、扫描、测试夹具和前端脚本可独立回退。前端脚本与工作流一起回退。发现清单不一致、隔离失效或遗漏用例时先恢复对应旧行为，再复测。保持原有四进程上限，不以单轮加速认定长期收益。

2026-12-20，Windows 开发环境，Python 3.13.13、Node 24.14.1。测试均使用离线夹具，未调用真实站点或模型。

| 验收 | 本地检查与结果 |
| --- | --- |
| AC-01 | `test_daily_groups_cover_full_discovery` 比较用例 ID 并集与完整发现。九个日常组覆盖 1,201 项，未归组 0。新增 `rules` 133 项、`manual` 28 项、`telemetry` 64 项和 `runner` 16 项。空筛选有失败断言。 |
| AC-02 | `build -k SkillDiscoveryTests -k test_build_fixture_uses_only` 3 项通过。用 `build` 分别加四个 `-k`，匹配 `test_build_id_includes_the_site_slug`、`test_build_brief_includes_the_operator_note`、`test_build_prompt_and_agent_rules_use_chinese`、`test_build_injects_engine_capabilities`，合计 1.43 秒（不含命令启动，基线 8.05／8.09 秒）。本机技能清单 128 项，单次 0.030 秒。 |
| AC-03 | 原有 68 条 Web 用例中有 30 条不引用默认客户端（静态核对）。首轮全量发现局域网测试启用鉴权后仍用默认客户端读取规则，改为在同一已认证客户端读取并检查 HTTP 200。`api -k test_lan_access_requires_basic_token_and_allowed_host -k test_default_client` 2 项复测通过。 |
| AC-04 | `npm run verify` 通过（104.67 秒，含全部静态检查与打包），其中 Vitest 118 文件 792 项全过（41.91 秒）。独立 `npm run build` 通过。解析工作流核对六个校验步骤与 verify 一致，均只执行一次 typecheck。未运行托管 CI。 |
| AC-05 | 修复后 `python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py all -q` 1,201 项全部通过，无跳过。四分片 319／285／271／326 项，耗时 129.82／115.19／108.49／118.58 秒，命令墙钟 131.20 秒。Ruff 通过。文档按[仓库命令](../23-测试策略.md#环境与命令)检查。 |

**结论**。首批在该快照实现。两次快照的测试集合、运行时负载和启动条件未做配对控制。构建模块累计用时从 113.39 秒变为 55.91 秒，工作台从 46.19 秒变为 108.49 秒，Web 从 34.58 秒变为 66.82 秒。前端测试耗时也高于基线。可以确认消除了重复工作，尚无整套提速证据。下阶段先复测工作台初始化和分片差异。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。后端完整发现 1,289 项，构建 234 项，前端 verify 874 项和独立 `build` 通过。分组覆盖和空筛选拒绝通过复核。Web 默认客户端按需创建，构建使用隔离技能目录。核对本地 `verify`、独立 `build` 与应用工作流的类型检查各执行一次。原有耗时只用于首批历史对照。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
