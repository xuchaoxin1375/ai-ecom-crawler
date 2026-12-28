# experiments

本目录保存实验定义和结论，不保存采集运行产物。

历史实验中的 robots 规则、`Disallow` 和 `Crawl-delay` 记录只说明当时实现或站点事实，不代表当前策略。当前统一策略是机会式探测一次、只保留 `Sitemap:` 行，见 [`docs/22`](../docs/22-网址发现与分页策略.md) 和 [ADR 0013](../docs/adr/0013-robots只探测sitemap行.md)。

## 保留内容

- 各实验的 `README.md`：目的、范围、命令、结果摘要和边界。
- 规则、方案与配置：`*.yaml`、`*.yml`、`context.example.json`、`manifest.example.yaml`。
- 可执行代码：`*.py`、`*.js`、`*.css`、`*.html`、`package.json`、`pyproject.toml`、`uv.lock`。
- 测试和合成 fixture；需要长期保留的小型输入样本放在各自的 `samples/`。

## 不保留内容

采集任务产生的 CSV、结果 JSON、NDJSON、事件流、trace、截图、导出 zip、日志和运行期数据库不放仓库。它们统一放在仓库外的私有证据库：

- 证据根由环境变量 `ECOM_EVIDENCE_ROOT` 指定（仓库外目录，示例 `/path/to/ai-ecom-crawler-evidence`）；未设置时各脚本按自身约定处理，跨机器复跑应显式设置。
- 路径与 `experiments/` 一一对应，例如 `experiments/d07/browser-mercerine/tasks/` 对应 `<evidence-root>/experiments/d07/browser-mercerine/tasks/`
- `meta.json` 记录来源仓库、分支和重写前提交；`MANIFEST.sha256` 记录逐文件校验值

不要把这些文件复制回仓库。

## 复跑

- 用 `--db` 和 `--out-root` 指向证据库或临时目录，例如 `"$env:ECOM_EVIDENCE_ROOT\experiments\d07\browser-mercerine\tasks"`。
- `experiments/build-agent/run_real_build.py` 的 `--evidence-dir` 也指向证据库。
- 仓库的忽略规则会拦截常见产物；只有明确需要的合成 fixture 才放在 `fixtures/` 下，并保持可提交。

## 目录索引

- `d01/`：D01 试点站点的方案包与构建记录。
- `d03/`～`d08/`：D03～D08 的切片实验、浏览器路径、虚拟列表和界面验收。
- `r04/`、`r06/`：旧流程对照和通用执行器原型；`r06/tests` 是可运行的契约与运行时测试。
- `framework-compare/`：框架对比的探针脚本、规则、样本和结论摘要；运行结果在证据库。
- `build-agent/`：构建 Agent 的纵向切片脚本、规则和说明；trace 与任务结果在证据库。
- `harness/`：构建 harness 的适配与依赖安装冒烟说明。
- `bennytex-full-2026-11-23/`：bennytex 全量目录实验的规则、构建记录和结论；CSV 与结果在证据库。
- `ui-workbench-drafts/`：工作台三窗格布局草稿（A–D），静态 HTML 原型与对比说明，不接后端。
- `ui-workbench-tree-drafts/`：任务目录树节点与信息层级改版（A–C，含标准/紧凑双视图与参考稿分组菜单），静态 HTML 原型与对比说明，不接后端。
- `ui-manual-rule-editor/`：已被 2026-12-22 重新设计取代的通用人工采集规则编辑器 v2 静态原型（旧 `docs/127` 配套，仅作历史）；含详情页字段、列表模式与页面点选，不接后端，不再作为现行设计、原型或验收依据。
- 2026-12-29 通用人工采集前端审查后，列表中行编辑器静态原型未纳入基线并已移除，等待按 React 应用壳与 `components/ui` 重新实现；审查结论与推进计划见 [docs/144](../docs/144-通用人工采集前端交互审查与推进计划.md)。
- `manual-engine-probes/`：旧 SPEC-127 引擎前置探针（提取复用与元素选择器生成、通用记录存储），只读结论仍被新版 `docs/127` 引用，但不是生产实现。
- `perf/`：生产性能 P0 采集执行与写入基线测量入口、指标口径与结论摘要；原始数据放仓库外证据库。
- `code-viewer-prototype/`：源码查看与编辑工作区的 HTML 参考稿、重建依赖和许可说明；示例不读写真实配置。
- `d08/run-analysis-prototype/`：任务详情「运行分析」Tab 的首版静态原型；生产实现已加入请求遥测和合图/分图，原型保留作布局对照。
- `d08/run-analysis-redesign-v2/`：运行分析主图重设计稿四稿（A 参考稿式 `index.html`、B 监控台式 `draft-b.html`、C 叙事卡片式 `draft-c.html`、D 大图极简式 `draft-d.html`；共同含每系列分图、底部滑条、暂停跟随与设置面板），静态原型、合成数据、不接后端，对比见该目录 `README.md`「四稿对比」，待评审选定后再落生产。
