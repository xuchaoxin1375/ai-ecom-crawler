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
