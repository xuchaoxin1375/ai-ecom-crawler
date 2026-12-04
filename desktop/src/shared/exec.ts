import { execFile } from "node:child_process";

import type { CommandResult } from "./types";

export interface RunOptions {
  cwd?: string;
  env?: NodeJS.ProcessEnv;
  timeoutMs?: number;
}

export function runCommand(
  command: string,
  args: string[],
  options: RunOptions = {},
): Promise<CommandResult> {
  return new Promise((resolve) => {
    execFile(
      command,
      args,
      {
        cwd: options.cwd,
        env: options.env,
        timeout: options.timeoutMs ?? 10_000,
        windowsHide: true,
        maxBuffer: 4 * 1024 * 1024,
        shell: false,
      },
      (error, stdout, stderr) => {
        if (!error) {
          resolve({ code: 0, stdout: String(stdout ?? ""), stderr: String(stderr ?? "") });
          return;
        }
        const code = typeof (error as NodeJS.ErrnoException).code === "number"
          ? Number((error as NodeJS.ErrnoException).code)
          : 127;
        resolve({
          code,
          stdout: String(stdout ?? ""),
          stderr: String(stderr ?? error.message ?? ""),
        });
      },
    );
  });
}

export async function findExecutable(
  name: string,
  platform: NodeJS.Platform = process.platform,
): Promise<string | null> {
  const command = platform === "win32" ? "where.exe" : "which";
  const result = await runCommand(command, [name], { timeoutMs: 5_000 });
  if (result.code !== 0) return null;
  const lines = result.stdout
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  if (platform === "win32") {
    return (
      lines.find((line) => /\.exe$/i.test(line)) ||
      lines.find((line) => /\.(cmd|bat)$/i.test(line)) ||
      lines[0] ||
      null
    );
  }
  return lines[0] ?? null;
}
