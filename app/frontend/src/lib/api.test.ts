import { afterEach, describe, expect, it, vi } from "vitest";

import {
  getPagePreview,
  pauseTask,
  requestTaskControl,
  startTask,
  TASK_CONTROL_TIMEOUT_MS,
} from "./api";

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status < 400,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as Response;
}

describe("task control API", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("reads the full task back after pausing", async () => {
    const task = {
      task_id: "task-1",
      state: "PAUSING",
      counts: { valid_products: 3, pending_products: 77 },
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ accepted: true, state: "PAUSING" }, 202))
      .mockResolvedValueOnce(jsonResponse(task));
    vi.stubGlobal("fetch", fetchMock);

    await expect(pauseTask("task-1")).resolves.toEqual(task);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/tasks/task-1/pause");
    expect(fetchMock.mock.calls[1][0]).toBe("/api/tasks/task-1");
  });

  it("starts a draft task through the task start endpoint", async () => {
    const task = { task_id: "task-1", state: "QUEUED", counts: {} };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ accepted: true, state: "QUEUED" }, 202))
      .mockResolvedValueOnce(jsonResponse(task));
    vi.stubGlobal("fetch", fetchMock);

    await expect(startTask("task-1")).resolves.toEqual(task);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/tasks/task-1/start");
    expect(fetchMock.mock.calls[1][0]).toBe("/api/tasks/task-1");
  });

  it("requests the page preview with task and source", async () => {
    const payload = {
      url: "https://1.1.1.1/item",
      final_url: "https://1.1.1.1/item",
      strategy: "source",
      origin: "live",
      html: "<html></html>",
    };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(payload));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      getPagePreview({
        url: "https://1.1.1.1/item",
        taskId: "task-1",
        source: "live",
      }),
    ).resolves.toEqual(payload);
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain("/api/page-preview?");
    expect(url).toContain("url=https%3A%2F%2F1.1.1.1%2Fitem");
    expect(url).toContain("task_id=task-1");
    expect(url).toContain("source=live");
  });
});

describe("requestTaskControl receipt handling", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("returns a validated 202 receipt without reading the task back", async () => {
    const receipt = {
      accepted: true,
      task_id: "task-1",
      state: "PAUSING",
      archived_at: null,
    };
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(receipt, 202));
    vi.stubGlobal("fetch", fetchMock);

    await expect(requestTaskControl("task-1", "pause")).resolves.toEqual({
      status: "accepted",
      receipt,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/tasks/task-1/pause");
  });

  it("separates an explicit rejection from an unconfirmed result", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          { error: { code: "INVALID_STATE", message: "cannot pause finished task" } },
          409,
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    const rejected = await requestTaskControl("task-1", "pause");
    expect(rejected.status).toBe("rejected");
    if (rejected.status === "rejected") {
      expect(rejected.error.status).toBe(409);
      expect(rejected.error.message).toBe("cannot pause finished task");
    }

    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const lost = await requestTaskControl("task-1", "pause");
    expect(lost).toMatchObject({ status: "unconfirmed", reason: "网络请求未完成" });
  });

  it.each([
    [{ accepted: true, state: "PAUSING", archived_at: null }, "回执缺少运行 ID"],
    [
      { accepted: true, task_id: "other-task", state: "PAUSING", archived_at: null },
      "回执运行 ID 不符",
    ],
    [{ accepted: true, task_id: "task-1", archived_at: null }, "回执缺少有效状态"],
    [{ accepted: true, task_id: "task-1", state: "PAUSING" }, "回执缺少归档字段"],
    [
      { accepted: false, task_id: "task-1", state: "PAUSING", archived_at: null },
      "回执未确认受理",
    ],
  ])("marks malformed receipt %j as unconfirmed", async (body, reason) => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(body, 202));
    vi.stubGlobal("fetch", fetchMock);
    await expect(requestTaskControl("task-1", "pause")).resolves.toMatchObject({
      status: "unconfirmed",
      reason,
    });
  });

  it("times out without resending the control request", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn().mockReturnValue(new Promise(() => undefined));
    vi.stubGlobal("fetch", fetchMock);
    const pending = requestTaskControl("task-1", "pause");
    await vi.advanceTimersByTimeAsync(TASK_CONTROL_TIMEOUT_MS);
    await expect(pending).resolves.toMatchObject({
      status: "unconfirmed",
      reason: "请求超时",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
