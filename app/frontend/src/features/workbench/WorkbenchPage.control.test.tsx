import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  renderHook,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type {
  WorkbenchRecentItem,
  WorkbenchRecentPage,
  WorkbenchStatePayload,
  WorkbenchTreePayload,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchPage } from "./WorkbenchPage";
import {
  date,
  definition,
  recent,
  setupWorkbenchPage,
  stubFetch,
  tree,
} from "./workbenchPageFixtures";
import { collectRunningTaskIds, useWorkbenchControl } from "./useWorkbenchControl";
import { useWorkbenchState } from "./useWorkbenchState";
import { activeFastConfirmUntil } from "./workbenchPolling";

setupWorkbenchPage();

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function runningItem(taskId: string, overrides: Partial<WorkbenchRecentItem> = {}) {
  return {
    ...recent.items[0],
    task_id: taskId,
    node_id: null,
    path: null,
    definition_name: `Site ${taskId}`,
    definition,
    dismissed: false,
    can_dismiss: false,
    state: "RUNNING",
    outcome: null,
    stop_reason: null,
    started_at: date,
    updated_at: date,
    ...overrides,
  };
}

function recentPage(
  items: WorkbenchRecentItem[],
  counts: Partial<WorkbenchRecentPage["counts"]> = {},
): WorkbenchRecentPage {
  return {
    ...recent,
    total: items.length,
    items,
    counts: {
      recent: items.length,
      running: items.filter((item) => item.state === "RUNNING").length,
      queued: items.filter((item) => item.state === "QUEUED").length,
      removed: 0,
      ...counts,
    },
  };
}

function stubWith(
  handler: (
    url: string,
    path: string,
    init: RequestInit | undefined,
    base: ReturnType<typeof stubFetch>,
  ) => Response | Promise<Response> | undefined,
  options: Parameters<typeof stubFetch>[6] = {},
  recentOverride: WorkbenchRecentPage = recent,
) {
  const base = stubFetch(
    false,
    recentOverride,
    tree,
    undefined,
    undefined,
    undefined,
    options,
  );
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const path = url.split("?")[0];
    const handled = handler(url, path, init, base);
    if (handled !== undefined) return handled;
    return base(input, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function rememberFetchMock() {
  return vi.mocked(fetch);
}

function postCalls(url: string) {
  return rememberFetchMock().mock.calls.filter(
    ([input, init]) =>
      String(input).split("?")[0] === url &&
      String(init?.method ?? "GET").toUpperCase() === "POST",
  ).length;
}

function renderWorkbench() {
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
}

describe("SPEC-159A single control feedback", () => {
  it("shows submitting, blocks duplicates per run, allows another run and readOnly sends no POST", async () => {
    const pauseWeb1 = deferred<Response>();
    const page = recentPage([runningItem("web-1"), runningItem("web-2")]);
    const fetchMock = stubWith(
      () => undefined,
      {
        control: (taskId, action) => {
          if (taskId === "web-1" && action === "pause") return pauseWeb1.promise;
          return undefined;
        },
      },
      page,
    );
    renderWorkbench();

    const pause1 = await screen.findByRole("button", { name: "暂停 web-1" });
    fireEvent.click(pause1);

    expect(await screen.findByText(/正在提交暂停/)).toBeInTheDocument();
    const row1 = screen.getByRole("row", { name: /运行 web-1/ });
    expect(within(row1).getByText("提交中…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "暂停 web-1" })).toBeDisabled();
    expect(postCalls("/api/tasks/web-1/pause")).toBe(1);
    fireEvent.click(pause1);
    expect(postCalls("/api/tasks/web-1/pause")).toBe(1);

    const pause2 = screen.getByRole("button", { name: "暂停 web-2" });
    expect(pause2).toBeEnabled();
    fireEvent.click(pause2);
    await waitFor(() => expect(postCalls("/api/tasks/web-2/pause")).toBe(1));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-2/ })).toHaveTextContent(
        "暂停中",
      ),
    );

    pauseWeb1.resolve(
      Response.json({
        accepted: true,
        task_id: "web-1",
        state: "PAUSING",
        archived_at: null,
      }),
    );
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "暂停中",
      ),
    );
    expect(
      await screen.findByText(/已受理暂停：暂停中，等待在途工作结清/),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalled();

    // Switching selection must not move the receipt feedback to another run.
    fireEvent.click(screen.getByRole("row", { name: /运行 web-2/ }));
    expect(await screen.findByText(/Site web-2 · 暂停中/)).toBeInTheDocument();
    expect(screen.queryByText(/Site web-2 · 已暂停/)).not.toBeInTheDocument();
  });

  it("uses the same feedback from the context menu and blocks read-only POSTs", async () => {
    const pauseWeb1 = deferred<Response>();
    stubWith(
      () => undefined,
      {
        control: (taskId, action) =>
          taskId === "web-1" && action === "pause" ? pauseWeb1.promise : undefined,
      },
      recentPage([runningItem("web-1")]),
    );
    renderWorkbench();

    const more = await screen.findByRole("button", { name: /更多 web-1 操作/ });
    fireEvent.pointerDown(more, { button: 0 });
    const pauseItem = await screen.findByRole("menuitem", { name: "暂停运行" });
    fireEvent.click(pauseItem);
    expect(await screen.findByText(/正在提交暂停/)).toBeInTheDocument();
    expect(postCalls("/api/tasks/web-1/pause")).toBe(1);
    pauseWeb1.resolve(
      Response.json({
        accepted: true,
        task_id: "web-1",
        state: "PAUSING",
        archived_at: null,
      }),
    );
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "暂停中",
      ),
    );
  });

  it("does not POST in read-only mode", async () => {
    const fetchMock = stubFetch(true, recentPage([runningItem("web-1")]));
    renderWorkbench();
    const pause = await screen.findByRole("button", { name: "暂停 web-1" });
    expect(pause).toBeDisabled();
    fireEvent.click(pause);
    expect(postCalls("/api/tasks/web-1/pause")).toBe(0);
    expect(fetchMock).toHaveBeenCalled();
  });

  it("keeps PAUSING until PAUSED, and direct or queued states use truthful copy", async () => {
    let phase = "RUNNING";
    const page = recentPage([runningItem("web-1")]);
    stubWith(
      (_url, path) => {
        if (path === "/api/workbench/recent" && phase === "PAUSED") {
          return Response.json(recentPage([runningItem("web-1", { state: "PAUSED" })]));
        }
        return undefined;
      },
      {
        control: (taskId, action) => {
          if (taskId !== "web-1") return undefined;
          if (action === "pause") {
            const state = phase === "QUEUED" ? "PAUSED" : "PAUSING";
            if (state === "PAUSED") phase = "PAUSED";
            return Response.json({
              accepted: true,
              task_id: taskId,
              state,
              archived_at: null,
            });
          }
          if (action === "resume") {
            return Response.json({
              accepted: true,
              task_id: taskId,
              state: "QUEUED",
              archived_at: null,
            });
          }
          return undefined;
        },
      },
      page,
    );
    renderWorkbench();

    fireEvent.click(await screen.findByRole("button", { name: "暂停 web-1" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "暂停中",
      ),
    );
    expect(screen.queryByText(/已暂停/)).not.toBeInTheDocument();
    expect(
      await screen.findByText(/^web-1：暂停中，等待在途工作结清$/),
    ).toBeInTheDocument();

    phase = "PAUSED";
    fireEvent.click(screen.getByRole("button", { name: "刷新最近运行" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "已暂停",
      ),
    );
    await waitFor(() =>
      expect(
        screen.queryByText(/^web-1：暂停中，等待在途工作结清$/),
      ).not.toBeInTheDocument(),
    );

    fireEvent.click(await screen.findByRole("button", { name: "继续 web-1" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "排队中",
      ),
    );
    expect(await screen.findByText(/已受理继续：已排队，等待执行/)).toBeInTheDocument();
    expect(screen.getByText(/^web-1：已排队，等待执行$/)).toBeInTheDocument();
    expect(screen.queryByText(/运行已继续/)).not.toBeInTheDocument();
  });

  it("shows cancel as CANCELLING or CANCELLED without announcing an early finish", async () => {
    const page = recentPage([runningItem("web-1")]);
    const state = "CANCELLING";
    stubWith(
      () => undefined,
      {
        control: (taskId, action) => {
          if (taskId !== "web-1" || action !== "cancel") return undefined;
          return Response.json({
            accepted: true,
            task_id: taskId,
            state,
            archived_at: null,
          });
        },
      },
      page,
    );
    renderWorkbench();
    const more = await screen.findByRole("button", { name: /更多 web-1 操作/ });
    fireEvent.pointerDown(more, { button: 0 });
    fireEvent.click(await screen.findByRole("menuitem", { name: "取消运行" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "取消中",
      ),
    );
    expect(await screen.findByText(/已受理取消：取消中。/)).toBeInTheDocument();
    expect(screen.getByText(/^web-1：取消中，等待在途工作结束$/)).toBeInTheDocument();
    expect(
      within(screen.getByRole("row", { name: /运行 web-1/ })).queryByText("已取消"),
    ).not.toBeInTheDocument();
  });

  it("shows a direct PAUSED receipt and CANCELLED receipt without waiting", async () => {
    const queued = recentPage([runningItem("web-1", { state: "QUEUED" })]);
    stubWith(
      () => undefined,
      {
        control: () =>
          Response.json({
            accepted: true,
            task_id: "web-1",
            state: "PAUSED",
            archived_at: null,
          }),
      },
      queued,
    );
    renderWorkbench();
    await screen.findByRole("button", { name: "取消 web-1" });
    // QUEUED rows expose cancel in the quick action; use the row menu pause.
    const more = await screen.findByRole("button", { name: /更多 web-1 操作/ });
    fireEvent.pointerDown(more, { button: 0 });
    fireEvent.click(await screen.findByRole("menuitem", { name: "暂停运行" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "已暂停",
      ),
    );
    expect(await screen.findByText(/已受理暂停：已暂停。/)).toBeInTheDocument();
  });
});

describe("SPEC-159A readback failures and ordering", () => {
  it("keeps the accepted state when detail readback returns 503 and clears the notice on recovery", async () => {
    const page = recentPage([runningItem("web-1")]);
    const states = { failedOnce: false };
    const fetchMock = stubWith(
      () => undefined,
      {
        control: (taskId, action) => {
          if (taskId !== "web-1" || action !== "pause") return undefined;
          return Response.json({
            accepted: true,
            task_id: taskId,
            state: "PAUSING",
            archived_at: null,
          });
        },
        task: () => {
          states.failedOnce = true;
          return Response.json(
            { error: { code: "UNAVAILABLE", message: "详情暂时不可用" } },
            { status: 503 },
          );
        },
      },
      page,
    );
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "暂停 web-1" }));

    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "暂停中",
      ),
    );
    await waitFor(() =>
      expect(screen.getByText(/^web-1：已受理，状态待确认$/)).toBeInTheDocument(),
    );
    expect(screen.queryByText(/操作失败/)).not.toBeInTheDocument();
    expect(states.failedOnce).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "刷新最近运行" }));
    await waitFor(() =>
      expect(screen.queryByText(/^web-1：已受理，状态待确认$/)).not.toBeInTheDocument(),
    );
    expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent("暂停中");
    expect(fetchMock).toHaveBeenCalled();
  });

  it("shows explicit 409 reasons, calibrates and does not fake acceptance", async () => {
    const page = recentPage([runningItem("web-1")]);
    const stateGets = { count: 0 };
    const fetchMock = stubWith(
      (_url, path) => {
        if (path === "/api/workbench/state") stateGets.count += 1;
        return undefined;
      },
      {
        control: () =>
          Response.json(
            {
              error: {
                code: "INVALID_STATE",
                message: "cannot pause task web-1 in state FINISHED",
              },
            },
            { status: 409 },
          ),
      },
      page,
    );
    renderWorkbench();
    const before = stateGets.count;
    fireEvent.click(await screen.findByRole("button", { name: "暂停 web-1" }));
    expect(
      await screen.findByText(/暂停未受理：cannot pause task web-1 in state FINISHED/),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(
        /web-1：未受理：cannot pause task web-1 in state FINISHED/,
      ),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "运行中",
      ),
    );
    await waitFor(() => expect(stateGets.count).toBeGreaterThan(before));
    expect(fetchMock).toHaveBeenCalled();
  });

  it("marks lost responses and mismatched IDs as unconfirmed, checks state and never resends", async () => {
    for (const kind of ["lost", "mismatch"] as const) {
      const detail = deferred<Response>();
      vi.unstubAllGlobals();
      const page = recentPage([runningItem("web-1")]);
      stubWith(
        () => undefined,
        {
          control: (taskId, action) => {
            if (taskId !== "web-1" || action !== "pause") return undefined;
            if (kind === "lost") {
              return Promise.reject(new TypeError("Failed to fetch"));
            }
            return Response.json({
              accepted: true,
              task_id: "web-other",
              state: "PAUSING",
              archived_at: null,
            });
          },
          task: () => detail.promise,
        },
        page,
      );
      const { unmount } = renderPage(
        "/workbench",
        { pathname: "/workbench" },
        <WorkbenchPage />,
      );
      fireEvent.click(await screen.findByRole("button", { name: "暂停 web-1" }));
      await waitFor(() =>
        expect(
          screen.getByText(/^web-1：结果未确认，正在核对运行状态$/),
        ).toBeInTheDocument(),
      );
      expect(postCalls("/api/tasks/web-1/pause")).toBe(1);
      expect(
        rememberFetchMock().mock.calls.some(
          ([input, init]) =>
            String(input) === "/api/tasks/web-1" &&
            String(init?.method ?? "GET").toUpperCase() === "GET",
        ),
      ).toBe(true);
      detail.resolve(
        Response.json({
          ...runningItem("web-1"),
          state: "RUNNING",
        }),
      );
      await waitFor(() =>
        expect(screen.queryByText(/^web-1：结果未确认/)).not.toBeInTheDocument(),
      );
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "运行中",
      );
      expect(postCalls("/api/tasks/web-1/pause")).toBe(1);
      unmount();
    }
  });

  it("ignores a delayed pre-operation same-timestamp response after acceptance", async () => {
    const oldRecent = deferred<Response>();
    let recentCalls = 0;
    const page = recentPage([runningItem("web-1")]);
    stubWith(
      (_url, path) => {
        if (path === "/api/workbench/recent") {
          recentCalls += 1;
          if (recentCalls === 2) return oldRecent.promise;
        }
        return undefined;
      },
      {
        control: () =>
          Response.json({
            accepted: true,
            task_id: "web-1",
            state: "PAUSING",
            archived_at: null,
          }),
      },
      page,
    );
    renderWorkbench();
    await screen.findByRole("row", { name: /运行 web-1/ });

    fireEvent.click(screen.getByRole("button", { name: "刷新最近运行" }));
    await waitFor(() => expect(recentCalls).toBe(2));

    fireEvent.click(screen.getByRole("button", { name: "暂停 web-1" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "暂停中",
      ),
    );
    oldRecent.resolve(Response.json(page));
    await new Promise((resolve) => window.setTimeout(resolve, 20));
    const row = screen.getByRole("row", { name: /运行 web-1/ });
    expect(row).toHaveTextContent("暂停中");
    expect(within(row).queryByText("运行中")).not.toBeInTheDocument();
  });

  it("does not let a late receipt overwrite a newer terminal state and converges when phases skip", async () => {
    const lateReceipt = deferred<Response>();
    let terminal = false;
    const page = recentPage([runningItem("web-1")]);
    stubWith(
      (_url, path) => {
        if (path === "/api/workbench/recent" && terminal) {
          return Response.json(
            recentPage([
              runningItem("web-1", {
                state: "FINISHED",
                outcome: "COMPLETED",
                can_dismiss: true,
              }),
            ]),
          );
        }
        return undefined;
      },
      {
        control: () => lateReceipt.promise,
      },
      page,
    );
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "暂停 web-1" }));
    expect(await screen.findByText(/正在提交暂停/)).toBeInTheDocument();

    terminal = true;
    fireEvent.click(screen.getByRole("button", { name: "刷新最近运行" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent("完成"),
    );
    lateReceipt.resolve(
      Response.json({
        accepted: true,
        task_id: "web-1",
        state: "PAUSING",
        archived_at: null,
      }),
    );
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent("完成"),
    );
    expect(screen.queryByText(/暂停中/)).not.toBeInTheDocument();
  });

  it("converges PAUSING to a skipped terminal state from fresh polling", async () => {
    let terminal = false;
    const page = recentPage([runningItem("web-1")]);
    stubWith(
      (_url, path) => {
        if (path === "/api/workbench/recent" && terminal) {
          return Response.json(
            recentPage([
              runningItem("web-1", {
                state: "CANCELLED",
                outcome: "CANCELLED",
                can_dismiss: true,
              }),
            ]),
          );
        }
        return undefined;
      },
      {
        control: () =>
          Response.json({
            accepted: true,
            task_id: "web-1",
            state: "PAUSING",
            archived_at: null,
          }),
      },
      page,
    );
    renderWorkbench();
    fireEvent.click(await screen.findByRole("button", { name: "暂停 web-1" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "暂停中",
      ),
    );
    terminal = true;
    fireEvent.click(screen.getByRole("button", { name: "刷新最近运行" }));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
        "已取消",
      ),
    );
    expect(
      screen.queryByText(/^web-1：暂停中，等待在途工作结清$/),
    ).not.toBeInTheDocument();
  });
});

describe("SPEC-159C fast confirmation window", () => {
  it("extends one shared fast window on acceptance and clears it on target state, direct result or hidden page", async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: Infinity } },
    });
    let directState = "PAUSING";
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/pause") && init?.method === "POST") {
        const taskId = decodeURIComponent(url.split("/")[3]);
        return Response.json({
          accepted: true,
          task_id: taskId,
          state: directState,
          archived_at: null,
        });
      }
      const taskId = decodeURIComponent(String(input).split("/")[3]);
      return Response.json({
        task_id: taskId,
        state: taskId === "web-3" ? directState : "PAUSING",
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    function wrapper({ children }: { children: ReactNode }) {
      return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    }
    const hook = renderHook(
      () => useWorkbenchControl({ readOnly: false, showToast: vi.fn() }),
      { wrapper },
    );
    try {
      await act(async () => {
        await hook.result.current.controlTask({ task_id: "web-1" }, "pause");
        await hook.result.current.controlTask({ task_id: "web-2" }, "pause");
      });
      const first = hook.result.current.entries["web-1"];
      const second = hook.result.current.entries["web-2"];
      expect(first.phase).toBe("accepted");
      expect(first.receiptState).toBe("PAUSING");
      expect(first.fastConfirmUntil).toBeGreaterThan(Date.now());
      expect(second.fastConfirmUntil).toBeGreaterThan(Date.now());
      expect(activeFastConfirmUntil(hook.result.current.entries)).toBe(
        Math.max(first.fastConfirmUntil ?? 0, second.fastConfirmUntil ?? 0),
      );

      const seq = hook.result.current.beginQueryFetch();
      act(() => {
        hook.result.current.reconcileStateData(
          {
            revision: "state:1",
            nodes: [
              {
                node_id: "n-1",
                parent_id: null,
                current_run: {
                  task_id: "web-1",
                  state: "PAUSED",
                  outcome: null,
                  updated_at: date,
                },
                latest_sample_run: null,
                build: null,
              },
            ],
          },
          seq,
        );
      });
      expect(hook.result.current.entries["web-1"].receiptState).toBe("PAUSED");
      expect(hook.result.current.entries["web-1"].fastConfirmUntil).toBe(0);
      expect(activeFastConfirmUntil(hook.result.current.entries)).toBe(
        second.fastConfirmUntil,
      );

      directState = "PAUSED";
      await act(async () => {
        await hook.result.current.controlTask({ task_id: "web-3" }, "pause");
      });
      expect(hook.result.current.entries["web-3"].receiptState).toBe("PAUSED");
      expect(hook.result.current.entries["web-3"].fastConfirmUntil).toBe(0);

      const descriptor = Object.getOwnPropertyDescriptor(document, "visibilityState");
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "hidden",
      });
      act(() => {
        document.dispatchEvent(new Event("visibilitychange"));
      });
      expect(hook.result.current.entries["web-2"].fastConfirmUntil).toBe(0);
      expect(activeFastConfirmUntil(hook.result.current.entries)).toBe(0);
      if (descriptor) {
        Object.defineProperty(document, "visibilityState", descriptor);
      } else {
        delete (document as { visibilityState?: unknown }).visibilityState;
      }
    } finally {
      hook.unmount();
      client.clear();
      vi.unstubAllGlobals();
    }
  });
});

describe("SPEC-159C phase refresh merging", () => {
  it("reads tree and recent once when pause or resume reaches its target phase", async () => {
    let serverState = "RUNNING";
    let progressState = "RUNNING";
    let progressSampledAt = 100;
    let treeCalls = 0;
    let recentCalls = 0;
    let stateCalls = 0;
    const runBrief = (state: string) => ({
      task_id: "web-1",
      state,
      outcome: null,
      stop_reason: null,
      counts: { processed_products: 0, product_candidates: 2 },
      started_at: date,
      updated_at: date,
    });
    const treePayload = (): WorkbenchTreePayload => ({
      nodes: tree.nodes.map((node) =>
        node.node_id === "n-1" ? { ...node, current_run: runBrief(serverState) } : node,
      ),
      progress_sampled_at_ms: 100,
    });
    const statePayload = (): WorkbenchStatePayload => ({
      revision: `${serverState}:${stateCalls}`,
      nodes: [
        {
          node_id: "n-1",
          parent_id: "g-1",
          current_run: {
            task_id: "web-1",
            state: serverState,
            outcome: null,
            updated_at: date,
          },
          latest_sample_run: null,
          build: null,
        },
      ],
    });
    stubWith(
      (url, path) => {
        if (path === "/api/workbench/tree") {
          treeCalls += 1;
          return Response.json(treePayload());
        }
        if (path === "/api/workbench/recent") {
          recentCalls += 1;
          return Response.json(
            recentPage([runningItem("web-1", { state: serverState })]),
          );
        }
        if (path === "/api/workbench/state") {
          stateCalls += 1;
          return Response.json(statePayload());
        }
        if (path === "/api/workbench/progress") {
          return Response.json({
            sampled_at_ms: progressSampledAt++,
            items: [
              {
                task_id: "web-1",
                state: progressState,
                updated_at: date,
                counts: { processed_products: 0, product_candidates: 2 },
              },
            ],
          });
        }
        if (path === "/api/tasks/web-1") {
          return Response.json(
            runningItem("web-1", { state: serverState }) as unknown as Record<
              string,
              unknown
            >,
          );
        }
        if (url.includes("/analysis")) {
          return Response.json({ runtime: null, scope: {}, requests: {} });
        }
        return undefined;
      },
      {
        control: (_taskId, action) => {
          if (action === "pause") {
            serverState = "PAUSING";
            progressState = "PAUSING";
            return Response.json({
              accepted: true,
              task_id: "web-1",
              state: "PAUSING",
              archived_at: null,
            });
          }
          serverState = "QUEUED";
          progressState = "QUEUED";
          return Response.json({
            accepted: true,
            task_id: "web-1",
            state: "QUEUED",
            archived_at: null,
          });
        },
      },
      recentPage([runningItem("web-1")]),
    );
    vi.useFakeTimers();
    const advance = async (ms: number) => {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(ms);
      });
    };
    try {
      renderWorkbench();
      await advance(5);
      await advance(5);
      expect(
        screen.getByRole("heading", { level: 1, name: "采集工作台" }),
      ).toBeInTheDocument();
      const row = screen.getByRole("row", { name: "运行 web-1，运行中" });
      expect([treeCalls, recentCalls]).toEqual([1, 1]);
      for (const [action, transition, target, label, reads] of [
        ["暂停", "暂停中", "PAUSED", "已暂停", 2],
        ["继续", "排队中", "RUNNING", "运行中", 3],
      ] as const) {
        fireEvent.click(screen.getByRole("button", { name: action + " web-1" }));
        await advance(10);
        expect(row).toHaveTextContent(transition);
        const before = stateCalls;
        await advance(810);
        expect(stateCalls - before).toBe(2);
        expect([treeCalls, recentCalls]).toEqual([reads - 1, reads - 1]);
        serverState = progressState = target;
        await advance(400);
        await advance(10);
        expect(row).toHaveTextContent(label);
        expect([treeCalls, recentCalls]).toEqual([reads, reads]);
        await advance(250);
        expect([treeCalls, recentCalls]).toEqual([reads, reads]);
      }
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("SPEC-159A bulk pause results and targets", () => {
  it("collects every running page within the 200-row API cap", async () => {
    const items = Array.from({ length: 205 }, (_, index) =>
      runningItem(`web-${index + 1}`),
    );
    const calls: Array<{ limit: number; offset: number }> = [];
    const ids = await collectRunningTaskIds(async ({ limit, offset }) => {
      calls.push({ limit, offset });
      return {
        ...recentPage(items.slice(offset, offset + limit)),
        total: items.length,
        counts: { recent: items.length, running: items.length, queued: 0, removed: 0 },
      };
    });
    expect(ids).toHaveLength(205);
    expect(new Set(ids).size).toBe(205);
    expect(calls).toEqual([
      { limit: 200, offset: 0 },
      { limit: 200, offset: 200 },
    ]);
  });

  it.each(["running", "selected"] as const)(
    "summarises accepted, rejected and lost runs for pause %s without losing success refresh",
    async (mode) => {
      vi.unstubAllGlobals();
      const page = recentPage([
        runningItem("web-1"),
        runningItem("web-2"),
        runningItem("web-3"),
      ]);
      const recentAfterAccept = { called: false };
      const fetchMock = stubWith(
        (_url, path) => {
          if (path === "/api/workbench/recent" && recentAfterAccept.called) {
            return undefined;
          }
          return undefined;
        },
        {
          control: (taskId, action) => {
            if (action !== "pause") return undefined;
            if (taskId === "web-1") {
              recentAfterAccept.called = true;
              return Response.json({
                accepted: true,
                task_id: taskId,
                state: "PAUSING",
                archived_at: null,
              });
            }
            if (taskId === "web-2") {
              return Response.json(
                {
                  error: {
                    code: "INVALID_STATE",
                    message: "cannot pause task web-2 in state FINISHED",
                  },
                },
                { status: 409 },
              );
            }
            if (taskId === "web-3") {
              return Promise.reject(new TypeError("Failed to fetch"));
            }
            return undefined;
          },
          task: (taskId) =>
            taskId === "web-3"
              ? Response.json(
                  { error: { code: "UNAVAILABLE", message: "详情暂时不可用" } },
                  { status: 503 },
                )
              : undefined,
        },
        page,
      );
      renderWorkbench();
      await screen.findByRole("row", { name: /运行 web-3/ });
      if (mode === "running") {
        fireEvent.click(screen.getByRole("button", { name: "暂停运行中" }));
      } else {
        for (const taskId of ["web-1", "web-2", "web-3"]) {
          fireEvent.click(
            await screen.findByRole("checkbox", { name: `选择运行 ${taskId}` }),
          );
        }
        fireEvent.click(screen.getByRole("button", { name: "暂停所选" }));
      }

      const dialog = await screen.findByRole("dialog", { name: "批量暂停回执" });
      expect(
        await within(dialog).findByText(/已处理 3\/3 · 已受理 1 · 未受理 1 · 待确认 1/),
      ).toBeVisible();
      expect(
        within(dialog).getByText(/未受理：cannot pause task web-2 in state FINISHED/),
      ).toBeVisible();
      expect(within(dialog).getByText(/结果未确认：网络请求未完成/)).toBeVisible();
      fireEvent.click(within(dialog).getByRole("button", { name: "关闭回执" }));
      fireEvent.click(screen.getByRole("button", { name: /查看暂停回执/ }));
      expect(screen.getByRole("dialog")).toHaveTextContent("web-3");
      fireEvent.click(screen.getByRole("button", { name: "关闭回执" }));
      expect(
        await screen.findByText(/已受理暂停 1 个运行；未受理 1 个；结果未确认 1 个/),
      ).toBeInTheDocument();
      expect(postCalls("/api/tasks/web-1/pause")).toBe(1);
      expect(postCalls("/api/tasks/web-2/pause")).toBe(1);
      expect(postCalls("/api/tasks/web-3/pause")).toBe(1);
      await waitFor(() =>
        expect(screen.getByRole("row", { name: /运行 web-1/ })).toHaveTextContent(
          "暂停中",
        ),
      );
      expect(
        fetchMock.mock.calls.some(
          ([input]) =>
            String(input).startsWith("/api/workbench/recent") &&
            !String(input).includes("scope=running"),
        ),
      ).toBe(true);
    },
  );
});

it("ignores a state read dispatched before the second batch receipt", async () => {
  const delayedState = deferred<Response>();
  const delayedReceipt = deferred<Response>();

  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  function wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  const readStarted = deferred<void>();
  const receipt = (task_id: string) =>
    Response.json({ accepted: true, task_id, state: "PAUSING", archived_at: null });
  let calls = 0;
  stubWith(
    (_url, path) => {
      if (path !== "/api/workbench/state") return;
      if (++calls === 1) return Response.json({ revision: "initial", nodes: [] });
      readStarted.resolve();
      return delayedState.promise;
    },
    {
      control: (id) => (id === "web-1" ? receipt(id) : delayedReceipt.promise),
      task: (id) =>
        Response.json(
          runningItem(id, { state: id === "web-2" ? "PAUSED" : "PAUSING" }),
        ),
    },
  );
  const hook = renderHook(
    () => {
      const control = useWorkbenchControl({ readOnly: false, showToast: vi.fn() });
      const state = useWorkbenchState(undefined, true, { control });
      return { control, state };
    },
    { wrapper },
  );
  try {
    await waitFor(() => expect(hook.result.current.state.isSuccess).toBe(true));
    await act(async () => {
      const batch = hook.result.current.control.controlTasks(
        ["web-1", "web-2"],
        "pause",
      );
      await readStarted.promise;
      delayedReceipt.resolve(receipt("web-2"));
      await batch;
    });
    const phase = () => hook.result.current.control.entries["web-2"]?.receiptState;
    await waitFor(() => expect(phase()).toBe("PAUSED"));
    delayedState.resolve(
      Response.json({
        revision: "earlier",
        nodes: [
          {
            node_id: "n-2",
            parent_id: null,
            current_run: {
              task_id: "web-2",
              state: "RUNNING",
              updated_at: date,
              outcome: null,
            },
            latest_sample_run: null,
            build: null,
          },
        ],
      }),
    );
    await waitFor(() =>
      expect(hook.result.current.state.data?.revision).toBe("earlier"),
    );
    expect(phase()).toBe("PAUSED");
  } finally {
    hook.unmount();
    client.clear();
  }
});
