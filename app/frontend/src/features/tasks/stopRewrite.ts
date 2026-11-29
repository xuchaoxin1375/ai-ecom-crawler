export const STOP_REWRITE_POLL_MS = 1500;
export const STOP_REWRITE_TIMEOUT_MS = 60_000;

export class StopRewriteTimeoutError extends Error {
  constructor(message = "等待运行结束超时") {
    super(message);
    this.name = "StopRewriteTimeoutError";
  }
}

export function isTerminalTaskState(state: string): boolean {
  return state === "CANCELLED" || state === "FINISHED";
}

interface WaitForTaskTerminalOptions<T extends { state: string }> {
  getTask: () => Promise<T>;
  sleep?: (ms: number) => Promise<void>;
  now?: () => number;
  timeoutMs?: number;
  pollMs?: number;
}

export async function waitForTaskTerminal<T extends { state: string }>({
  getTask,
  sleep = (ms) => new Promise<void>((resolve) => window.setTimeout(resolve, ms)),
  now = () => Date.now(),
  timeoutMs = STOP_REWRITE_TIMEOUT_MS,
  pollMs = STOP_REWRITE_POLL_MS,
}: WaitForTaskTerminalOptions<T>): Promise<T> {
  const deadline = now() + timeoutMs;
  while (true) {
    const task = await getTask();
    if (isTerminalTaskState(task.state)) return task;
    if (now() >= deadline) {
      throw new StopRewriteTimeoutError(
        `运行在 ${Math.round(timeoutMs / 1000)} 秒内没有结束`,
      );
    }
    await sleep(pollMs);
  }
}
