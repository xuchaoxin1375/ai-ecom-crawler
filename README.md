# ai-ecom-crawler

**AI 建规则，平台管规则运行。** 接入公开电商站点时，先由 AI 分析站点并生成、验证可保存的采集规则；日常采集由确定性执行器按固定规则版本运行，不逐页调用大模型，减少新站接入和站点改版后的重复排查。

## 适用与边界

- **适合**：需要持续接入公开电商站点，并保留规则版本、运行记录和结果追溯的采集运营与数据分析人员；主要操作在本地 Web 工作台完成，复杂场景可由技术负责人复核构建结果。
- **不适用**：多用户或公网访问、采集登录或付费内容、绕过访问控制，以及跨机分布式并发。
- **当前阶段**：单机、单用户受控试点；Windows 已实测，Linux／WSL2 为目标环境，完整部署尚未实测。新站首次构建和规则修复仍可能需要技术复核；当前状态与下一步以[交接与继续](docs/15-交接.md)为准。
- **合规边界**：仅处理公开商品数据，不登录、不付费、不绕过年龄门或访问控制；逐站评估见[合规检查清单](docs/17-合规检查清单.md)。

## 工作方式

- **接入目标**：在工作台创建任务并提交目标站点。
- **构建规则**：构建 Agent 分析公开页面，生成并验证规则；验证失败时按配置自动修复，候选规则经确认或按激活策略生效。
- **确定性采集**：运行期由执行器按锁定规则版本采集，不逐页调用大模型；任务状态和结果保存在本地 SQLite 账本。
- **核对与交付**：查看覆盖、质量异常、请求日志和 Agent 时间线，导出固定列结构的 CSV、JSONL 或运行包。

## 快速开始

### 前置条件

- 开发与 CI 使用 Python 3.13.x（见 [app/.python-version](app/.python-version)）和 `uv`，包声明保留 `>=3.11`。前端构建需要 Node.js 24（以仓库根 [.nvmrc](.nvmrc) 为准）和 npm。
- 浏览器采集需要 Chromium；只运行静态规则时可暂不安装。安装命令与完整环境检查见 [app/README.md](app/README.md) 和[部署与迁移指南](docs/94-部署与迁移指南.md)。
- AI 构建还需要 OpenCode 和模型提供方配置，模型调用、代理和服务器成本另计；只运行已有规则、查看记录和导出时不需要 OpenCode。应用不保存模型提供方的 API Key。

### 最小启动

在仓库根目录执行 PowerShell 命令；把 `/path/to/evidence/workbench` 换成仓库外的本机数据目录。

1. 首次安装并构建前端：

   ```powershell
   cd app/frontend
   npm install
   npm run build
   cd ../..
   ```

2. 首次运行或锁文件变化后同步应用依赖：

   ```powershell
   python -m uv sync --project app --extra dev --frozen
   ```

3. 创建数据目录并启动本地服务：

   ```powershell
   $data = "/path/to/evidence/workbench"
   New-Item -ItemType Directory -Force -Path $data, "$data/out", "$data/rules" | Out-Null
   python -m uv run --project app ecom-crawler serve --db "$data/tasks.db" --out-root "$data/out" --rules-dir "$data/rules" --port 8765
   ```

启动后打开 [http://127.0.0.1:8765/workbench](http://127.0.0.1:8765/workbench)，也可以运行 `python scripts/live_probe.py health` 检查健康接口是否返回 `ok: true`。端口固定使用 `8765`；停止服务用 `Ctrl+C`，运行数据保存在 `--db`、`--out-root` 和 `--rules-dir` 指定的仓库外目录。

完整前置、开发期热更新（Vite `5175`）与开发实例管理见 [app/README.md](app/README.md) 的「启动项目」和「开发实例与前端热更新」；日志诊断、备份恢复、内容重置、局域网访问及 CLI／接口细节见 [app/reference.md](app/reference.md)。

## 按角色找文档

| 你想做什么 | 入口 |
| --- | --- |
| 了解产品定位、改进路线与阶段背景 | [项目定位、可行性与改进路线](docs/00-项目定位与可行性.md)（阶段快照，当前状态以交接页为准） |
| 查当前状态、阻塞项和活跃规格 | [交接与继续](docs/15-交接.md)、[规格索引](docs/specs/README.md) |
| 使用工作台、处理异常与规则修复 | [采集流程与问题处理](docs/03-采集流程与问题处理.md)、[用户工作流与前端信息架构](docs/33-用户工作流与前端信息架构.md)、[规则修复与异常工作流](docs/34-规则修复与异常工作流.md) |
| 安装、部署、升级或跨机器迁移 | [部署与迁移指南](docs/94-部署与迁移指南.md) |
| 开发应用或前端、运行测试、查实现参考 | [app/README.md](app/README.md)、[app/reference.md](app/reference.md)、[前端开发契约](docs/120-前端开发契约.md)、[测试策略](docs/23-测试策略.md) |
| 查业务口径、数据标准与导出契约 | [业务需求与范围](docs/01-业务需求与范围.md)、[数据标准与导出](docs/02-数据标准与导出.md)、[任务状态与计数契约](docs/09-任务状态与计数契约.md) |
| 查术语、编号和内部代号 | [术语表](docs/术语表.md)、[编号与代号索引](docs/36-编号与代号索引.md) |
| 浏览全部文档或历史归档 | [文档入口](docs/README.md)、[交接归档](docs/15-交接-归档.md) |

## 目录与职责

| 路径 | 职责 |
| --- | --- |
| [app/](app/README.md) | 生产应用：本地 Web 工作台、任务账本、规则解析与执行、导出 CLI 和 FastAPI 服务 |
| [desktop/](desktop/README.md) | 可选 Electron 桌面壳、环境检查与打包；状态和边界见该目录 README |
| [docs/](docs/README.md) | 业务口径、数据标准、设计、ADR、规格和验收的唯一文档入口 |
| [experiments/](experiments/README.md) | 实验定义、原型和对比记录，不作为生产代码；运行产物在仓库外证据库 |
| [baseline/](baseline/README.md) | 共用采集环境的基础依赖声明、锁文件和说明 |
| `scripts/` | 文档导出与链接检查、开发实例管理、结构化探测和校验脚本 |
| `dist/` | 文档导出产物，默认不提交 |

[AGENTS.md](AGENTS.md) 是仓库代理执行约定，[HANDOFF.md](HANDOFF.md) 是交接入口指针。

## 文档校验

日常提交在本地按改动范围验证。大版本发布前手动运行应用、文档、桌面壳工作流。其他远端检查按需发起。见[测试策略](docs/23-测试策略.md#ci-与失败政策)。

文档修改后运行以下检查。

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

应用后端和前端测试按改动范围分层运行，命令与分组见 [app/README.md](app/README.md) 的「环境与测试」与[测试策略](docs/23-测试策略.md)。提交前前端运行 `npm --prefix app/frontend run verify`（或按改动文件定向运行）；缺依赖时先安装，Schema 测试不得跳过，带 skip 的结果不算通过。

## 许可证与合规

本仓库最终闭源，原创代码与文档未授予开源复用许可；根目录 [LICENSE](LICENSE) 是“保留所有权利”声明。第三方网站内容、商标、商品数据和样本页面仍归各自权利人，第三方依赖和上游参考保留各自许可证（见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）。

生产化、对外分发和版权内容再发布前，按[合规检查清单](docs/17-合规检查清单.md)和[立项结项记录（G0）](docs/24-G0结项记录.md)重新确认。文档包不包含真实商品网页、生产数据库、密钥、登录会话或浏览器二进制。

## 维护

文档正本在 [docs/](docs/README.md)，修改后运行上方校验命令重新导出；不直接编辑已发出的副本。业务口径的唯一维护约定见[文档来源与维护](docs/来源与维护.md)。
