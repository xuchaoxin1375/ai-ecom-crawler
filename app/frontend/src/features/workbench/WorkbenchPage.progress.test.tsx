import { focusManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type {
  WorkbenchProgressPayload,
  WorkbenchRecentItem,
  WorkbenchRecentPage,
  WorkbenchTreePayload,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchPage } from "./WorkbenchPage";
import {
  date,
  nodes,
  recent,
  setupWorkbenchPage,
  stubFetch,
  tree,
} from "./workbenchPageFixtures";

setupWorkbenchPage();

async function rowMenuAction(taskId: string, label: string | RegExp) {
  const more = await screen.findByRole("button", {
    name: new RegExp(`更多 ${taskId} 操作`),
  });
  fireEvent.pointerDown(more, { button: 0 });
  fireEvent.click(await screen.findByRole("menuitem", { name: label }));
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const initialCounts = {
  processed_products: 0,
  product_candidates: 2,
  discovered_urls: 2,
  valid_products: 0,
  failed_products: 0,
  excluded_products: 0,
};

function runningTree(counts = initialCounts): WorkbenchTreePayload {
  const base = tree;
  return {
    ...base,
    progress_sampled_at_ms: 100,
    nodes: base.nodes.map((node) =>
      node.node_id === "n-1"
        ? {
            ...node,
            current_run: {
              task_id: "web-1",
              state: "RUNNING",
              outcome: null,
              stop_reason: null,
              counts: { ...counts },
              started_at: date,
              updated_at: date,
            },
          }
        : node,
    ),
  };
}

function runningItem(
  taskId: string,
  counts = initialCounts,
  overrides: Partial<WorkbenchRecentItem> = {},
): WorkbenchRecentItem {
  return {
    ...recent.items[0],
    task_id: taskId,
    node_id: "n-1",
    state: "RUNNING",
    outcome: null,
    stop_reason: null,
    counts: { ...counts },
    started_at: date,
    updated_at: date,
    ...overrides,
  };
}

function recentPage(
  items: WorkbenchRecentItem[],
  overrides: Partial<WorkbenchRecentPage> = {},
): WorkbenchRecentPage {
  return {
    ...recent,
    total: items.length,
    items,
    counts: {
      recent: items.length,
      running: items.filter((item) => item.state === "RUNNING").length,
      queued: 0,
      removed: 0,
    },
    ...overrides,
  };
}

function progressPayload(
  sampledAt: number,
  items: WorkbenchProgressPayload["items"],
): WorkbenchProgressPayload {
  return { sampled_at_ms: sampledAt, items };
}

function stubWith(
  handler: (
    url: string,
    path: string,
    init: RequestInit | undefined,
    base: ReturnType<typeof stubFetch>,
  ) => Response | Promise<Response> | undefined,
  options: {
    recentPage?: WorkbenchRecentPage;
    treePage?: WorkbenchTreePayload;
  } = {},
) {
  const base = stubFetch(
    false,
    options.recentPage ?? recentPage([runningItem("web-1")]),
    options.treePage ?? runningTree(),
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

function progressIdsFromUrl(url: string): string[] {
  return new URL(url, "http://localhost").searchParams.getAll("task_id");
}

it("B-1 shows 0/2 then one progress sample updates tree, recent row and summary to 1/3", async () => {
  const pendingProgress = deferred<Response>();
  let progressCalls = 0;
  stubWith((url, path) => {
    if (path === "/api/workbench/progress") {
      progressCalls += 1;
      expect(progressIdsFromUrl(url)).toEqual(["web-1"]);
      return pendingProgress.promise;
    }
    return undefined;
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByRole("complementary", { name: "任务目录" });
  const treeRow = (await within(treePanel).findByText("fixture.example")).closest(
    '[data-tree-node-id="n-1"]',
  );
  const recentRow = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
  await waitFor(() => expect(summary).toHaveTextContent("web-1"));
  expect(treeRow).toHaveTextContent("0 / 2");
  expect(recentRow).toHaveTextContent("0 / 2");
  expect(summary).toHaveTextContent("0 / 2");
  await waitFor(() => expect(progressCalls).toBe(1));

  pendingProgress.resolve(
    Response.json(
      progressPayload(200, [
        {
          task_id: "web-1",
          state: "RUNNING",
          updated_at: date,
          counts: {
            processed_products: 1,
            product_candidates: 3,
            discovered_urls: 3,
            valid_products: 1,
            failed_products: 0,
            excluded_products: 0,
          },
        },
      ]),
    ),
  );

  await waitFor(() => {
    expect(treeRow).toHaveTextContent("1 / 3");
    expect(recentRow).toHaveTextContent("1 / 3");
    expect(summary).toHaveTextContent("1 / 3");
  });
  expect(treeRow).toHaveTextContent("33%");
  expect(recentRow).toHaveTextContent("33%");
  expect(summary).toHaveTextContent("33%");
  expect(
    within(summary).getByText("有效").closest("div")?.parentElement,
  ).toHaveTextContent("1");
});

it("C-2 applies a normal product commit without refetching the full tree", async () => {
  let treeCalls = 0;
  let recentCalls = 0;
  let progressCalls = 0;
  stubWith((_url, path) => {
    if (path === "/api/workbench/tree") {
      treeCalls += 1;
      return Response.json(runningTree());
    }
    if (path === "/api/workbench/recent") {
      recentCalls += 1;
      return Response.json(recentPage([runningItem("web-1")]));
    }
    if (path === "/api/workbench/progress") {
      progressCalls += 1;
      return Response.json(
        progressCalls === 1
          ? progressPayload(100, [
              {
                task_id: "web-1",
                state: "RUNNING",
                updated_at: date,
                counts: { ...initialCounts },
              },
            ])
          : progressPayload(200, [
              {
                task_id: "web-1",
                state: "RUNNING",
                updated_at: date,
                counts: {
                  ...initialCounts,
                  processed_products: 1,
                  product_candidates: 3,
                  discovered_urls: 3,
                  valid_products: 1,
                },
              },
            ]),
      );
    }
    return undefined;
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
  const recentRow = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  await waitFor(() => expect(treeCalls).toBe(1));
  expect(recentCalls).toBe(1);
  expect(recentRow).toHaveTextContent("0 / 2");
  await waitFor(() => expect(recentRow).toHaveTextContent("1 / 3"), {
    timeout: 2_500,
  });
  expect(treeCalls).toBe(1);
  expect(progressCalls).toBeGreaterThanOrEqual(2);
});

it("B-2 follows collapsed tree, recent filter, selection and hidden tree consumers", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width: 1280px"),
    media: query,
    onchange: null,
    addListener: () => undefined,
    removeListener: () => undefined,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    dispatchEvent: () => false,
  }));
  const treeWithTwo: WorkbenchTreePayload = {
    ...runningTree(),
    nodes: [
      { ...nodes[0], task_count: 2, running_count: 2 },
      {
        ...nodes[1],
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: { ...initialCounts },
          started_at: date,
          updated_at: date,
        },
      },
      {
        ...nodes[1],
        node_id: "n-2",
        name: "second.example",
        sort_order: 1,
        current_run: {
          task_id: "web-2",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: { ...initialCounts },
          started_at: date,
          updated_at: date,
        },
      },
    ],
  };
  const unlinkedRecent = recentPage([
    {
      ...runningItem("web-3"),
      node_id: null,
      path: null,
      definition_name: null,
      definition: null,
    },
  ]);
  const progressRequests: string[][] = [];
  const fetchMock = stubWith(
    (url, path) => {
      if (path === "/api/workbench/progress") {
        progressRequests.push(progressIdsFromUrl(url));
        return Response.json({ sampled_at_ms: 0, items: [] });
      }
      if (path === "/api/workbench/recent") {
        const query = new URL(url, "http://localhost").searchParams
          .get("q")
          ?.toLowerCase();
        if (query && query !== "third") {
          return Response.json(recentPage([]));
        }
        return Response.json(unlinkedRecent);
      }
      return undefined;
    },
    { treePage: treeWithTwo, recentPage: unlinkedRecent },
  );
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  await waitFor(() =>
    expect([...new Set(progressRequests.flat())].sort()).toEqual([
      "web-1",
      "web-2",
      "web-3",
    ]),
  );
  for (const batch of progressRequests) {
    expect(new Set(batch).size).toBe(batch.length);
  }
  const treePanel = screen.getByRole("complementary", { name: "任务目录" });
  const groupRow = within(treePanel)
    .getByText("英国")
    .closest('[data-tree-node-id="g-1"]') as HTMLElement;
  const collapsedAt = progressRequests.length;
  fireEvent.click(within(groupRow).getByRole("button", { name: "收起目录" }));
  await waitFor(
    () =>
      expect(
        progressRequests
          .slice(collapsedAt)
          .some((batch) => batch.length === 1 && batch[0] === "web-3"),
      ).toBe(true),
    { timeout: 2_500 },
  );
  expect(
    progressRequests
      .slice(collapsedAt)
      .every((batch) => !batch.includes("web-1") && !batch.includes("web-2")),
  ).toBe(true);

  const expandedAt = progressRequests.length;
  fireEvent.click(within(groupRow).getByRole("button", { name: "展开目录" }));
  await waitFor(() =>
    expect(
      progressRequests
        .slice(expandedAt)
        .some((batch) => batch.join(",") === "web-1,web-2"),
    ).toBe(true),
  );
  for (const batch of progressRequests.slice(expandedAt)) {
    expect(new Set(batch).size).toBe(batch.length);
  }

  const hiddenAt = progressRequests.length;
  fireEvent.click(screen.getByRole("button", { name: "收起任务目录" }));
  await waitFor(
    () =>
      expect(
        progressRequests
          .slice(hiddenAt)
          .some((batch) => batch.length === 1 && batch[0] === "web-3"),
      ).toBe(true),
    { timeout: 2_500 },
  );
  expect(
    progressRequests
      .slice(hiddenAt)
      .every((batch) => !batch.includes("web-1") && !batch.includes("web-2")),
  ).toBe(true);

  // Selecting the group clears selectedTaskId; filtering out the recent row
  // leaves no consumer, so the progress queries are disabled.
  fireEvent.click(within(treePanel).getByText("英国"));
  await waitFor(() => expect(progressRequests.at(-1)).toEqual(["web-3"]));
  const beforeFilter = progressRequests.length;
  const search = screen.getByLabelText("搜索最近运行");
  fireEvent.change(search, { target: { value: "missing" } });
  fireEvent.keyDown(search, { key: "Enter" });
  await waitFor(() =>
    expect(screen.queryByRole("row", { name: /运行 web-3/ })).not.toBeInTheDocument(),
  );
  await new Promise((resolve) => window.setTimeout(resolve, 300));
  expect(progressRequests.length).toBe(beforeFilter);

  fireEvent.click(screen.getByRole("button", { name: "清除最近运行搜索" }));
  await waitFor(() =>
    expect(screen.getByRole("row", { name: /运行 web-3/ })).toBeInTheDocument(),
  );
  await waitFor(
    () =>
      expect(
        progressRequests.length > beforeFilter &&
          progressRequests.at(-1)?.join(",") === "web-3",
      ).toBe(true),
    { timeout: 2_500 },
  );
  expect(fetchMock).toHaveBeenCalled();
});

it("B-4 calibrates after progress becomes missing on a natural end and stops active sampling", async () => {
  const phase = { value: "running" as "running" | "finished" };
  let progressCalls = 0;
  const finishedCounts = {
    processed_products: 1,
    product_candidates: 4,
    discovered_urls: 4,
    valid_products: 1,
    failed_products: 0,
    excluded_products: 0,
  };
  const finishedTree: WorkbenchTreePayload = {
    ...runningTree(finishedCounts),
    progress_sampled_at_ms: 300,
    nodes: runningTree(finishedCounts).nodes.map((node) =>
      node.node_id === "n-1"
        ? {
            ...node,
            data_count: 1,
            data_validity: "CURRENT",
            current_run: {
              ...node.current_run!,
              state: "FINISHED",
              outcome: "COMPLETED",
              updated_at: "2026-12-05T10:00:05Z",
            },
          }
        : node,
    ),
  };
  const finishedRecent = recentPage([
    runningItem("web-1", finishedCounts, {
      state: "FINISHED",
      outcome: "COMPLETED",
      can_dismiss: true,
      started_at: date,
      updated_at: "2026-12-05T10:00:05Z",
    }),
  ]);
  stubWith((_url, path) => {
    if (path === "/api/workbench/tree") {
      return Response.json(phase.value === "running" ? runningTree() : finishedTree);
    }
    if (path === "/api/workbench/recent") {
      return Response.json(
        phase.value === "running" ? recentPage([runningItem("web-1")]) : finishedRecent,
      );
    }
    if (path === "/api/workbench/progress") {
      progressCalls += 1;
      return Response.json(
        phase.value === "running"
          ? progressPayload(100, [
              {
                task_id: "web-1",
                state: "RUNNING",
                updated_at: date,
                counts: { ...initialCounts },
              },
            ])
          : progressPayload(400, []),
      );
    }
    return undefined;
  });
  focusManager.setFocused(true);
  try {
    renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
    const recentRow = await screen.findByRole("row", { name: "运行 web-1，运行中" });
    expect(recentRow).toHaveTextContent("0 / 2");
    await waitFor(() => expect(progressCalls).toBeGreaterThanOrEqual(1));

    phase.value = "finished";
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    const finishedRow = await screen.findByRole("row", { name: "运行 web-1，完成" });
    await waitFor(() => expect(finishedRow).toHaveTextContent("1 / 4"));
    const treePanel = screen.getByRole("complementary", { name: "任务目录" });
    const treeRow = within(treePanel)
      .getByText("fixture.example")
      .closest('[data-tree-node-id="n-1"]');
    await waitFor(() => expect(treeRow).toHaveTextContent("数据 1"));
    expect(
      within(treePanel).getByRole("button", { name: "新建运行 fixture.example" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
    const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
    expect(summary).toHaveTextContent("1 / 4 · 25%");
    expect(
      within(summary).getByText("有效").closest("div")?.parentElement,
    ).toHaveTextContent("1");

    const callsAfterFinish = progressCalls;
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await waitFor(() =>
      expect(screen.getByRole("row", { name: "运行 web-1，完成" })).toBeInTheDocument(),
    );
    expect(progressCalls).toBe(callsAfterFinish);
  } finally {
    focusManager.setFocused(undefined);
  }
});

it("B-4 reads back paused then cancelled counts and actions and stops active sampling", async () => {
  const phase = { value: "running" as "running" | "paused" | "cancelled" };
  let progressCalls = 0;
  const pausedCounts = {
    processed_products: 1,
    product_candidates: 3,
    discovered_urls: 3,
    valid_products: 1,
    failed_products: 0,
    excluded_products: 0,
  };
  const cancelledCounts = {
    processed_products: 2,
    product_candidates: 4,
    discovered_urls: 4,
    valid_products: 2,
    failed_products: 0,
    excluded_products: 0,
  };
  const withRun = (
    counts: typeof initialCounts,
    state: string,
    outcome: string | null,
    updatedAt: string,
  ) => {
    const base = runningTree(counts);
    return {
      ...base,
      progress_sampled_at_ms: 200,
      nodes: base.nodes.map((node) =>
        node.node_id === "n-1"
          ? {
              ...node,
              data_count: counts.valid_products,
              data_validity: "CURRENT",
              current_run: {
                ...node.current_run!,
                state,
                outcome,
                updated_at: updatedAt,
              },
            }
          : node,
      ),
    };
  };
  const pausedTree = withRun(pausedCounts, "PAUSED", null, "2026-12-05T10:00:05Z");
  const cancelledTree = withRun(
    cancelledCounts,
    "CANCELLED",
    "CANCELLED",
    "2026-12-05T10:00:08Z",
  );
  const pausedRecent = recentPage([
    runningItem("web-1", pausedCounts, {
      state: "PAUSED",
      updated_at: "2026-12-05T10:00:05Z",
    }),
  ]);
  const cancelledRecent = recentPage([
    runningItem("web-1", cancelledCounts, {
      state: "CANCELLED",
      outcome: "CANCELLED",
      can_dismiss: true,
      updated_at: "2026-12-05T10:00:08Z",
    }),
  ]);
  stubWith((_url, path) => {
    if (path === "/api/workbench/tree") {
      return Response.json(
        phase.value === "running"
          ? runningTree()
          : phase.value === "paused"
            ? pausedTree
            : cancelledTree,
      );
    }
    if (path === "/api/workbench/recent") {
      return Response.json(
        phase.value === "running"
          ? recentPage([runningItem("web-1")])
          : phase.value === "paused"
            ? pausedRecent
            : cancelledRecent,
      );
    }
    if (path === "/api/workbench/progress") {
      progressCalls += 1;
      return Response.json(
        phase.value === "running"
          ? progressPayload(100, [
              {
                task_id: "web-1",
                state: "RUNNING",
                updated_at: date,
                counts: { ...initialCounts },
              },
            ])
          : progressPayload(400, []),
      );
    }
    return undefined;
  });
  focusManager.setFocused(true);
  try {
    renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
    const runningRow = await screen.findByRole("row", { name: "运行 web-1，运行中" });
    expect(runningRow).toHaveTextContent("0 / 2");
    await waitFor(() => expect(progressCalls).toBeGreaterThanOrEqual(1));

    phase.value = "paused";
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    const pausedRow = await screen.findByRole("row", { name: "运行 web-1，已暂停" });
    await waitFor(() => expect(pausedRow).toHaveTextContent("1 / 3"));
    expect(screen.getByRole("button", { name: /更多 web-1 操作/ })).toBeInTheDocument();
    const treePanel = screen.getByRole("complementary", { name: "任务目录" });
    const treeRow = within(treePanel)
      .getByText("fixture.example")
      .closest('[data-tree-node-id="n-1"]');
    await waitFor(() => expect(treeRow).toHaveTextContent("1 / 3"));
    const callsAfterPause = progressCalls;
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 40));
    });
    expect(progressCalls).toBe(callsAfterPause);

    phase.value = "cancelled";
    fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    const cancelledRow = await screen.findByRole("row", { name: "运行 web-1，已取消" });
    await waitFor(() => expect(cancelledRow).toHaveTextContent("2 / 4"));
    const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
    await waitFor(() => expect(summary).toHaveTextContent("2 / 4 · 50%"));
    await waitFor(() => expect(treeRow).toHaveTextContent("已取消"));
    expect(
      within(treePanel).getByRole("button", { name: "新建运行 fixture.example" }),
    ).toBeInTheDocument();
    expect(progressCalls).toBe(callsAfterPause);
  } finally {
    focusManager.setFocused(undefined);
  }
});

it("keeps a filtered historical run separate from its node's active run", async () => {
  const history = runningItem(
    "web-old",
    { ...initialCounts, product_candidates: 7 },
    { state: "FINISHED", outcome: "COMPLETED" },
  );
  const current = runningItem("web-1");
  const sampled: string[] = [];
  stubWith((url, path) => {
    if (path === "/api/workbench/recent")
      return Response.json(
        recentPage(url.includes("q=active") ? [current] : [history, current]),
      );
    if (path === "/api/tasks/web-old") return Response.json(history);
    if (path === "/api/workbench/progress") {
      sampled.push(...progressIdsFromUrl(url));
      return Response.json(progressPayload(0, []));
    }
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
  fireEvent.click(await screen.findByRole("row", { name: /运行 web-old/ }));
  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  const summary = screen.getByRole("tabpanel", { name: "运行摘要" });
  expect(summary).toHaveTextContent("0 / 7");
  const search = screen.getByLabelText("搜索最近运行");
  fireEvent.change(search, { target: { value: "active" } });
  fireEvent.keyDown(search, { key: "Enter" });
  await waitFor(() =>
    expect(screen.queryByRole("row", { name: /运行 web-old/ })).not.toBeInTheDocument(),
  );
  await waitFor(() => expect(summary).toHaveTextContent("web-old"));
  expect(summary).toHaveTextContent("0 / 7");
  expect(sampled).toContain("web-1");
  expect(sampled).not.toContain("web-old");
});

it("preserves the last sampled counts through pause and failed final reads", async () => {
  let state = "RUNNING";
  let failedReads = 0;
  stubWith((_url, path) => {
    if (path === "/api/workbench/progress")
      return Response.json(
        progressPayload(200, [
          {
            task_id: "web-1",
            state: "RUNNING",
            updated_at: date,
            counts: {
              processed_products: 1,
              product_candidates: 3,
              valid_products: 0,
              failed_products: 0,
            },
          },
        ]),
      );
    if (path === "/api/tasks/web-1/pause") {
      state = "PAUSING";
      return Response.json({ accepted: true, task_id: "web-1", state });
    }
    if (path === "/api/tasks/web-1")
      return Response.json(runningItem("web-1", initialCounts, { state }));
    if (path === "/api/workbench/state")
      return Response.json({
        revision: state,
        nodes: [
          {
            node_id: "n-1",
            parent_id: "g-1",
            current_run: { task_id: "web-1", state, updated_at: date, outcome: null },
            latest_sample_run: null,
            build: null,
          },
        ],
      });
    if (
      state === "PAUSED" &&
      ["/api/workbench/tree", "/api/workbench/recent"].includes(path)
    ) {
      failedReads++;
      return Response.json(
        { error: { code: "UNAVAILABLE", message: "offline" } },
        { status: 503 },
      );
    }
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
  const treePanel = await screen.findByRole("complementary", { name: "任务目录" });
  const treeRow = (await within(treePanel).findByText("fixture.example")).closest(
    '[data-tree-node-id="n-1"]',
  );
  await waitFor(() => expect(treeRow).toHaveTextContent("1 / 3"));
  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  const summary = screen.getByRole("tabpanel", { name: "运行摘要" });
  expect(
    within(summary).getByText("已排除").closest("div")?.parentElement,
  ).toHaveTextContent("1");
  await rowMenuAction("web-1", "暂停运行");
  expect(
    await screen.findByRole("row", { name: "运行 web-1，暂停中" }),
  ).toHaveTextContent("1 / 3");
  expect(treeRow).toHaveTextContent("1 / 3");
  state = "PAUSED";
  await waitFor(() => expect(failedReads).toBeGreaterThanOrEqual(2));
  expect(
    await screen.findByRole("row", { name: "运行 web-1，已暂停" }),
  ).toHaveTextContent("1 / 3");
  expect(treeRow).toHaveTextContent("1 / 3");
  expect(summary).toHaveTextContent("1 / 3");
});
