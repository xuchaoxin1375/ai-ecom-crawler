import fs from "node:fs/promises";
import net from "node:net";
import os from "node:os";
import path from "node:path";

import { findExecutable, runCommand } from "../exec";
import { sha256Text } from "../manifest";
import { desktopPaths } from "../paths";
import type { CheckStatus, CommandResult, EnvCheck, EnvironmentManifest, EnvReport } from "../types";
import {
  browserCandidates,
  browserExecutableCandidates,
  emptyResolvedResources,
  opencodeCandidates,
  pythonCandidates,
  skillsCandidates,
  uvCandidates,
  venvRootForPython,
  type ResourceCandidate,
  type ResourceOverrides,
  type ResourceSearchOptions,
  type ResolvedResource,
  type ResolvedResources,
} from "./resources";

export interface CheckDeps {
  platform: NodeJS.Platform;
  arch: string;
  exists(file: string): Promise<boolean>;
  isFile(file: string): Promise<boolean>;
  readFile(file: string): Promise<string>;
  listDir(dir: string): Promise<string[]>;
  probeWritable(dir: string): Promise<boolean>;
  run(command: string, args: string[], options?: { timeoutMs?: number; env?: NodeJS.ProcessEnv }): Promise<CommandResult>;
  findExecutable(name: string): Promise<string | null>;
  freeDisk(dir: string): Promise<number | null>;
  canBindLoopback(): Promise<boolean>;
}

export interface CheckOptions {
  home: string;
  dataRoot: string;
  backendRoot: string;
  overrides?: ResourceOverrides;
  userHome?: string;
  env?: NodeJS.ProcessEnv;
}

export function createDefaultCheckDeps(): CheckDeps {
  return {
    platform: process.platform,
    arch: process.arch,
    async exists(file) {
      try {
        await fs.access(file);
        return true;
      } catch {
        return false;
      }
    },
    async isFile(file) {
      try {
        return (await fs.stat(file)).isFile();
      } catch {
        return false;
      }
    },
    async readFile(file) {
      return fs.readFile(file, "utf8");
    },
    async listDir(dir) {
      try {
        return await fs.readdir(dir);
      } catch {
        return [];
      }
    },
    async probeWritable(dir) {
      try {
        await fs.mkdir(dir, { recursive: true });
        const probe = path.join(dir, `.ecom-write-${process.pid}-${Date.now()}`);
        await fs.writeFile(probe, "ok", "utf8");
        await fs.rm(probe, { force: true });
        return true;
      } catch {
        return false;
      }
    },
    run: runCommand,
    findExecutable,
    async freeDisk(dir) {
      try {
        const stats = await fs.statfs(dir);
        return Number(stats.bavail) * Number(stats.bsize);
      } catch {
        return null;
      }
    },
    async canBindLoopback() {
      return new Promise((resolve) => {
        const server = net.createServer();
        server.once("error", () => resolve(false));
        server.listen(0, "127.0.0.1", () => {
          server.close(() => resolve(true));
        });
      });
    },
  };
}

function versionAtLeast(text: string, major: number, minor: number): boolean {
  const match = text.match(/(\d+)\.(\d+)(?:\.(\d+))?/);
  if (!match) return false;
  const foundMajor = Number(match[1]);
  const foundMinor = Number(match[2]);
  return foundMajor > major || (foundMajor === major && foundMinor >= minor);
}

function firstLine(text: string): string {
  return text.split(/\r?\n/).map((line) => line.trim()).find(Boolean) ?? "";
}

function executableCall(file: string, args: string[]): [string, string[]] {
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

function check(
  id: string,
  label: string,
  level: EnvCheck["level"],
  status: CheckStatus,
  detail: string,
  action?: string,
): EnvCheck {
  return { id, label, level, status, detail, ...(action ? { action } : {}) };
}

function respectOverride(candidates: ResourceCandidate[]): ResourceCandidate[] {
  const overrides = candidates.filter((candidate) => candidate.source === "override");
  return overrides.length > 0 ? overrides : candidates;
}

function resolved(candidate: ResourceCandidate): ResolvedResource {
  return {
    path: candidate.path,
    source: candidate.source,
    label: candidate.label,
  };
}

function appendExecutableCandidate(
  candidates: ResourceCandidate[],
  executable: string | null,
  label: string,
): void {
  if (!executable) return;
  if (candidates.some((candidate) => candidate.path.toLowerCase() === executable.toLowerCase())) {
    return;
  }
  candidates.push({ path: executable, source: "path", label });
}

async function countSkillFiles(deps: CheckDeps, root: string, depth = 0): Promise<number> {
  if (depth > 3) return 0;
  const entries = await deps.listDir(root);
  let count = 0;
  for (const name of entries) {
    const full = path.join(root, name);
    if (await deps.isFile(path.join(full, "SKILL.md"))) {
      count += 1;
      continue;
    }
    if (await deps.exists(full)) {
      count += await countSkillFiles(deps, full, depth + 1);
    }
  }
  return count;
}

export async function checkEnvironment(
  options: CheckOptions,
  deps: CheckDeps = createDefaultCheckDeps(),
): Promise<EnvReport> {
  const paths = desktopPaths(options.home, options.backendRoot, options.dataRoot, deps.platform);
  const search: ResourceSearchOptions = {
    home: options.home,
    backendRoot: options.backendRoot,
    platform: deps.platform,
    userHome: options.userHome ?? os.homedir(),
    env: options.env ?? process.env,
    overrides: options.overrides,
  };
  const resolvedResources: ResolvedResources = emptyResolvedResources();
  const env = search.env ?? process.env;
  const checks: EnvCheck[] = [];
  const add = (item: EnvCheck) => checks.push(item);

  if (deps.platform !== "win32") {
    add(check("platform", "Windows 10／11 x64", "required", "blocked",
      `首版只支持 Windows，当前平台为 ${deps.platform}。`));
  } else if (deps.arch !== "x64") {
    add(check("platform", "Windows 10／11 x64", "required", "blocked",
      `首版只支持 x64，当前架构为 ${deps.arch}。`));
  } else {
    add(check("platform", "Windows 10／11 x64", "required", "ok", "平台和架构受支持。"));
  }

  const coreFiles = [
    path.join(options.backendRoot, "src", "ecom_crawler", "cli.py"),
    path.join(options.backendRoot, "frontend", "dist", "index.html"),
    path.join(options.backendRoot, "pyproject.toml"),
    path.join(options.backendRoot, "uv.lock"),
  ];
  const missingCore: string[] = [];
  for (const file of coreFiles) {
    if (!(await deps.isFile(file))) missingCore.push(file);
  }
  add(
    missingCore.length === 0
      ? check("core", "Electron 核心资源", "required", "ok", "前端构建和后端源码完整。")
      : check("core", "Electron 核心资源", "required", "blocked",
        `核心包缺少：${missingCore.join("；")}`, "重装或修复核心包"),
  );

  add(
    (await deps.probeWritable(options.home))
      ? check("home", "托管目录可写", "required", "ok", options.home)
      : check("home", "托管目录可写", "required", "blocked",
        `无法写入托管目录：${options.home}`, "选择其他目录或修复权限"),
  );

  add(
    (await deps.probeWritable(paths.dataRoot))
      ? check("data", "数据目录可写", "required", "ok", paths.dataRoot)
      : check("data", "数据目录可写", "required", "blocked",
        `无法写入数据目录：${paths.dataRoot}`, "选择其他数据目录或修复权限"),
  );

  const freeBytes = await deps.freeDisk(options.home);
  if (freeBytes === null) {
    add(check("disk", "磁盘空间", "required", "unverified", "无法读取可用空间。"));
  } else if (freeBytes < 2 * 1024 * 1024 * 1024) {
    add(check("disk", "磁盘空间", "required", "blocked",
      `可用空间不足 2 GB（${Math.floor(freeBytes / 1024 / 1024)} MB）。`, "释放磁盘空间"));
  } else {
    add(check("disk", "磁盘空间", "required", "ok",
      `可用约 ${Math.floor(freeBytes / 1024 / 1024 / 1024)} GB。`));
  }

  const uvChoices = respectOverride(uvCandidates(search));
  if (!uvChoices.some((candidate) => candidate.source === "override")) {
    appendExecutableCandidate(uvChoices, await deps.findExecutable("uv"), "PATH");
  }
  let uvCandidate: ResourceCandidate | null = null;
  let uvVersion = "";
  for (const candidate of uvChoices) {
    if (!(await deps.isFile(candidate.path))) continue;
    const result = await deps.run(candidate.path, ["--version"], { timeoutMs: 5_000 });
    if (result.code === 0) {
      uvCandidate = candidate;
      uvVersion = firstLine(result.stdout || result.stderr);
      break;
    }
  }
  if (!uvCandidate) {
    add(check("uv", "uv", "required", "missing",
      "未找到可用的 uv；已检查托管目录和 PATH。", "安装 uv 或恢复自动检测"));
  } else {
    resolvedResources.uv = resolved(uvCandidate);
    add(check("uv", "uv", "required", "ok",
      `${uvVersion}（${uvCandidate.label}）`));
  }

  const pythonChoices = respectOverride(pythonCandidates(search));
  if (!pythonChoices.some((candidate) => candidate.source === "override")) {
    appendExecutableCandidate(pythonChoices, await deps.findExecutable("python"), "PATH");
  }
  let pythonCandidate: ResourceCandidate | null = null;
  let pythonVersion = "";
  const pythonErrors: string[] = [];
  for (const candidate of pythonChoices) {
    if (!(await deps.isFile(candidate.path))) {
      if (candidate.source === "override") {
        pythonErrors.push(`手动选择的解释器不存在：${candidate.path}`);
      }
      continue;
    }
    const version = await deps.run(candidate.path, ["--version"], { timeoutMs: 5_000 });
    if (version.code !== 0) {
      if (candidate.source === "override") {
        pythonErrors.push(`Python 无法执行：${firstLine(version.stderr)}`);
      }
      continue;
    }
    const text = firstLine(version.stdout || version.stderr);
    if (!versionAtLeast(text, 3, 11)) {
      if (candidate.source === "override") {
        pythonErrors.push(`Python 版本低于 3.11：${text}`);
      }
      continue;
    }
    const imports = await deps.run(
      candidate.path,
      ["-c", "import ecom_crawler, fastapi, uvicorn; print('ok')"],
      { timeoutMs: 15_000 },
    );
    if (imports.code !== 0) {
      if (candidate.source === "override") {
        pythonErrors.push(`后端依赖不可导入：${firstLine(imports.stderr)}`);
      }
      continue;
    }
    pythonCandidate = candidate;
    pythonVersion = text;
    break;
  }

  let pythonPath: string | null = null;
  if (!pythonCandidate) {
    const detail = pythonErrors.length > 0
      ? pythonErrors.join("；")
      : "未找到可用的 Python 3.11+ 虚拟环境；已检查托管目录、app/.venv、仓库根 .venv、crawl-base 和 PATH。";
    add(check("python", "Python 环境", "required", "missing", detail, "选择虚拟环境或安装运行环境"));
    add(check("venv", "后端依赖", "required", "missing", "没有可导入后端依赖的 Python 环境。", "选择虚拟环境或安装运行环境"));
  } else {
    pythonPath = pythonCandidate.path;
    const venvRoot = pythonCandidate.root ?? venvRootForPython(pythonCandidate.path);
    resolvedResources.python = resolved(pythonCandidate);
    resolvedResources.venv = {
      path: venvRoot,
      source: pythonCandidate.source,
      label: pythonCandidate.label,
    };
    add(check("python", "Python 环境", "required", "ok",
      `${pythonVersion}（${pythonCandidate.label}：${pythonCandidate.path}）`));

    if (pythonCandidate.source === "managed") {
      let manifest: EnvironmentManifest | null = null;
      try {
        const parsed = JSON.parse(
          await deps.readFile(path.join(options.home, "environment.json")),
        ) as EnvironmentManifest;
        if (parsed?.schema === 1) manifest = parsed;
      } catch {
        manifest = null;
      }
      const lockPath = path.join(options.backendRoot, "uv.lock");
      const expected = manifest?.venv?.lockSha256;
      if (expected) {
        const actual = sha256Text(await deps.readFile(lockPath));
        add(
          actual === expected
            ? check("venv", "后端依赖", "required", "ok", "锁文件与虚拟环境一致。")
            : check("venv", "后端依赖", "required", "outdated",
              "uv.lock 已变化，虚拟环境需要重新同步。", "修复后端依赖"),
        );
      } else {
        add(check("venv", "后端依赖", "required", "unverified",
          "依赖可导入，但尚未记录锁文件哈希。", "运行环境修复"));
      }
    } else {
      add(check("venv", "后端依赖", "required", "unverified",
        `使用已有虚拟环境：${venvRoot}；依赖可导入，但未记录 uv.lock 哈希。`,
        "需要严格校验时改用托管环境"));
    }
  }

  add(
    (await deps.canBindLoopback())
      ? check("port", "本机端口", "required", "ok", "可以在 127.0.0.1 上分配空闲端口。")
      : check("port", "本机端口", "required", "blocked", "无法绑定回环端口。", "检查网络或安全软件"),
  );

  const browserExeChoices = respectOverride(browserExecutableCandidates(search));
  let browserExeCandidate: ResourceCandidate | null = null;
  for (const candidate of browserExeChoices) {
    if (await deps.isFile(candidate.path)) {
      browserExeCandidate = candidate;
      break;
    }
  }
  if (browserExeCandidate) {
    resolvedResources.browserExecutable = resolved(browserExeCandidate);
    add(check("browser", "浏览器采集", "feature", "ok",
      `使用系统浏览器：${browserExeCandidate.path}（${browserExeCandidate.label}）`));
  } else if (browserExeChoices.some((candidate) => candidate.source === "override")) {
    add(check("browser", "浏览器采集", "feature", "missing",
      `手动选择的浏览器不可用：${browserExeChoices[0]?.path ?? ""}`, "重新选择或恢复自动检测"));
  } else {
    const browserChoices = respectOverride(browserCandidates(search));
    let browserCandidate: ResourceCandidate | null = null;
    for (const candidate of browserChoices) {
      const entries = await deps.listDir(candidate.path);
      if (entries.some((name) => /^(chromium|chrome)-/i.test(name))) {
        browserCandidate = candidate;
        break;
      }
    }
    if (browserCandidate) {
      resolvedResources.browser = resolved(browserCandidate);
      add(check("browser", "浏览器采集", "feature", "ok",
        `使用已有 Playwright／Patchright 浏览器：${browserCandidate.path}（${browserCandidate.label}）`));
    } else if (browserChoices.some((candidate) => candidate.source === "override")) {
      add(check("browser", "浏览器采集", "feature", "missing",
        `手动选择的浏览器目录不可用：${browserChoices[0]?.path ?? ""}`, "重新选择或恢复自动检测"));
    } else {
      const systemBrowsers = deps.platform === "win32"
        ? [
            path.join(env.PROGRAMFILES || "C:\\Program Files", "Google", "Chrome", "Application", "chrome.exe"),
            path.join(env.PROGRAMFILES || "C:\\Program Files", "Microsoft", "Edge", "Application", "msedge.exe"),
            path.join(env["PROGRAMFILES(X86)"] || "C:\\Program Files (x86)", "Google", "Chrome", "Application", "chrome.exe"),
            path.join(env["PROGRAMFILES(X86)"] || "C:\\Program Files (x86)", "Microsoft", "Edge", "Application", "msedge.exe"),
            path.join(env.LOCALAPPDATA || "", "Google", "Chrome", "Application", "chrome.exe"),
            path.join(env.LOCALAPPDATA || "", "Microsoft", "Edge", "Application", "msedge.exe"),
          ]
        : [
            "/usr/bin/google-chrome",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
          ];
      let systemBrowser: string | null = null;
      for (const candidate of systemBrowsers) {
        if (candidate && (await deps.isFile(candidate))) {
          systemBrowser = candidate;
          break;
        }
      }
      if (!systemBrowser) {
        for (const name of ["chrome", "msedge"]) {
          const found = await deps.findExecutable(name);
          if (found && (await deps.isFile(found))) {
            systemBrowser = found;
            break;
          }
        }
      }
      if (systemBrowser) {
        resolvedResources.browserExecutable = {
          path: systemBrowser,
          source: "system",
          label: "系统浏览器",
        };
        add(check("browser", "浏览器采集", "feature", "ok", `使用系统浏览器：${systemBrowser}`));
      } else {
        add(check("browser", "浏览器采集", "feature", "missing",
          "未找到 Patchright Chromium、Playwright 浏览器或系统 Chrome／Edge。", "安装浏览器环境"));
      }
    }
  }

  const opencodeChoices = respectOverride(opencodeCandidates(search));
  if (!opencodeChoices.some((candidate) => candidate.source === "override")) {
    appendExecutableCandidate(opencodeChoices, await deps.findExecutable("opencode"), "PATH");
  }
  let opencodeCandidate: ResourceCandidate | null = null;
  let opencodeVersion = "";
  for (const candidate of opencodeChoices) {
    if (!(await deps.isFile(candidate.path))) continue;
    const [command, commandArgs] = executableCall(candidate.path, ["--version"]);
    const version = await deps.run(command, commandArgs, { timeoutMs: 8_000 });
    if (version.code === 0) {
      opencodeCandidate = candidate;
      opencodeVersion = firstLine(version.stdout || version.stderr);
      break;
    }
  }
  if (!opencodeCandidate) {
    add(check("opencode", "AI 构建", "feature", "missing",
      "未找到 OpenCode；已有规则仍可运行。安装与配置见 https://opencode.ai/docs/，也可设置 OPENCODE_BIN。",
      "打开官方安装说明"));
  } else {
    resolvedResources.opencode = resolved(opencodeCandidate);
    add(check("opencode", "AI 构建", "feature", "ok",
      `${opencodeVersion}（${opencodeCandidate.label}：${opencodeCandidate.path}）`));
  }

  const skillChoices = respectOverride(skillsCandidates(search));
  if (!skillChoices.some((candidate) => candidate.source === "override")) {
    const repoParent = path.dirname(path.resolve(options.backendRoot, ".."));
    const currentRepo = path.basename(path.resolve(options.backendRoot, ".."));
    for (const name of await deps.listDir(repoParent)) {
      if (name === currentRepo) continue;
      const candidatePath = path.join(repoParent, name, "skills");
      if (skillChoices.some((candidate) => candidate.path.toLowerCase() === candidatePath.toLowerCase())) {
        continue;
      }
      skillChoices.push({
        path: candidatePath,
        source: "auto",
        label: `${name}/skills`,
      });
    }
  }
  let skillsCandidate: ResourceCandidate | null = null;
  let skillsCount = 0;
  for (const candidate of skillChoices) {
    const count = await countSkillFiles(deps, candidate.path);
    if (count > 0) {
      skillsCandidate = candidate;
      skillsCount = count;
      break;
    }
  }
  if (skillsCandidate) {
    resolvedResources.skills = resolved(skillsCandidate);
    add(check("skills", "构建技能", "feature", "ok",
      `使用${skillsCandidate.label}：${skillsCandidate.path}（${skillsCount} 个 SKILL.md）`));
  } else if (skillChoices.some((candidate) => candidate.source === "override")) {
    add(check("skills", "构建技能", "feature", "missing",
      `手动选择的技能目录不可用：${skillChoices[0]?.path ?? ""}`, "重新选择或恢复自动检测"));
  } else {
    add(check("skills", "构建技能", "feature", "missing",
      "未找到构建技能；已扫描托管目录、项目 skills、OpenCode／Claude／Agents／Codex 技能目录。", "同步技能"));
  }

  const requiredTools = ["git", "curl", "rg", "jq"];
  const missingTools: string[] = [];
  for (const tool of requiredTools) {
    if (!(await deps.findExecutable(tool))) missingTools.push(tool);
  }
  add(
    missingTools.length === 0
      ? check("tools", "构建辅助工具", "optional", "ok", "Git、curl、rg、jq 可用。")
      : check("tools", "构建辅助工具", "optional", "missing",
        `缺少：${missingTools.join("、")}；只影响部分构建技能。`),
  );

  const dbPath = path.join(paths.dataRoot, "tasks.db");
  if (!(await deps.isFile(dbPath))) {
    add(check("database", "任务账本", "required", "ok", "尚未创建账本，首次运行会新建。"));
  } else if (!pythonPath) {
    add(check("database", "任务账本", "required", "unverified", "账本存在，但 Python 环境缺失，暂不能检查。"));
  } else {
    const result = await deps.run(
      pythonPath,
      [
        "-c",
        "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('PRAGMA quick_check').fetchone()[0]); c.close()",
        dbPath,
      ],
      { timeoutMs: 15_000 },
    );
    add(
      result.code === 0 && firstLine(result.stdout).toLowerCase() === "ok"
        ? check("database", "任务账本", "required", "ok", "SQLite quick_check 通过。")
        : check("database", "任务账本", "required", "blocked",
          `账本检查失败：${firstLine(result.stderr || result.stdout)}`, "备份后恢复账本"),
    );
  }

  const requiredFailed = checks.some(
    (item) =>
      item.level === "required" &&
      (item.status === "missing" || item.status === "outdated" || item.status === "blocked"),
  );
  const degraded = checks.some(
    (item) =>
      item.level === "feature" &&
      (item.status === "missing" || item.status === "outdated" || item.status === "blocked" || item.status === "unverified"),
  );

  return {
    schema: 1,
    checkedAt: new Date().toISOString(),
    platform: deps.platform,
    arch: deps.arch,
    home: options.home,
    dataRoot: paths.dataRoot,
    backendRoot: options.backendRoot,
    ok: !requiredFailed,
    degraded,
    checks,
    resolved: resolvedResources,
  };
}
