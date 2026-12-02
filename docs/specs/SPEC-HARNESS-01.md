---
title: Harness 中立层 P0：descriptor、capabilities 与会话链接
spec_id: SPEC-HARNESS-01
document_type: spec
status: implemented
owner: OpenCode
design: ../adr/0037-构建Harness中立层与CLI接入.md
updated: 2026-12-02
---

# SPEC-HARNESS-01：Harness 中立层 P0

## 目标

在不改变 OpenCode 构建行为的前提下，把 Harness 的展示、能力和会话链接从业务层与 API 层收回到适配器边界，为后续 pi 或 CLI 适配器留下可替换的 seam。

本切片只做 P0：

- 定义 `HarnessDescriptor`、`HarnessCapabilities` 和中立会话引用。
- 增加 `HarnessProvider` 注册表和工厂，`BuildManager` 不再直接 import OpenCode 适配器。
- `builds` 增加 `harness_id`，旧记录按 `opencode` 兼容读取。
- 构建详情 API 返回 Harness 名称、能力和中立会话链接。
- 会话链接、OpenCode 事件映射和依赖桥从公共层移回 OpenCode 适配器；`BuildService` 按 capability 决定是否启动依赖桥。
- 前端使用 `harness.label` 和能力决定文案与动作，不再硬编码 OpenCode。

## 非目标

- 不接入 pi、CLI 或其他 Harness 到生产路径。
- 不重写 `build_models.py` 的模型发现和探测；模型目录抽离留到后续 spec。
- 不改变构建状态机、采集运行、规则 schema、导出和任务控制。
- 不改变 OpenCode 的服务启动方式、权限规则、依赖安装和现有 API 语义。
- 不实现多 Harness 并存；一次只启用一个 Harness，默认 OpenCode。
- 不删除旧 `session_id` 字段；只把它当不透明引用。

## 任务与边界

| 任务 | 负责人 | 可修改路径 | 不修改 | 依赖 | 完成判据 |
| --- | --- | --- | --- | --- | --- |
| T-01 中立契约 | OpenCode | `app/src/ecom_crawler/harness/contracts.py`、`app/src/ecom_crawler/harness/__init__.py`、`app/tests/test_harness.py` | 现有 `BuildTask`／`BuildSession` 字段语义 | ADR 0037 | `HarnessDescriptor`、`HarnessCapabilities`、`SessionRef` 有类型和测试；能力枚举能表达 `tool_boundary`／`abort_only`／`none` |
| T-02 Provider 与工厂 | OpenCode | `app/src/ecom_crawler/harness/provider.py`、`app/src/ecom_crawler/builds.py`、`app/tests/test_builds.py` | OpenCode 适配器内部协议 | T-01 | 默认仍为 OpenCode；`BuildManager` 不再直接 import `OpenCodeHttpAdapter`／`OpenCodeServer`；未配置的 Harness 返回明确错误 |
| T-03 账本与 API | OpenCode | `app/src/ecom_crawler/runtime/models.py`、`app/src/ecom_crawler/runtime/store.py`、`app/src/ecom_crawler/web/app.py`、`app/tests/test_builds.py` | 采集任务和导出字段 | T-01、T-02 | 新增 `builds.harness_id` 迁移；旧记录默认 `opencode`；构建详情返回 `harness` 和 `capabilities`；旧 API 字段保持兼容 |
| T-04 会话链接 | OpenCode | `app/src/ecom_crawler/harness/opencode.py`、`app/src/ecom_crawler/web/app.py`、`app/frontend/src/lib/api.ts`、`app/frontend/src/features/builds/BuildDetailPage.tsx`、对应测试 | 旧 `opencode-session` 响应字段可保留兼容 | T-01～T-03 | API 通过中立 `session_link` 生成链接；无会话、已取消、Web 未运行分别有明确 reason；前端文案使用 `harness.label`，不硬编码 OpenCode |
| T-05 事件与依赖桥 | OpenCode | `app/src/ecom_crawler/harness/events.py`、`app/src/ecom_crawler/harness/opencode_events.py`、`app/src/ecom_crawler/harness/service.py`、`app/tests/test_harness.py`、`app/tests/test_service.py` | 现有 trace 和消息格式 | T-01 | OpenCode 事件映射只出现在 OpenCode 适配器；`events.py` 只保留兼容 re-export；公共 `HarnessEvent` 不变；依赖桥只在 capability 允许时启动；无能力时明确跳过 |
| T-06 回归与证据 | OpenCode | `app/tests/`、`app/frontend/src/`、`docs/specs/`、`docs/15-交接.md` | 真实模型调用 | T-01～T-05 | 后端 `build`／`api` 分组、`ruff`、前端测试/lint/typecheck/format/build、8765 走查和文档检查通过 |

共享文件只由协调者更新；不修改 `docs/specs/README.md` 以外的索引结构，不新增第二套 Harness 插件目录。

## AC

| 编号 | 级别 | 判据 |
| --- | --- | --- |
| AC-01 | MUST | `HarnessDescriptor`、`HarnessCapabilities` 和 `SessionRef` 有明确类型；能力字段能表达暂停、权限、依赖、continue、fork、adopt、模型发现、会话链接和用量。 |
| AC-02 | MUST | 默认 Harness 仍为 OpenCode；`BuildManager` 不直接 import OpenCode 适配器或 Server；未知 Harness 或缺少必备能力时返回明确错误，不静默回退。 |
| AC-03 | MUST | `builds.harness_id` 可空迁移；旧记录读取为 `opencode`；新构建写入当前 Harness；现有 `session_id` 保持不透明兼容。 |
| AC-04 | MUST | 构建详情 API 返回 `harness: {id, label}` 和 `capabilities`；现有前端不因新增字段报错。 |
| AC-05 | MUST | 会话链接通过适配器／Provider 的中立方法返回；无会话、取消、外部 Web 不可用分别有 reason；前端使用 Harness label 生成文案，取消构建不显示失效链接。 |
| AC-06 | MUST | OpenCode 事件映射移入 OpenCode 适配器；公共事件名和 trace 不变；依赖桥仅在 capability 允许时启动，禁用时不产生后台线程或错误请求。 |
| AC-07 | MUST | 前端隐藏或禁用当前 Harness 不支持的动作；不出现 `if harness === "opencode"` 之类的业务分支。 |
| AC-08 | MUST | 后端 `build`／`api` 分组、`ruff`、前端测试、lint、typecheck、format、build、8765 走查和文档检查通过；不执行真实模型构建。 |

## 实施要点

### 中立契约

- `HarnessDescriptor`：`id`、`label`、`version`、`capabilities`。
- `HarnessCapabilities`：按 ADR 0037 的字段；默认值必须 fail closed。
- `SessionRef`：`harness_id`、`session_id`、`session_web_url`；`session_id` 只作不透明引用。
- 不把 OpenCode 的 `providerID`、`id`、`variant` 结构暴露到公共类型；模型目录抽离前，现有模型字典保持原样，避免本切片扩大范围。

### Provider 与工厂

- `HarnessProvider` 至少提供 `descriptor`、`create_adapter()`；默认注册 OpenCode。
- `BuildManager` 通过工厂创建适配器；未配置或未知 Harness 返回 `BuildError`，不退回 OpenCode。
- `ECOM_BUILD_HARNESS` 只接受已注册 ID；默认 `opencode`。
- `BuildSession.harness` 继续记录实际名称、版本和适配器版本。

### 账本与 API

- 迁移只加列：`builds.harness_id TEXT`；旧行读取时归一化为 `opencode`。
- 构建详情响应新增：
  - `harness: {"id": "...", "label": "..."}`；
  - `capabilities: {...}`；
  - `session_link: {"url": ..., "available": ..., "reason": ...}` 或兼容现有 `opencode-session` 端点。
- 保留旧 `session_id` 和现有 `opencode-session` 响应字段，前端可逐步切换。

### 会话链接

- OpenCode 的 `opencode_web_base_url()` 和 `opencode_session_url()` 只由 OpenCode Provider／Adapter 使用。
- `web/app.py` 不再 import OpenCode URL helper；API 只调用中立方法。
- 前端文案由 `harness.label` 和 capability 决定；取消构建和无会话分别显示原因，不生成链接。
- 外部 Web 未运行时只显示复制会话 ID，不把 127.0.0.1 链接当作可用。

### 事件与依赖桥

- OpenCode 事件映射移到 `harness/opencode/events.py`；公共 `HarnessEvent` 和现有事件类型不变。
- `BuildService` 只通过 `capabilities.dependency_requests` 决定是否启动依赖桥；无能力时不创建后台线程。
- OpenCode 的 pause-gate、权限和依赖文件桥仍留在 OpenCode 适配器内部。

## 验证

后端：

```powershell
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py api -q
python -m uv run --project app --extra dev --frozen --no-sync python app/tests/run.py build -q
python -m uv run --project app --extra dev --frozen --no-sync ruff check app
```

前端：

```powershell
cd app/frontend
npm run lint
npm run typecheck
npm test
npm run format:check
npm run build
```

文档：

```powershell
python scripts/check_docs_links.py --require-tracked
python scripts/export_docs.py
python scripts/export_docs.py --check dist/ai-ecom-crawler-docs.zip
```

## 证据与回滚

- 证据记录在仓库外 `workbench/harness-p0-20261202/`；至少包含 API 响应、前端截图、8765 走查记录和测试命令输出摘要。
- 回滚以代码回退为主：`harness_id` 只加列，旧代码可忽略；不删除旧 `session_id` 和 `opencode-session` 响应字段。
- 本切片不切换 Harness；出现 OpenCode 行为回归时直接回退 Provider 工厂，保留旧适配器路径。

## 实现记录（2026-12-02）

- 已新增 `harness/contracts.py`、`harness/provider.py`；OpenCode 仍是唯一注册的 Provider，`BuildManager` 通过 Provider 创建适配器。
- `builds.harness_id` 只加列并兼容读取；旧构建默认 `opencode`。构建详情返回 `harness` 和 `capabilities`。
- 会话链接改为 `/api/builds/{build_id}/session-link`，旧 `/opencode-session` 保留兼容；链接由 `HarnessProvider.session_link()` 或适配器提供。
- OpenCode 事件映射移到 `harness/opencode_events.py`；`harness/events.py` 只保留兼容 re-export。`BuildService` 按 `dependency_requests` capability 决定是否启动依赖桥。
- 前端使用 `harness.label` 生成会话文案，取消构建不生成失效链接。
- 后端 `build` 分组 176 项、`api` 分组 251 项、`ruff` 通过；前端 407 项测试、lint、typecheck、format:check、build 通过；OpenAPI 快照已更新。
- 8765 走查构建 `build-9ab87f718a95`：构建详情显示 OpenCode 标签和复制会话 ID；`GET /api/builds/{id}` 返回 `harness`／`capabilities`，`GET /session-link` 对已取消构建返回 `SESSION_DELETED`，不显示失效链接。
- 未执行：真实活跃会话的“在 OpenCode 中打开”点击；没有启动真实模型构建。该路径由 Provider 和组件测试覆盖，真实会话链接需在下一次有效构建后走查。

## 后续切片

- `SPEC-HARNESS-02`：模型目录、模型探测和设置页按 Harness 分开。
- `SPEC-HARNESS-03`：CLI 适配器、进程生命周期、NDJSON 解析和假 CLI 契约测试。
- pi 适配器在 CLI／原生接入边界稳定后另立 spec；没有审批和沙箱能力时只能作为受控试验。
