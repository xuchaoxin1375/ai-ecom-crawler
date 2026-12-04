import path from "node:path";

import { describe, expect, it } from "vitest";

import { sha256Text } from "../manifest";
import { desktopPaths } from "../paths";
import type { CommandResult, EnvironmentManifest } from "../types";
import { checkEnvironment, type CheckDeps } from "./check";

function makeDeps(
  files: Record<string, string>,
  options: {
    platform?: NodeJS.Platform;
    dirs?: Record<string, string[]>;
    opencode?: string | null;
    writable?: boolean;
    disk?: number;
  } = {},
): CheckDeps {
  const dirs = options.dirs ?? {};
  const run = async (command: string, args: string[]): Promise<CommandResult> => {
    if (command.includes("opencode")) return { code: 0, stdout: "2.3.2\n", stderr: "" };
    if (args.includes("--version")) {
      if (command.toLowerCase().includes("python")) {
        return { code: 0, stdout: "Python 3.13.0\n", stderr: "" };
      }
      return { code: 0, stdout: "uv 0.13.9\n", stderr: "" };
    }
    if (args.includes("-c") && args.some((arg) => arg.includes("quick_check"))) {
      return { code: 0, stdout: "ok\n", stderr: "" };
    }
    return { code: 0, stdout: "ok\n", stderr: "" };
  };
  return {
    platform: options.platform ?? "win32",
    arch: "x64",
    async exists(file) {
      return file in files || file in dirs;
    },
    async isFile(file) {
      return file in files;
    },
    async readFile(file) {
      if (!(file in files)) throw new Error(`missing file: ${file}`);
      return files[file];
    },
    async listDir(dir) {
      return dirs[dir] ?? [];
    },
    async probeWritable() {
      return options.writable ?? true;
    },
    run,
    async findExecutable(name) {
      if (name === "opencode") {
        return options.opencode === undefined ? "/usr/bin/opencode" : options.opencode;
      }
      if (name === "uv") return "/usr/bin/uv";
      return `/usr/bin/${name}`;
    },
    async freeDisk() {
      return options.disk ?? 10 * 1024 * 1024 * 1024;
    },
    async canBindLoopback() {
      return true;
    },
  };
}

function fixture() {
  const home = path.resolve("desktop-test-home");
  const backendRoot = path.join(home, "app");
  const dataRoot = path.join(home, "data");
  const paths = desktopPaths(home, backendRoot, dataRoot, "win32");
  const lock = "lock-content";
  const manifest: EnvironmentManifest = {
    schema: 1,
    updatedAt: "2026-12-04T00:00:00.000Z",
    venv: { path: paths.venvRoot, lockSha256: sha256Text(lock) },
  };
  const managedSkill = path.join(paths.skillsRoot, "product-crawl-workflow");
  const files: Record<string, string> = {
    [path.join(backendRoot, "src", "ecom_crawler", "cli.py")]: "",
    [path.join(backendRoot, "frontend", "dist", "index.html")]: "<html></html>",
    [path.join(backendRoot, "pyproject.toml")]: "",
    [path.join(backendRoot, "uv.lock")]: lock,
    [paths.uvPath]: "",
    [paths.venvPython]: "",
    "/usr/bin/opencode": "",
    [path.join(managedSkill, "SKILL.md")]: "# skill",
    [path.join(home, "environment.json")]: JSON.stringify(manifest),
  };
  return {
    home,
    backendRoot,
    dataRoot,
    paths,
    files,
    dirs: {
      [paths.browserRoot]: ["chromium-123"],
      [paths.skillsRoot]: ["product-crawl-workflow"],
      [managedSkill]: [],
    },
  };
}

describe("checkEnvironment", () => {
  it("reports ready when required and feature checks pass", async () => {
    const f = fixture();
    const report = await checkEnvironment(
      { home: f.home, backendRoot: f.backendRoot, dataRoot: f.dataRoot },
      makeDeps(f.files, { dirs: f.dirs }),
    );
    expect(report.ok).toBe(true);
    expect(report.degraded).toBe(false);
    expect(report.checks.find((item) => item.id === "venv")?.status).toBe("ok");
  });

  it("blocks when core files or the virtual environment are missing", async () => {
    const f = fixture();
    delete f.files[f.paths.venvPython];
    const report = await checkEnvironment(
      { home: f.home, backendRoot: f.backendRoot, dataRoot: f.dataRoot },
      makeDeps(f.files, { dirs: f.dirs }),
    );
    expect(report.ok).toBe(false);
    expect(report.checks.find((item) => item.id === "python")?.status).toBe("missing");
    expect(report.checks.find((item) => item.id === "venv")?.status).toBe("missing");
  });

  it("allows startup with feature degradation", async () => {
    const f = fixture();
    const report = await checkEnvironment(
      { home: f.home, backendRoot: f.backendRoot, dataRoot: f.dataRoot },
      makeDeps(f.files, {
        dirs: { ...f.dirs, [f.paths.browserRoot]: [], [f.paths.skillsRoot]: [] },
        opencode: null,
      }),
    );
    expect(report.ok).toBe(true);
    expect(report.degraded).toBe(true);
    expect(report.checks.find((item) => item.id === "browser")?.status).toBe("missing");
    expect(report.checks.find((item) => item.id === "opencode")?.status).toBe("missing");
    expect(report.checks.find((item) => item.id === "skills")?.status).toBe("missing");
  });

  it("blocks unsupported platforms", async () => {
    const f = fixture();
    const report = await checkEnvironment(
      { home: f.home, backendRoot: f.backendRoot, dataRoot: f.dataRoot },
      makeDeps(f.files, { platform: "linux", dirs: f.dirs }),
    );
    expect(report.ok).toBe(false);
    expect(report.checks.find((item) => item.id === "platform")?.status).toBe("blocked");
  });

  it("marks a changed uv.lock as outdated", async () => {
    const f = fixture();
    f.files[path.join(f.backendRoot, "uv.lock")] = "changed-lock";
    const report = await checkEnvironment(
      { home: f.home, backendRoot: f.backendRoot, dataRoot: f.dataRoot },
      makeDeps(f.files, { dirs: f.dirs }),
    );
    expect(report.ok).toBe(false);
    expect(report.checks.find((item) => item.id === "venv")?.status).toBe("outdated");
  });

  it("reuses repo venv, global skills and Playwright cache without managed installs", async () => {
    const f = fixture();
    delete f.files[f.paths.venvPython];
    f.dirs[f.paths.skillsRoot] = [];
    f.dirs[f.paths.browserRoot] = [];

    const userHome = path.join(f.home, "user");
    const appVenv = path.join(f.backendRoot, ".venv");
    const appPython = path.join(appVenv, "Scripts", "python.exe");
    f.files[appPython] = "";

    const skillsRoot = path.join(userHome, ".config", "opencode", "skills");
    const skillDir = path.join(skillsRoot, "product-crawl-workflow");
    f.dirs[skillsRoot] = ["product-crawl-workflow"];
    f.dirs[skillDir] = [];
    f.files[path.join(skillDir, "SKILL.md")] = "# skill";

    const browserRoot = path.join(userHome, "AppData", "Local", "ms-playwright");
    f.dirs[browserRoot] = ["chromium-1248"];

    const env = {
      LOCALAPPDATA: path.join(userHome, "AppData", "Local"),
      APPDATA: path.join(userHome, "AppData", "Roaming"),
      USERPROFILE: userHome,
      HOME: userHome,
    } as NodeJS.ProcessEnv;
    const report = await checkEnvironment(
      {
        home: f.home,
        backendRoot: f.backendRoot,
        dataRoot: f.dataRoot,
        userHome,
        env,
      },
      makeDeps(f.files, { dirs: f.dirs }),
    );

    expect(report.ok).toBe(true);
    expect(report.resolved?.python.path).toBe(appPython);
    expect(report.resolved?.python.source).toBe("auto");
    expect(report.resolved?.skills.path).toBe(skillsRoot);
    expect(report.resolved?.browser.path).toBe(browserRoot);
    expect(report.checks.find((item) => item.id === "venv")?.status).toBe("unverified");
  });

  it("respects an explicit venv override and reports an invalid one", async () => {
    const f = fixture();
    delete f.files[f.paths.venvPython];
    const external = path.join(f.home, "external-venv");
    const externalPython = path.join(external, "Scripts", "python.exe");
    f.files[externalPython] = "";

    const selected = await checkEnvironment(
      {
        home: f.home,
        backendRoot: f.backendRoot,
        dataRoot: f.dataRoot,
        overrides: { pythonPath: externalPython },
      },
      makeDeps(f.files, { dirs: f.dirs }),
    );
    expect(selected.ok).toBe(true);
    expect(selected.resolved?.python.source).toBe("override");

    const invalid = await checkEnvironment(
      {
        home: f.home,
        backendRoot: f.backendRoot,
        dataRoot: f.dataRoot,
        overrides: { pythonPath: path.join(f.home, "missing-python.exe") },
      },
      makeDeps(f.files, { dirs: f.dirs }),
    );
    expect(invalid.ok).toBe(false);
    expect(invalid.resolved?.python.path).toBeNull();
    expect(invalid.checks.find((item) => item.id === "python")?.status).toBe("missing");
  });

  it("uses a system Chrome executable as the browser source", async () => {
    const f = fixture();
    f.dirs[f.paths.browserRoot] = [];
    const programFiles = path.join(f.home, "Program Files");
    const chrome = path.join(programFiles, "Google", "Chrome", "Application", "chrome.exe");
    f.files[chrome] = "";
    const report = await checkEnvironment(
      {
        home: f.home,
        backendRoot: f.backendRoot,
        dataRoot: f.dataRoot,
        env: { PROGRAMFILES: programFiles } as NodeJS.ProcessEnv,
      },
      makeDeps(f.files, { dirs: f.dirs }),
    );
    expect(report.ok).toBe(true);
    expect(report.resolved?.browserExecutable.path).toBe(chrome);
    expect(report.resolved?.browserExecutable.source).toBe("system");
  });
});
