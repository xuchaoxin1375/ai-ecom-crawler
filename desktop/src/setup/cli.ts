import fs from "node:fs";
import fsp from "node:fs/promises";
import path from "node:path";
import { spawn } from "node:child_process";

import { checkEnvironment, createDefaultCheckDeps } from "../shared/env/check";
import { readEnvironmentManifest, sha256File, writeEnvironmentManifest } from "../shared/manifest";
import { defaultDesktopHome, desktopPaths } from "../shared/paths";
import { runCommand } from "../shared/exec";
import {
  countSkillFiles,
  findSkillsDirectory,
  skillsArchiveUrls,
  type SkillsLock,
} from "../shared/skills";
import type {
  EnvReport,
  EnvironmentManifest,
  ResourceOverrides,
} from "../shared/types";

interface SetupManifest {
  schema: number;
  coreVersion?: string;
  uv?: {
    version?: string;
    platforms?: Record<string, { url?: string; sha256?: string }>;
  };
  python?: { version?: string };
  browser?: { engine?: string };
  opencode?: { optional?: boolean; version?: string; url?: string | null; sha256?: string | null };
  skills?: { source?: string; ref?: string | null; archiveSha256?: string | null };
}

interface CliArgs {
  command: string;
  profile: string;
  component: string | null;
  home: string;
  dataRoot: string;
  backendRoot: string;
  pythonPath: string | null;
  venvRoot: string | null;
  skillsRoot: string | null;
  browserRoot: string | null;
  browserExecutable: string | null;
  opencodePath: string | null;
  uvPath: string | null;
  json: boolean;
  dryRun: boolean;
  force: boolean;
  proxy: string | null;
  browserDownloadHost: string | null;
  log: string | null;
}

function parseArgs(argv: string[]): CliArgs {
  const args: CliArgs = {
    command: argv[0] || "check",
    profile: "runtime",
    component: null,
    home: process.env.ECOM_DESKTOP_HOME || defaultDesktopHome(),
    dataRoot: process.env.ECOM_DESKTOP_DATA || "",
    backendRoot: process.env.ECOM_DESKTOP_BACKEND || "",
    pythonPath: null,
    venvRoot: null,
    skillsRoot: null,
    browserRoot: null,
    browserExecutable: null,
    opencodePath: null,
    uvPath: null,
    json: false,
    dryRun: false,
    force: false,
    proxy: process.env.ECOM_SETUP_PROXY || process.env.HTTPS_PROXY || null,
    browserDownloadHost: process.env.PLAYWRIGHT_DOWNLOAD_HOST || null,
    log: null,
  };
  const startIndex = argv[0] === "skills" && argv[1] === "sync" ? 2 : 1;
  for (let index = startIndex; index < argv.length; index += 1) {
    const value = argv[index];
    if (value === "--json") args.json = true;
    else if (value === "--dry-run") args.dryRun = true;
    else if (value === "--force") args.force = true;
    else if (value === "--profile") args.profile = argv[++index] || "runtime";
    else if (value === "--component") args.component = argv[++index] || null;
    else if (value === "--home") args.home = argv[++index] || args.home;
    else if (value === "--data-root") args.dataRoot = argv[++index] || args.dataRoot;
    else if (value === "--backend") args.backendRoot = argv[++index] || args.backendRoot;
    else if (value === "--python") args.pythonPath = argv[++index] || null;
    else if (value === "--venv") args.venvRoot = argv[++index] || null;
    else if (value === "--skills-dir") args.skillsRoot = argv[++index] || null;
    else if (value === "--browser-dir") args.browserRoot = argv[++index] || null;
    else if (value === "--browser-executable") args.browserExecutable = argv[++index] || null;
    else if (value === "--opencode") args.opencodePath = argv[++index] || null;
    else if (value === "--uv") args.uvPath = argv[++index] || null;
    else if (value === "--proxy") args.proxy = argv[++index] || null;
    else if (value === "--browser-download-host") args.browserDownloadHost = argv[++index] || null;
    else if (value === "--log") args.log = argv[++index] || null;
    else if (value === "--help" || value === "-h") {
      printHelp();
      process.exit(0);
    } else {
      throw new Error(`unknown argument: ${value}`);
    }
  }
  if (!args.dataRoot) args.dataRoot = path.join(args.home, "data");
  if (!args.backendRoot) args.backendRoot = defaultBackendRoot();
  return args;
}

function resourceOverrides(args: CliArgs): ResourceOverrides {
  return {
    ...(args.pythonPath ? { pythonPath: args.pythonPath } : {}),
    ...(args.venvRoot ? { venvRoot: args.venvRoot } : {}),
    ...(args.skillsRoot ? { skillsRoot: args.skillsRoot } : {}),
    ...(args.browserRoot ? { browserRoot: args.browserRoot } : {}),
    ...(args.browserExecutable ? { browserExecutable: args.browserExecutable } : {}),
    ...(args.opencodePath ? { opencodePath: args.opencodePath } : {}),
    ...(args.uvPath ? { uvPath: args.uvPath } : {}),
  };
}

function proxyEnv(proxy: string | null): NodeJS.ProcessEnv {
  if (!proxy) return {};
  return {
    HTTP_PROXY: proxy,
    HTTPS_PROXY: proxy,
    ALL_PROXY: proxy,
    http_proxy: proxy,
    https_proxy: proxy,
    all_proxy: proxy,
  };
}

function printHelp(): void {
  process.stderr.write(
    [
      "Usage: setup <check|install|repair|skills> [options]",
      "",
      "  check                        检查环境，不安装",
      "  install --profile runtime    安装 uv、托管 Python 和虚拟环境",
      "  install --profile browser    安装 runtime + Patchright Chromium",
      "  repair --component venv      修复指定组件",
      "  skills sync                  同步固定版本的构建技能",
      "",
      "Options:",
      "  --home <dir>                 托管目录",
      "  --data-root <dir>            数据目录",
      "  --backend <dir>              后端源码目录",
      "  --python <file>              指定 Python 解释器",
      "  --venv <dir>                 指定虚拟环境目录",
      "  --skills-dir <dir>           指定构建技能目录",
      "  --browser-dir <dir>          指定 Playwright／Patchright 浏览器目录",
      "  --browser-executable <file>  指定系统 Chrome／Edge 可执行文件",
      "  --opencode <file>            指定 OpenCode 可执行文件",
      "  --uv <file>                  指定 uv 可执行文件",
      "  --proxy <url>                下载代理（http/https/socks5）",
      "  --browser-download-host <url> 浏览器下载源（PLAYWRIGHT_DOWNLOAD_HOST）",
      "  --json                       stdout 输出 JSON",
      "  --dry-run                    只打印计划，不执行",
      "  --force                      允许覆盖不匹配版本",
      "  --log <file>                 追加日志文件",
      "",
    ].join("\n"),
  );
}

function resourcesPath(): string | null {
  const value = (process as NodeJS.Process & { resourcesPath?: string }).resourcesPath;
  return typeof value === "string" && value ? value : null;
}

function defaultBackendRoot(): string {
  const packaged = resourcesPath();
  if (packaged) {
    const candidate = path.join(packaged, "backend", "app");
    if (fs.existsSync(path.join(candidate, "pyproject.toml"))) return candidate;
  }
  return path.resolve(__dirname, "../../../app");
}

function setupDir(): string {
  if (process.env.ECOM_DESKTOP_SETUP_DIR) return process.env.ECOM_DESKTOP_SETUP_DIR;
  const packaged = resourcesPath();
  if (packaged) {
    const candidate = path.join(packaged, "setup");
    if (fs.existsSync(path.join(candidate, "manifest.json"))) return candidate;
  }
  return path.resolve(__dirname, "../../resources/setup");
}

function logStream(args: CliArgs): (line: string) => void {
  const file = args.log || path.join(args.home, "logs", `setup-${dateStamp()}.log`);
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
  } catch {
    // Keep progress visible even when the log directory is unavailable.
  }
  return (line: string) => {
    if (!args.json) process.stderr.write(`${line}\n`);
    else process.stderr.write(`${line}\n`);
    try {
      fs.appendFileSync(file, `[${new Date().toISOString()}] ${line}\n`, "utf8");
    } catch {
      // The caller still gets the terminal output.
    }
  };
}

function dateStamp(): string {
  return new Date().toISOString().replace(/[:.]/g, "-");
}

function loadJson<T>(file: string): T {
  return JSON.parse(fs.readFileSync(file, "utf8")) as T;
}

function platformKey(): string {
  return `${process.platform}-${process.arch}`;
}

async function runStreaming(
  command: string,
  args: string[],
  options: { env?: NodeJS.ProcessEnv; cwd?: string; log: (line: string) => void; dryRun?: boolean },
): Promise<number> {
  if (options.dryRun) {
    options.log(`[dry-run] ${command} ${args.join(" ")}`);
    return 0;
  }
  options.log(`$ ${command} ${args.join(" ")}`);
  return new Promise((resolve) => {
    const child = spawn(command, args, {
      cwd: options.cwd,
      env: options.env,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    const forward = (chunk: Buffer) => {
      const text = chunk.toString();
      for (const line of text.split(/\r?\n/)) {
        if (line.trim()) options.log(line);
      }
    };
    child.stdout.on("data", forward);
    child.stderr.on("data", forward);
    child.once("error", (error) => {
      options.log(`command failed: ${error.message}`);
      resolve(127);
    });
    child.once("close", (code) => resolve(code ?? 1));
  });
}

async function download(url: string, target: string, proxy: string | null, log: (line: string) => void): Promise<void> {
  await fsp.mkdir(path.dirname(target), { recursive: true });
  const proxyUrl = argsProxy(proxy);
  if (proxyUrl && process.platform === "win32") {
    const quote = (value: string) => value.replaceAll("'", "''");
    const script = `Invoke-WebRequest -Uri '${quote(url)}' -OutFile '${quote(target)}' -Proxy '${quote(proxyUrl)}' -UseBasicParsing`;
    const code = await runStreaming("powershell.exe", ["-NoProfile", "-Command", script], { log });
    if (code !== 0) throw new Error(`download failed with exit code ${code}`);
    return;
  }
  log(`download ${url}`);
  try {
    const response = await fetch(url, { redirect: "follow", signal: AbortSignal.timeout(120_000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const buffer = Buffer.from(await response.arrayBuffer());
    await fsp.writeFile(target, buffer);
    return;
  } catch (error) {
    if (process.platform !== "win32") throw error;
    const reason = error instanceof Error ? error.message : String(error);
    log(`Node 下载失败（${reason}），改用 PowerShell 下载。`);
    const quote = (value: string) => value.replaceAll("'", "''");
    const script = `Invoke-WebRequest -Uri '${quote(url)}' -OutFile '${quote(target)}'${proxyUrl ? ` -Proxy '${quote(proxyUrl)}'` : ""} -UseBasicParsing`;
    const code = await runStreaming("powershell.exe", ["-NoProfile", "-Command", script], { log });
    if (code !== 0) throw new Error(`download failed with exit code ${code}`);
  }
}

function argsProxy(value: string | null): string | null {
  return value && value.trim() ? value.trim() : null;
}

async function verifyHash(file: string, expected: string, label: string): Promise<void> {
  if (!expected) throw new Error(`${label} 的 SHA256 未在 manifest 中配置`);
  const actual = await sha256File(file);
  if (actual.toLowerCase() !== expected.toLowerCase()) {
    throw new Error(`${label} 校验失败：期望 ${expected}，实际 ${actual}`);
  }
}

async function extractZip(file: string, target: string, log: (line: string) => void): Promise<void> {
  await fsp.mkdir(target, { recursive: true });
  const code = await runStreaming("tar", ["-xf", file, "-C", target], { log });
  if (code !== 0) throw new Error(`解压失败：${file}`);
}

async function findFile(root: string, name: string): Promise<string | null> {
  const entries = await fsp.readdir(root, { withFileTypes: true });
  for (const entry of entries) {
    const full = path.join(root, entry.name);
    if (entry.isFile() && entry.name.toLowerCase() === name.toLowerCase()) return full;
    if (entry.isDirectory()) {
      const found = await findFile(full, name);
      if (found) return found;
    }
  }
  return null;
}

async function ensureUv(args: CliArgs, manifest: SetupManifest, log: (line: string) => void): Promise<string> {
  const paths = desktopPaths(args.home, args.backendRoot, args.dataRoot);
  if (args.dryRun) {
    log(`[dry-run] 安装 uv ${manifest.uv?.version || ""} 到 ${paths.uvPath}`);
    return paths.uvPath;
  }
  if (!args.force && fs.existsSync(paths.uvPath)) {
    const existing = await runCommand(paths.uvPath, ["--version"], { timeoutMs: 5_000 });
    if (existing.code === 0 && (!manifest.uv?.version || existing.stdout.includes(manifest.uv.version))) {
      log(`uv 已存在：${existing.stdout.trim()}`);
      return paths.uvPath;
    }
  }
  const entry = manifest.uv?.platforms?.[platformKey()];
  if (!entry?.url || !entry.sha256) {
    throw new Error(`没有为 ${platformKey()} 配置 uv 下载地址或 SHA256`);
  }
  const cache = path.join(args.home, "cache", `uv-${manifest.uv?.version || "latest"}.zip`);
  await download(entry.url, cache, args.proxy, log);
  await verifyHash(cache, entry.sha256, "uv");
  const temp = path.join(args.home, "cache", `uv-extract-${Date.now()}`);
  await extractZip(cache, temp, log);
  const uvExe = await findFile(temp, process.platform === "win32" ? "uv.exe" : "uv");
  if (!uvExe) throw new Error("uv 压缩包中未找到可执行文件");
  const targetDir = path.dirname(paths.uvPath);
  const backup = `${targetDir}.bak`;
  await fsp.rm(backup, { recursive: true, force: true });
  if (fs.existsSync(targetDir)) await fsp.rename(targetDir, backup);
  await fsp.mkdir(targetDir, { recursive: true });
  await fsp.copyFile(uvExe, paths.uvPath);
  try {
    if (process.platform !== "win32") await fsp.chmod(paths.uvPath, 0o755);
    const version = await runCommand(paths.uvPath, ["--version"], { timeoutMs: 5_000 });
    if (version.code !== 0) throw new Error(version.stderr || "uv 无法执行");
    await fsp.rm(backup, { recursive: true, force: true });
    await fsp.rm(temp, { recursive: true, force: true });
    log(`uv 安装完成：${version.stdout.trim()}`);
    return paths.uvPath;
  } catch (error) {
    await fsp.rm(targetDir, { recursive: true, force: true });
    if (fs.existsSync(backup)) await fsp.rename(backup, targetDir);
    throw error;
  }
}

async function ensurePython(args: CliArgs, uvPath: string, manifest: SetupManifest, log: (line: string) => void): Promise<void> {
  const paths = desktopPaths(args.home, args.backendRoot, args.dataRoot);
  const version = manifest.python?.version || "3.13";
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    ...proxyEnv(args.proxy),
    UV_PYTHON_INSTALL_DIR: paths.pythonRoot,
    UV_PROJECT_ENVIRONMENT: paths.venvRoot,
  };
  let code = await runStreaming(uvPath, ["python", "install", version], { env, log, dryRun: args.dryRun });
  if (code !== 0) throw new Error(`uv python install 失败（退出码 ${code}）`);
  code = await runStreaming(
    uvPath,
    ["sync", "--project", args.backendRoot, "--frozen", "--python", version],
    { env, cwd: args.backendRoot, log, dryRun: args.dryRun },
  );
  if (code !== 0) throw new Error(`uv sync 失败（退出码 ${code}）`);
}

async function ensureBrowser(
  args: CliArgs,
  pythonPath: string,
  log: (line: string) => void,
): Promise<void> {
  const paths = desktopPaths(args.home, args.backendRoot, args.dataRoot);
  if (!fs.existsSync(pythonPath)) throw new Error(`Python 解释器不存在：${pythonPath}`);
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    ...proxyEnv(args.proxy),
    PLAYWRIGHT_BROWSERS_PATH: paths.browserRoot,
    ...(args.browserDownloadHost
      ? { PLAYWRIGHT_DOWNLOAD_HOST: args.browserDownloadHost }
      : {}),
  };
  log("安装应用运行所需的 Patchright Chromium 到托管目录；检查页检测到的 Scrapling／Playwright 缓存可单独选择复用。");
  const code = await runStreaming(
    pythonPath,
    ["-m", "patchright", "install", "chromium"],
    { env, log, dryRun: args.dryRun },
  );
  if (code !== 0) throw new Error(`Chromium 安装失败（退出码 ${code}）`);
}

function browserPythonPath(args: CliArgs): string | null {
  const paths = desktopPaths(args.home, args.backendRoot, args.dataRoot);
  if (args.pythonPath) return args.pythonPath;
  if (fs.existsSync(paths.venvPython)) return paths.venvPython;
  return null;
}

async function browserPythonForInstall(args: CliArgs): Promise<string> {
  const direct = browserPythonPath(args);
  if (direct) return direct;
  const report = await checkEnvironment(
    {
      home: args.home,
      dataRoot: args.dataRoot,
      backendRoot: args.backendRoot,
      overrides: resourceOverrides(args),
    },
    createDefaultCheckDeps(),
  );
  const resolved = report.resolved?.python.path;
  if (!resolved) throw new Error("没有可用的 Python 环境，无法安装浏览器。");
  return resolved;
}

async function writeManifest(args: CliArgs, uvPath: string, log: (line: string) => void): Promise<void> {
  if (args.dryRun) {
    log("[dry-run] 跳过写入环境清单");
    return;
  }
  const paths = desktopPaths(args.home, args.backendRoot, args.dataRoot);
  const previous = (await readEnvironmentManifest(args.home)) || { schema: 1, updatedAt: "" };
  const uvVersion = await runCommand(uvPath, ["--version"], { timeoutMs: 5_000 });
  const pyVersion = fs.existsSync(paths.venvPython)
    ? await runCommand(paths.venvPython, ["--version"], { timeoutMs: 5_000 })
    : { code: 127, stdout: "", stderr: "missing" };
  const manifest: EnvironmentManifest = {
    ...previous,
    schema: 1,
    coreVersion: "0.1.0",
    platform: platformKey(),
    updatedAt: new Date().toISOString(),
    uv: {
      path: uvPath,
      version: (uvVersion.stdout || uvVersion.stderr).trim() || "unknown",
      sha256: fs.existsSync(uvPath) ? await sha256File(uvPath) : undefined,
    },
    python: {
      version: (pyVersion.stdout || pyVersion.stderr).trim() || "unknown",
      path: paths.venvPython,
    },
    venv: {
      path: paths.venvRoot,
      lockSha256: await sha256File(path.join(args.backendRoot, "uv.lock")),
      syncedAt: new Date().toISOString(),
    },
    browser: fs.existsSync(paths.browserRoot)
      ? { kind: "patchright", path: paths.browserRoot }
      : previous.browser,
    opencode: previous.opencode,
    skills: previous.skills,
    checks: previous.checks,
  };
  await writeEnvironmentManifest(args.home, manifest);
  log(`环境清单已写入 ${path.join(args.home, "environment.json")}`);
}

async function executeInstall(args: CliArgs, log: (line: string) => void): Promise<EnvReport> {
  if (!["runtime", "browser", "build", "full"].includes(args.profile)) {
    throw new Error(`未知 profile：${args.profile}`);
  }
  const setup = loadJson<SetupManifest>(path.join(setupDir(), "manifest.json"));
  const uvPath = await ensureUv(args, setup, log);
  await ensurePython(args, uvPath, setup, log);
  if (args.profile === "browser" || args.profile === "full") {
    await ensureBrowser(args, await browserPythonForInstall(args), log);
  }
  if (args.profile === "build" || args.profile === "full") {
    log("OpenCode／技能安装属于 P3；本次只检查现有安装。");
  }
  await writeManifest(args, uvPath, log);
  if (args.dryRun) return plannedReport(args);
  return checkEnvironment(
    {
      home: args.home,
      dataRoot: args.dataRoot,
      backendRoot: args.backendRoot,
      overrides: resourceOverrides(args),
    },
    createDefaultCheckDeps(),
  );
}

function plannedReport(args: CliArgs): EnvReport {
  return {
    schema: 1,
    checkedAt: new Date().toISOString(),
    platform: process.platform,
    arch: process.arch,
    home: args.home,
    dataRoot: args.dataRoot,
    backendRoot: args.backendRoot,
    ok: true,
    degraded: false,
    checks: [],
  };
}

async function executeRepair(args: CliArgs, log: (line: string) => void): Promise<EnvReport> {
  const setup = loadJson<SetupManifest>(path.join(setupDir(), "manifest.json"));
  const component = args.component || "venv";
  if (component === "uv") {
    const uvPath = await ensureUv({ ...args, force: true }, setup, log);
    await writeManifest(args, uvPath, log);
  } else if (component === "python" || component === "venv") {
    const uvPath = await ensureUv(args, setup, log);
    await ensurePython(args, uvPath, setup, log);
    await writeManifest(args, uvPath, log);
  } else if (component === "browser") {
    await ensureBrowser(args, await browserPythonForInstall(args), log);
  } else {
    throw new Error(`未知组件：${component}`);
  }
  if (args.dryRun) return plannedReport(args);
  return checkEnvironment(
    {
      home: args.home,
      dataRoot: args.dataRoot,
      backendRoot: args.backendRoot,
      overrides: resourceOverrides(args),
    },
    createDefaultCheckDeps(),
  );
}

async function executeSkills(args: CliArgs, log: (line: string) => void): Promise<EnvReport> {
  const lock = loadJson<SkillsLock>(path.join(setupDir(), "skills.lock.json"));
  if (!lock.ref || !lock.archiveSha256) {
    throw new Error("skills.lock.json 尚未固定提交或归档 SHA256");
  }
  const urls = skillsArchiveUrls(lock);
  if (urls.length === 0) throw new Error("skills.lock.json 没有归档下载地址");
  if (args.dryRun) {
    log(`[dry-run] 同步技能 ${lock.source}@${lock.ref} -> ${desktopPaths(args.home, args.backendRoot, args.dataRoot).skillsRoot}`);
    return plannedReport(args);
  }

  const cache = path.join(args.home, "cache", `skills-${lock.ref}.zip`);
  let lastError: unknown = null;
  for (const url of urls) {
    try {
      await download(url, cache, args.proxy, log);
      lastError = null;
      break;
    } catch (error) {
      lastError = error;
      log(`技能归档下载失败：${error instanceof Error ? error.message : String(error)}`);
      await fsp.rm(cache, { force: true });
    }
  }
  if (lastError) throw lastError;
  await verifyHash(cache, lock.archiveSha256, "skills archive");

  const temp = path.join(args.home, "cache", `skills-extract-${Date.now()}`);
  await extractZip(cache, temp, log);
  const source = await findSkillsDirectory(temp);
  if (!source) throw new Error("技能归档中没有找到 skills/ 目录");
  const sourceRoot = path.dirname(source);
  const count = await countSkillFiles(source);
  if (count === 0) throw new Error("技能归档中没有任何 SKILL.md");

  const paths = desktopPaths(args.home, args.backendRoot, args.dataRoot);
  const target = paths.skillsRoot;
  const backup = `${target}.bak`;
  await fsp.rm(backup, { recursive: true, force: true });
  if (fs.existsSync(target)) await fsp.rename(target, backup);
  try {
    await fsp.mkdir(target, { recursive: true });
    await fsp.cp(source, target, { recursive: true });
    for (const name of ["LICENSE", "LICENSE.md", "COPYING"]) {
      const license = path.join(sourceRoot, name);
      if (fs.existsSync(license)) {
        await fsp.copyFile(license, path.join(target, name));
        break;
      }
    }
    await fsp.rm(backup, { recursive: true, force: true });
  } catch (error) {
    await fsp.rm(target, { recursive: true, force: true });
    if (fs.existsSync(backup)) await fsp.rename(backup, target);
    throw error;
  } finally {
    await fsp.rm(temp, { recursive: true, force: true });
  }

  const previous = (await readEnvironmentManifest(args.home)) || { schema: 1, updatedAt: "" };
  await writeEnvironmentManifest(args.home, {
    ...previous,
    schema: 1,
    updatedAt: new Date().toISOString(),
    skills: {
      source: lock.source,
      ref: lock.ref,
      sha256: lock.archiveSha256,
      path: target,
    },
  });
  log(`已同步 ${count} 个技能到 ${target}`);
  if (lock.submodules?.length) {
    log(`注意：归档中的子模块可能为空：${lock.submodules.join("、")}`);
  }
  return checkEnvironment(
    {
      home: args.home,
      dataRoot: args.dataRoot,
      backendRoot: args.backendRoot,
      overrides: resourceOverrides(args),
    },
    createDefaultCheckDeps(),
  );
}

function printReport(report: EnvReport, asJson: boolean): void {
  if (asJson) {
    process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
    return;
  }
  process.stdout.write(`环境检查：${report.ok ? "通过" : "未通过"}${report.degraded ? "（有降级项）" : ""}\n`);
  for (const item of report.checks) {
    const marker = item.status === "ok" ? "OK" : item.status.toUpperCase();
    process.stdout.write(`  [${marker}] ${item.label}：${item.detail}\n`);
    if (item.action && item.status !== "ok") process.stdout.write(`         操作：${item.action}\n`);
  }
}

async function main(): Promise<number> {
  const args = parseArgs(process.argv.slice(2));
  const log = logStream(args);
  await fsp.mkdir(args.home, { recursive: true });
  try {
    if (args.command === "check") {
      const report = await checkEnvironment(
        {
          home: args.home,
          dataRoot: args.dataRoot,
          backendRoot: args.backendRoot,
          overrides: resourceOverrides(args),
        },
        createDefaultCheckDeps(),
      );
      printReport(report, args.json);
      return report.ok ? 0 : 2;
    }
    if (args.command === "install") {
      const report = await executeInstall(args, log);
      printReport(report, args.json);
      return report.ok ? 0 : 2;
    }
    if (args.command === "repair") {
      const report = await executeRepair(args, log);
      printReport(report, args.json);
      return report.ok ? 0 : 2;
    }
    if (args.command === "skills") {
      const report = await executeSkills(args, log);
      printReport(report, args.json);
      return report.ok ? 0 : 2;
    }
    printHelp();
    return 2;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    log(`失败：${message}`);
    if (args.json) process.stdout.write(`${JSON.stringify({ ok: false, error: message })}\n`);
    return 2;
  }
}

main().then((code) => {
  process.exitCode = code;
});
