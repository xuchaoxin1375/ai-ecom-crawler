---
title: 可见浏览器协助（构建与采集）
spec_id: SPEC-93
document_type: spec
status: verified
owner: OpenCode
design: ../93-接入构建可见浏览器协助设计.md
updated: 2026-12-03
---

# SPEC-93：可见浏览器协助（构建与采集）

## 目标

把“允许有头浏览器”做成任务级许可，默认关闭；同一许可约束接入构建和采集运行。关闭时禁止有头；开启时 `browser`／`stealth` 引擎使用可见窗口，操作员可自行选择是否协助。规则仍决定获取引擎，任务许可只决定窗口是否可见。

## 非目标

- 不实现自动点击、验证码代答、登录、付费或地区限制绕过。
- 不实现“等待人工验证 → 继续”的实时状态机。
- 不实现跨任务共享 profile、clearance 或 Cookie。
- 不新增每次运行的强制有头／无头第二开关。
- 不改变规则 schema、代理、出口和浏览器指纹选项。
- 不把有头作为无人值守站点的默认。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 规格与设计 | OpenCode | `docs/93-接入构建可见浏览器协助设计.md`、`docs/specs/SPEC-93.md`、`docs/specs/README.md`、`docs/README.md` | 其他历史设计、ADR | 方向确认 | 设计、AC 和边界可查 |
| T-02 任务字段与迁移 | OpenCode | `app/src/ecom_crawler/runtime/models.py`、`runtime/store.py`、`web/app.py`、`app/tests/test_workbench.py` | 任务状态机、规则加载 | T-01 | `browser_assist` 创建、编辑、克隆、旧库迁移和 API 回显通过 |
| T-03 启动门禁与预览 | OpenCode | `app/src/ecom_crawler/web/app.py`、`app/tests/test_workbench.py`、`app/schemas/openapi.json` | 运行期 fetcher、规则 schema | T-02 | 静态、无头、有头、`HEADFUL_FORBIDDEN` 四种预览通过；运行快照写入 `Task.input` |
| T-04 运行期覆盖 | OpenCode | `app/src/ecom_crawler/runtime/worker.py`、`app/src/ecom_crawler/execution.py`、`app/tests/test_stealth.py` | 挑战求解、规则 schema、浏览器指纹 | T-02 | `browser`／`stealth` 按任务许可覆盖 headless；缺失时沿用规则 |
| T-05 构建期许可 | OpenCode | `app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` | 构建队列、Harness、规则 schema | T-02 | `build_assist` 从任务派生；简报开启／关闭文案；规则要求有头但许可关闭时验证拒绝 |
| T-06 前端交互 | OpenCode | `app/frontend/src/lib/api.ts`、`features/workbench/WorkbenchTaskDialog.tsx`、`WorkbenchStartDialogs.tsx`、`features/builds/BuildDetailPage.tsx`、对应测试 | 工作台树、运行控制 | T-02、T-03 | 任务新建／编辑复选框；启动预览浏览器模式；构建详情提示；1280／390 无横向溢出 |
| T-07 验证与文档 | OpenCode | 本 spec、`docs/15-交接.md`、`app/README.md`、`app/schemas/openapi.json`、相关测试 | 历史验收、真实运行数据 | T-02～T-06 | 后端 `api`／`build`／`runtime`、前端全量、文档和 OpenAPI 通过；8765 走查记录 |

共享文件（`docs/15-交接.md`、`docs/specs/README.md`、`docs/README.md`、`AGENTS.md`）由协调者更新。本切片不创建真实构建、不调用模型、不修改真实采集数据。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | 新建和编辑任务表单提供“允许有头浏览器（操作员在场时可选）”复选框，默认不勾选；保存后任务定义回显正确；克隆任务复制该字段。 |
| AC-02 | MUST | `workbench_task_defs` 增加 `browser_assist`，旧库启动时自动加列并默认 0；不丢失已有任务、规则、运行和构建数据。 |
| AC-03 | MUST | 启动预览返回生效后的浏览器模式：`static` 不需要；`browser`／`stealth` 且许可关闭为无头；许可开启为有头；规则要求有头但许可关闭时 `can_start=false` 且存在 `HEADFUL_FORBIDDEN`。 |
| AC-04 | MUST | 规则要求有头但任务许可关闭时，`POST /api/workbench/tasks/{node_id}/start` 返回 409 `HEADFUL_FORBIDDEN`，不创建运行。 |
| AC-05 | MUST | 任务许可写入运行快照 `Task.input.browser_assist` 和 `request_json`；worker 对 `stealth` 按许可覆盖 headless，对 `browser` 在许可开启时沿用规则、许可关闭时强制无头；字段缺失时沿用规则默认。 |
| AC-06 | MUST | 首次接入构建的 `build_assist` 从任务许可派生；简报开启时允许有界 `--headful`，关闭时禁止 `--headful` 并要求无头规则；候选规则要求有头但许可关闭时宿主验证拒绝。 |
| AC-07 | MUST | 构建详情在 `build_assist=true` 时显示有头协助提示；未开启不显示。 |
| AC-08 | MUST | 后端 `api`／`build`／`runtime` 分组、`ruff`、前端全量测试／lint／typecheck／format／build、文档链接／示例／导出和 OpenAPI 快照通过；8765 在 1280／390 走查任务表单、启动预览和构建详情，无页面级横向溢出、控制台无项目错误。 |

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py runtime -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
python -m uv run --project app python app/tools/export_openapi.py
```

前端：

```powershell
cd app/frontend
npm test
npm run lint
npm run typecheck
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/check_examples.py
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

真实入口：

- 8765 打开 `http://127.0.0.1:8765/workbench`，新建或编辑任务，确认复选框默认关闭、可开启、保存后回显。
- 用无头规则任务打开启动预览，确认许可关闭显示无头；开启任务许可后显示有头提示。
- 用规则要求有头的任务在许可关闭时确认启动被阻断，错误码为 `HEADFUL_FORBIDDEN`。
- 不启动真实模型构建；有头窗口和真实挑战站按站点与费用授权另测。

## 证据

- 设计：[可见浏览器协助（构建与采集）设计](../93-接入构建可见浏览器协助设计.md)。
- 后端：`api` 分组 225 项、`build` 分组 133 项、`runtime` 分组 124 项通过；`ruff check app` 通过；OpenAPI 快照已重生成，`api` 组的快照校验通过。新增用例覆盖任务 `browser_assist` 创建／编辑、启动预览静态／无头／有头／阻断、`HEADFUL_FORBIDDEN`、构建简报开启／关闭，以及 worker 对 `stealth` 的有头覆盖和 `browser` 的规则跟随／许可关闭强制无头。
- 前端：72 个测试文件、449 项通过；`lint`、`typecheck`、`format:check`、`build` 通过。新增用例覆盖新建任务的复选框和请求体、启动预览有头提示、构建详情提示。
- 8765 走查（2026-12-03，重启后自动迁移旧库并加载新后端和 `dist`）：打开验收临时任务 `n-e6b73226b75d` 的「编辑任务」，复选框默认关闭，勾选并保存后 API 返回 `browser_assist=true`，再次重启后仍保留；再次打开「接入并生成规则？」确认框，显示“任务允许有头浏览器：接入构建可使用可见窗口，操作员可在场协助”，不再提供构建级复选框。390 宽度下确认框 `scrollWidth=clientWidth=364`，页面无横向溢出；工作台重载控制台无项目错误。
- 未覆盖：没有启动真实接入构建或调用模型，因此没有真实 `build_assist=true` 的构建详情提示走查；有头浏览器窗口、真实挑战站和 `HEADFUL_FORBIDDEN` 的真实页面点击未在本轮执行，分别由组件、API 和单元测试覆盖。
- 用户验收：2026-12-03 验收通过；验收范围为任务级开关、运行期有头语义、启动阻断和构建简报。临时验收任务 `n-e6b73226b75d` 已删除，任务树恢复原状；真实有头窗口和挑战站保留为后续站点实测缺口。

## 风险与回滚

- 有头浏览器需要运行服务的本机桌面；远程、容器或无桌面环境启动会失败。界面必须写清“本机桌面”和“操作员可选”，不能承诺无人值守。
- 任务许可覆盖规则默认，可能让原本无头的规则开窗；这是显式许可的结果，预览必须展示生效模式。
- 规则要求有头但许可关闭时拒绝启动，而不是静默改无头；避免验证模式与运行模式不一致。
- 旧运行缺少 `browser_assist` 时沿用规则默认，避免升级后改变历史运行行为。
- 回滚：移除任务字段、启动门禁、worker 覆盖和前端开关；已有运行快照中的字段可忽略。
