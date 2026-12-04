---
title: Electron 核心打包与环境部署设计
document_type: design
status: accepted
updated: 2026-12-04
---

# Electron 核心打包与环境部署设计

> **状态（2026-12-04）**：方向已由项目方确认；P1 已实现待验收（[SPEC-102](specs/SPEC-102.md) `implemented`），P2 技能同步、OpenCode 引导和已有数据目录确认已实现待验收（[SPEC-104](specs/SPEC-104.md) `implemented`），蜘蛛图标和未签名 NSIS 安装包已实现待验收（[SPEC-105](specs/SPEC-105.md) `implemented`；本机安装、静默安装和卸载已实测），已有依赖扫描、系统浏览器和网络设置已实现待验收（[SPEC-106](specs/SPEC-106.md) `implemented`）。首版只做 Windows；Python、Chromium、OpenCode 和构建技能不由 Electron 包内置。代码签名和自动更新仍为后续切片。

## 用途与边界

本文定义 Electron 桌面壳如何打包、首次运行如何检查环境、部署脚本如何安装依赖，以及后端如何作为受管子进程启动。它补充[部署与迁移指南](94-部署与迁移指南.md)的 Electron 章节，不改变现有 FastAPI API、任务账本、规则运行时和前端页面。

覆盖范围：

- Electron 核心包的内容和目录布局。
- 首次运行的环境检查、状态分级和引导安装。
- 部署脚本的检查、安装、修复、技能同步和回滚。
- 托管 Python、虚拟环境、Chromium、OpenCode 和技能的目录与清单。
- Electron 启动 FastAPI、登录、加载工作台和退出回收。
- 数据目录选择、旧数据导入和升级边界。
- 已有依赖扫描、手动位置、系统浏览器、安装代理和浏览器下载源。
- Windows 便携目录到 NSIS 安装包的交付顺序。

不覆盖：

- 不实现自动点击、验证码代答、登录或付费内容绕过。
- 不把模型 API Key、Cookie、浏览器 profile 打进安装包。
- 不在首版实现 Linux／macOS 安装包、代码签名、自动更新或系统服务。
- 不改变现有 Web／局域网入口和 API 认证模型。
- 不把 OpenCode 会话迁移、浏览器指纹或代理策略改成桌面专用实现。
- 不在本切片实现完整数据迁移向导；只定义导入边界和只读核对路径。

## 总体架构

```mermaid
flowchart TB
    subgraph Core["Electron 核心包"]
        Main["主进程<br/>窗口、生命周期、日志"]
        Setup["本地环境检查页<br/>不依赖 FastAPI"]
        Preload["preload<br/>受限 IPC"]
        Frontend["frontend/dist"]
        BackendSrc["后端源码<br/>pyproject.toml / uv.lock"]
        Manifest["环境与来源清单"]
    end

    subgraph Managed["托管环境（部署脚本安装）"]
        UV["uv"]
        Python["托管 Python"]
        Venv["虚拟环境<br/>后端依赖"]
        Browser["Patchright Chromium<br/>或系统 Chrome/Edge"]
        OpenCode["OpenCode<br/>可选"]
        Skills["构建技能<br/>固定提交"]
    end

    subgraph Data["用户数据"]
        DB["tasks.db"]
        Rules["rules/"]
        Out["out/"]
        Logs["logs/"]
    end

    Setup --> Main
    Main -->|"检查"| Managed
    Main -->|"启动"| BackendSrc
    BackendSrc --> Venv
    Venv --> Python
    Main -->|"加载"| Frontend
    Main -->|"随机端口 + 密钥"| BackendSrc
    BackendSrc --> DB
    BackendSrc --> Rules
    BackendSrc --> Out
    BackendSrc --> Browser
    BackendSrc --> OpenCode
    BackendSrc --> Skills
    Main --> Logs
```

核心包和托管环境是两条独立的更新线：Electron 版本跟随后端源码和前端构建；Python、Chromium、OpenCode 和技能由环境清单锁定，可单独修复或升级。

## 包布局

```text
desktop/
  package.json
  electron-builder.yml
  src/
    main/                  Electron 主进程、窗口、sidecar、日志
    preload/               受限 IPC 桥
    setup/                 本地环境检查与安装进度页
  resources/
    backend/
      app/
        src/ecom_crawler/  后端源码
        pyproject.toml
        uv.lock
        schemas/
        frontend/dist/     前端构建产物
    setup/
      manifest.json        版本、下载源、SHA256、允许的域名
      cli.mjs              check / install / repair / skills sync
      checks.mjs           环境检查实现
      sources.json         镜像、代理、技能来源
      skills.lock.json     固定提交、归档哈希、文件清单
```

- 后端源码放在 `resources/backend/app`，保持 FastAPI 现有的 `app/frontend/dist` 相对布局，避免首版修改前端静态目录解析。
- 如果后续打包布局变化，再给后端增加 `--frontend-dist` 或环境变量覆盖；本切片不先加配置项。
- `resources/setup` 只包含检查、安装和清单逻辑，不包含模型密钥、浏览器 profile 或用户数据。
- Electron 的 `asar` 只打包壳和本地检查页；`extraResources` 放后端源码、前端构建和 setup 资源，保证 Python 能读取。

## 托管目录与清单

推荐目录（Windows）：

```text
%LOCALAPPDATA%\ai-ecom-crawler\
  runtime\
    uv\uv.exe
    python\                 uv 管理的解释器
    venv\                   后端虚拟环境
    browsers\               Patchright Chromium
    opencode\opencode.exe   可选
  skills\                   托管构建技能
  cache\                    下载缓存
  environment.json          环境清单
  logs\                     安装和服务日志
```

```text
<用户选择的数据根>\          默认在托管目录下，也可指向已有数据
  tasks.db
  rules\
  out\
```

- `ECOM_DESKTOP_HOME` 可覆盖托管目录；测试和便携版用它隔离环境。
- 数据根由用户选择；默认不把账本放进 Electron 的 `userData`，避免与窗口配置、缓存混在一起。
- 环境清单用临时文件写入后原子替换；内容只包含路径、版本、锁文件哈希和检查结果，不包含 token、Cookie 或模型密钥。

清单示例：

```json
{
  "schema": 1,
  "core_version": "0.1.0",
  "platform": "win32-x64",
  "updated_at": "2026-12-04T00:00:00Z",
  "uv": { "path": "runtime/uv/uv.exe", "version": "0.13.9", "sha256": "..." },
  "python": { "path": "runtime/python/3.13", "version": "3.13.x", "managed_by": "uv" },
  "venv": { "path": "runtime/venv", "lock_sha256": "...", "synced_at": "..." },
  "browser": { "kind": "patchright", "path": "runtime/browsers", "version": "..." },
  "opencode": { "path": "runtime/opencode/opencode.exe", "version": "2.3.2", "status": "ok" },
  "skills": { "source": "github", "ref": "<commit>", "sha256": "...", "path": "skills" },
  "checks": { "runtime": "ok", "browser": "ok", "build": "missing" }
}
```

## 首次运行流程

```mermaid
flowchart TD
    A["启动 Electron"] --> B["加载本地环境检查页"]
    B --> C["读取 environment.json + 实时检查"]
    C --> D{"必需项通过？"}
    D -- "否" --> E["显示缺失项、影响、修复入口"]
    E --> F{"用户选择安装或修复？"}
    F -- "是" --> G["运行部署脚本<br/>显示进度和日志"]
    G --> C
    F -- "否" --> H["停留在检查页<br/>不启动后端"]
    D -- "是" --> I["分配随机回环端口和访问密钥"]
    I --> J["从托管虚拟环境启动 FastAPI"]
    J --> K{"健康检查通过？"}
    K -- "否" --> L["显示退出码、日志和重试"]
    K -- "是" --> M["同一会话调用登录接口"]
    M --> N["加载 /workbench"]
    N --> O{"可选项缺失？"}
    O -- "是" --> P["在工作台显示降级提示"]
    O -- "否" --> Q["正常使用"]
```

首次运行必须能在没有 Python、Chromium 和 OpenCode 的机器上打开检查页；检查页由 Electron 本地加载，不能依赖 FastAPI。

## 环境检查

| 检查项 | 级别 | 检查方式 | 缺失时的行为 |
| --- | --- | --- | --- |
| Windows 版本与架构 | 必需 | `process.platform`、`process.arch`、系统版本 | 阻止启动并说明支持范围 |
| 核心资源 | 必需 | 检查 `frontend/dist/index.html`、后端源码和清单 | 阻止启动，提示重装或修复核心包 |
| 托管目录可写 | 必需 | 创建临时文件并删除 | 阻止启动，提示选择目录或修权限 |
| 数据根可写 | 必需 | 创建临时文件并删除 | 阻止启动，提示选择数据目录 |
| 磁盘空间 | 必需 | 读取可用空间，低于阈值警告 | 低空间阻止安装；运行前仅警告 |
| `uv` | 必需 | 执行 `uv --version`，匹配清单 | 阻止启动，引导安装 |
| 托管 Python | 必需 | 执行 Python，检查版本 >=3.11 | 阻止启动，引导安装 |
| 虚拟环境与锁文件 | 必需 | 检查 venv、`uv.lock` 哈希、导入 smoke | 阻止启动，引导同步或修复 |
| SQLite 账本 | 必需 | 存在时做轻量 `PRAGMA quick_check` | 损坏时只读提示和备份恢复入口 |
| 回环端口 | 必需 | 主进程分配空闲端口 | 失败时重试并显示错误 |
| Chromium／Patchright | 功能 | 检查托管浏览器路径或系统 Chrome／Edge | 允许启动；浏览器采集不可用 |
| OpenCode | 功能 | 执行 `opencode --version` 或读取清单 | 允许启动；AI 构建不可用 |
| 模型 provider | 功能 | 检查 OpenCode 配置是否存在；不读取密钥 | 允许启动；构建前提示配置 |
| 构建技能 | 功能 | 检查托管技能清单和哈希 | 允许启动；构建质量降级警告 |
| 系统工具 | 可选 | 检查 `git`、`curl`、`rg`、`jq`、`tar` | 仅提示，部分构建技能不可用 |
| 代理出口 | 可选 | 非阻塞探测；不在启动时强制联网 | 提示，不阻止静态运行 |

检查结果统一为 `ok`、`missing`、`outdated`、`unverified`、`blocked`。`unverified` 表示无法判断但不等于通过，界面不能把它画成绿色。

## 环境检查状态机

```mermaid
stateDiagram-v2
    [*] --> Checking
    Checking --> Ready: 必需项通过
    Checking --> NeedsSetup: 必需项缺失
    Checking --> Degraded: 仅可选项缺失
    NeedsSetup --> Installing: 用户确认安装
    Installing --> Checking: 安装完成或重试
    Installing --> Failed: 下载/校验/安装失败
    Failed --> NeedsSetup: 保留旧版本
    Ready --> Running: 启动后端
    Degraded --> Running: 启动后端（降级）
    Running --> Stopped: 用户退出或后端退出
    Stopped --> Checking: 重新启动
```

- 安装失败时保留旧环境和旧清单，不把半成品写进 `environment.json`。
- 用户关闭安装页时，下载缓存可以保留；下次从校验步骤继续，不从头重复下载。
- `Degraded` 必须显示具体缺什么、影响哪个功能、如何修复，不能只说“环境异常”。

## 部署脚本

部署脚本是 Electron 和手动安装共用的唯一安装逻辑，不能桌面端一套、命令行一套。

### 命令

```text
setup check --json
setup install --profile runtime
setup install --profile browser
setup install --profile build
setup repair --component uv|python|venv|browser
setup skills sync
```

- `runtime`：uv、托管 Python、虚拟环境、后端依赖。
- `browser`：`runtime` + Patchright Chromium。
- `build`：在 `runtime` 基础上检查 OpenCode 并给出安装引导；构建技能用独立的 `skills sync` 安装。没有模型凭据时仍算环境可用，只标记构建未配置。
- `full`：`runtime` + `browser` + `build` 检查；技能仍需显式同步。
- 所有命令支持 `--json`、`--dry-run`、`--force`、`--proxy`、`--home` 和 `--log`；默认不删除用户数据。

### 安装步骤

1. 预检：平台、目录权限、磁盘空间、网络和代理；输出可机读结果。
2. 下载：按 `manifest.json` 的固定 URL 和 SHA256 下载到 `cache/`；支持断点续传和镜像。
3. 校验：哈希不匹配立即停止，不执行下载内容。
4. 解压：先解压到临时目录，检查文件清单和可执行权限。
5. 安装：用目录切换或原子替换安装新版本；保留上一版本用于回滚。
6. 同步：对 `uv` 托管的 Python 执行 `uv sync --project <backend> --frozen`，使用 `UV_PROJECT_ENVIRONMENT` 指向托管 venv。
7. 浏览器：执行 `python -m patchright install chromium`，`PLAYWRIGHT_BROWSERS_PATH` 指向托管目录；失败不破坏已安装的 Python 环境。
8. 技能：按 `skills.lock.json` 下载并校验，解压到临时目录后原子替换。
9. 写入清单：记录版本、路径、哈希、时间和检查结果；写临时文件后原子替换。
10. 后置检查：重新执行检查，失败时保留旧清单并报告。

### 幂等与回滚

- 已满足的组件跳过；`--repair` 才重装指定组件，`--force` 才允许覆盖不匹配版本。
- 每次安装保留上一版本目录和清单；失败时恢复旧目录，不把用户环境留在半安装状态。
- 下载缓存和临时目录可清理；清理不能删除 `data/`、`rules/`、`out/` 或用户技能。
- 脚本退出码：`0` 成功，`2` 可预期失败（缺网络、校验失败、权限不足），`130` 用户中断；Electron 按退出码显示不同反馈。

### 来源与镜像

- `manifest.json` 固定组件版本、URL、SHA256 和允许的域名；脚本不接受任意 URL。
- `uv`、Python、PyPI、Playwright／Patchright 和技能源分别支持镜像或代理配置；镜像只影响下载，不改变校验。
- 技能源：GitHub `https://github.com/xuchaoxin1375/skills-for-developer` 的固定提交归档为主，`gh-proxy.com` 镜像优先、GitHub 原站回退；Gitee `https://gitee.com/xuchaoxin1375/skills-for-developer` 可用于浏览和 clone，但匿名归档下载返回登录页，不作为归档源。固定提交，不使用浮动分支，安装前校验归档 SHA256。
- 下载失败按错误类型分流：超时、403、429、5xx、哈希不匹配分别记录，不无限重试，不在失败后静默换到未登记源。

### 安全边界

- 不执行 `curl | sh`、不运行远程脚本、不调用未登记的系统包管理器。
- 不静默提权；需要系统级依赖时显示命令和影响，由用户自行确认。
- 不把 token、Cookie、模型 Key、代理凭据写入日志或环境清单。
- 安装过程只写托管目录和用户选择的数据根；不写全局 `site-packages`、系统 PATH 或用户主目录中的其他文件。

## 技能同步

- 技能是构建 Agent 的输入，不是运行期依赖；缺失时只影响 AI 构建，不影响已有规则运行。
- `skills.lock.json` 记录来源、提交、归档 SHA256、文件清单和抓取时间；Electron 包只带锁文件，不带技能正文。
- 安装到 `skills/`，通过 `ECOM_BUILD_SKILLS_DIR` 指向；用户已有的全局技能根仍按现有只读规则处理，环境页展示实际生效的根目录。
- 更新必须显式点击“同步技能”，显示来源、提交和变更摘要；不在每次启动时拉取最新。
- 离线或校验失败时保留旧技能，AI 构建继续使用旧版本并显示警告；不能静默使用未校验内容。

## Electron 启动链

```mermaid
sequenceDiagram
    participant U as 用户
    participant E as Electron 主进程
    participant S as 环境检查页
    participant B as FastAPI 子进程
    participant W as 工作台窗口

    U->>E: 启动应用
    E->>S: 加载本地检查页
    E->>E: 读取清单并执行检查
    alt 必需项缺失
        E->>S: 显示缺失项和安装入口
        U->>S: 确认安装
        S->>E: 运行部署脚本
        E->>E: 更新清单并重新检查
    end
    E->>E: 分配随机端口和访问密钥
    E->>B: 启动 ecom_crawler serve
    E->>B: 轮询 /api/health
    B-->>E: 健康
    E->>B: POST /api/auth/login
    B-->>E: 会话 Cookie
    E->>W: loadURL /workbench
    U->>W: 正常使用
    U->>E: 关闭窗口
    E->>B: 优雅停止
    E->>E: 回收子进程树并写日志
```

- 端口由主进程分配，不使用固定 8765；同一台机器可以同时运行 Web 实例和桌面实例，但账本路径必须不同，避免两个进程写同一个 SQLite。
- 访问密钥只存在于主进程内存和子进程环境，不写入窗口、日志或清单。
- 登录复用现有 `/api/auth/login`，通过同一 Electron session 保存 Cookie；不新增免认证接口。
- 窗口加载失败时显示 HTTP 状态、后端日志位置和重试按钮，不直接显示空白页。

## 数据目录与导入

- 首次运行提供两个选项：新建数据目录，或导入已有的本地 Web 数据目录。
- 导入前检查 `tasks.db`、`rules/`、`out/` 的存在和可读性；默认复制到新数据根，不移动源目录。
- 导入时先做账本一致性备份；如果源目录正在被服务写入，先停止源服务再复制。
- 路径变化可能影响历史构建工作区和规则中的绝对路径；导入后先只读打开工作台、任务详情和导出，确认后再启动写入。
- 不自动覆盖已有账本；冲突时要求用户选择新目录、备份后替换或取消。
- 升级沿用[部署与迁移指南](94-部署与迁移指南.md)的备份、迁移和回滚步骤。

## 日志、崩溃与退出

- 后端 stdout／stderr 写入 `logs/backend-<date>.log`，安装日志写入 `logs/setup-<date>.log`；按大小轮转，默认保留有限份数。
- 后端异常退出时显示退出码和日志入口，允许重试；连续崩溃超过阈值后停止自动重启，避免循环。
- 窗口关闭时先发送优雅停止信号，等待后端收尾；超时后终止进程树。Windows 使用 `taskkill /T`，POSIX 使用进程组。
- Electron 使用单实例锁；第二次启动聚焦已有窗口，不创建第二个后端。
- 退出不删除数据；卸载时默认保留数据目录，另行确认才清理 runtime 和缓存。

## Windows 打包与分发

- 已交付便携目录、蜘蛛图标和未签名 NSIS 安装包：Electron 可执行文件、`resources/`、setup 资源和按用户安装的安装器；2026-12-04 本机安装、静默安装、启动和卸载已实测，代码签名、自动更新、干净机器和升级仍需后续验收。
- 安装包使用 `electron-builder`，`asar` 打包壳，`extraResources` 放后端源码、前端构建和 setup 资源。
- 首版不做代码签名和自动更新；安装包会触发 Windows SmartScreen 提示，发布说明必须写明。
- 卸载默认保留 `tasks.db`、`rules/`、`out/` 和用户配置；runtime、缓存和技能可另行清理。
- 安装包不写系统 PATH、不注册系统服务、不修改全局 Python 环境。

## 失败与降级

| 缺失项 | 影响 | 界面行为 | 允许的操作 |
| --- | --- | --- | --- |
| Python／uv／venv | 后端无法启动 | 必需项阻断，显示安装进度 | 运行 runtime 安装或修复 |
| 前端产物 | 工作台无法加载 | 阻断，提示核心包损坏 | 重装或修复核心包 |
| 数据目录不可写 | 无法创建账本和输出 | 阻断，要求选择目录 | 重新选择或修权限 |
| Chromium | 浏览器规则不可用 | 启动后警告 | 安装 browser 配置或使用系统 Chrome／Edge |
| OpenCode | AI 构建不可用 | 启动后警告 | 安装 build 配置或指向已有二进制 |
| 模型 provider | 构建请求失败 | 构建前提示 | 按文档配置 OpenCode |
| 构建技能 | 构建质量下降 | 警告，不阻断运行 | 同步固定版本技能 |
| 代理不可达 | 目标站点请求失败 | 运行或构建时提示 | 检查登记、出口和网络 |
| 账本损坏 | 历史不可读 | 只读或阻断 | 备份后恢复，不自动重建 |

## 安全与隐私

- 只绑定回环地址；不因为桌面壳而开放局域网。
- 随机访问密钥 + 现有会话 Cookie；不把密钥写入 URL、日志、崩溃报告或环境清单。
- 不读取或上传用户浏览器 Cookie、模型 Key 和代理凭据；导入只处理账本、规则和输出。
- 下载内容必须固定版本和哈希；脚本只执行内置安装步骤，不执行用户输入的命令。
- 安装日志对路径和 token 做脱敏；错误报告默认只在本机保存。

## 测试与验收

- 单元测试：版本比较、哈希校验、清单读写、路径解析、检查状态聚合、退出码映射。
- 集成测试：临时 `ECOM_DESKTOP_HOME` 下执行 `check`、`install --dry-run`、重复安装、校验失败、断点续跑和回滚。
- Electron E2E：使用 Playwright 的 Electron 支持启动应用，验证环境缺失页、安装入口、sidecar 启停、登录 Cookie、窗口加载、单实例和退出回收。
- 手动验收：Windows 10／11 干净环境安装便携版，至少验证静态任务、浏览器任务、历史导出和可选 AI 构建；AI 构建按模型费用授权另测。
- 安全验收：哈希不匹配不执行、日志无 token、无静默提权、无全局 PATH 修改、导入不覆盖旧数据。
- 真实安装包由 [SPEC-105](specs/SPEC-105.md) 承接；2026-12-04 本机安装、静默安装和卸载已实测，签名、自动更新、干净机器和升级不在本切片验收。

## 分阶段实施

| 阶段 | 内容 | 完成判据 |
| --- | --- | --- |
| P0 | ADR、设计、SPEC-102 | 边界、检查项、目录和 AC 可评审 |
| P1 | Electron 空壳、本地检查页、sidecar 启停、登录和工作台加载 | 便携目录可启动，必需项缺失时阻断，退出无孤儿进程 |
| P2 | 部署脚本 runtime／browser、技能同步、OpenCode 引导、已有数据目录确认 | 干净机器可安装 Python、venv、Chromium；技能固定版本可同步；已有账本可确认后原地使用 |
| P2.5 | 已有依赖扫描、手动位置、系统浏览器、代理与浏览器下载源 | 空托管目录可复用现有 venv／技能／浏览器；可选择系统 Chrome／Edge；网络设置可保存 |
| P3 | OpenCode 自动安装、数据复制迁移、技能增量更新 | 另行规格；不默认静默下载或覆盖用户数据 |
| P4 | 蜘蛛图标、未签名 NSIS 安装包 | 图标与安装器可生成；本机安装／静默安装／卸载已实测，升级和干净机器验收仍需 |
| P5 | 代码签名、自动更新 | 另行规格和发布验收 |

## 未决项

- OpenCode 的固定下载地址、版本矩阵和二进制哈希需要按发布渠道核实；首版可以先检测已有安装，缺失时给出官方安装引导。
- 技能仓库的 Gitee 归档匿名下载会返回登录页，当前固定使用 GitHub 归档加 `gh-proxy.com` 镜像；`codex-model-config` 是空子模块，尚未自动拉取。归档中的许可证和技能数量已在同步日志和契约中记录。
- Python 镜像、PyPI 镜像和 Patchright 下载镜像的默认值需要按目标网络环境确认。
- Windows 代码签名证书、SmartScreen 和自动更新渠道尚未确定。
- 安装页的视觉和信息层级已随 P1 落地，仍待用户验收；错误态、窄屏和安装进度细节未单独走查。
- 后端源码随包分发是否符合最终闭源分发策略，需要项目方确认；若不允许，再评估 PyInstaller／Nuitka。

## 关联文档

- [ADR 0045：Electron 桌面壳与环境自检](adr/0045-Electron桌面壳与环境自检.md)
- [SPEC-102：Electron 核心壳与环境自检](specs/SPEC-102.md)
- [部署与迁移指南](94-部署与迁移指南.md)
- [构建环境与依赖基线](20-构建环境与依赖基线.md)
- [构建 Agent Harness 集成与使用说明](37-构建Agent-Harness集成与使用说明.md)
- [ADR 0041：前端路由切换为路径式](adr/0041-前端路由切换为路径式.md)
- [开发实例管理与前端热更新](50-开发实例与前端热更新.md)
