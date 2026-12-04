import { spawn } from "node:child_process";
import crypto from "node:crypto";
import { existsSync } from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";

import { app, BrowserWindow, dialog, ipcMain, session, shell } from "electron";

import { checkEnvironment, createDefaultCheckDeps } from "../shared/env/check";
import { runCommand } from "../shared/exec";
import { normalizeNetworkSettings } from "../shared/network";
import { defaultDesktopHome } from "../shared/paths";
import { countSkillFiles } from "../shared/skills";
import type {
  EnvReport,
  NetworkSettings,
  ResourceKind,
  ResourceOverrides,
} from "../shared/types";
import { inspectDataRoot } from "./data-root";
import { findFreePort, startSidecar, type Sidecar } from "./sidecar";

interface DesktopConfig {
  dataRoot?: string;
  resources?: ResourceOverrides;
  proxy?: string;
  browserDownloadHost?: string;
}

type InstallProfile = "runtime" | "browser" | "build" | "full";

const home = process.env.ECOM_DESKTOP_HOME || defaultDesktopHome();
let dataRoot = process.env.ECOM_DESKTOP_DATA || path.join(home, "data");
let backendRoot = "";
let config: DesktopConfig = {};
let setupWindow: BrowserWindow | null = null;
let workbenchWindow: BrowserWindow | null = null;
let sidecar: Sidecar | null = null;
let quitting = false;

function configPath(): string {
  const configured = process.env.ECOM_DESKTOP_CONFIG?.trim();
  if (configured) return path.resolve(configured);
  return path.join(app.getPath("userData"), "desktop-config.json");
}

function resolveBackendRoot(): string {
  const configured = process.env.ECOM_DESKTOP_BACKEND?.trim();
  if (configured) return path.resolve(configured);
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "backend", "app");
  }
  return path.resolve(app.getAppPath(), "..", "app");
}

function resolveSetupDir(): string {
  if (app.isPackaged) return path.join(process.resourcesPath, "setup");
  return path.join(app.getAppPath(), "resources", "setup");
}

function windowIconPath(): string {
  if (app.isPackaged) return path.join(process.resourcesPath, "icon.png");
  return path.join(app.getAppPath(), "resources", "icon.png");
}

function logsRoot(): string {
  return path.join(home, "logs");
}

async function loadConfig(): Promise<DesktopConfig> {
  try {
    return JSON.parse(await fs.readFile(configPath(), "utf8")) as DesktopConfig;
  } catch {
    return {};
  }
}

async function saveConfig(): Promise<void> {
  await fs.mkdir(path.dirname(configPath()), { recursive: true });
  await fs.writeFile(configPath(), `${JSON.stringify(config, null, 2)}\n`, "utf8");
}

function executableCommand(file: string, args: string[]): [string, string[]] {
  if (process.platform === "win32" && /\.(cmd|bat)$/i.test(file)) {
    return [process.env.ComSpec || "cmd.exe", ["/d", "/s", "/c", file, ...args]];
  }
  if (process.platform === "win32" && /\.ps1$/i.test(file)) {
    return [
      "powershell.exe",
      ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", file, ...args],
    ];
  }
  return [file, args];
}

async function runCheck(): Promise<EnvReport> {
  return checkEnvironment(
    { home, dataRoot, backendRoot, overrides: config.resources },
    createDefaultCheckDeps(),
  );
}

function pythonFromDirectory(directory: string): string | null {
  const candidates = process.platform === "win32"
    ? [path.join(directory, "Scripts", "python.exe"), path.join(directory, "python.exe")]
    : [path.join(directory, "bin", "python"), path.join(directory, "python")];
  return candidates.find((candidate) => existsSync(candidate)) ?? null;
}

async function describeExecutable(file: string): Promise<string | null> {
  const [command, args] = executableCommand(file, ["--version"]);
  const result = await runCommand(command, args, { timeoutMs: 8_000 });
  if (result.code !== 0) return null;
  return (result.stdout || result.stderr).trim().split(/\r?\n/)[0] || "可执行";
}

async function chooseResource(kind: ResourceKind): Promise<EnvReport | null> {
  const parent = setupWindow && !setupWindow.isDestroyed() ? setupWindow : undefined;
  const dialogOptions: Electron.OpenDialogOptions = {
    title: "选择依赖位置",
    properties: ["openDirectory"],
  };
  if (kind === "opencode") {
    dialogOptions.properties = ["openFile"];
    dialogOptions.filters = [{ name: "OpenCode", extensions: ["exe", "cmd", "bat", "ps1"] }];
    dialogOptions.title = "选择 OpenCode 可执行文件";
  } else if (kind === "browser-executable") {
    dialogOptions.properties = ["openFile"];
    dialogOptions.filters = [{ name: "Chrome／Edge", extensions: ["exe"] }];
    dialogOptions.title = "选择系统浏览器可执行文件";
  }
  const result = parent
    ? await dialog.showOpenDialog(parent, dialogOptions)
    : await dialog.showOpenDialog(dialogOptions);
  if (result.canceled || !result.filePaths[0]) return null;
  const selected = result.filePaths[0];
  const next: ResourceOverrides = { ...config.resources };

  if (kind === "python") {
    const pythonPath = pythonFromDirectory(selected);
    if (!pythonPath) {
      await dialog.showMessageBox({
        type: "error",
        title: "虚拟环境不可用",
        message: "所选目录中没有找到虚拟环境 Python。",
        detail: "请选择包含 Scripts/python.exe 或 bin/python 的虚拟环境目录。",
      });
      return null;
    }
    next.pythonPath = pythonPath;
    next.venvRoot = selected;
  } else if (kind === "skills") {
    const count = await countSkillFiles(selected);
    if (count === 0) {
      await dialog.showMessageBox({
        type: "error",
        title: "技能目录不可用",
        message: "所选目录中没有找到 SKILL.md。",
        detail: selected,
      });
      return null;
    }
    next.skillsRoot = selected;
  } else if (kind === "browser") {
    const entries = await fs.readdir(selected).catch(() => [] as string[]);
    if (!entries.some((entry) => /^(chromium|chrome)-/i.test(entry))) {
      await dialog.showMessageBox({
        type: "error",
        title: "浏览器目录不可用",
        message: "所选目录中没有找到 Chromium 或 Chrome。",
        detail: "请选择 ms-playwright、Patchright 或托管浏览器根目录。",
      });
      return null;
    }
    next.browserRoot = selected;
    delete next.browserExecutable;
  } else if (kind === "browser-executable") {
    if (!existsSync(selected)) {
      await dialog.showMessageBox({
        type: "error",
        title: "浏览器不可用",
        message: "所选文件不存在。",
        detail: selected,
      });
      return null;
    }
    next.browserExecutable = selected;
    delete next.browserRoot;
  } else if (kind === "opencode") {
    const version = await describeExecutable(selected);
    if (!version) {
      await dialog.showMessageBox({
        type: "error",
        title: "OpenCode 不可用",
        message: "所选文件无法执行 --version。",
        detail: selected,
      });
      return null;
    }
    next.opencodePath = selected;
  } else {
    return null;
  }

  config = { ...config, resources: next };
  if (Object.keys(next).length === 0) delete config.resources;
  await saveConfig();
  return runCheck();
}

async function resetResources(): Promise<EnvReport> {
  config = {
    dataRoot: config.dataRoot,
    ...(config.proxy ? { proxy: config.proxy } : {}),
    ...(config.browserDownloadHost
      ? { browserDownloadHost: config.browserDownloadHost }
      : {}),
  };
  await saveConfig();
  return runCheck();
}

async function saveNetworkSettings(settings: NetworkSettings): Promise<NetworkSettings> {
  const normalized = normalizeNetworkSettings(settings);
  config = {
    ...config,
    ...(normalized.proxy ? { proxy: normalized.proxy } : {}),
    ...(normalized.browserDownloadHost
      ? { browserDownloadHost: normalized.browserDownloadHost }
      : {}),
  };
  if (!normalized.proxy) delete config.proxy;
  if (!normalized.browserDownloadHost) delete config.browserDownloadHost;
  await saveConfig();
  return normalized;
}

function sendSetupLine(line: string): void {
  if (setupWindow && !setupWindow.isDestroyed()) {
    setupWindow.webContents.send("desktop:setup-output", line);
  }
}

async function clearResources(kinds: ResourceKind[]): Promise<void> {
  if (!config.resources) return;
  const next: ResourceOverrides = { ...config.resources };
  for (const kind of kinds) {
    if (kind === "python") {
      delete next.pythonPath;
      delete next.venvRoot;
    } else if (kind === "skills") {
      delete next.skillsRoot;
    } else if (kind === "browser") {
      delete next.browserRoot;
      delete next.browserExecutable;
    } else if (kind === "opencode") {
      delete next.opencodePath;
    } else if (kind === "uv") {
      delete next.uvPath;
    }
  }
  config = { ...config, resources: next };
  if (Object.keys(next).length === 0) delete config.resources;
  await saveConfig();
}

async function runSetup(profile: InstallProfile): Promise<EnvReport> {
  if (profile === "runtime" || profile === "full") await clearResources(["python"]);
  if (profile === "browser" || profile === "full") await clearResources(["browser"]);
  return runCli(["install", "--profile", profile]);
}

async function runSkillsSync(): Promise<EnvReport> {
  await clearResources(["skills"]);
  return runCli(["skills", "sync"]);
}

function runCli(commandArgs: string[]): Promise<EnvReport> {
  const cli = path.join(app.getAppPath(), "dist", "setup", "cli.js");
  const resourceArgs: string[] = [];
  if (config.resources?.pythonPath) resourceArgs.push("--python", config.resources.pythonPath);
  if (config.resources?.venvRoot) resourceArgs.push("--venv", config.resources.venvRoot);
  if (config.resources?.skillsRoot) resourceArgs.push("--skills-dir", config.resources.skillsRoot);
  if (config.resources?.browserRoot) resourceArgs.push("--browser-dir", config.resources.browserRoot);
  if (config.resources?.browserExecutable) {
    resourceArgs.push("--browser-executable", config.resources.browserExecutable);
  }
  if (config.resources?.opencodePath) resourceArgs.push("--opencode", config.resources.opencodePath);
  if (config.resources?.uvPath) resourceArgs.push("--uv", config.resources.uvPath);
  if (config.proxy) resourceArgs.push("--proxy", config.proxy);
  if (config.browserDownloadHost) {
    resourceArgs.push("--browser-download-host", config.browserDownloadHost);
  }
  return new Promise((resolve, reject) => {
    const child = spawn(
      process.execPath,
      [
        cli,
        ...commandArgs,
        "--home",
        home,
        "--data-root",
        dataRoot,
        "--backend",
        backendRoot,
        ...resourceArgs,
        "--json",
      ],
      {
        env: {
          ...process.env,
          ELECTRON_RUN_AS_NODE: "1",
          ECOM_DESKTOP_HOME: home,
          ECOM_DESKTOP_DATA: dataRoot,
          ECOM_DESKTOP_BACKEND: backendRoot,
          ECOM_DESKTOP_SETUP_DIR: resolveSetupDir(),
        },
        windowsHide: true,
      },
    );
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk: Buffer) => {
      stdout += chunk.toString();
    });
    child.stderr.on("data", (chunk: Buffer) => {
      const text = chunk.toString();
      stderr += text;
      for (const line of text.split(/\r?\n/)) {
        if (line.trim()) sendSetupLine(line);
      }
    });
    child.once("error", (error) => reject(error));
    child.once("close", (code) => {
      if (code !== 0) {
        reject(new Error(stderr.trim() || `环境命令失败（退出码 ${code}）`));
        return;
      }
      try {
        const report = JSON.parse(stdout.trim()) as EnvReport;
        resolve(report);
      } catch {
        reject(new Error("环境命令完成，但没有返回可读的检查结果。"));
      }
    });
  });
}

async function login(port: number, token: string): Promise<void> {
  const base = `http://127.0.0.1:${port}`;
  const response = await session.defaultSession.fetch(`${base}/api/auth/login`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: base,
      "X-Requested-With": "XMLHttpRequest",
    },
    body: JSON.stringify({ key: token }),
    credentials: "include",
  });
  if (!response.ok) {
    throw new Error(`登录本地服务失败：HTTP ${response.status}`);
  }
}

async function startWorkbench(): Promise<void> {
  if (workbenchWindow && !workbenchWindow.isDestroyed()) {
    workbenchWindow.focus();
    return;
  }
  const report = await runCheck();
  if (!report.ok) {
    throw new Error("环境检查未通过，请先安装或修复必需项。");
  }
  if (sidecar) {
    workbenchWindow?.focus();
    return;
  }

  const pythonPath = report.resolved?.python.path;
  if (!pythonPath) throw new Error("没有解析到可用的 Python 环境。");
  const browserExecutable = report.resolved?.browserExecutable.path ?? undefined;
  const browserRoot = browserExecutable
    ? undefined
    : report.resolved?.browser.path ?? undefined;
  const port = await findFreePort();
  const token = crypto.randomBytes(32).toString("base64url");
  const current = await startSidecar({
    pythonPath,
    backendRoot,
    dataRoot,
    logsRoot: logsRoot(),
    skillsRoot: report.resolved?.skills.path ?? undefined,
    browserRoot,
    browserExecutable,
    port,
    token,
  });
  sidecar = current;
  current.onExit((code) => {
    sidecar = null;
    if (!quitting) {
      void dialog.showMessageBox({
        type: "error",
        title: "本地服务已退出",
        message: `FastAPI 子进程已退出（退出码 ${code ?? "未知"}）。`,
        detail: `日志目录：${logsRoot()}`,
        buttons: ["确定"],
      });
    }
  });

  try {
    await current.waitForHealth();
    await login(port, token);
    const win = new BrowserWindow({
      width: 1440,
      height: 900,
      minWidth: 1024,
      minHeight: 700,
      backgroundColor: "#f7f8fa",
      show: false,
      title: "AI Ecom Crawler",
      icon: windowIconPath(),
      webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
      },
    });
    workbenchWindow = win;
    win.once("ready-to-show", () => win.show());
    win.on("closed", () => {
      workbenchWindow = null;
      if (!quitting) app.quit();
    });
    win.webContents.setWindowOpenHandler(({ url }) => {
      if (url.startsWith(`http://127.0.0.1:${port}/`)) return { action: "allow" };
      void shell.openExternal(url);
      return { action: "deny" };
    });
    await win.loadURL(`http://127.0.0.1:${port}/workbench`);
    if (setupWindow && !setupWindow.isDestroyed()) setupWindow.close();
  } catch (error) {
    await current.stop();
    sidecar = null;
    throw error;
  }
}

function createSetupWindow(): void {
  if (setupWindow && !setupWindow.isDestroyed()) {
    setupWindow.focus();
    return;
  }
  const win = new BrowserWindow({
    width: 980,
    height: 760,
    minWidth: 760,
    minHeight: 640,
    backgroundColor: "#f7f8fa",
    show: false,
    title: "AI Ecom Crawler - 环境检查",
    icon: windowIconPath(),
    webPreferences: {
      preload: path.join(__dirname, "..", "preload", "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  setupWindow = win;
  win.once("ready-to-show", () => win.show());
  win.on("closed", () => {
    setupWindow = null;
    if (!workbenchWindow && !quitting) app.quit();
  });
  void win.loadFile(path.join(app.getAppPath(), "dist", "setup", "index.html"));
}

function registerIpc(): void {
  ipcMain.handle("desktop:get-config", () => ({
    home,
    dataRoot,
    backendRoot,
    version: app.getVersion(),
    proxy: config.proxy,
    browserDownloadHost: config.browserDownloadHost,
  }));
  ipcMain.handle("desktop:check", () => runCheck());
  ipcMain.handle("desktop:install", (_event, profile: InstallProfile) => runSetup(profile));
  ipcMain.handle("desktop:sync-skills", () => runSkillsSync());
  ipcMain.handle("desktop:open-opencode-docs", () =>
    shell.openExternal("https://opencode.ai/docs/"),
  );
  ipcMain.handle("desktop:choose-data-dir", async () => {
    const options: Electron.OpenDialogOptions = {
      title: "选择数据目录",
      properties: ["openDirectory", "createDirectory"],
    };
    const result = setupWindow
      ? await dialog.showOpenDialog(setupWindow, options)
      : await dialog.showOpenDialog(options);
    if (result.canceled || !result.filePaths[0]) return null;
    const selected = result.filePaths[0];
    const inspection = await inspectDataRoot(selected);
    if (!inspection.readable) {
      await dialog.showMessageBox({
        type: "error",
        title: "数据目录不可读",
        message: "无法读取所选目录，请检查权限后重试。",
        detail: selected,
      });
      return null;
    }
    if (inspection.hasLedger) {
      const confirmOptions: Electron.MessageBoxOptions = {
        type: "question",
        buttons: ["直接使用此目录", "取消"],
        defaultId: 0,
        cancelId: 1,
        title: "检测到已有数据",
        message: "检测到已有任务账本",
        detail:
          `将直接使用 ${selected}，不会移动或覆盖其中的 tasks.db、rules/ 和 out/。` +
          "如果原目录仍被另一个服务使用，请先停止原服务，避免两个进程同时写账本。",
      };
      const confirm = setupWindow
        ? await dialog.showMessageBox(setupWindow, confirmOptions)
        : await dialog.showMessageBox(confirmOptions);
      if (confirm.response !== 0) return null;
    }
    dataRoot = selected;
    config = { ...config, dataRoot };
    await saveConfig();
    return runCheck();
  });
  ipcMain.handle("desktop:choose-resource", (_event, kind: ResourceKind) =>
    chooseResource(kind),
  );
  ipcMain.handle("desktop:reset-resources", () => resetResources());
  ipcMain.handle("desktop:save-network", (_event, settings: NetworkSettings) =>
    saveNetworkSettings(settings),
  );
  ipcMain.handle("desktop:start", async () => {
    await startWorkbench();
    return { ok: true };
  });
  ipcMain.handle("desktop:open-logs", async () => {
    await fs.mkdir(logsRoot(), { recursive: true });
    return shell.openPath(logsRoot());
  });
  ipcMain.handle("desktop:quit", () => {
    app.quit();
  });
}

async function bootstrap(): Promise<void> {
  backendRoot = resolveBackendRoot();
  config = await loadConfig();
  if (!process.env.ECOM_DESKTOP_DATA && config.dataRoot) dataRoot = config.dataRoot;
  registerIpc();
  createSetupWindow();
}

app.setAppUserModelId("com.xuchaoxin.ai-ecom-crawler");

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (workbenchWindow && !workbenchWindow.isDestroyed()) {
      if (workbenchWindow.isMinimized()) workbenchWindow.restore();
      workbenchWindow.focus();
    } else if (setupWindow && !setupWindow.isDestroyed()) {
      setupWindow.focus();
    } else {
      createSetupWindow();
    }
  });

  app.on("before-quit", (event) => {
    if (quitting || !sidecar) return;
    event.preventDefault();
    quitting = true;
    void sidecar.stop().finally(() => {
      sidecar = null;
      app.quit();
    });
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });

  app.on("activate", () => {
    if (!setupWindow && !workbenchWindow) createSetupWindow();
  });

  app.whenReady().then(bootstrap).catch((error) => {
    void dialog.showErrorBox("启动失败", error instanceof Error ? error.message : String(error));
    app.quit();
  });
}
