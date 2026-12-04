# ai-ecom-crawler

**AI 建规则，平台管规则运行。**

接入一个新站点，通常要先配一套采集规则；站点一改版，任务就可能空跑，结果还得重新核对。

这个工具把一次性的站点分析变成可保存的规则资产：规则可以复用，站点改版时也能定向修复；日常采集由确定性执行器按固定版本运行，不逐页调用大模型。目标是降低新站接入和站点改版后的维护成本，让采集结果可核对、可复跑、可导出。

## 项目速览

- **是什么**：AI 驱动的公开电商站点分析与采集规则编写（通常说的爬虫规则），加上规则版本的可控运行管理。
- **适合**：需要持续接入多个公开电商站点，并希望保留规则版本、运行记录和结果追溯的采集运营与数据分析人员。
- **不适合**：需要多用户或公网访问、采集登录或付费内容、绕过访问控制，或跨机分布式并发的场景。
- **当前阶段**：单机、单用户受控试点（[当前状态](docs/15-交接.md)）；Windows 已实测，Linux／WSL2 为目标环境；新站首次构建仍可能需要技术复核。
- **许可与成本**：闭源，保留所有权利；模型、代理和服务器成本另计。
- **下一步**：按 [app/README](app/README.md#启动项目) 启动本地应用（`http://127.0.0.1:8765/workbench`）；需要先了解业务口径时，从 [docs/README](docs/README.md) 开始。

本仓库是 monorepo：`docs/` 维护业务口径与验收，`app/` 是生产应用，`experiments/` 保留框架对比、试点与原型证据。

## 核心特点

- **AI 建规则，采集时不调模型**：新站点由 AI 分析并验证规则；日常采集按固定规则执行，成本和结果更可控。
- **规则和结果可追溯**：每次运行绑定规则版本，能查到结果来自哪次构建、哪次运行。
- **本地单用户**：数据、规则和账本都在本机；只采公开商品数据，不登录、不付费、不绕过访问控制。

## 目录

| 路径 | 作用 |
| --- | --- |
| `AGENTS.md` | 代理执行约定：站点评估入口、已有结论复用与探测预算 |
| `app/` | 生产应用承载目录（monorepo）；含 D02 数据合同与导出 CLI、静态／浏览器／hybrid 执行、SQLite 任务账本、任务工作台、构建与规则版本管理；不进入文档导出包 |
| `desktop/` | 可选 Electron 桌面壳与环境检查（P1）；核心包不含 Python／Chromium／OpenCode，环境依赖由部署脚本安装 |
| `docs/` | 业务核心：需求、数据标准、流程、交付、验收、界面、Agent 约定、方案契约、状态契约、实施路线、需求对照、验收基准站点、框架对比实验、技术选型 ADR、方法指导、合成示例 |
| `scripts/export_docs.py` | 生成可分发的文档 ZIP 与 `manifest.json`，并可按清单复核 |
| `scripts/setup_crawl_env.py` | 创建仓库外的共享 uv venv，安装采集基线并执行冒烟 |
| `baseline/` | 共用采集基础环境的顶层依赖、跨平台锁文件和说明；venv 不提交 |
| `experiments/framework-compare/` | 框架对比实验代码、探针与结果；不进入业务正文 |
| `experiments/d01/` | D01 单站试点方案包与运行证据；当前含 S1、S2、S4、S5、S6 |
| `experiments/r04/` | R04 旧任务对照试点；当前含 familidoo 新流程侧 |
| `experiments/r06/` | R06 声明式执行器与任务运行时原型、familidoo 方案、单站与两任务并行证据；不是生产应用 |
| `dist/` | 导出产物，默认不提交 |

## 快速开始

### 启动本地应用

按 [`app/README.md`](app/README.md#启动项目) 的「启动项目」一节构建前端并运行 `serve`，默认入口 `http://127.0.0.1:8765/workbench`。首次使用的前置（Python 3.11+、`uv`、Node.js、Chromium）和完整命令见该节；端口固定使用 8765。部署到新机器、升级、迁移和 Electron 打包边界见[部署与迁移指南](docs/94-部署与迁移指南.md)。

### 阅读与接手

新 Agent 或接手方先读[项目定位、可行性与改进路线](docs/00-项目定位与可行性.md)了解主旨、类似物和改进路线，再读[交接文档](docs/15-交接.md)了解当前状态、已验证覆盖、下一批测试队列和操作命令；仓库根 `HANDOFF.md` 只是入口指针。从 [`docs/README.md`](docs/README.md) 开始阅读，按其中的任务入口和阅读顺序进入各主题。

### 采集环境与文档导出

创建或刷新共用采集环境（可选，默认写到仓库外）：

```powershell
python scripts/setup_crawl_env.py
```

环境定义、依赖请求和边界见 `docs/20-构建环境与依赖基线.md` 与 `baseline/README.md`。

导出文档包（需要 Python 3.11+）：

```powershell
python scripts/export_docs.py
```

默认生成 `dist/ai-ecom-crawler-docs.zip`，包根为 `docs/` 的内容，内含 `manifest.json`（每个文件的大小与 SHA-256；清单自身不计入）。

## 校验

```powershell
python scripts/check_docs_links.py
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

R06 原型测试见 [`experiments/r06/README.md`](experiments/r06/README.md)。完整测试必须带 `jsonschema`，Schema 测试不得 skip；缺依赖时先安装再跑，带 skip 的结果不算通过。

D02 导出层测试见 [`app/README.md`](app/README.md)：

```powershell
python -m uv run --project app --extra dev python -m unittest discover -s app/tests -t app -v
```

## 当前状态与边界

- 这是业务与验收基线；`app/` 是当前生产应用，已包含 D02 数据合同与导出 CLI、静态／浏览器／hybrid 执行、SQLite 任务账本、构建与规则版本管理、任务工作台和本地 Web UI；`experiments/d01/javaestate` 是有限的单站试点，`experiments/r06/` 是单站执行器与任务运行时原型，不能当作生产应用。当前处于单机、单用户受控试点；D01 已由用户授权代理签字为“有条件通过（试点）”；ADR 与逐层选型状态以[开工前检查清单](docs/21-开工前检查清单.md)和[G0 结项记录](docs/24-G0结项记录.md)为准。
- 新站首次构建和规则修复仍可能需要技术操作者复核；完整多轮构建会话 UI 尚未作为 v1 承诺，当前入口与边界见 [`app/README.md`](app/README.md) 和[业务需求与范围](docs/01-业务需求与范围.md)。
- 参考实现来自 `skills-for-developer` 真源中的 `resilient-browser-fetch`；本仓库不附源码副本，方法摘要见 `docs/方法指导/04-浏览器与会话复用.md`，需要代码时按当前上游版本验证。
- 文档包不包含真实商品网页、生产数据库、密钥、登录会话或浏览器二进制。
- 分发前请确认文档与上游参考的使用范围；本仓库最终闭源，原创代码与文档未授予开源复用许可（见 `LICENSE`），第三方网站内容、商标、商品数据和样本页面不在授权范围内；第三方依赖和上游 `resilient-browser-fetch` 保留各自许可证。

## 许可证

本仓库最终闭源，原创代码与文档未授予开源复用许可；根目录 [`LICENSE`](LICENSE) 是“保留所有权利”声明。第三方网站内容、商标、商品数据和样本页面仍归各自权利人；第三方依赖保留各自许可证。生产化、对外分发和版权内容再发布前，按 `docs/17-合规检查清单.md` 和 `docs/24-G0结项记录.md` 重新确认。

## 维护

修改从 `docs/` 开始，再重新导出；不直接编辑已发出的副本。业务口径的唯一维护入口见 [`docs/来源与维护.md`](docs/来源与维护.md)。
