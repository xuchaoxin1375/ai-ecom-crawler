import type { InstallProfile } from "../shared/desktop-api";
import type {
  CheckLevel,
  EnvCheck,
  EnvReport,
  ResourceKind,
  ResolvedResource,
} from "../shared/types";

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
const resourcesRoot = $("resources");
const resetResourcesButton = $<HTMLButtonElement>("reset-resources");
const saveNetworkButton = $<HTMLButtonElement>("save-network");
const proxyInput = $<HTMLInputElement>("proxy");
const browserDownloadHostInput = $<HTMLInputElement>("browser-download-host");
const networkStatus = $("network-status");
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
  resetResourcesButton.disabled = next;
  saveNetworkButton.disabled = next;
  proxyInput.disabled = next;
  browserDownloadHostInput.disabled = next;
  for (const button of document.querySelectorAll<HTMLButtonElement>(".resource-button")) {
    button.disabled = next;
  }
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

function sourceLabel(source: ResolvedResource["source"] | undefined): string {
  if (!source) return "未找到";
  return {
    override: "手动选择",
    managed: "托管目录",
    auto: "自动检测",
    path: "PATH",
    system: "系统浏览器",
  }[source];
}

function renderResourceRow(
  label: string,
  resource: ResolvedResource | undefined,
  detail: string,
  actions: Array<{ kind: ResourceKind; label: string }>,
): HTMLElement {
  const row = document.createElement("div");
  row.className = "resource-row";

  const name = document.createElement("div");
  name.className = "resource-label";
  name.textContent = label;

  const main = document.createElement("div");
  main.className = "resource-main";
  const pathElement = document.createElement("div");
  pathElement.className = "resource-path";
  pathElement.textContent = resource?.path ?? "未找到";
  const meta = document.createElement("div");
  meta.className = "resource-meta";
  meta.textContent = [sourceLabel(resource?.source), detail].filter(Boolean).join(" · ");
  main.append(pathElement, meta);

  const actionRoot = document.createElement("div");
  actionRoot.className = "resource-actions";
  for (const action of actions) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button secondary small resource-button";
    button.textContent = action.label;
    button.addEventListener("click", () => void chooseResource(action.kind));
    actionRoot.append(button);
  }

  row.append(name, main, actionRoot);
  return row;
}

function renderResources(report: EnvReport): void {
  const resolved = report.resolved;
  const browser = resolved?.browserExecutable?.path
    ? resolved.browserExecutable
    : resolved?.browser;
  const browserDetail = resolved?.browserExecutable?.path
    ? "系统 Chrome／Edge"
    : "Scrapling／Playwright／Patchright 缓存目录；应用运行需要 Patchright 兼容版本";
  const rows = [
    renderResourceRow(
      "Python 环境",
      resolved?.python,
      resolved?.venv?.path ? `虚拟环境：${resolved.venv.path}` : "选择包含 Scripts/python.exe 的目录",
      [{ kind: "python", label: "选择虚拟环境" }],
    ),
    renderResourceRow("uv", resolved?.uv, "安装与修复工具", []),
    renderResourceRow(
      "构建技能",
      resolved?.skills,
      "读取 SKILL.md 的目录",
      [{ kind: "skills", label: "选择技能目录" }],
    ),
    renderResourceRow("浏览器", browser, browserDetail, [
      { kind: "browser", label: "选目录" },
      { kind: "browser-executable", label: "选 Chrome／Edge" },
    ]),
    renderResourceRow(
      "OpenCode",
      resolved?.opencode,
      "AI 构建只检查现有安装，不自动下载",
      [{ kind: "opencode", label: "选择程序" }],
    ),
  ];
  resourcesRoot.replaceChildren(...rows);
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
  const usingExisting = Boolean(
    report.resolved &&
      [
        report.resolved.python,
        report.resolved.skills,
        report.resolved.browser,
        report.resolved.browserExecutable,
        report.resolved.opencode,
      ].some((item) => item.path && item.source !== "managed"),
  );

  if (!report.ok) {
    setSummary("error", "还有必需项未通过", `请先处理 ${failed} 个启动必需项，再启动工作台。`);
  } else if (report.degraded) {
    setSummary(
      "warn",
      "可以使用，但有降级项",
      usingExisting
        ? `已复用本机已有依赖；有 ${degraded} 个功能项缺失。`
        : `有 ${degraded} 个功能项缺失；相关功能会不可用。`,
    );
  } else {
    setSummary(
      "ok",
      "环境已就绪",
      usingExisting
        ? "已复用本机已有依赖，无需重新安装。"
        : "必需项和功能项均通过，可以启动工作台。",
    );
  }

  paths.textContent = `托管目录：${report.home} · 数据：${report.dataRoot}`;
  dataRoot.textContent = report.dataRoot;
  installRuntimeButton.textContent =
    report.resolved?.python.path && report.resolved.python.source !== "managed"
      ? "改用托管环境"
      : "安装运行环境";
  installBrowserButton.textContent =
    report.resolved?.browser.path || report.resolved?.browserExecutable.path
      ? "安装到托管目录"
      : "安装浏览器";
  syncSkillsButton.textContent = report.resolved?.skills.path
    ? "同步到托管目录"
    : "同步技能";
  checksRoot.replaceChildren();
  renderResources(report);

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

async function chooseResource(kind: ResourceKind): Promise<void> {
  if (busy) return;
  setBusy(true);
  try {
    const report = await window.desktop.chooseResource(kind);
    if (report) render(report);
  } catch (error) {
    renderFailure(error);
  } finally {
    setBusy(false);
  }
}

async function resetResources(): Promise<void> {
  if (busy) return;
  setBusy(true);
  try {
    render(await window.desktop.resetResources());
    networkStatus.textContent = "已恢复自动检测；手动选择的位置已清除。";
  } catch (error) {
    renderFailure(error);
  } finally {
    setBusy(false);
  }
}

async function saveNetwork(): Promise<void> {
  if (busy) return;
  setBusy(true);
  try {
    const saved = await window.desktop.saveNetworkSettings({
      proxy: proxyInput.value,
      browserDownloadHost: browserDownloadHostInput.value,
    });
    proxyInput.value = saved.proxy ?? "";
    browserDownloadHostInput.value = saved.browserDownloadHost ?? "";
    networkStatus.textContent = saved.proxy || saved.browserDownloadHost
      ? "网络设置已保存。安装和下载会使用这些设置。"
      : "已清空桌面网络设置；安装将使用环境变量或默认源。";
    appendLog("网络设置已保存。");
  } catch (error) {
    renderFailure(error);
    networkStatus.textContent = "网络设置保存失败，请检查地址格式。";
  } finally {
    setBusy(false);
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
  proxyInput.value = config.proxy ?? "";
  browserDownloadHostInput.value = config.browserDownloadHost ?? "";
  recheckButton.addEventListener("click", () => void runCheck());
  installRuntimeButton.addEventListener("click", () => void install("runtime"));
  installBrowserButton.addEventListener("click", () => void install("browser"));
  syncSkillsButton.addEventListener("click", () => void syncSkills());
  chooseDataButton.addEventListener("click", () => void chooseDataDir());
  resetResourcesButton.addEventListener("click", () => void resetResources());
  saveNetworkButton.addEventListener("click", () => void saveNetwork());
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
