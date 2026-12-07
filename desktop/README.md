# Desktop（Electron）

这是 `ai-ecom-crawler` 的可选 Electron 桌面壳。它只承载窗口、首次运行环境检查和 FastAPI 子进程；依赖优先复用本机已有环境，缺失时再由 `resources/setup` 部署脚本安装到托管目录。

## 当前切片

> 状态：P1／P2、图标、未签名 NSIS，以及依赖扫描／位置选择已实现待验收（2026-12-04）。开发与打包版 E2E 通过；本机 NSIS 安装、静默安装、启动和卸载已实测，清理环境后 `/S` 默认按当前用户安装。干净机器、升级、真实采集／AI 构建、代码签名和自动更新未验证。

- Windows 10／11 x64 便携目录。
- 首次运行环境检查：必需项阻断启动，可选项显示降级。
- 已有依赖扫描：`app/.venv`、仓库根 `.venv`、`crawl-base`、项目／同级仓库／OpenCode／Claude／Agents／Codex 技能目录、`ms-playwright`、系统 Chrome／Edge 和 PATH 中的 OpenCode。
- 手动位置：虚拟环境、技能目录、浏览器目录／系统 Chrome／Edge、OpenCode 可执行文件；选择保存到 `desktop-config.json`，可恢复自动检测。
- 网络设置：安装代理和浏览器下载源（`PLAYWRIGHT_DOWNLOAD_HOST`），不修改系统或全局包管理器配置。
- `runtime`／`browser` 安装：uv、托管 Python、虚拟环境、后端依赖和 Patchright Chromium；已有兼容浏览器时跳过重复下载。
- 技能同步：固定 GitHub 提交、镜像回退、归档 SHA256 校验，只安装 `skills/` 到托管目录。
- 已有数据目录：识别 `tasks.db`，用户确认后原地使用，不移动或覆盖。
- OpenCode 缺失时给出官方安装说明入口，不自动下载或保存密钥。
- 应用图标：蜘蛛与蛛网，窗口和安装包使用同一图标；任务栏图标随 exe。WebUI 的 favicon 和页眉品牌块由同一脚本生成线描版（无底色，favicon 带只在深色标签栏可见的白色外轮廓），桌面图标保持完整蜘蛛／蛛网。
- sidecar：随机回环端口、随机访问密钥、健康检查、登录、`ECOM_BUILD_SKILLS_DIR`、浏览器环境变量和退出回收。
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

首次运行会打开环境检查页。检查页会先扫描本机已有 Python／技能／浏览器／OpenCode；通过后可以直接启动，不需要为了通过检查再安装一份。调试时可以用独立的托管目录，避免污染本机数据：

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
node dist/setup/cli.js check --python "C:\path\to\venv\Scripts\python.exe" `
  --skills-dir "C:\path\to\skills" `
  --browser-executable "C:\Program Files\Google\Chrome\Application\chrome.exe" `
  --proxy "http://127.0.0.1:7890" `
  --browser-download-host "https://cdn.npmmirror.com/binaries/playwright" `
  --json
```

默认托管目录在 Windows 是 `%LOCALAPPDATA%\ai-ecom-crawler`；可用 `--home` 或 `ECOM_DESKTOP_HOME` 覆盖。数据目录默认是 `<home>\data`，可用 `--data-root` 或 `ECOM_DESKTOP_DATA` 覆盖。

安装清单在 `resources/setup/manifest.json`。uv 下载地址和 SHA256 必须固定；技能来源、提交和归档哈希在 `resources/setup/skills.lock.json` 固定，默认使用 GitHub 归档和 `gh-proxy.com` 镜像，失败时回退原站。Gitee 归档匿名下载会返回登录页，因此不作为归档源；Gitee 仍可用于浏览和 clone。`codex-model-config` 是归档中的空子模块，脚本会保留空目录并在日志中提示。

### 已有依赖、浏览器与代理

- 检查页中的“依赖位置”显示最终路径和来源（手动选择／托管目录／自动检测／PATH／系统浏览器）。
- Python 只接受能导入 `ecom_crawler`、`fastapi`、`uvicorn` 的环境；外部 venv 标记“未记录锁文件哈希”，但不阻断启动。
- `scrapling install` 从 0.5.2 起执行 `python -m patchright install chromium`，浏览器落在 `%LOCALAPPDATA%\ms-playwright`；本应用浏览器适配器和 Scrapling stealth 都使用 Patchright。检测到缓存目录后会按目录识别为可用；如果运行时 Patchright 找不到对应版本，应改选系统 Chrome／Edge 或补齐 Patchright 浏览器。
- “选 Chrome／Edge”保存系统浏览器可执行文件；sidecar 设置 `ECOM_BROWSER_EXECUTABLE` 和 `SCRAPLING_EXECUTABLE_PATH`，应用和 Scrapling 配置默认使用它，规则中显式设置的 `executable_path`／`real_chrome` 仍优先。
- 浏览器下载源可填 `https://cdn.npmmirror.com/binaries/playwright`（2026-12-04 核对 cft 156.0.8078.4 与 159.0.8154.6 可下载）。镜像可能落后于未来版本，失败时改用官方源或代理。
- 网络代理写入 `desktop-config.json`，通过子进程环境传给 uv、技能和浏览器安装；不会写系统代理、Git、npm 或 pip 全局配置。日志不打印带认证信息的代理 URL。

## 测试

```powershell
npm run typecheck
npm test
npm run build
```

E2E 使用 Electron + Playwright。托管环境用例需要指向一个已安装运行环境的托管目录；自动复用用例在本机存在 `app/.venv` 时运行；其余用例覆盖打包版、技能同步和无 Python 阻断：

```powershell
$env:ECOM_E2E_HOME = "C:\path\to\desktop-home"
$env:ECOM_E2E_PACKAGED = "C:\path\to\release\win-unpacked\AI Ecom Crawler.exe"
$env:ECOM_E2E_SKILLS = "1"
npm run test:e2e
```

当前桌面单测为 4 个文件、15 项；E2E 为 6 项。没有 Windows 干净环境或真实模型凭据时，只运行单元测试和便携目录走查；不要用 mock 结果替代手工验收。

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

产物是 `release/AI Ecom Crawler-Setup-<version>-x64.exe` 和 `.blockmap`。安装器按当前用户安装，不自动提权；未签名时 Windows SmartScreen 会提示。2026-12-04 本机实测 `/S`、`/S /currentuser` 安装、启动、关闭回收和卸载通过，卸载保留 `%LOCALAPPDATA%\ai-ecom-crawler` 数据与 `%APPDATA%\ai-ecom-crawler-desktop` 配置；干净机器、升级和图形向导尚未验证。
