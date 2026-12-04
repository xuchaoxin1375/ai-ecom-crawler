# Desktop（Electron）

这是 `ai-ecom-crawler` 的可选 Electron 桌面壳。它只承载窗口、首次运行环境检查和 FastAPI 子进程；Python、Chromium、OpenCode 和构建技能由 `resources/setup` 的部署脚本安装到托管目录。

## 当前切片

> 状态：P1／P2、蜘蛛图标和未签名 NSIS 安装包已实现待验收（2026-12-04）。开发与打包版 E2E 通过；干净机器安装、真实采集／AI 构建、代码签名和自动更新未验证。

- Windows 10／11 x64 便携目录。
- 首次运行环境检查：必需项阻断启动，可选项显示降级。
- `runtime`／`browser` 安装：uv、托管 Python、虚拟环境、后端依赖和 Patchright Chromium。
- 技能同步：固定 GitHub 提交、镜像回退、归档 SHA256 校验，只安装 `skills/` 到托管目录。
- 已有数据目录：识别 `tasks.db`，用户确认后原地使用，不移动或覆盖。
- OpenCode 缺失时给出官方安装说明入口，不自动下载或保存密钥。
- 应用图标：蜘蛛与蛛网，窗口和安装包使用同一图标；任务栏图标随 exe。
- sidecar：随机回环端口、随机访问密钥、健康检查、登录、`ECOM_BUILD_SKILLS_DIR` 和退出回收。
- 不包含代码签名、自动更新和 OpenCode 自动安装。

## 开发

从仓库根目录执行：

```powershell
cd desktop
# 国内网络下载 Electron 时先设置镜像；海外环境可省略
$env:ELECTRON_MIRROR = "https://npmmirror.com/mirrors/electron/"
npm install
npm run build
npm start
```

首次运行会打开环境检查页。需要先安装运行环境时，点击“安装运行环境”；Chromium 需要“安装浏览器”。调试时可以用独立的托管目录，避免污染本机数据：

```powershell
$env:ECOM_DESKTOP_HOME = "C:\path\to\desktop-home"
npm start
```

后端源码默认使用仓库的 `app/`；打包后使用 `resources/backend/app`。前端 `dist` 必须已存在：

```powershell
cd app/frontend
npm run build
cd ..\..
```

## 检查与安装脚本

脚本编译到 `dist/setup/cli.js`，也可以直接用 Node 运行：

```powershell
node dist/setup/cli.js check --json
node dist/setup/cli.js install --profile runtime --dry-run
node dist/setup/cli.js install --profile runtime
node dist/setup/cli.js install --profile browser
node dist/setup/cli.js repair --component venv
node dist/setup/cli.js skills sync
```

默认托管目录在 Windows 是 `%LOCALAPPDATA%\ai-ecom-crawler`；可用 `--home` 或 `ECOM_DESKTOP_HOME` 覆盖。数据目录默认是 `<home>\data`，可用 `--data-root` 或 `ECOM_DESKTOP_DATA` 覆盖。

安装清单在 `resources/setup/manifest.json`。uv 下载地址和 SHA256 必须固定；技能来源、提交和归档哈希在 `resources/setup/skills.lock.json` 固定，默认使用 GitHub 归档和 `gh-proxy.com` 镜像，失败时回退原站。Gitee 归档匿名下载会返回登录页，因此不作为归档源；Gitee 仍可用于浏览和 clone。`codex-model-config` 是归档中的空子模块，脚本会保留空目录并在日志中提示。

## 测试

```powershell
npm run typecheck
npm test
npm run build
```

E2E 使用 Electron + Playwright。启动工作台的用例需要指向一个已安装运行环境的托管目录；缺省时该用例会跳过：

```powershell
$env:ECOM_E2E_HOME = "C:\path\to\desktop-home"
$env:ECOM_E2E_PACKAGED = "C:\path\to\release\win-unpacked\AI Ecom Crawler.exe"
npm run test:e2e
```

没有 Windows 干净环境或真实模型凭据时，只运行单元测试和便携目录走查；不要用 mock 结果替代手工验收。

## 图标

图标由 `scripts/generate_icon.py` 生成；脚本用 PEP 723 声明 Pillow，不写入后端运行依赖：

```powershell
npm run generate:icon
```

输出 `build/icon.png`、`build/icon.ico` 和 `resources/icon.png`。修改图形后重新生成再打包，不直接手改 ICO。

## 打包

便携目录：

```powershell
npm run package:dir
```

产物是 `release/win-unpacked/AI Ecom Crawler.exe`。

未签名 NSIS 安装包：

```powershell
$env:ELECTRON_MIRROR = "https://npmmirror.com/mirrors/electron/"
$env:ELECTRON_BUILDER_BINARIES_MIRROR = "https://npmmirror.com/mirrors/electron-builder-binaries/"
npm run package:win
```

产物是 `release/AI Ecom Crawler-Setup-<version>-x64.exe` 和 `.blockmap`。安装器按当前用户安装，不自动提权；未签名时 Windows SmartScreen 会提示。干净机器安装、升级、卸载和静默安装尚未验证。
