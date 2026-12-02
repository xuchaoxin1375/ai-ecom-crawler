---
title: 构建 Harness 中立层与 CLI 接入
document_type: adr
status: Accepted
validation: partial
updated: 2026-12-02
---

# ADR 0037：构建 Harness 中立层与 CLI 接入

## 状态与适用范围

**Accepted**（2026-12-02，验证 partial）。本 ADR 决定构建 Harness 的中立契约、能力声明、Provider／Adapter 分层，以及 CLI 类 Harness 的接入边界。它只覆盖构建期 Agent；采集运行、规则 schema、任务状态机、导出契约和运行期执行器不变。P0 中立层已由 [SPEC-HARNESS-01](../specs/SPEC-HARNESS-01.md) 实现；pi、CLI 适配器和模型目录抽离尚未实现。

本 ADR 只定接口和迁移顺序，不授权切换到 pi 或其他 Harness 进入生产。真正切换前，必须按“能力矩阵”和“验证”章节逐项取证；缺少审批、暂停或沙箱能力的 Harness 只能作为受控试验，不能伪装成 OpenCode 的对等替代。

## 背景

[ADR 0005](0005-构建Agent与Harness契约.md) 和 [ADR 0006](0006-构建Harness选型与集成方式.md) 已经定下“Harness 可替换、构建期与执行期分离”的方向。`HarnessAdapter` 也是正确的 seam：`BuildService` 和 `BuildManager` 通过它启动、发送指令、订阅事件、暂停、取消和收集产物。

但当前实现仍有几处把 OpenCode 当成唯一 Harness：

- `builds.py` 直接 import `OpenCodeHttpAdapter`、`OpenCodeServer` 和 `OpenCodeError`，默认适配器写死。
- `build_models.py` 直接启动 OpenCode、读 `/api/model`、运行 OpenCode 探测插件。
- `web/app.py` 直接 import `opencode_session_url`，由 API 层拼 OpenCode Web 链接。
- `harness/service.py` 无条件启动依赖桥；依赖桥读取的是 OpenCode 工作区文件协议。
- `harness/events.py` 把 OpenCode 事件名写进公共事件归一化层。
- `BuildRecord` 只有不透明的 `session_id`，没有 `harness_id`；前端文案硬编码“OpenCode”。
- `BuildTask.extra` 同时承载宿主数据、OpenCode 权限、skills 和会话标题，边界不清楚。

这些问题不影响 OpenCode 单独运行，但会让第二个 Harness 的接入变成在业务层和 UI 里到处加分支。

CLI 的吸引力在于通用性：大多数 Harness 都提供 `run`、`exec` 或 `-p` 类一次性命令，通常还能输出 JSON／NDJSON。CLI 适合做低成本的第二适配器，但它是**粗粒度传输**：通常没有逐工具审批、工具边界暂停、结构化事件、会话 fork、实时 token 用量和模型元数据。把业务契约建在 CLI 文本上，会把“Harness 差异”变成“日志解析差异”。

## 决策

### Provider 与 Adapter 分开

新增 `HarnessProvider`，一个 Harness 一个 Provider。Provider 负责与具体构建无关的能力：

- 声明 `descriptor` 和 `capabilities`；
- 创建一次构建使用的 `HarnessAdapter`；
- 提供模型目录、模型探测和默认模型；
- 解析 Harness 专属配置和 CLI 参数；
- 提供 Harness 的展示名称和版本。

`HarnessAdapter` 继续负责一次构建的生命周期：启动、发送指令、事件、暂停／恢复、取消、审批、依赖请求、产物收集、关闭和会话链接。`BuildManager`、`BuildService`、API 和 UI 只依赖中立契约，不 import 任何具体 Harness 的客户端、Server 或事件名。

```mermaid
flowchart TB
  UI["Web UI / API<br/>只认中立契约"]
  BM["BuildManager<br/>编排、验证、安装、运行"]
  HP["HarnessProvider<br/>descriptor + capabilities + factory"]
  A1["OpenCode 原生适配器<br/>HTTP / SSE"]
  A2["Pi 原生适配器<br/>RPC / SDK"]
  A3["CLI 适配器<br/>subprocess + JSON / NDJSON"]
  UI --> BM
  BM --> HP
  HP --> A1
  HP --> A2
  HP --> A3
```

### 用能力声明差异，不做最小公倍数

能力不是布尔开关堆叠，而是可降级的模式：

```python
@dataclass(frozen=True)
class HarnessCapabilities:
    pause_mode: Literal["tool_boundary", "abort_only", "none"]
    permissions: Literal["native_ask", "host_policy", "none"]
    dependency_requests: bool
    continue_session: bool
    fork_session: bool
    adopt_session: bool
    model_discovery: bool
    model_probe: bool
    session_link: bool
    usage: bool
```

- `tool_boundary` 表示可以在工具调用边界暂停；`abort_only` 只能中断当前执行；`none` 只能取消或等待结束。
- `native_ask` 表示 Harness 自身有审批请求；`host_policy` 表示宿主在启动前或工具边界外做策略控制；`none` 表示没有可靠审批。
- UI 和 `BuildService` 按能力隐藏、禁用或降级，不根据 Harness 名称写分支。
- 不支持的能力必须 fail closed：返回 `HarnessUnsupportedError` 或明确的 `409`，不能静默假装成功。

### 中立类型

建议把以下类型放在 `harness/contracts.py`，由所有适配器共享：

```python
@dataclass(frozen=True)
class HarnessDescriptor:
    id: str
    label: str
    version: str | None
    capabilities: HarnessCapabilities


@dataclass(frozen=True)
class SessionRef:
    harness_id: str
    session_id: str
    web_url: str | None = None


@dataclass(frozen=True)
class ModelRef:
    provider: str
    model: str
    variant: str | None = None

    def __str__(self) -> str:
        suffix = f"#{self.variant}" if self.variant else ""
        return f"{self.provider}/{self.model}{suffix}"
```

- `SessionRef.session_id` 是不透明引用。OpenCode 可以填 `ses_...`，CLI 可以填进程运行 ID 或原生 session id。
- `ModelRef` 以字符串 `provider/model#variant` 为稳定标识；具体 Harness 在内部转换成 `providerID/id/variant`、CLI 参数或其他格式。
- `HarnessEvent` 保持现在的公共结构；OpenCode 事件映射移到 `harness/opencode/events.py`，CLI 输出解析放在 CLI 适配器内部。
- `BuildTask` 增加中立的 `agent` 字段，承载 Harness、模型和选项；`extra` 只放宿主数据（代理登记、技能清单、规则归属等），不再作为 Harness 私有字段的倾倒场。

### Provider 接口

```python
class HarnessProvider(Protocol):
    descriptor: HarnessDescriptor

    def create_adapter(self) -> HarnessAdapter: ...
    def default_model(self) -> ModelRef | None: ...
    def list_models(self) -> list[ModelInfo]: ...
    def probe_model(self, model: ModelRef) -> ModelProbeResult: ...
    def session_link(self, session: SessionRef) -> str | None: ...
```

`session_link` 也可以放在 Adapter 上；如果链接只依赖会话而不依赖 Provider 进程，放在 Adapter 上更直接。无论放哪一层，API 和前端都只调用中立方法。

### CLI 适配器

CLI 作为独立适配器实现，不污染原生适配器：

```python
@dataclass(frozen=True)
class CliProfile:
    command: tuple[str, ...]
    prompt_mode: Literal["stdin", "arg", "file"]
    output: Literal["text", "json", "ndjson"]
    session_flag: str | None
    resume_flag: str | None
    model_flag: str | None
    cwd: str
```

`CliHarnessAdapter` 负责：

- 用独立进程组启动，限制工作目录、环境变量、超时和输出大小；
- 把 stdout／stderr 转成中立事件：`process_started`、`log`、`message_delta`、`finished`、`process_exited`；
- 有 JSON／NDJSON 时才解析结构化的消息和工具事件；纯文本输出不要伪造 `tool_started`；
- 退出码、`out/result.json` 和产物收集仍由宿主负责；
- 取消用终止进程树，不把 `SIGSTOP` 之类包装成“暂停”；
- 继续会话只在 CLI 明确支持 `--continue`／session id 时开放；否则用 replay 新建一轮；
- 权限和依赖请求默认 `none`：CLI 通常不能在运行中审批，只能预授权、预装依赖或失败后重跑。

CLI 适配器适合一次性构建：prompt 写入文件或 stdin，进程跑完，宿主验证产物。它不适合需要逐工具审批、fork、工具边界暂停的交互式修复；这些能力应由原生适配器提供。

### 能力矩阵

下表是接入时的核对起点，不是对 pi 当前版本的最终结论；每次接入都要以官方接口和本机冒烟重新核对。

| 能力 | OpenCode 原生 | pi 原生／RPC | 通用 CLI |
| --- | --- | --- | --- |
| 启动、发送指令、事件流、取消、收集产物、关闭 | 有 | 按接口核对 | 有，事件可能只有文本 |
| 工具边界暂停 | 有 | 按接口核对 | 无；通常只能中断 |
| 原生审批 | 有 | ADR 0006 当前判断为无 | 无；通常靠预授权参数 |
| 依赖请求桥 | 有 | 按接口核对 | 无；预装或失败后重跑 |
| 继续已结束会话 | 有 | 按接口核对 | 仅当 CLI 有 resume |
| fork 会话 | 有 | 按接口核对 | 通常无；用 replay 替代 |
| 跨重启接管 | 有 | 按接口核对 | 通常无 |
| 模型发现／探测 | 有 | 按接口核对 | 可能只有模型列表命令 |
| 会话链接 | Web 链接 | 按产品核对 | 通常无 |
| 实时用量 | 有 | 按接口核对 | 通常只有结束时汇总 |

### 持久化与兼容

- `builds` 增加 `harness_id TEXT`，旧记录回填 `opencode`；`session_id` 继续作为不透明引用保留，避免大规模改列。
- `build-task.json` 增加中立的 `harness` 描述和 `agent` 配置；不写入 OpenCode 私有字段。
- `out/result.json` 继续记录 Harness 名称、版本和模型；旧构建读取时缺 `harness_id` 视为 `opencode`。
- API 的构建详情增加 `harness: {id, label}` 和 `capabilities`；会话链接改为中立字段，不再暴露 `opencode_session_url`。
- 前端使用 `harness.label` 和 capability 决定文案与按钮，例如“在 OpenCode 中打开”改为“在 Agent Harness 中打开”或按 label 生成。

### 配置与切换

- 配置入口使用 `ECOM_BUILD_HARNESS`（环境变量）或账本设置，由 `HarnessProvider` 注册表解析；未配置时仍为 `opencode`。
- 模型池按 Harness 分开保存；切换 Harness 时不能直接把 OpenCode 的模型引用套到 pi 或 CLI。
- CLI 适配器可以有独立的 profile 配置（命令、输出格式、resume 参数），但只由 Provider 读取，不进入 `BuildManager`。
- 生产切换前先跑 OpenCode 回归：同一构建、同一规则验证、同一产物和同一错误分类都不能退化。

## 迁移顺序

这是有依赖关系的顺序，不要求一次完成：

1. **ADR 与接口冻结**：确认 `HarnessProvider`、`HarnessDescriptor`、capabilities、`SessionRef`、`ModelRef` 和中立事件；先不写生产代码。
2. **加 `harness_id` 和 descriptor**：API、账本和 UI 先能显示 Harness 名称与能力；OpenCode 行为不变。
3. **收回会话链接和文案**：把 `opencode_session_url`、`opencode_web_base_url` 移到 OpenCode Provider／Adapter；前端改用中立字段。
4. **收回事件映射和依赖桥**：OpenCode 事件映射进入 `harness/opencode/`；`BuildService` 只在 capability 允许时启动依赖桥。
5. **抽模型目录与探测**：`BuildModelPool` 继续保存 `provider/model#variant` 字符串，具体发现和探测由 `HarnessProvider` 实现。
6. **加 CLI 适配器**：用假 CLI 脚本覆盖启动、NDJSON、超时、取消、非零退出、产物收集和错误分类。
7. **加 pi 适配器**：只启用它真实支持的能力；缺审批／沙箱时用独立 worktree、独立 OS 用户或容器补边界。
8. **按能力矩阵验收后再切换**：没有通过的能力保持禁用，不以“先跑起来”代替安全和控制验收。

## 替代方案

| 方案 | 不采用的原因 |
| --- | --- |
| 继续只支持 OpenCode | 实现最简单，但用户已经明确要尝试 pi；后续每次切换都会扩散分支 |
| 所有 Harness 都只走 CLI | CLI 最通用，但会丢失结构化事件、审批、暂停、continue、fork 和实时用量；安全和 UI 都会退化 |
| 只做 ACP／stdio | ACP 比 CLI 结构化，但不是所有 Harness 都支持；作为第二传输层保留，不作为唯一契约 |
| 做一个最小公倍数接口 | 会隐藏 Harness 差异，迫使 UI 假装不支持的能力存在；最终还是在业务层加分支 |
| 一次性重写所有适配器 | 风险大且没有收益；当前 OpenCode 路径已验收，应先收回泄漏点再增加第二个适配器 |

## 后果与风险

- 抽象层会增加代码量，但收益来自“第二个 Harness 不改业务层”；如果最终不接第二个 Harness，这层抽象不值得继续扩张。
- CLI 适配器的安全边界弱于原生审批。pi 按 ADR 0006 当前判断没有内置审批和沙箱，不能仅靠 prompt 或 CLI 参数约束 `shell`。
- 模型引用、模型目录和设置页需要按 Harness 分开；切换时可能需要重新配置模型池。
- 事件归一化和会话链接会从公共层移走，短期需要同步 API、前端和测试。
- CLI 输出格式可能随版本变化；解析器需要版本记录、失败关闭和契约测试。
- 旧构建的 `session_id` 仍然是不透明值；缺少 `harness_id` 时按 OpenCode 兼容读取，不能反推其他 Harness。

## 验证

- **OpenCode 回归**：现有构建、继续、fork、暂停、取消、审批、依赖、trace 和模型配置测试保持通过；API 和 UI 行为不变。
- **契约测试**：为一个 fake Harness 编写共享适配器契约测试，覆盖启动、事件、取消、产物、关闭、能力缺失和错误关闭。
- **CLI 契约测试**：用假 CLI 脚本覆盖 stdout／stderr、NDJSON、超时、取消、非零退出、畸形输出和产物收集。
- **能力测试**：`pause_mode=none` 时 UI 不显示暂停；`session_link=false` 时不生成链接；`dependency_requests=false` 时不启动依赖桥。
- **真实冒烟**：OpenCode 用隔离账本和临时工作区跑一次构建；pi／CLI 只在受控环境跑，不接触生产账本和真实站点。
- **切换验收**：同一站点、同一规则和同一宿主验证下，产物、错误分类、预算和清理行为与 OpenCode 对照；差异写入能力矩阵。

## 复审条件

- 确认长期只使用 OpenCode，不再接入第二个 Harness：停止扩张抽象，保留现有 Adapter 即可。
- pi 或 CLI 无法提供构建所需的权限／隔离边界：只允许在独立用户、容器或 VM 中作为试验，不进入默认路径。
- CLI 输出格式或模型目录频繁变化：优先改用原生 API／RPC，CLI 只保留一次性构建。
- `HarnessProvider` 接口开始出现大量 Harness 专属参数：说明抽象层次不对，回到 Provider 内部，不继续扩大公共接口。
- 模型池按 Harness 分开后设置页复杂度明显上升：重新评估是否需要多 Harness 并存，或改为一次只启用一个 Harness。

## 参考

- [ADR 0005：构建 Agent 与 Harness 契约](0005-构建Agent与Harness契约.md)
- [ADR 0006：构建 Harness 选型与集成方式](0006-构建Harness选型与集成方式.md)
- [构建 Agent Harness 集成与使用说明](../37-构建Agent-Harness集成与使用说明.md)
- [构建环境与依赖基线](../20-构建环境与依赖基线.md)
- [Agent 对话时间线与输入提示词设计](../83-Agent对话时间线与输入提示词设计.md)
