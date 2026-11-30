---
title: 构建期资源直读与出口选择
spec_id: SPEC-69
document_type: spec
status: implemented
owner: OpenCode
updated: 2026-11-30
design_doc: ../69-构建期资源直读与出口选择设计.md
---

# SPEC-69 构建期资源直读与出口选择

## 用户结果

构建 Agent 能在构建早期只读本机代理登记、按需运行 `resource-inventory`，并从可用出口中选择一个写回工作区。宿主用同一出口完成验证、样本存档和后续自动采集；构建详情和 trace 能解释“选了哪个出口、为什么、是否被接受”。

没有选择、选择无效或选中未登记远端代理时，构建继续使用原记录的出口，并留下明确原因；不会静默切换，也不会把错误出口带进采集。

## 非目标

- 不实现运行期出口轮换、自动健康检查、按站点自动选出口或并发多出口调度。
- 不允许 Agent 写代理登记；新增出口仍由操作员维护。
- 不改变规则 schema、任务状态机、CSV、`task-result.json` 和导出白名单。
- 不在本切片新增前端出口选择器；只通过现有 API、验证信息和 trace 暴露。
- 不改变 `browse` MCP 的登录态和浏览器出口行为。

## 已确认与假设

- 代理登记路径由 `ECOM_PROXY_RESOURCES` 覆盖，缺省为 `~/.config/proxy-resources.json`。
- 用户可以接受“登记内出口或回环代理”的可信范围；未登记远端代理仍拒绝。
- Agent 的探测预算最多 3 个候选、5 秒，计入构建简报的请求／时间预算。
- `browse` 可能不经过构建出口；价格／币种核对以带所选出口的静态请求为准。
- 出口变更后，构建创建时的 robots 探测仍来自旧出口；Sitemap 线索通常与市场无关。

## 约束与 Oracle

- 只放开代理登记文件的读取，不放开整个用户主目录。
- 代理 URL 不允许 userinfo 凭据；日志、API、trace 使用遮蔽后的值。
- 主机验证、样本存档、自动采集和站点保存必须使用同一个最终出口。
- 选择无效时保留原出口并记录原因，不静默失败、不静默换出口。
- Oracle 是权限规则、`build-task.json`、`out/plan/egress.json`、验证器入参、构建记录、站点出口和回归测试，不是实现者自述。

## 验收条件

| AC | 级别 | 场景与可观察结果 |
| --- | --- | --- |
| AC-01 | MUST | `default_permissions()` 对代理登记文件生成 `external_directory` 读取允许和 `edit` 拒绝；其他用户主目录路径仍拒绝。 |
| AC-02 | MUST | `build-task.json` 的 `resources` 包含 `proxy_registry`、`proxy_registry_exists`、`egress_file` 和探测预算；简报与 `work/AGENTS.md` 说明直读、探测和选择协议。 |
| AC-03 | MUST | Agent 写 `out/plan/egress.json` 选择登记内代理后，构建记录、验证器、样本存档、站点和自动采集都使用该出口。 |
| AC-04 | MUST | `mode=direct` 会清空构建记录和站点出口，验证和采集走直连。 |
| AC-05 | MUST | 文件缺失、JSON 无效、协议不支持、含凭据或未登记远端代理时，保留原出口并在 `validation.egress.error` 写入原因。 |
| AC-06 | MUST | 修复轮重写 `egress.json` 时，下一次验证使用最后一个有效选择；无效选择不覆盖上一次有效值。 |
| AC-07 | MUST | 构建详情 API 的 `validation.egress` 包含 `source`、`mode`、`name`、`reason`、`evidence`、`recorded_proxy` 和 `error`；代理值已遮蔽。 |
| AC-08 | MUST | 受影响后端测试分组、`ruff`、文档链接检查和离线导出通过。 |
| AC-09 | SHOULD | 用真实模型和出口敏感站点完成一次 T3 验证，记录出口、市场、币种和验证结果；未获预算授权时标记待验，不写成通过。 |

## 任务与边界

| 任务 | 负责人 | 允许修改 | 只读／禁止 | 依赖 | 完成判据 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 权限与构建输入 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` | 规则 schema、任务状态机 | — | AC-01、AC-02 通过 | `test_builds` | 测试 | IMPLEMENTED |
| T-02 出口选择与绑定 | OpenCode | 同上 | 运行期轮换、任意远端代理 | T-01 | AC-03～AC-07 通过 | `test_builds` | 测试 | IMPLEMENTED |
| T-03 提示词与简报 | OpenCode | `app/src/ecom_crawler/builds.py`、`docs/20`、`docs/37`、`docs/07` | 规则包正文 | T-01 | 简报、AGENTS 和权限说明一致 | `test_builds`、文档检查 | 测试／文档 | IMPLEMENTED |
| T-04 设计、ADR 与索引 | OpenCode | `docs/69`、`docs/adr/0036`、`docs/specs/README.md`、`docs/README.md` | 其他设计正文 | — | 链接与状态一致 | 文档检查 | 文档 | IMPLEMENTED |
| T-05 验证与证据 | OpenCode | 测试、文档、仓库外证据目录 | 未授权真实模型／站点 | T-01～T-04 | 分组测试、`ruff`、文档检查；T3 按授权 | 命令输出 | `workbench/spec-69-egress-20261130/` | IMPLEMENTED（T3 待授权） |

## 共享文件

`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md` 和 `AGENTS.md` 由协调者更新；本 spec 完成后回报状态、测试计数和证据路径。

## RTM

| AC | 正确结果依据 | 实现位置 | 验证 | 证据 | 状态 |
| --- | --- | --- | --- | --- | --- |
| AC-01 | 精确文件只读例外 | `builds.py` `default_permissions()` | 权限测试 | `test_builds` | PASS |
| AC-02 | 构建输入暴露资源路径 | `builds.py` `_build_task()`、`_brief()`、`_agent_rules()` | 构建输入测试 | `test_builds` | PASS |
| AC-03 | 代理选择绑定验证与采集 | `builds.py` `_finalize()`、`_apply_agent_egress()` | 验证器入参、站点和记录断言 | `test_builds` | PASS |
| AC-04 | 直连选择 | 同上 | direct 分支测试 | `test_builds` | PASS |
| AC-05 | 无效选择回退 | 同上 | 无效／未登记／含凭据分支 | `test_builds` | PASS |
| AC-06 | 修复轮最后有效选择 | 同上 | 重读 `egress.json`；最后有效值生效 | `test_builds`（含修复轮测试） | PASS |
| AC-07 | 可复盘的选择信息 | 验证信息与 API | 响应字段断言 | `test_builds` | PASS |
| AC-08 | 仓库质量门禁 | 全部改动 | `build` 分组 164 项、`ruff`、文档链接 140 文件／1858 条、导出 150 文件 | 命令输出 | PASS |
| AC-09 | 真实出口验证 | 构建记录与证据 | T3 真实构建 | 待授权 | PENDING |

## 实现与验证

2026-11-30 完成离线实现：

- `default_permissions()` 增加代理登记文件的 `external_directory`／`read` 允许和 `edit` 拒绝；`BuildManager` 按 `ECOM_PROXY_RESOURCES` 或默认位置解析，并写入 `build-task.json` 的 `resources`。
- `work/AGENTS.md` 和三类简报增加资源直读、`resource-inventory`、`egress.json` 协议、探测预算和可信范围说明。
- `_agent_egress_choice()` 支持 `proxy`／`direct`，校验协议、凭据、登记或回环范围；`_apply_agent_egress()` 在验证前更新构建记录，验证器、存档、站点和自动采集沿用同一出口。
- 无效、缺失、含凭据或未登记远端选择保留记录出口，并把原因写入 `validation.egress.error`；直连选择清空构建和站点出口。
- 新增权限、构建输入、代理绑定、直连、未登记回退、解析分支和修复轮选择测试；`test_builds.py` 105 项通过。
- 后端 `build` 分组 164 项通过；`ruff` 通过；文档链接 140 个文件、1858 条链接通过；导出 150 个文件，ZIP 复核通过。
- T3 真实模型／出口敏感站点验证未执行，等待模型预算和站点授权；spec 状态为 `implemented`，待用户验收后改为 `verified`。

## 停止条件

- 需要修改规则 schema、任务状态、CSV 或导出白名单：停止报告。
- 需要放开整个用户主目录或允许未登记远端代理：先回设计确认。
- 需要运行真实模型或真实站点但没有预算／授权：只完成离线部分，标记 T3 阻塞。
- 发现并行改动覆盖同一文件：先保留并报告，不直接覆盖。
