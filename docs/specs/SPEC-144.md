---
title: 降低单次 FastAPI 应用创建耗时
spec_id: SPEC-144
document_type: spec
status: verified
owner: Codex
design: ../23-测试策略.md
updated: 2026-12-21
---

# SPEC-144 降低单次 FastAPI 应用创建耗时

承接 [SPEC-143](SPEC-143.md#验证记录) 的路由测量。使用现有 Python、FastAPI、SQLite 和 Git。保留所有路由、响应校验、中间件、启动身份快照、独立的应用和账本。禁止共享路由对象、延迟到首个请求初始化或修改框架内部实现。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 路由签名、启动设置和 Git 快照 | Codex | VERIFIED | `app/src/ecom_crawler/web/app.py`、`app/src/ecom_crawler/web/*_api.py`、`app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/runtime/identity.py` |
| T2 兼容性回归 | Codex | VERIFIED | `app/tests/test_identity.py`、`app/tests/test_store_migrations.py`、`app/tests/test_web.py` |
| T3 对照与交接 | Codex | VERIFIED | `docs/specs/SPEC-144.md`、`docs/specs/README.md`、`docs/15-交接.md` |

## 验收

- 每次创建保留相同顺序的路由、完整 OpenAPI 和真实 HTTP 行为。对照独立进程首次与预热后的工厂耗时，分别测量路由耗时。核对 Python 3.11 和 3.13。
- 启动设置单次查询，保留缺表只读预览、命令行覆盖和运行期设置更新。不同应用不串用状态。
- Git 正常检出只启动一次进程，区分干净、已修改、未跟踪、尚无提交和不可用。保持启动快照及缓存边界。
- 运行定向测试、跨组后端全量、Ruff 及文档检查。可分别回退三处改动，不更改账本格式、测试选择和分片权重。

## 验证记录

2026-12-20，Windows，FastAPI 0.165.0，Pydantic 2.14.4。以 `d77b2c4` 为基线。原先在 215 次路由注册中，FastAPI 反复解析字符串注解并创建 514 个模型字段。路由模块直接使用 Python 3.11+ 支持的类型表达式，保留 Pydantic 对请求和响应的校验。新增类型若有前向引用，需要确保导入和路由注册时能解析。

### 单次创建

在相同工作树中分别载入基线和候选源码。每个独立进程导入完成后运行 13 次 `create_app`，每次用新临时账本，计时前回收垃圾。用计时包装器累计 `APIRouter.add_api_route` 的耗时。次序为旧、新、新、旧、旧、新。每进程保留首次值和随后 12 次的中位数，表内为各版本 3 个进程的中位数。单位为毫秒，路由耗时已包含在创建耗时内。

| Python 3.13.13 | 基线 | 新实现 |
| --- | ---: | ---: |
| 进程内首次创建 | 266.78 | 211.67 |
| 首次注册路由 | 143.78 | 122.39 |
| 后续单次创建 | 145.56 | 123.26 |
| 后续注册路由 | 111.22 | 91.80 |

- Python 3.11.18 单轮复核，首次 298.31 → 253.44，后续三次中位数 125.81 → 114.62。两种 Python 下新旧路由类型、顺序、路径、名称、方法清单均相同，含静态挂载共 218 项。OpenAPI 共 188 个路径，按键排序后的完整 JSON 摘要均为 `5e52611aea786e0c3aff565d69e3ae7d6d84335fee886fa6d87646d63c178cb8`。
- Git 快照用 `status --porcelain=v2 --branch --no-ahead-behind`，正常检出仅一次调用。临时仓库分别核对无提交、未跟踪、已暂存、干净、游离 HEAD、文件已修改六种状态，与原两条命令结果一致。状态命令失败仍尝试读取提交号。
- 五个启动设置从五次读连接减到一次。保留按键查询、缺表旧库、CLI 覆盖和设置接口的即时查询。新增双应用回归，核对每个实例只读一次启动配置、开发免认证设置及任务计数彼此隔离。
- Python 3.11 定向执行 `runtime -k test_identity. -k test_store_migrations. -q` 17 项，API 启动、并发配置与访问控制筛选 7 项通过。Python 3.13 默认 `all -q` 共 1,218 项通过，无跳过。四片 61.06、63.27、62.51、61.96 秒，含启动 64.34 秒。Ruff 通过。本轮新增五项测试，全量是单次回归，不能据此推算长期提速幅度。

## 本地验收复核

2026-12-21，基线 `2000207`，Windows、Python 3.13.13。从临时账本创建应用并生成 OpenAPI，与已跟踪快照完整相等，共 189 个路径。启动设置快照和 Git 单次状态读取的回归随 `all -q` 1,289 项通过。性能和 3.11 兼容记录保留为原快照实测，现行日常验收使用 3.13。

仓库外复跑日志见 `workbench/spec-followup-acceptance-20261221/`。
