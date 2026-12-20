import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { useWorkbenchState } from "./useWorkbenchState";

it("backs off failed probes, recovers immediately on return, and resumes 2s polling", async () => {
  vi.useFakeTimers();
  const client = new QueryClient();
  let healthy = false;
  const request = vi.fn(async () =>
    healthy
      ? Response.json({ revision: "test:0", nodes: [] })
      : new Response(null, { status: 503 }),
  );
  vi.stubGlobal("fetch", request);
  function wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  const advance = async (ms: number) => {
    await act(async () => vi.advanceTimersByTimeAsync(ms));
  };

  focusManager.setFocused(true);
  const hook = renderHook(() => useWorkbenchState(), { wrapper });
  try {
    await advance(0);
    expect(request).toHaveBeenCalledTimes(1);
    await advance(4_999);
    expect(request).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(request).toHaveBeenCalledTimes(2);
    await advance(9_999);
    expect(request).toHaveBeenCalledTimes(2);
    await advance(1);
    expect(request).toHaveBeenCalledTimes(3);
    await advance(29_999);
    expect(request).toHaveBeenCalledTimes(3);

    act(() => focusManager.setFocused(false));
    await advance(60_000);
    expect(request).toHaveBeenCalledTimes(3);

    healthy = true;
    act(() => focusManager.setFocused(true));
    await advance(0);
    expect(request).toHaveBeenCalledTimes(4);
    await advance(2_000);
    expect(request).toHaveBeenCalledTimes(5);
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("polls at 400ms inside the shared fast window and returns to 2s idle cadence", async () => {
  vi.useFakeTimers();
  const client = new QueryClient();
  const requestTimes: number[] = [];
  const request = vi.fn(async () => {
    requestTimes.push(Date.now());
    return Response.json({ revision: "test:0", nodes: [] });
  });
  vi.stubGlobal("fetch", request);
  function wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  const advance = async (ms: number) => {
    await act(async () => vi.advanceTimersByTimeAsync(ms));
  };
  focusManager.setFocused(true);
  const deadline = Date.now() + 1_000;
  const hook = renderHook(
    () => useWorkbenchState(undefined, true, { fastConfirmUntil: deadline }),
    { wrapper },
  );
  try {
    await advance(0);
    expect(request).toHaveBeenCalledTimes(1);
    await advance(399);
    expect(request).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(request).toHaveBeenCalledTimes(2);
    await advance(400);
    expect(request).toHaveBeenCalledTimes(3);
    await advance(400);
    expect(request).toHaveBeenCalledTimes(4);
    await advance(1_999);
    expect(request).toHaveBeenCalledTimes(4);
    await advance(1);
    expect(request).toHaveBeenCalledTimes(5);
    expect(requestTimes[4] - requestTimes[3]).toBeGreaterThanOrEqual(2_000);
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});

it("resets failure backoff on node switch and does not duplicate subscriptions on remount", async () => {
  vi.useFakeTimers();
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const request = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("node_id=n-1")) return new Response(null, { status: 503 });
    return Response.json({ revision: "test:0", nodes: [] });
  });
  vi.stubGlobal("fetch", request);
  function wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  const advance = async (ms: number) => {
    await act(async () => vi.advanceTimersByTimeAsync(ms));
  };
  focusManager.setFocused(true);
  const hook = renderHook(
    ({ nodeId }: { nodeId: string }) => useWorkbenchState(nodeId, true),
    { wrapper, initialProps: { nodeId: "n-1" } },
  );
  try {
    await advance(0);
    expect(request).toHaveBeenCalledTimes(1);
    await advance(5_000);
    expect(request).toHaveBeenCalledTimes(2);
    await act(async () => {
      hook.rerender({ nodeId: "n-2" });
    });
    await advance(0);
    expect(request).toHaveBeenCalledTimes(3);
    await advance(1_999);
    expect(request).toHaveBeenCalledTimes(3);
    await advance(1);
    expect(request).toHaveBeenCalledTimes(4);
    await advance(2_000);
    expect(request).toHaveBeenCalledTimes(5);
    hook.unmount();
    const remounted = renderHook(
      ({ nodeId }: { nodeId: string }) => useWorkbenchState(nodeId, true),
      { wrapper, initialProps: { nodeId: "n-2" } },
    );
    await advance(0);
    const afterMount = request.mock.calls.length;
    expect(afterMount).toBeGreaterThanOrEqual(5);
    await advance(2_000);
    expect(request.mock.calls.length).toBe(afterMount + 1);
    remounted.unmount();
  } finally {
    hook.unmount();
    client.clear();
    focusManager.setFocused(undefined);
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});
