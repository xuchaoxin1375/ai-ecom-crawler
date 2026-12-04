import os from "node:os";
import path from "node:path";

export interface DesktopPaths {
  home: string;
  dataRoot: string;
  backendRoot: string;
  runtimeRoot: string;
  uvPath: string;
  pythonRoot: string;
  venvRoot: string;
  venvPython: string;
  browserRoot: string;
  opencodePath: string;
  skillsRoot: string;
  logsRoot: string;
}

export function defaultDesktopHome(
  platform: NodeJS.Platform = process.platform,
  env: NodeJS.ProcessEnv = process.env,
): string {
  if (platform === "win32") {
    return path.join(env.LOCALAPPDATA || env.APPDATA || os.homedir(), "ai-ecom-crawler");
  }
  if (platform === "darwin") {
    return path.join(os.homedir(), "Library", "Application Support", "ai-ecom-crawler");
  }
  return path.join(env.XDG_DATA_HOME || path.join(os.homedir(), ".local", "share"), "ai-ecom-crawler");
}

export function desktopPaths(
  home: string,
  backendRoot: string,
  dataRoot?: string,
  platform: NodeJS.Platform = process.platform,
): DesktopPaths {
  const runtimeRoot = path.join(home, "runtime");
  const venvRoot = path.join(runtimeRoot, "venv");
  const venvPython =
    platform === "win32"
      ? path.join(venvRoot, "Scripts", "python.exe")
      : path.join(venvRoot, "bin", "python");
  return {
    home,
    dataRoot: dataRoot || path.join(home, "data"),
    backendRoot,
    runtimeRoot,
    uvPath: path.join(runtimeRoot, "uv", platform === "win32" ? "uv.exe" : "uv"),
    pythonRoot: path.join(runtimeRoot, "python"),
    venvRoot,
    venvPython,
    browserRoot: path.join(runtimeRoot, "browsers"),
    opencodePath: path.join(
      runtimeRoot,
      "opencode",
      platform === "win32" ? "opencode.exe" : "opencode",
    ),
    skillsRoot: path.join(home, "skills"),
    logsRoot: path.join(home, "logs"),
  };
}
