import type { InstallProfile } from "../shared/desktop-api";
import type { CheckLevel, EnvCheck, EnvReport } from "../shared/types";

const $ = <T extends HTMLElement>(id: string): T => {
  const element = document.getElementById(id);
  if (!element) throw new Error(`missing element: ${id}`);
  return element as T;
};

const summary = $("summary");
const summaryTitle = $("summary-title");
const summaryDetail = $("summary-detail");
const checksRoot = $("checks");
const paths = $("paths");
const logPanel = $("log-panel");
const log = $<HTMLPreElement>("log");
const startButton = $<HTMLButtonElement>("start");
const recheckButton = $<HTMLButtonElement>("recheck");
const installRuntimeButton = $<HTMLButtonElement>("install-runtime");
const installBrowserButton = $<HTMLButtonElement>("install-browser");
const syncSkillsButton = $<HTMLButtonElement>("sync-skills");
const chooseDataButton = $<HTMLButtonElement>("choose-data");
const opencodeDocsButton = $<HTMLButtonElement>("opencode-docs");
const openLogsButton = $<HTMLButtonElement>("open-logs");
const clearLogButton = $<HTMLButtonElement>("clear-log");
const quitButton = $<HTMLButtonElement>("quit");
const version = $("version");
const dataRoot = $("data-root");

let current: EnvReport | null = null;
let busy = false;
let unsubscribe: (() => void) | null = null;

function setSummary(kind: "ok" | "warn" | "error" | "pending", title: string, detail: string): void {
  summary.classList.remove("is-ok", "is-warn", "is-error");
  if (kind === "ok") summary.classList.add("is-ok");
  if (kind === "warn") summary.classList.add("is-warn");
  if (kind === "error") summary.classList.add("is-error");
  summaryTitle.textContent = title;
  summaryDetail.textContent = detail;
}

function setBusy(next: boolean): void {
  busy = next;
  recheckButton.disabled = next;
  installRuntimeButton.disabled = next;
  installBrowserButton.disabled = next;
  syncSkillsButton.disabled = next;
  chooseDataButton.disabled = next;
  startButton.disabled = next || !current?.ok;
}

function statusLabel(status: EnvCheck["status"]): string {
  return {
    ok: "通过",
    missing: "缺失",
    outdated: "需更新",
    unverified: "未确认",
    blocked: "阻断",
  }[status];
}

function levelLabel(level: CheckLevel): string {
  return {
    required: "启动必需",
    feature: "按功能需要",
    optional: "可选",
  }[level];
}

function appendLog(line: string): void {
  logPanel.hidden = false;
  const text = log.textContent || "";
  const next = `${text}${text ? "\n" : ""}${line}`;
  log.textContent = next.length > 40_000 ? next.slice(-40_000) : next;
  log.scrollTop = log.scrollHeight;
}

function renderCheck(item: EnvCheck): HTMLElement {
  const row = document.createElement("div");
  row.className = "check-row";

  const label = document.createElement("div");
  label.className = "check-label";
  label.textContent = item.label;

  const badge = document.createElement("span");
  badge.className = `badge badge-${item.status}`;
  badge.textContent = statusLabel(item.status);

  const detail = document.createElement("div");
  detail.className = "check-detail";
  detail.append(document.createTextNode(item.detail));
  if (item.action && item.status !== "ok") {
    const action = document.createElement("div");
    action.className = "check-action";
    action.textContent = `建议：${item.action}`;
    detail.append(action);
  }

  row.append(label, badge, detail);
  return row;
}

function render(report: EnvReport): void {
  current = report;
  const failed = report.checks.filter(
    (item) =>
      item.level === "required" &&
      (item.status === "missing" || item.status === "outdated" || item.status === "blocked"),
  ).length;
  const degraded = report.checks.filter(
    (item) => item.level === "feature" && item.status !== "ok",
  ).length;

  if (!report.ok) {
    setSummary("error", "还有必需项未通过", `请先处理 ${failed} 个启动必需项，再启动工作台。`);
  } else if (report.degraded) {
    setSummary("warn", "可以使用，但有降级项", `有 ${degraded} 个功能项缺失；相关功能会不可用。`);
  } else {
    setSummary("ok", "环境已就绪", "必需项和功能项均通过，可以启动工作台。");
  }

  paths.textContent = `托管目录：${report.home} · 数据：${report.dataRoot}`;
  dataRoot.textContent = report.dataRoot;
  checksRoot.replaceChildren();

  for (const level of ["required", "feature", "optional"] as const) {
    const items = report.checks.filter((item) => item.level === level);
    if (items.length === 0) continue;
    const heading = document.createElement("div");
    heading.className = "section-label";
    heading.textContent = levelLabel(level);
    checksRoot.append(heading);
    for (const item of items) checksRoot.append(renderCheck(item));
  }

  setBusy(false);
}

function renderFailure(error: unknown): void {
  const message = error instanceof Error ? error.message : String(error);
  setSummary("error", "检查失败", message);
  appendLog(message);
  setBusy(false);
}

async function runCheck(): Promise<void> {
  if (busy) return;
  setBusy(true);
  setSummary("pending", "正在检查环境…", "读取托管目录、Python 和浏览器状态。");
  try {
    render(await window.desktop.check());
  } catch (error) {
    renderFailure(error);
  }
}

async function install(profile: InstallProfile): Promise<void> {
  if (busy) return;
  setBusy(true);
  setSummary("pending", "正在安装环境…", "下载和安装可能需要几分钟，请保持窗口打开。");
  appendLog(`开始安装：${profile}`);
  unsubscribe?.();
  unsubscribe = window.desktop.onSetupOutput((line) => appendLog(line));
  try {
    render(await window.desktop.install(profile));
  } catch (error) {
    renderFailure(error);
    setSummary("error", "环境安装失败", error instanceof Error ? error.message : String(error));
  } finally {
    unsubscribe?.();
    unsubscribe = null;
    setBusy(false);
  }
}

async function syncSkills(): Promise<void> {
  if (busy) return;
  setBusy(true);
  setSummary("pending", "正在同步构建技能…", "下载固定提交的技能归档并校验 SHA256。");
  appendLog("开始同步构建技能。");
  unsubscribe?.();
  unsubscribe = window.desktop.onSetupOutput((line) => appendLog(line));
  try {
    render(await window.desktop.syncSkills());
  } catch (error) {
    renderFailure(error);
    setSummary("error", "技能同步失败", error instanceof Error ? error.message : String(error));
  } finally {
    unsubscribe?.();
    unsubscribe = null;
    setBusy(false);
  }
}

async function start(): Promise<void> {
  if (busy || !current?.ok) return;
  setBusy(true);
  setSummary("pending", "正在启动本地服务…", "等待 FastAPI 健康检查并加载工作台。");
  try {
    await window.desktop.start();
  } catch (error) {
    renderFailure(error);
    setSummary("error", "启动失败", error instanceof Error ? error.message : String(error));
  } finally {
    setBusy(false);
  }
}

async function chooseDataDir(): Promise<void> {
  if (busy) return;
  try {
    const report = await window.desktop.chooseDataDir();
    if (report) render(report);
  } catch (error) {
    renderFailure(error);
  }
}

async function init(): Promise<void> {
  if (!window.desktop) {
    setSummary("error", "桌面桥接不可用", "请通过 Electron 启动本页面。");
    return;
  }
  const config = await window.desktop.getConfig();
  version.textContent = `版本 ${config.version}`;
  dataRoot.textContent = config.dataRoot;
  recheckButton.addEventListener("click", () => void runCheck());
  installRuntimeButton.addEventListener("click", () => void install("runtime"));
  installBrowserButton.addEventListener("click", () => void install("browser"));
  syncSkillsButton.addEventListener("click", () => void syncSkills());
  chooseDataButton.addEventListener("click", () => void chooseDataDir());
  opencodeDocsButton.addEventListener("click", () => void window.desktop.openOpencodeDocs());
  openLogsButton.addEventListener("click", () => void window.desktop.openLogs());
  clearLogButton.addEventListener("click", () => {
    log.textContent = "";
    logPanel.hidden = true;
  });
  quitButton.addEventListener("click", () => void window.desktop.quit());
  startButton.addEventListener("click", () => void start());
  await runCheck();
}

void init();
