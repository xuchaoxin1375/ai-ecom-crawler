---
title: 工作台使用任务归档试跑商品规则
spec_id: SPEC-176
document_type: spec
status: verified
design: ../19-采集规则与任务运行时.md
updated: 2026-12-21
---

# SPEC-176 工作台使用任务归档试跑商品规则

操作者从已有采集结果打开原页预览，点击「规则试跑」即可核对该页面在原运行绑定规则下的字段、选择器命中、获选来源和回退结果。试跑复用 [SPEC-175](SPEC-175.md) 的正式提取、校验和报告。原页预览继续按自身逻辑展示，试跑只读原始归档。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 归档校验、任务试跑 API 与契约 | Codex | VERIFIED | `app/src/ecom_crawler/rule_trial.py`、`app/src/ecom_crawler/runtime/rule.py`、`app/src/ecom_crawler/page_preview.py`、`app/src/ecom_crawler/web/{app,tasks_api,schemas}.py`、`app/schemas/openapi.json`、`app/tests/test_page_preview.py` |
| T2 预览入口、结果呈现与交付 | Codex | VERIFIED | `app/frontend/src/features/preview/{PagePreviewProvider,PagePreviewWindow,PagePreviewWindow.test,RuleTrialDialog}.tsx`、`app/frontend/src/features/sites/TaskCsvPreview.tsx`、`app/frontend/src/features/workbench/RealtimeProductTable.tsx`、`app/frontend/src/lib/{apiSystem,apiTypes}.ts`、本页及 `docs/19-采集规则与任务运行时.md` |

沿用 FastAPI、React、页面预览和现有归档。规则版本取运行记录的绑定，复用完整商品提取。归档缺失时告知操作者按需开启归档。在线补抓、草稿编辑和跨版本试跑分别由后续工作处理。

## 验收

- 采集结果的普通链接按用户设置打开。新标签页模式可用商品地址旁的内部预览按钮。原页预览可打开试跑弹窗，宽屏及窄屏可滚动查看结果、关闭并回到原页。候选命中数、获选状态和字段校验问题可见。默认省略值，明确点击后可预览摘要。
- 归档须属于当前运行，抓取时间须匹配预览，正文摘要须匹配记录。请求入口及归档最终 URL 均处于规则来源和路径范围内。绑定规则文件的版本和摘要须匹配这条运行记录。共用归档被后来的运行替换时，提示当前样本不可用。
- 使用实际归档正文和同一规则得到与离线试跑一致的结果。缺失、超限、归属冲突、规则漂移及挑战页均有可见反馈。试跑不联网，不更新任务或运行数据，可在只读服务使用。
- 使用本地合成归档覆盖请求校验、权限与只读边界、取值一致性、弹窗操作和错误反馈。证据保留在仓库外。

## 验证记录

2026-12-21，Windows、Python 3.13.13。以 `73cbde1` 和本规格工作区改动为验证版本。

| 范围 | 实测结果 |
| --- | --- |
| API 与数据边界 | `api` 527 项通过，包含 OpenAPI 快照、归档归属、时间和正文摘要、规则漂移、地址范围、超限、访问验证页、只读部署和跨来源写入拦截。合成归档的价格为 25 USD，与离线报告一致，运行记录及归档保持原样 |
| CLI 与规则 | CLI 模块 27 项、规则组 149 项通过。Ruff 通过 |
| 前端 | 59 个受影响文件的 521 项测试通过，lint、设计契约、格式检查、类型检查和生产构建通过 |
| 浏览器 | Chromium 156 在 1280×900、390×620、320×480 的只读临时实例中，从运行详情的采集结果打开原页并试跑。核对默认隐藏值、展开后价格为 25 USD、键盘可滚动到末尾、关闭后焦点返回。桌面复现共用归档被替换，接口返回 409 且弹窗提示刷新。三种尺寸的弹窗 axe 检查均无违规，截图已由实现代理查看 |
| 工作台入口 | `python scripts/serve_dev.py restart` 后，[工作台](http://127.0.0.1:8765/workbench) 返回 200，OpenAPI 包含试跑路由。临时 8766 实例在检查后关闭 |

浏览器截图、运行日志和复跑脚本保存在仓库外的 `workbench/spec-176-rule-trial-20261221/`。8765 当前账本没有自有原页归档的采集运行，成功及冲突场景使用隔离的本地合成归档。实时商品列表覆盖在前端测试范围内，真实浏览器从运行详情验证。

2026-12-21，项目方收到上述验收边界和证据后确认提交。

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api --jobs 4 -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -k test_cli. -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py rules -q
python -m uv run --project app --extra dev --frozen ruff check app
npm --prefix app/frontend run test:changed
npm --prefix app/frontend run lint
npm --prefix app/frontend run design:check
npm --prefix app/frontend run format:check
npm --prefix app/frontend run build
```
