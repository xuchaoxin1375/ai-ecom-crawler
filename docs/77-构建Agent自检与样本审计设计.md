---
title: 构建 Agent 自检与样本内容审计设计
document_type: design
status: accepted
updated: 2026-12-01
---

# 构建 Agent 自检与样本内容审计设计

> **实施状态（2026-12-01）**：构建工作区生成 `work/check_rule.py`，在 Agent 返回前检查规则 schema、选择器、视觉证据和已保存样本的描述块覆盖；构建简报、`work/AGENTS.md` 和修复提示同步要求保存样本并运行自检。项目方已接受本地证据，见 [SPEC-77](specs/SPEC-77.md)。真实 `build-1618837b5850` 的已保存商品页可复现 `specifications` 缺块；真实模型构建待后续预算。

## 问题

2026-11-30 的两次 `skatepro.es` 构建暴露了三类可在 Agent 回合内发现、却直到宿主校验才暴露的问题：

- `build-1618837b5850`：763 秒后因内容审计 2/5 缺 `#product_specifications` 失败；唯一的自动修复轮已被 `preset only accepts transforms; remove: label` 消耗。
- `build-a6d03ac1a6c1`：首轮 802 秒后因 `preset` schema 错误失败，38 秒修复后又出现 `audit.blocks[0] must be a mapping`，只能人工继续原会话约 344 秒。
- 两次构建分别调用 75／110 次工具，其中大量是 Agent 自己写的一次性 `inspect_*.py`／`fetch.py`；同时视觉证据字段仍为 `missing`。

共同点是：Agent 有页面和规则，但宿主只在回合结束后才做 schema 与内容检查；Agent 没有与宿主一致的静态检查入口，也没有把已看过的页面变成可复用的审计样本。

## 方案

### 入环自检

构建工作区生成 `work/check_rule.py`，由宿主运行时 Python 执行。脚本固定检查：

- 规则清单加载：与宿主相同的 `load_rule`／`preflight_rule`，覆盖 `preset` 只允许 `preset`／`transforms`、`audit.blocks` 必须是 mapping、选择器可编译等。
- 已保存样本：读取 `work/samples/*.html`，用同一 `extract_product` 提取五个核心字段，并用 `audit_description_blocks` 检查声明的描述块是否进入 `description_html`。
- 视觉证据：复用宿主的 `capture.screenshot`／`capture.product_image` 兼容读取，缺失时给出具体缺项；视觉仍是软要求，记为警告。

规则声明了 `audit.blocks` 但没有任何已保存样本时，自检返回错误，避免“未验证即返回”。

### 样本保存

Agent 每检查一个商品页，就把最终 HTML（静态字节或挑战后的渲染页）保存为 `work/samples/<slug>.html`。页面 URL 优先取 `<link rel="canonical">`／`og:url`，缺失时可用同名 `.url` 文件。样本不额外发起请求，直接复用 Agent 已经获取的页面。

### 指导

- 构建简报：给出 `preset` 与 `audit.blocks` 的正确写法；要求约 50% 预算时先写规则并跑自检，70% 停止发现，至少留 120 秒收口。
- `work/AGENTS.md`：把自检列为返回前的必需动作；明确出现 `ERROR` 时不得返回。
- 修复提示：要求改完后重跑自检，并给出 `preset`、描述块缺口的修复方向；优先审计已保存样本，不再重复抓页面。

## 边界

- 不改变宿主的最终校验、修复轮上限、规则激活和运行状态机；自检是提前暴露，不替代宿主验证。
- 不在模型运行中注入消息或强制中断；预算 checkpoint 仍是简报约束，强制执行留待后续。
- 视觉证据仍是软要求，宿主和自检都不因缺失改写 `PASSED`。
- 不新增网络请求预算；样本审计只读工作区文件。

## 集成点

| 位置 | 变化 |
| --- | --- |
| `app/src/ecom_crawler/build_check.py` | 新增自检模块；视觉证据检查从 `builds.py` 迁入并复用 |
| `app/src/ecom_crawler/cli.py` | `preflight` 新增 `--workspace`／`--samples`，输出样本与视觉结论 |
| `app/src/ecom_crawler/builds.py` | 生成 `work/check_rule.py`；简报、AGENTS、修复提示补充自检与正确示例 |
| `app/tests/test_build_check.py` | 覆盖 schema 错误、缺块、无样本、CLI 退出码和生成脚本执行 |

## 后续

- 预算 checkpoint 的宿主强制执行（到达 50%／70% 时提醒或收口）。
- 标准构建工具包（fetch／inspect／validate／visual 一体），减少一次性脚本与 shell 调用。
- schema 修复是否单独计一轮修复预算；当前仍共用 `repair_limit`。
- 站点访问 profile 复用、`options` 分阶段验证和模型／思考等级对照。
