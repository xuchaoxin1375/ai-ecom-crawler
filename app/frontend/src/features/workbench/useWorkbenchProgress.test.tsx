import {
  focusManager,
  onlineManager,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import type { WorkbenchRecentPage } from "../../lib/api";
import { useWorkbenchProgress } from "./useWorkbenchProgress";

function jsonResponse(body: unknown, status = 200) {
  return {
    ok: status < 400,
    status,
    json: async () => body,
    text: async () => JSON.stringify(body),
  } as Response;
}

function wrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

function requestIds(input: RequestInfo | URL): string[] {
  return new URL(String(input), "http://localhost").searchParams.getAll("task_id");
}

const date = "2026-12-05T10:00:00Z";

it("requests deduped IDs, applies progress, ingests recent updates and prunes non-consumers", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  const requests: string[][] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const ids = requestIds(input);
    requests.push(ids);
    return jsonResponse({
      sampled_at_ms: 100,
      items: ids.map((id) => ({
        task_id: id,
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 1, product_candidates: 3 },
      })),
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  const recentPage: WorkbenchRecentPage = {
    total: 1,
    counts: { recent: 1, running: 1, queued: 0, removed: 0 },
    items: [
      {
        task_id: "a",
        node_id: null,
        path: null,
        definition_name: null,
        definition: null,
        dismissed: false,
        can_dismiss: false,
        task_type: "product",
        plan_id: "fixture",
        plan_version: "1",
        site_key: "fixture.example",
        domain_key: "fixture.example",
        market: "GB",
        state: "RUNNING",
        outcome: null,
        stop_reason: null,
        counts: { processed_products: 0, product_candidates: 2 },
        coverage: { status: "UNKNOWN" },
        quality_exceptions: [],
        content_audit: {},
        rule: null,
        feedback: null,
        archived_at: null,
        created_at: date,
        updated_at: date,
        started_at: date,
        finished_at: null,
      },
    ],
  };
  let seq = 10;
  const nextRequestSeq = () => ++seq;
  focusManager.setFocused(true);
  const hook = renderHook(
    (props: {
      taskIds: string[];
      recentPage?: WorkbenchRecentPage | null;
      recentRequestSeq?: number;
    }) =>
      useWorkbenchProgress({
        taskIds: props.taskIds,
        nextRequestSeq,
        recentPage: props.recentPage,
        recentRequestSeq: props.recentRequestSeq ?? 0,
      }),
    {
      wrapper: wrapper(client),
      initialProps: { taskIds: ["b", "a", "a"], recentPage, recentRequestSeq: 2 },
    },
  );
  try {
    await waitFor(() =>
      expect(hook.result.current.entries["a"].counts).toEqual({
        processed_products: 1,
        product_candidates: 3,
      }),
    );
    expect(requests[0]).toEqual(["a", "b"]);
    expect(hook.result.current.entries["b"].counts).toEqual({
      processed_products: 1,
      product_candidates: 3,
    });

    const refreshedRecent = {
      ...recentPage,
      items: [
        {
          ...recentPage.items[0],
          counts: { processed_products: 1, product_candidates: 3 },
        },
      ],
    };
    await act(async () => {
      hook.rerender({
        taskIds: ["b", "a"],
        recentPage: refreshedRecent,
        recentRequestSeq: 12,
      });
    });
    await waitFor(() =>
      expect(hook.result.current.entries["a"]).toMatchObject({
        source: "recent",
        request_seq: 12,
        counts: { processed_products: 1, product_candidates: 3 },
      }),
    );

    await act(async () => {
      hook.rerender({
        taskIds: ["b"],
        recentPage: refreshedRecent,
        recentRequestSeq: 12,
      });
    });
    await waitFor(() => expect(hook.result.current.entries["a"]).toBeUndefined());
    await waitFor(() => expect(requests.at(-1)).toEqual(["b"]));
    expect(hook.result.current.entries["b"]).toBeDefined();
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
  }
});

it("keeps last trusted entries and asks for calibration on missing or partial samples", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  const ids = Array.from({ length: 101 }, (_, index) => `task-${index}`);
  const sortedIds = [...ids].sort();
  const lastId = sortedIds[sortedIds.length - 1];
  let mode: "initial" | "partial" | "missing" = "initial";
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const batch = requestIds(input);
    if (mode === "initial") {
      return Promise.resolve(
        jsonResponse({
          sampled_at_ms: 100,
          items: batch.map((id) => ({
            task_id: id,
            state: "RUNNING",
            updated_at: date,
            counts: { processed_products: 0, product_candidates: 2 },
          })),
        }),
      );
    }
    if (mode === "partial") {
      if (batch.length === 100) {
        return Promise.resolve(
          jsonResponse({
            sampled_at_ms: 200,
            items: batch.map((id) => ({
              task_id: id,
              state: "RUNNING",
              updated_at: date,
              counts: { processed_products: 1, product_candidates: 3 },
            })),
          }),
        );
      }
      return Promise.resolve(
        jsonResponse(
          { error: { code: "UNAVAILABLE", message: "进度暂时不可用" } },
          503,
        ),
      );
    }
    return Promise.resolve(jsonResponse({ sampled_at_ms: 300, items: [] }));
  });
  vi.stubGlobal("fetch", fetchMock);
  const onCalibration = vi.fn();
  let seq = 0;
  focusManager.setFocused(true);
  const hook = renderHook(
    () =>
      useWorkbenchProgress({
        taskIds: ids,
        nextRequestSeq: () => ++seq,
        onCalibration,
      }),
    { wrapper: wrapper(client) },
  );
  const advance = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  };
  try {
    await advance(1);
    expect(hook.result.current.entries["task-0"].counts.product_candidates).toBe(2);
    expect(hook.result.current.entries[lastId].counts.product_candidates).toBe(2);
    expect(
      fetchMock.mock.calls
        .slice(0, 2)
        .map(([input]) => requestIds(input).length)
        .sort((left, right) => left - right),
    ).toEqual([1, 100]);

    mode = "partial";
    await advance(2500);
    expect(onCalibration).toHaveBeenCalledWith(
      expect.objectContaining({
        reason: "partial",
        taskIds: [lastId],
        timedOut: false,
      }),
    );
    expect(hook.result.current.entries["task-0"].counts.processed_products).toBe(1);
    expect(hook.result.current.entries[lastId].counts).toEqual({
      processed_products: 0,
      product_candidates: 2,
    });

    const retries = () =>
      fetchMock.mock.calls.filter(([input]) => requestIds(input).includes(lastId))
        .length;
    await advance(2500);
    expect(retries()).toBe(2);
    expect(onCalibration).toHaveBeenCalledTimes(1);
    // At 5 seconds only the failed ID is retried alongside the regular healthy batch.
    await advance(2500);
    expect(retries()).toBe(3);
    await advance(7500);
    expect(retries()).toBe(3);
    expect(
      fetchMock.mock.calls.filter(([input]) => requestIds(input).length === 100),
    ).toHaveLength(7);
    mode = "missing";
    await advance(2500);
    expect(retries()).toBe(4);
    expect(onCalibration).toHaveBeenCalledWith(
      expect.objectContaining({
        reason: "missing",
        taskIds: sortedIds,
      }),
    );
    expect(hook.result.current.entries["task-0"].counts.processed_products).toBe(1);
    expect(hook.result.current.entries[lastId].counts.processed_products).toBe(0);
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("keeps last trusted entries and calibrates when the whole progress query fails", async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  let fail = false;
  const fetchMock = vi.fn(() => {
    if (fail) return Promise.reject(new TypeError("Failed to fetch"));
    return Promise.resolve(
      jsonResponse({
        sampled_at_ms: 100,
        items: [
          {
            task_id: "web-1",
            state: "RUNNING",
            updated_at: date,
            counts: { processed_products: 1, product_candidates: 3 },
          },
        ],
      }),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  const onCalibration = vi.fn();
  let seq = 0;
  focusManager.setFocused(true);
  const hook = renderHook(
    () =>
      useWorkbenchProgress({
        taskIds: ["web-1"],
        nextRequestSeq: () => ++seq,
        onCalibration,
        refetchIntervalMs: 25,
      }),
    { wrapper: wrapper(client) },
  );
  try {
    await waitFor(() =>
      expect(hook.result.current.entries["web-1"].counts.processed_products).toBe(1),
    );
    fail = true;
    await waitFor(() =>
      expect(onCalibration).toHaveBeenCalledWith(
        expect.objectContaining({ reason: "error", taskIds: ["web-1"] }),
      ),
    );
    expect(hook.result.current.entries["web-1"].counts).toEqual({
      processed_products: 1,
      product_candidates: 3,
    });
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
  }
});

it("polls a selected active run every 1s without stacking an in-flight request", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  let calls = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    calls += 1;
    await gate;
    return jsonResponse({
      sampled_at_ms: 100,
      items: requestIds(input).map((id) => ({
        task_id: id,
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 1, product_candidates: 3 },
      })),
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  let seq = 0;
  focusManager.setFocused(true);
  const hook = renderHook(
    () =>
      useWorkbenchProgress({
        taskIds: ["web-1"],
        selectedTaskId: "web-1",
        nextRequestSeq: () => ++seq,
      }),
    { wrapper: wrapper(client) },
  );
  const advance = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
      await Promise.resolve();
      await Promise.resolve();
    });
  };
  try {
    await advance(0);
    expect(calls).toBe(1);
    await advance(5_000);
    expect(calls).toBe(1);
    release();
    await advance(0);
    expect(hook.result.current.entries["web-1"]).toBeDefined();
    await advance(999);
    expect(calls).toBe(1);
    await advance(1);
    expect(calls).toBe(2);
    await advance(1_000);
    expect(calls).toBe(3);
  } finally {
    release();
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("uses a 2.5s visible tier and backs failures off to 5s, 10s and 30s", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  let fail = false;
  const fetchMock = vi.fn((input: RequestInfo | URL) =>
    fail
      ? Promise.reject(new TypeError("Failed to fetch"))
      : Promise.resolve(
          jsonResponse({
            sampled_at_ms: 100,
            items: requestIds(input).map((id) => ({
              task_id: id,
              state: "RUNNING",
              updated_at: date,
              counts: { processed_products: 0, product_candidates: 1 },
            })),
          }),
        ),
  );
  vi.stubGlobal("fetch", fetchMock);
  let seq = 0;
  focusManager.setFocused(true);
  const hook = renderHook(
    () =>
      useWorkbenchProgress({
        taskIds: ["web-1", "web-2"],
        nextRequestSeq: () => ++seq,
      }),
    { wrapper: wrapper(client) },
  );
  const advance = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
      await Promise.resolve();
      await Promise.resolve();
    });
  };
  try {
    await advance(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await advance(2_499);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    fail = true;
    await advance(2_500);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await advance(4_999);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await advance(1);
    expect(fetchMock).toHaveBeenCalledTimes(4);
    await advance(9_999);
    expect(fetchMock).toHaveBeenCalledTimes(4);
    await advance(1);
    expect(fetchMock).toHaveBeenCalledTimes(5);
    await advance(29_999);
    expect(fetchMock).toHaveBeenCalledTimes(5);
    await advance(1);
    expect(fetchMock).toHaveBeenCalledTimes(6);
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("splits selected and other visible runs into non-overlapping 1s and 2.5s tiers", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  const requests: string[][] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const ids = requestIds(input);
    requests.push(ids);
    return jsonResponse({
      sampled_at_ms: 100,
      items: ids.map((id) => ({
        task_id: id,
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 0, product_candidates: 2 },
      })),
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  const advance = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
      await Promise.resolve();
      await Promise.resolve();
    });
  };
  let seq = 0;
  focusManager.setFocused(true);
  const hook = renderHook(
    () =>
      useWorkbenchProgress({
        taskIds: ["web-1", "web-2"],
        selectedTaskId: "web-1",
        nextRequestSeq: () => ++seq,
      }),
    { wrapper: wrapper(client) },
  );
  try {
    await advance(0);
    expect(requests.map((ids) => ids.join(","))).toEqual(
      expect.arrayContaining(["web-1", "web-2"]),
    );
    expect(requests).toHaveLength(2);
    await advance(1_000);
    expect(requests).toHaveLength(3);
    expect(requests[2]).toEqual(["web-1"]);
    await advance(1_499);
    expect(requests).toHaveLength(4);
    expect(requests[3]).toEqual(["web-1"]);
    await advance(1);
    expect(requests).toHaveLength(5);
    expect(requests[4]).toEqual(["web-2"]);
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("stops polling while hidden and refetches immediately once on return or reconnect", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  const fetchMock = vi.fn(async (input: RequestInfo | URL) =>
    jsonResponse({
      sampled_at_ms: 100,
      items: requestIds(input).map((id) => ({
        task_id: id,
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 0, product_candidates: 2 },
      })),
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
  const advance = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
      await Promise.resolve();
      await Promise.resolve();
    });
  };
  let seq = 0;
  focusManager.setFocused(true);
  onlineManager.setOnline(true);
  const hook = renderHook(
    () =>
      useWorkbenchProgress({
        taskIds: ["web-1"],
        selectedTaskId: "web-1",
        nextRequestSeq: () => ++seq,
      }),
    { wrapper: wrapper(client) },
  );
  try {
    await advance(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await advance(1_000);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    act(() => focusManager.setFocused(false));
    await advance(5_000);
    expect(fetchMock).toHaveBeenCalledTimes(2);

    act(() => focusManager.setFocused(true));
    await advance(0);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await advance(999);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await advance(1);
    expect(fetchMock).toHaveBeenCalledTimes(4);

    const beforeReconnect = fetchMock.mock.calls.length;
    act(() => onlineManager.setOnline(false));
    act(() => onlineManager.setOnline(true));
    await advance(0);
    expect(fetchMock.mock.calls.length).toBeGreaterThan(beforeReconnect);
  } finally {
    hook.unmount();
    client.clear();
    onlineManager.setOnline(true);
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("cools missing IDs independently across selected and visible tiers", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  const fetchMock = vi.fn(async () => jsonResponse({ sampled_at_ms: 100, items: [] }));
  vi.stubGlobal("fetch", fetchMock);
  const onCalibration = vi.fn();
  let seq = 0;
  focusManager.setFocused(true);
  const hook = renderHook(
    () =>
      useWorkbenchProgress({
        taskIds: ["unlinked-run", "other-run"],
        selectedTaskId: "unlinked-run",
        nextRequestSeq: () => ++seq,
        onCalibration,
      }),
    { wrapper: wrapper(client) },
  );
  const advance = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  };
  try {
    await advance(1);
    for (const id of ["unlinked-run", "other-run"]) {
      expect(onCalibration).toHaveBeenCalledWith(
        expect.objectContaining({ reason: "missing", taskIds: [id] }),
      );
    }
    await advance(5000);
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(7);
    expect(onCalibration).toHaveBeenCalledTimes(2);
    await advance(5000);
    expect(onCalibration).toHaveBeenCalledTimes(4);
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});
