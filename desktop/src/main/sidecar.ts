import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";

export interface SidecarOptions {
  pythonPath: string;
  backendRoot: string;
  dataRoot: string;
  logsRoot: string;
  skillsRoot?: string;
  browserRoot?: string;
  browserExecutable?: string;
  port: number;
  token: string;
}

export interface Sidecar {
  port: number;
  token: string;
  child: ChildProcess;
  waitForHealth(timeoutMs?: number): Promise<void>;
  stop(): Promise<void>;
  onExit(callback: (code: number | null) => void): void;
}

export async function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

export async function startSidecar(options: SidecarOptions): Promise<Sidecar> {
  const logsRoot = options.logsRoot;
  fs.mkdirSync(logsRoot, { recursive: true });
  fs.mkdirSync(path.join(options.dataRoot, "rules"), { recursive: true });
  fs.mkdirSync(path.join(options.dataRoot, "out"), { recursive: true });
  const logPath = path.join(logsRoot, `backend-${new Date().toISOString().slice(0, 10)}.log`);
  const logFd = fs.openSync(logPath, "a");

  const child = spawn(
    options.pythonPath,
    [
      "-m",
      "ecom_crawler",
      "serve",
      "--db",
      path.join(options.dataRoot, "tasks.db"),
      "--out-root",
      path.join(options.dataRoot, "out"),
      "--rules-dir",
      path.join(options.dataRoot, "rules"),
      "--host",
      "127.0.0.1",
      "--port",
      String(options.port),
      "--access-token",
      options.token,
    ],
    {
      cwd: options.backendRoot,
      env: {
        ...process.env,
        PYTHONUTF8: "1",
        PYTHONIOENCODING: "utf-8",
        ECOM_LOG_DIR: options.logsRoot,
        ...(options.skillsRoot ? { ECOM_BUILD_SKILLS_DIR: options.skillsRoot } : {}),
        ...(options.browserRoot ? { PLAYWRIGHT_BROWSERS_PATH: options.browserRoot } : {}),
        ...(options.browserExecutable
          ? {
              ECOM_BROWSER_EXECUTABLE: options.browserExecutable,
              SCRAPLING_EXECUTABLE_PATH: options.browserExecutable,
            }
          : {}),
      },
      stdio: ["ignore", logFd, logFd],
      windowsHide: true,
      detached: process.platform !== "win32",
    },
  );

  let exitCallback: ((code: number | null) => void) | null = null;
  let stopped = false;
  child.once("exit", (code) => {
    fs.closeSync(logFd);
    if (!stopped) exitCallback?.(code);
  });

  const sidecar: Sidecar = {
    port: options.port,
    token: options.token,
    child,
    async waitForHealth(timeoutMs = 60_000) {
      const deadline = Date.now() + timeoutMs;
      let lastError = "未收到健康响应";
      while (Date.now() < deadline) {
        if (child.exitCode !== null) {
          throw new Error(`后端已退出（退出码 ${child.exitCode}），日志：${logPath}`);
        }
        try {
          const response = await fetch(`http://127.0.0.1:${options.port}/api/health`, {
            signal: AbortSignal.timeout(3_000),
          });
          // /api/health is protected when an access key is configured.
          // A 401 still proves the server is listening; login happens next.
          if (response.ok || response.status === 401) return;
          lastError = `HTTP ${response.status}`;
        } catch (error) {
          lastError = error instanceof Error ? error.message : String(error);
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
      throw new Error(`等待后端健康检查超时：${lastError}；日志：${logPath}`);
    },
    async stop() {
      if (stopped || child.exitCode !== null) return;
      stopped = true;
      try {
        if (process.platform === "win32") {
          child.kill();
        } else if (child.pid) {
          process.kill(-child.pid, "SIGTERM");
        }
      } catch {
        // Fall through to the forced kill.
      }
      const exited = await new Promise<boolean>((resolve) => {
        const timer = setTimeout(() => resolve(false), 5_000);
        child.once("exit", () => {
          clearTimeout(timer);
          resolve(true);
        });
      });
      if (!exited && child.pid) {
        if (process.platform === "win32") {
          spawn("taskkill.exe", ["/PID", String(child.pid), "/T", "/F"], {
            windowsHide: true,
            stdio: "ignore",
          });
        } else {
          try {
            process.kill(-child.pid, "SIGKILL");
          } catch {
            // Already gone.
          }
        }
      }
    },
    onExit(callback) {
      exitCallback = callback;
    },
  };
  return sidecar;
}
