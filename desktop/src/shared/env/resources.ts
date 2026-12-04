import os from "node:os";
import path from "node:path";

import { desktopPaths } from "../paths";
import type {
  ResourceOverrides,
  ResourceSource,
  ResolvedResource,
  ResolvedResources,
} from "../types";

export type { ResourceKind, ResourceOverrides, ResourceSource, ResolvedResource, ResolvedResources } from "../types";

export interface ResourceCandidate {
  path: string;
  source: ResourceSource;
  label: string;
  root?: string;
}

export interface ResourceSearchOptions {
  home: string;
  backendRoot: string;
  platform?: NodeJS.Platform;
  userHome?: string;
  env?: NodeJS.ProcessEnv;
  overrides?: ResourceOverrides;
}

export function emptyResolvedResources(): ResolvedResources {
  const empty = (): ResolvedResource => ({ path: null, source: null });
  return {
    uv: empty(),
    python: empty(),
    venv: empty(),
    skills: empty(),
    browser: empty(),
    browserExecutable: empty(),
    opencode: empty(),
  };
}

export function pythonPathForVenv(root: string, platform: NodeJS.Platform = process.platform): string {
  return platform === "win32"
    ? path.join(root, "Scripts", "python.exe")
    : path.join(root, "bin", "python");
}

export function venvRootForPython(pythonPath: string): string {
  const parent = path.dirname(pythonPath);
  return /^(Scripts|bin)$/i.test(path.basename(parent)) ? path.dirname(parent) : parent;
}

export function defaultCrawlBaseHome(platform: NodeJS.Platform, userHome: string, env: NodeJS.ProcessEnv): string {
  const override = env.CRAWL_BASE_HOME?.trim();
  if (override) return path.resolve(override);
  if (platform === "win32") {
    return path.join(env.LOCALAPPDATA || path.join(userHome, "AppData", "Local"), "crawl-base");
  }
  if (platform === "darwin") return path.join(userHome, ".crawl-base");
  return path.join(env.XDG_DATA_HOME || path.join(userHome, ".local", "share"), "crawl-base");
}

function samePath(left: string, right: string, platform: NodeJS.Platform): boolean {
  return platform === "win32"
    ? left.toLowerCase() === right.toLowerCase()
    : left === right;
}

function push(
  candidates: ResourceCandidate[],
  platform: NodeJS.Platform,
  candidate: ResourceCandidate,
): void {
  const normalized = path.resolve(candidate.path);
  if (candidates.some((item) => samePath(item.path, normalized, platform))) return;
  candidates.push({ ...candidate, path: normalized });
}

function searchContext(options: ResourceSearchOptions) {
  const platform = options.platform ?? process.platform;
  const userHome = options.userHome ?? os.homedir();
  const env = options.env ?? process.env;
  return {
    platform,
    userHome,
    env,
    localAppData: env.LOCALAPPDATA || path.join(userHome, "AppData", "Local"),
    appData: env.APPDATA || path.join(userHome, "AppData", "Roaming"),
    paths: desktopPaths(options.home, options.backendRoot, undefined, platform),
    overrides: options.overrides ?? {},
  };
}

export function pythonCandidates(options: ResourceSearchOptions): ResourceCandidate[] {
  const { platform, env, userHome, paths, overrides } = searchContext(options);
  const candidates: ResourceCandidate[] = [];

  if (overrides.pythonPath) {
    push(candidates, platform, {
      path: overrides.pythonPath,
      source: "override",
      label: "手动选择",
      root: venvRootForPython(overrides.pythonPath),
    });
  }
  if (overrides.venvRoot) {
    const pythonPath = pythonPathForVenv(overrides.venvRoot, platform);
    push(candidates, platform, {
      path: pythonPath,
      source: "override",
      label: "手动选择",
      root: overrides.venvRoot,
    });
  }

  push(candidates, platform, {
    path: paths.venvPython,
    source: "managed",
    label: "托管虚拟环境",
    root: paths.venvRoot,
  });
  const appVenv = path.join(options.backendRoot, ".venv");
  push(candidates, platform, {
    path: pythonPathForVenv(appVenv, platform),
    source: "auto",
    label: "仓库 app/.venv",
    root: appVenv,
  });
  const repoVenv = path.resolve(options.backendRoot, "..", ".venv");
  push(candidates, platform, {
    path: pythonPathForVenv(repoVenv, platform),
    source: "auto",
    label: "仓库根 .venv",
    root: repoVenv,
  });
  const crawlBase = defaultCrawlBaseHome(platform, userHome, env);
  push(candidates, platform, {
    path: pythonPathForVenv(path.join(crawlBase, ".venv"), platform),
    source: "auto",
    label: "crawl-base",
    root: path.join(crawlBase, ".venv"),
  });
  return candidates;
}

export function uvCandidates(options: ResourceSearchOptions): ResourceCandidate[] {
  const { platform, userHome, env, paths, overrides } = searchContext(options);
  const candidates: ResourceCandidate[] = [];
  if (overrides.uvPath) {
    push(candidates, platform, { path: overrides.uvPath, source: "override", label: "手动选择" });
  }
  push(candidates, platform, { path: paths.uvPath, source: "managed", label: "托管目录" });
  if (env.UV) {
    push(candidates, platform, { path: env.UV, source: "auto", label: "UV 环境变量" });
  }
  push(candidates, platform, {
    path: path.join(userHome, ".local", "bin", platform === "win32" ? "uv.exe" : "uv"),
    source: "auto",
    label: "用户目录",
  });
  push(candidates, platform, {
    path: path.join(userHome, ".cargo", "bin", platform === "win32" ? "uv.exe" : "uv"),
    source: "auto",
    label: "Cargo 目录",
  });
  return candidates;
}

export function skillsCandidates(options: ResourceSearchOptions): ResourceCandidate[] {
  const { platform, userHome, env, localAppData, appData, paths, overrides } = searchContext(options);
  const candidates: ResourceCandidate[] = [];
  if (overrides.skillsRoot) {
    push(candidates, platform, {
      path: overrides.skillsRoot,
      source: "override",
      label: "手动选择",
    });
  }
  push(candidates, platform, { path: paths.skillsRoot, source: "managed", label: "托管目录" });
  if (env.ECOM_BUILD_SKILLS_DIR) {
    push(candidates, platform, {
      path: env.ECOM_BUILD_SKILLS_DIR,
      source: "auto",
      label: "ECOM_BUILD_SKILLS_DIR",
    });
  }
  push(candidates, platform, {
    path: path.resolve(options.backendRoot, "..", "skills"),
    source: "auto",
    label: "项目 skills",
  });
  push(candidates, platform, {
    path: path.join(userHome, ".config", "opencode", "skills"),
    source: "auto",
    label: "OpenCode 全局技能",
  });
  push(candidates, platform, {
    path: path.join(userHome, ".claude", "skills"),
    source: "auto",
    label: "Claude 全局技能",
  });
  push(candidates, platform, {
    path: path.join(userHome, ".agents", "skills"),
    source: "auto",
    label: "Agents 全局技能",
  });
  push(candidates, platform, {
    path: path.join(userHome, ".codex", "skills"),
    source: "auto",
    label: "Codex 全局技能",
  });
  push(candidates, platform, {
    path: path.join(appData, "opencode", "skills"),
    source: "auto",
    label: "OpenCode AppData",
  });
  push(candidates, platform, {
    path: path.join(localAppData, "opencode", "skills"),
    source: "auto",
    label: "OpenCode 本地数据",
  });
  push(candidates, platform, {
    path: path.join(userHome, ".local", "share", "opencode", "skills"),
    source: "auto",
    label: "OpenCode 用户数据",
  });
  return candidates;
}

export function browserCandidates(options: ResourceSearchOptions): ResourceCandidate[] {
  const { platform, userHome, env, localAppData, paths, overrides } = searchContext(options);
  const candidates: ResourceCandidate[] = [];
  if (overrides.browserRoot) {
    push(candidates, platform, {
      path: overrides.browserRoot,
      source: "override",
      label: "手动选择",
    });
  }
  push(candidates, platform, { path: paths.browserRoot, source: "managed", label: "托管目录" });
  if (env.PLAYWRIGHT_BROWSERS_PATH) {
    push(candidates, platform, {
      path: env.PLAYWRIGHT_BROWSERS_PATH,
      source: "auto",
      label: "PLAYWRIGHT_BROWSERS_PATH",
    });
  }
  if (platform === "win32") {
    push(candidates, platform, {
      path: path.join(localAppData, "ms-playwright"),
      source: "auto",
      label: "Playwright 缓存",
    });
  } else if (platform === "darwin") {
    push(candidates, platform, {
      path: path.join(userHome, "Library", "Caches", "ms-playwright"),
      source: "auto",
      label: "Playwright 缓存",
    });
  } else {
    push(candidates, platform, {
      path: path.join(userHome, ".cache", "ms-playwright"),
      source: "auto",
      label: "Playwright 缓存",
    });
  }
  return candidates;
}

export function browserExecutableCandidates(options: ResourceSearchOptions): ResourceCandidate[] {
  const { platform, env, overrides } = searchContext(options);
  const candidates: ResourceCandidate[] = [];
  if (overrides.browserExecutable) {
    push(candidates, platform, {
      path: overrides.browserExecutable,
      source: "override",
      label: "手动选择",
    });
  }
  for (const name of ["ECOM_BROWSER_EXECUTABLE", "ECOM_CHROME_PATH", "CHROME_PATH"]) {
    const value = env[name];
    if (value) {
      push(candidates, platform, { path: value, source: "auto", label: name });
    }
  }
  return candidates;
}

export function opencodeCandidates(options: ResourceSearchOptions): ResourceCandidate[] {
  const { platform, userHome, env, localAppData, appData, paths, overrides } = searchContext(options);
  const candidates: ResourceCandidate[] = [];
  if (overrides.opencodePath) {
    push(candidates, platform, {
      path: overrides.opencodePath,
      source: "override",
      label: "手动选择",
    });
  }
  push(candidates, platform, { path: paths.opencodePath, source: "managed", label: "托管目录" });
  if (env.OPENCODE_BIN) {
    push(candidates, platform, {
      path: env.OPENCODE_BIN,
      source: "auto",
      label: "OPENCODE_BIN",
    });
  }
  if (platform === "win32") {
    for (const name of ["opencode.cmd", "opencode.ps1"]) {
      push(candidates, platform, {
        path: path.join(appData, "npm", name),
        source: "auto",
        label: "npm 全局目录",
      });
    }
    push(candidates, platform, {
      path: path.join(localAppData, "opencode", "opencode.exe"),
      source: "auto",
      label: "本地安装目录",
    });
  }
  push(candidates, platform, {
    path: path.join(userHome, ".opencode", "bin", platform === "win32" ? "opencode.exe" : "opencode"),
    source: "auto",
    label: "OpenCode 用户目录",
  });
  push(candidates, platform, {
    path: path.join(userHome, ".local", "bin", platform === "win32" ? "opencode.exe" : "opencode"),
    source: "auto",
    label: "用户 bin",
  });
  return candidates;
}
