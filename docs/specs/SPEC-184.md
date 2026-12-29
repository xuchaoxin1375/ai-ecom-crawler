---
title: 通用人工采集真实站点走查修复
spec_id: SPEC-184
document_type: spec
status: verified
owner: OpenCode
design: ../146-通用人工采集真实站点走查与修复设计.md
updated: 2026-12-29
visual_review: 2026-12-29 在 8765 对任务 n-6927ed09828b（mylussocasa）真实走查；默认适应宽度预览、遮挡层隐藏、行选择器 20 行、下一页点选、草稿重开恢复试跑证据均实际查看；证据在仓库外 workbench/manual-mylussocasa-20261229/。
---

# SPEC-184 通用人工采集真实站点走查修复

在任务 `n-6927ed09828b` 上以人类操作员身份编写通用人工采集规则时发现：预览依赖用户浏览器加载站点外部样式与字体、固定遮挡层挡住页面、窄预览只能看到侧栏、行点选会把内部唯一 ID 当行、重开草稿丢失试跑证据、翻页不能点选以及入口与规则提示不准确。本切片修复这些影响编写闭环的交互与读模型问题，不扩大 P0 采集范围。

## 任务与边界

| 任务 | 负责人 | 状态 | 允许修改 |
| --- | --- | --- | --- |
| T1 预览样式内联、预览缓存与试跑恢复读模型 | OpenCode | VERIFIED | `app/src/ecom_crawler/manual/sampling.py`、`app/src/ecom_crawler/manual/service.py`、`app/tests/test_manual_samples.py`、`app/tests/test_manual_trials.py` |
| T2 前端点选、预览缩放、遮挡层隐藏、翻页点选与入口告警 | OpenCode | VERIFIED | `app/frontend/src/features/manual/` 中相关组件、脚本、测试与 `app/frontend/src/lib/apiManual.ts` |
| T3 规则页签人工候选文案与验证标签 | OpenCode | VERIFIED | `app/frontend/src/features/workbench/WorkbenchTaskRulesTab.tsx`、`ruleVersions.ts`、`ManualCandidateActivation.test.tsx` |
| T4 设计、规格与索引收口 | OpenCode | VERIFIED | `docs/127`、`docs/146`、`docs/specs/SPEC-184.md`、`docs/specs/README.md`、`docs/15-交接.md`、`docs/README.md` |

不在范围：`manual-v1` schema、试跑与运行求值、商品任务路径、规则版本清理政策、真实图片代理、模型调用；不改变 P0 支持的站点类型与翻页类型。

## 验收条件

- **AC-01 行切换定位到重复行容器（MUST）**：点选商品卡片内部图片或标题时，候选行选择器指向同级重复的卡片容器而不是内部唯一 ID 或图片；命中多行；表格单元格点击上移到 `tr`；行选择候选显示容器文本；确认后行数正确。
- **AC-02 预览不依赖浏览器访问站点且可直接阅读（MUST）**：样本创建时只抓取任务范围内的同站链接样式表（最多 3 个，单项 512 KiB、总计 1 MiB，经任务出口/限速/超时），内联并移除 `@import`／`@font-face`；跨站样式表不抓取；不向浏览器暴露外部样式链接；净化预览写入缓存并随样本读取、删除与淘汰清理；无站点样式的旧样本仍有回退。固定 cookie／模态遮挡层在预览内隐藏；预览默认「适应宽度」缩放整页，提供「100%」切换，仅 iframe 内纵向滚动，页面无横向溢出，浏览器侧无外部样式与字体请求、无控制台错误。
- **AC-03 重开草稿恢复试跑证据（MUST）**：`GET /api/manual-drafts/{draft_id}` 返回 `latest_trial` 及 `stale`／`stale_reasons`；无试跑为 `null`。编辑器打开草稿恢复最近结果：未过期证据允许直接发布而不重跑；过期证据标记旧结果并阻断发布。草稿修订、文档、样本或目标变化能在过期原因中体现。
- **AC-04 `next_link` 可从预览点选（MUST）**：`next_link` 翻页卡提供「在页面选择下一页链接」，选中后在预览点击下一页链接祖先 `a[href]`，优先使用 `rel`／`title`／`aria-label` 属性选择器；响应式重复但 href 相同的链接可得到稳定选择器；Esc 或再次点击取消，焦点回到触发按钮；输入框与验证入口保持等价。
- **AC-05 入口与规则页签提示一致（MUST）**：样本条始终显示正式运行入口，样本地址与入口不同（忽略末尾斜杠）时提示正式运行仍从任务入口开始；已有当前字段时点选菜单说明写入当前字段及新增字段入口；无当前规则时提示不再只要求“先完成接入构建”；首个通用采集候选按钮为「激活规则」，人工版本验证列显示「试跑证据」。
- **AC-06 验证与文档（MUST）**：后端测试覆盖样式内联/缓存/删除与 `latest_trial`；受影响后端分组、`ruff check app` 通过；前端相关测试与 `npm run verify` 通过；8765 实际入口用任务 `n-6927ed09828b` 重新走查预览、点选、翻页与草稿重开；文档链接、示例、导出检查通过。

## 验证方式与证据

- 后端：`python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py manual -q`、`api -k test_workbench -q`、`ruff check app`。
- 前端：`npm test -- src/features/manual/manualPicker.test.ts src/features/manual/ManualEditorPage.test.tsx src/features/manual/ManualCandidateActivation.test.tsx`、`npm run verify`。
- 真实入口：`python scripts/serve_dev.py restart` 后 8765 打开 `http://127.0.0.1:8765/tasks/n-6927ed09828b/manual/md-aaeccb0ad81240b9`；真实站点请求台账、截图和 JSON 记录在仓库外 `workbench/manual-mylussocasa-20261229/`。
- 文档：`python scripts/check_docs_links.py --require-tracked`、`python scripts/check_examples.py`、`python scripts/export_docs.py`、`python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip`。

## 验证记录

2026-12-29，Windows，Python 3.13，Node 24；真实站点访问经用户在本任务走查中授权，样本抓取使用任务代理 `127.0.0.1:7897`，请求台账在仓库外证据目录。

| 范围 | 实测结果 |
| --- | --- |
| 走查复现（修复前） | 任务入口 `/` 与样本 `/sofas.html` 不同且无告警；无浏览器站点网络时预览空白（`readyState=loading`），有网络时向站点发起 17 个样式/图片/字体请求并出现 6 条字体 CORS 错误；点选商品图片候选 `#image_0_4933 > img` 仅 1 行；预览面板 374px 宽固定 1280px 并出现内外两条纵向滚动；重开草稿显示 `TRIAL_REQUIRED`；`next_link` 无点选入口；规则页签人工版本显示“未验证”。 |
| 修复后真实入口 | 重新抓取样本：HTML + 2 个同站样式表经任务代理抓取，预览缓存 163,704 字节，含内联 `style[data-source]`，无 `<link>`／`@font-face`；浏览器无站点代理时预览 `readyState=interactive`、正常渲染、控制台 0 错误；默认适应宽度 `scale(0.292)` 整页可见，cookie 弹层 `display:none`；点选商品图片得到 `div.products.columns_4 > div`（命中 20 行）；点选下一页得到 `a[title="Next page"]`；100% 切换后 iframe 宽 1280px、容器横向滚动、纵向仅 iframe 内滚动；重开草稿恢复 `试跑 r2 · 通过` 与发布资格，发布同内容候选去重到 `2026.12.29-1`。 |
| 后端测试 | `manual -q`：126 项通过（含新增样式内联、预览缓存、`latest_trial` 恢复测试）；`api -k test_workbench -q`：125 项通过；`ruff check app` 通过 |
| 前端测试 | 定向 3 文件 28 项通过；`npm run verify`：`lint`、`typecheck`、`design:check`、130 个测试文件 922 项、`format:check`、`vite build` 全部通过 |
| 文档检查 | `check_docs_links.py --require-tracked`：346 个文件 3,734 条链接通过；`check_examples.py` 通过；`export_docs.py` 导出 358 个文件，`--check dist/ai-ecom-crawler-docs.zip` 复核通过 |
| 范围边界 | 不改 schema、运行器、商品任务与导出；图片仍由用户浏览器按安全 URL 加载；旧样本无预览缓存时回退为无站点样式预览；任务 `n-6927ed09828b` 的站点 URL、国家、代理使用本次走查值，草稿 `md-aaeccb0ad81240b9` 与已激活规则 `2026.12.29-1` 保留供用户验收。 |

2026-12-29 用户验收通过。

## 回退

按提交恢复 `sampling.py`／`service.py` 的样式内联、预览缓存与草稿 `latest_trial` 响应，以及前端 `manualPicker.ts`、`ManualPreview.tsx`、`ManualEditor.tsx`、`ManualSampleBar.tsx`、`ManualBlueprint.tsx`、`WorkbenchTaskRulesTab.tsx` 等改动与相关测试；样本侧车文件可随样本清理或保留，不涉及账本迁移。
