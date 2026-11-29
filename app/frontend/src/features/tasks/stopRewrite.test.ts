import { describe, expect, it, vi } from "vitest";
import { StopRewriteTimeoutError, waitForTaskTerminal } from "./stopRewrite";

describe("waitForTaskTerminal", () => {
  it("returns immediately when the task is already terminal", async () => {
    const sleep = vi.fn(async () => undefined);
    const task = await waitForTaskTerminal({
      getTask: async () => ({ state: "CANCELLED" }),
      sleep,
    });
    expect(task.state).toBe("CANCELLED");
    expect(sleep).not.toHaveBeenCalled();
  });

  it("polls until the task reaches a terminal state", async () => {
    let calls = 0;
    let nowMs = 0;
    const sleep = vi.fn(async (ms: number) => {
      nowMs += ms;
    });
    const task = await waitForTaskTerminal({
      getTask: async () => {
        calls += 1;
        return { state: calls < 3 ? "CANCELLING" : "FINISHED" };
      },
      sleep,
      now: () => nowMs,
      timeoutMs: 10_000,
      pollMs: 1_000,
    });
    expect(task.state).toBe("FINISHED");
    expect(calls).toBe(3);
    expect(sleep).toHaveBeenCalledTimes(2);
  });

  it("throws a timeout error when the task never ends", async () => {
    let nowMs = 0;
    const sleep = vi.fn(async (ms: number) => {
      nowMs += ms;
    });
    await expect(
      waitForTaskTerminal({
        getTask: async () => ({ state: "CANCELLING" }),
        sleep,
        now: () => nowMs,
        timeoutMs: 3_000,
        pollMs: 1_000,
      }),
    ).rejects.toBeInstanceOf(StopRewriteTimeoutError);
    expect(sleep).toHaveBeenCalledTimes(3);
  });
});
