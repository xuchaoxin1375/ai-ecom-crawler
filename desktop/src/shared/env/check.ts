import fs from "node:fs/promises";
import net from "node:net";
import path from "node:path";

import { findExecutable, runCommand } from "../exec";
import { sha256Text } from "../manifest";
import { desktopPaths } from "../paths";
import type { CheckStatus, CommandResult, EnvCheck, EnvironmentManifest, EnvReport } from "../types";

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

export async function checkEnvironment(
  options: CheckOptions,
  deps: CheckDeps = createDefaultCheckDeps(),
): Promise<EnvReport> {
  const paths = desktopPaths(options.home, options.backendRoot, options.dataRoot, deps.platform);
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

  let uvPath: string | null = (await deps.isFile(paths.uvPath)) ? paths.uvPath : null;
  if (!uvPath) uvPath = await deps.findExecutable("uv");
  if (!uvPath) {
    add(check("uv", "uv", "required", "missing", "未找到 uv。", "运行环境安装"));
  } else {
    const result = await deps.run(uvPath, ["--version"], { timeoutMs: 5_000 });
    add(
      result.code === 0
        ? check("uv", "uv", "required", "ok", firstLine(result.stdout || result.stderr))
        : check("uv", "uv", "required", "missing", `uv 无法执行：${firstLine(result.stderr)}`, "修复 uv"),
    );
  }

  const pythonExists = await deps.isFile(paths.venvPython);
  if (!pythonExists) {
    add(check("python", "托管 Python", "required", "missing",
      `虚拟环境不存在：${paths.venvPython}`, "运行环境安装"));
    add(check("venv", "后端依赖", "required", "missing", "虚拟环境尚未创建。", "运行环境安装"));
  } else {
    const version = await deps.run(paths.venvPython, ["--version"], { timeoutMs: 5_000 });
    if (version.code !== 0) {
      add(check("python", "托管 Python", "required", "missing",
        `Python 无法执行：${firstLine(version.stderr)}`, "修复 Python"));
    } else {
      const text = firstLine(version.stdout || version.stderr);
      add(
        versionAtLeast(text, 3, 11)
          ? check("python", "托管 Python", "required", "ok", text)
          : check("python", "托管 Python", "required", "outdated", text, "安装 Python 3.11+"),
      );
    }

    const imports = await deps.run(
      paths.venvPython,
      ["-c", "import ecom_crawler, fastapi, uvicorn; print('ok')"],
      { timeoutMs: 15_000 },
    );
    if (imports.code !== 0) {
      add(check("venv", "后端依赖", "required", "missing",
        `后端依赖不可导入：${firstLine(imports.stderr)}`, "重新同步后端依赖"));
    } else {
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
    }
  }

  add(
    (await deps.canBindLoopback())
      ? check("port", "本机端口", "required", "ok", "可以在 127.0.0.1 上分配空闲端口。")
      : check("port", "本机端口", "required", "blocked", "无法绑定回环端口。", "检查网络或安全软件"),
  );

  const browserEntries = await deps.listDir(paths.browserRoot);
  const hasManagedBrowser = browserEntries.some((name) =>
    /^(chromium|chrome)-/i.test(name),
  );
  const systemBrowsers = deps.platform === "win32"
    ? [
        path.join(process.env.PROGRAMFILES || "C:\\Program Files", "Google", "Chrome", "Application", "chrome.exe"),
        path.join(process.env["PROGRAMFILES(X86)"] || "C:\\Program Files (x86)", "Microsoft", "Edge", "Application", "msedge.exe"),
      ]
    : [
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
      ];
  let systemBrowser: string | null = null;
  for (const candidate of systemBrowsers) {
    if (await deps.isFile(candidate)) {
      systemBrowser = candidate;
      break;
    }
  }
  add(
    hasManagedBrowser || systemBrowser
      ? check("browser", "浏览器采集", "feature", "ok",
        hasManagedBrowser ? "已安装托管 Chromium。" : `使用系统浏览器：${systemBrowser}`)
      : check("browser", "浏览器采集", "feature", "missing",
        "未找到 Patchright Chromium 或系统 Chrome／Edge。", "安装浏览器环境"),
  );

  let opencodePath: string | null = (await deps.isFile(paths.opencodePath)) ? paths.opencodePath : null;
  if (!opencodePath) opencodePath = await deps.findExecutable("opencode");
  if (!opencodePath) {
    add(check("opencode", "AI 构建", "feature", "missing",
      "未找到 OpenCode；已有规则仍可运行。安装与配置见 https://opencode.ai/docs/，也可设置 OPENCODE_BIN。",
      "打开官方安装说明"));
  } else {
    const [command, commandArgs] = executableCall(opencodePath, ["--version"]);
    const version = await deps.run(command, commandArgs, { timeoutMs: 8_000 });
    add(
      version.code === 0
        ? check("opencode", "AI 构建", "feature", "ok", firstLine(version.stdout || version.stderr))
        : check("opencode", "AI 构建", "feature", "missing",
          `OpenCode 无法执行：${firstLine(version.stderr)}`, "检查 OpenCode 安装"),
    );
  }

  const skillEntries = await deps.listDir(paths.skillsRoot);
  add(
    skillEntries.length > 0
      ? check("skills", "构建技能", "feature", "ok", `已找到 ${skillEntries.length} 个技能条目。`)
      : check("skills", "构建技能", "feature", "missing",
        "未同步构建技能；AI 构建可能缺少分析方法。", "同步技能"),
  );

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
  } else if (!pythonExists) {
    add(check("database", "任务账本", "required", "unverified", "账本存在，但虚拟环境缺失，暂不能检查。"));
  } else {
    const result = await deps.run(
      paths.venvPython,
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
  };
}
