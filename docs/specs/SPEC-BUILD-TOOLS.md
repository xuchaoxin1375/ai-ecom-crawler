---
title: 构建工作区 probe 工具与时间线即时高亮
spec_id: SPEC-BUILD-TOOLS
document_type: spec
status: implemented
owner: OpenCode
design: ../108-构建工作区常用动作与时间线即时高亮设计.md
updated: 2026-12-04
---

# SPEC-BUILD-TOOLS：构建工作区 probe 工具与时间线即时高亮

## 目标

减少构建 Agent 为截图、样本下载和选择器核对临时写脚本的次数；让时间线在构建运行期间尽早显示标准代码块和 YAML／Python 语法颜色。

## 非目标

- 不改变生产 worker、任务状态、规则、验证、采集和导出语义。
- 不安装新包，不修改 `app/pyproject.toml` 和 `app/uv.lock`。
- 不自动激活候选规则，不调用真实模型。
- 不处理挑战页、登录、付费或访问控制。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 probe 模块 | OpenCode | `app/src/ecom_crawler/build_tools.py`（新）、`app/tests/test_build_tools.py`（新） | 生产 worker、规则加载器 | 现有 build Python 依赖 | `fetch`／`inspect`／`capture` 解析、路径校验和摘要函数有单测；可选依赖缺失时给出结构化错误 |
| T-02 工作区生成与提示 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py`、`app/tests/test_build_check.py` | 构建状态、验证和会话语义 | T-01 | 新构建、修复和重写工作区都有 `work/probe.py`；`AGENTS.md` 含工具示例；脚本能重入构建 Python |
| T-03 时间线预热与 live 回归 | OpenCode | `app/frontend/src/features/activity/agentCode.tsx`、`AgentActivityTimeline.tsx`、`AgentMarkdown.tsx`（如需要）、`AgentActivityTimeline.test.tsx`、`AgentMarkdown.test.tsx`、`AgentCodeBlock.test.tsx` | 现有 Shiki 分包和静态代码块行为 | T-02 无 | live YAML 围栏和 live `write` 卡片在运行期间出现代码块结构和 token；静态路径不回归 |
| T-04 文档与交接 | 协调者 | `docs/108-...`、本 spec、`docs/specs/README.md`、`docs/15-交接.md` | 历史验收和并行 SPEC-108 | T-01～T-03 | 设计、AC、证据和未覆盖项写清；文档检查通过 |

## 验收条件

| 编号 | 级别 | 条件 |
| --- | --- | --- |
| AC-01 | MUST | 新构建工作区存在 `work/probe.py`；脚本包含 `BUILD_PYTHON`、`SOURCE_ROOT` 和切换逻辑；用宿主 Python 启动 `--help` 能切换并返回 0。 |
| AC-02 | MUST | `probe.py fetch --url ... --out ...` 保存原始字节并输出 JSON 摘要；目标失败时非零退出且不写伪成功摘要。 |
| AC-03 | MUST | `probe.py inspect --html ... --selector ...` 输出匹配数量和文本／属性；无匹配时返回 0 并明确标记 `count: 0`。 |
| AC-04 | MUST | `probe.py capture` 生成截图、商品图和 `capture.json`；默认阻止字体，支持 `--block-third-party`、`--proxy`、`--headful`；截图超时后尝试 CDP，再失败时返回可操作错误。 |
| AC-05 | MUST | `capture` 的输出文件名和 `--out` 路径不能逃逸输出目录；不接受绝对文件名或 `..`；商品图内容类型决定扩展名。 |
| AC-06 | MUST | `work/AGENTS.md` 增加工具入口和“不要为同类动作新建临时脚本”的约束；`build-brief.md`／`repair-brief.md` 只增加简短入口提示，不复制完整参数。 |
| AC-07 | MUST | 时间线挂载后空闲预热 Shiki；live YAML Markdown 围栏在运行期间显示标准代码块并出现 token；live `.yaml` `write` 卡片同样如此。 |
| AC-08 | MUST | 不新增前端高亮依赖、不改变 Shiki 精细分包和静态模式；现有时间线滚动、折叠、复制和代码块高度测试通过。 |
| AC-09 | MUST | 后端 `build` 分组和 `ruff`、前端 lint／typecheck／test／format／build 通过；文档链接和导出复核通过。 |

## 验证

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen ruff check app
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

工作区脚本冒烟：

```powershell
python "C:\repos\ai-ecom-crawler-evidence\workbench\model-pool-config-2026-11-24\out\builds\build-39669c12c7c8\work\probe.py" --help
```

时间线组件测试覆盖 live Markdown 和 live write；真实 8765 走查在合并后执行。

## 验证记录

- 后端 `build` 分组：168 项通过（新增 `test_build_tools` 7 项和 `test_build_check` 的 probe 生成检查）。
- `ruff check app`：通过。
- 前端：502 项测试（`--maxWorkers=2`）、lint、typecheck、format:check、build 通过；无 500 kB 警告。
- 工作区冒烟：用 crawl-base Python 生成 `probe.py`，`--help`、`fetch`、`inspect`、`capture` 在本机 HTTP fixture 上通过；`capture` 生成 `product-viewport.png`、`product-image.png` 和 `capture.json`。
- 真实构建 `build-8bb2c9f96581`：Agent 已实际使用 `probe.py fetch` 和 `inspect`；旧版 `capture` 在商品图未解码时截图，Agent 因此写了临时 `shot.py`，构建在 751 秒取消。修正后 `capture` 等待可见商品图 `naturalWidth/naturalHeight`，本机真实商品页截图从 91 KB 的空白图恢复为 240 KB 的已绘制图，且无警告。
- 最终真实构建 `build-15f4fec19f1f`：`FINISHED / succeeded`、`PASSED`、6/6、0 回归、437 秒；Agent 使用 `probe.py fetch`／`inspect`／`capture`，没有再写临时截图脚本；`capture` 截图 265,567 字节、商品图 26,924 字节、`warnings` 为空。效率报告 56 次工具调用、1 次失败、成本约 0.0483。
- 时间线：live `write` 代码块展开后 1 个代码块、68 个着色 token；组件测试覆盖 live YAML Markdown 围栏。本次规则 YAML 通过 `edit` 修改，实时显示为 diff，未覆盖完整 YAML 写入卡。
- 文档：`check_docs_links.py --require-tracked`、`check_examples.py`、`export_docs.py` 和导出复核通过。
- 未覆盖：项目方 8765 视觉验收、完整 YAML `write` 卡和 `crawl_baseline_missing` 真实回退路径。

## 风险与回滚

- `probe.py` 依赖构建 Python 的 requests／bs4／playwright；缺失时命令返回结构化错误，不安装包。
- 预热高亮器只做空闲加载；若影响首屏，移除预热调用即可回退，不影响静态路径。
- 回滚：删除 `build_tools.py`、工作区生成和提示、预热调用与新增测试；不迁移账本或规则。

## 未覆盖项

- 真实站点上 `capture` 对字体、第三方 CSS、挑战页和多语言页面的覆盖；需要在合并后的 8765 用一个真实构建复核。
- `fetch`／`inspect` 对超大数据、压缩响应和异常编码的覆盖；首版只保证 JSON 摘要和有界输出。压缩站点地图已由 [SPEC-110](SPEC-110.md) 的 `sitemap` 子命令覆盖，通用压缩响应仍未覆盖。
- 时间线问题若来自特定构建的 SSE 事件顺序，组件测试不能替代真实构建走查。
