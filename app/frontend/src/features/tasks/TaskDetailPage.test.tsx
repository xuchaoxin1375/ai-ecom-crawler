import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  BuildStatus,
  TaskAnalysis,
  TaskDiscovery,
  TaskRequestPage,
  TaskSummary,
  WorkbenchStartPreview,
} from "../../lib/api";
import { renderPage, type RenderEntry } from "../../test/renderPage";
import { TaskDetailPage } from "./TaskDetailPage";

const task: TaskSummary = {
  task_id: "web-1",
  task_type: "product",
  plan_id: "fixture-rule",
  plan_version: "1",
  site_key: "fixture.test",
  domain_key: "fixture.test",
  market: "GB",
  state: "RUNNING",
  outcome: null,
  stop_reason: null,
  counts: { valid_products: 1 },
  quality_exceptions: [],
  created_at: "2026-11-24T10:00:00Z",
  updated_at: "2026-11-24T10:00:00Z",
  started_at: "2026-11-24T10:00:00Z",
  finished_at: null,
};

const finishedBuild = {
  build_id: "build-1",
  site_key: "fixture.test",
  state: "FINISHED",
  outcome: "succeeded",
  mode: "repair",
  rule: {
    rule_id: "fixture-rule",
    rule_version: "1",
    path: "rules/fixture.yaml",
  },
} as unknown as BuildStatus;

const activeBuild = {
  ...finishedBuild,
  build_id: "build-active",
  state: "RUNNING",
  outcome: null,
} as BuildStatus;

const startPreview: WorkbenchStartPreview = {
  node_id: "node-1",
  name: "Fixture task",
  kind: "production",
  definition: {
    input_url: "https://fixture.test/",
    domain: "fixture.test",
    site_key: "fixture.test",
    country: "GB",
    language: "en-GB",
    market: "GB",
    category: null,
    task_type: "product",
    collection_mode: "formal",
    rule_id: "fixture-rule",
    rule_version: "2",
    limits: { max_products: 3 },
    proxy: null,
    note: null,
  },
  rule: {
    task_version: "2",
    current_version: "2",
    active_version: "2",
    is_current: true,
    historical: false,
    status: "active",
    validation_status: "PASSED",
    needs_update: false,
    task_status: "active",
  },
  market: "GB",
  language: "en-GB",
  task_type: "product",
  collection_mode: "formal",
  browser: null,
  limits: {
    max_urls: 100,
    max_products: 3,
    max_seconds: 180,
    max_attempts: 2,
  },
  limits_source: {
    max_urls: "default",
    max_products: "task",
    max_seconds: "default",
  },
  scope: {
    entry_url: "https://fixture.test/",
    target_entry: "https://fixture.test/",
    max_urls: 100,
    max_products: 3,
    max_seconds: 180,
  },
  warnings: [],
  blockers: [],
  can_start: true,
  requires_confirmation: false,
  acknowledge: { stale_rule: false, unlimited_limits: false },
  onboarding: null,
};

interface TaskPageOptions {
  builds?: BuildStatus[];
  cancel?: () => Response;
  rewrite?: () => Response;
  buildRoute?: boolean;
}

function openTaskPage(
  initial: TaskSummary = task,
  entry: RenderEntry = "/tasks/web-1",
  analysis: TaskAnalysis = analysisFixture,
  options: TaskPageOptions = {},
) {
  let currentTask = initial;
  const getTask = vi.fn(() => currentTask);
  const setTask = (next: TaskSummary) => {
    currentTask = next;
  };
  const cancelTask = vi.fn(async () =>
    options.cancel
      ? options.cancel()
      : Response.json({ error: { message: "服务暂不可用，请重试" } }, { status: 503 }),
  );
  const rewriteBuild = vi.fn(async () =>
    options.rewrite
      ? options.rewrite()
      : Response.json({
          accepted: true,
          build: { ...finishedBuild, build_id: "build-2", state: "QUEUED" },
        }),
  );
  const startNewRun = vi.fn(() =>
    Response.json({
      created: true,
      node_id: "node-1",
      task: { ...initial, task_id: "web-2", state: "QUEUED" },
    }),
  );
  const sources: FakeEventSource[] = [];
  class FakeEventSource extends EventTarget {
    onopen: (() => void) | null = null;
    onerror: (() => void) | null = null;
    close = vi.fn();

    constructor() {
      super();
      sources.push(this);
    }
  }
  vi.stubGlobal("EventSource", FakeEventSource);
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/tasks/web-1" && (!init?.method || init.method === "GET")) {
      return Response.json(getTask());
    }
    if (path === "/api/workbench/tasks/node-1/start-preview")
      return Response.json(startPreview);
    if (path === "/api/workbench/tasks/node-1/start" && init?.method === "POST")
      return startNewRun();
    if (path.startsWith("/api/tasks/web-2")) {
      if (path === "/api/tasks/web-2/items")
        return Response.json({ items: [], total: 0 });
      if (path === "/api/tasks/web-2/analysis")
        return Response.json({ ...analysis, task_id: "web-2" });
      if (path === "/api/tasks/web-2/discovery")
        return Response.json({ ...discoveryFixture, task_id: "web-2" });
      if (path === "/api/tasks/web-2/csv")
        return Response.json({ columns: [], rows: [], total: 0 });
      if (path === "/api/tasks/web-2/feedback")
        return Response.json({ items: [], total: 0 });
      return Response.json({ ...initial, task_id: "web-2", state: "QUEUED" });
    }
    if (path === "/api/tasks/web-1/cancel" && init?.method === "POST")
      return cancelTask();
    if (path === "/api/builds") {
      return Response.json({ builds: options.builds ?? [] });
    }
    if (path === "/api/system") {
      return Response.json({ runtime: { read_only: false } });
    }
    if (path === "/api/sites/fixture.test/rule") {
      return Response.json({
        site_key: "fixture.test",
        rule_id: "fixture-rule",
        active: {
          rule_version: "1",
          sha256: "a".repeat(64),
          path: "rules/fixture.yaml",
          activated_at: "2026-11-24T09:00:00Z",
        },
        candidates: [],
        stale_tasks: 0,
        open_feedback: 0,
        retired_at: null,
        retired_by: null,
      });
    }
    if (path === "/api/rules/fixture-rule/versions") {
      return Response.json({
        total: 1,
        items: [
          {
            rule_id: "fixture-rule",
            rule_version: "1",
            sha256: "a".repeat(64),
            parent_version: null,
            status: "active",
            source_build_id: null,
            source_feedback_id: null,
            path: "rules/fixture.yaml",
            created_at: "2026-11-24T09:00:00Z",
            activated_at: "2026-11-24T09:00:00Z",
            activated_by: null,
            reviewed_by: null,
            reviewed_at: null,
            notes: null,
          },
        ],
      });
    }
    if (path === "/api/builds/build-1/rewrite" && init?.method === "POST")
      return rewriteBuild();
    if (path === "/api/tasks/web-1/items" || path === "/api/tasks/web-1/feedback") {
      return Response.json({ items: [], total: 0 });
    }
    if (path === "/api/tasks/web-1/requests") {
      return Response.json(requestsFixture);
    }
    if (path === "/api/tasks/web-1/analysis") {
      return Response.json(analysis);
    }
    if (path === "/api/tasks/web-1/discovery") {
      return Response.json(discoveryFixture);
    }
    if (path === "/api/tasks/web-1/csv")
      return Response.json({ columns: [], rows: [], total: 0 });
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  const { unmount } = renderPage(
    "/tasks/:taskId",
    entry,
    <TaskDetailPage />,
    options.buildRoute ? (
      <Route path="/builds/:buildId" element={<div>构建详情</div>} />
    ) : undefined,
  );
  return {
    getTask,
    setTask,
    cancelTask,
    rewriteBuild,
    fetchMock,
    startNewRun,
    sources,
    unmount,
  };
}

function productCount() {
  const overview = screen.getByRole("region", { name: "运行概览" });
  return within(overview).getByText("有效商品").parentElement!;
}

const finishedTask: TaskSummary = {
  ...task,
  state: "FINISHED",
  outcome: "COMPLETED",
  counts: { valid_products: 20, failed_products: 0, excluded_products: 0 },
  finished_at: "2026-11-24T10:20:00Z",
};

const workbenchTask: TaskSummary = {
  ...finishedTask,
  workbench: {
    node_id: "node-1",
    name: "fixture.test",
    definition: {
      input_url: "https://fixture.test/",
      site_key: "fixture.test",
      task_type: "product",
      collection_mode: "full",
      rule_id: "fixture-rule",
      rule_version: "1",
      limits: {},
    },
    active_run: null,
    can_start: true,
    blocked_reason: null,
  },
};

const runningWorkbenchTask: TaskSummary = {
  ...task,
  workbench: workbenchTask.workbench,
};

const finishedWorkbenchTask: TaskSummary = {
  ...finishedTask,
  workbench: workbenchTask.workbench,
};

const analysisFixture: TaskAnalysis = {
  task_id: "web-1",
  generated_at: "2026-11-24T10:21:00Z",
  observed_at: "2026-11-24T10:20:00Z",
  scope: {
    task_type: "product",
    state: "FINISHED",
    started_at: "2026-11-24T10:00:00Z",
    finished_at: "2026-11-24T10:20:00Z",
    run_seconds: 1200,
    window_seconds: null,
    bucket_seconds: 60,
    first_bucket_at: "2026-11-24T10:00:00Z",
    last_bucket_at: "2026-11-24T10:19:00Z",
    truncated: false,
  },
  summary: {
    processed: 250,
    valid: 246,
    excluded: 0,
    failed: 4,
    yield_rate: 0.984,
    failure_rate: 0.016,
    average_throughput_per_minute: 12.5,
    recent_throughput_per_minute: 11.8,
    recent_buckets: 5,
    discovered_urls: 260,
    product_candidates: 250,
    pending_products: 0,
    coverage: {
      status: "PARTIAL",
      label: "声明来源内 96%",
      denominator: 260,
      covered: 250,
    },
  },
  series: {
    bucket_seconds: 60,
    points: [
      {
        start: "2026-11-24T10:00:00Z",
        end: "2026-11-24T10:01:00Z",
        processed: 12,
        valid: 12,
        excluded: 0,
        failed: 0,
        cumulative_processed: 12,
        cumulative_valid: 12,
        cumulative_excluded: 0,
        cumulative_failed: 0,
        requests: { total: 14, retries: 1, errors: 0, rate_limited: 0 },
        cumulative_requests: {
          total: 14,
          retries: 1,
          errors: 0,
          rate_limited: 0,
        },
      },
      {
        start: "2026-11-24T10:01:00Z",
        end: "2026-11-24T10:02:00Z",
        processed: 10,
        valid: 9,
        excluded: 0,
        failed: 1,
        cumulative_processed: 22,
        cumulative_valid: 21,
        cumulative_excluded: 0,
        cumulative_failed: 1,
        requests: { total: 12, retries: 0, errors: 1, rate_limited: 0 },
        cumulative_requests: {
          total: 26,
          retries: 1,
          errors: 1,
          rate_limited: 0,
        },
      },
    ],
  },
  requests: {
    available: true,
    reason: null,
    truncated: false,
    total: 26,
    retries: 1,
    errors: 1,
    rate_limited: 0,
    status_classes: { "2xx": 25, "3xx": 0, "4xx": 1, "5xx": 0, none: 0 },
    average_per_minute: 1.3,
  },
  active_intervals: [{ start: "2026-11-24T10:00:00Z", end: "2026-11-24T10:20:00Z" }],
  failures: {
    total: 4,
    by_class: { permanent: 4 },
    by_reason: [
      {
        code: "validation_error",
        label: "商品数据校验失败",
        count: 4,
        share: 1,
        sample_url: "https://fixture.test/p/1",
      },
    ],
    peaks: [],
  },
  budget: {
    max_products: 300,
    max_seconds: 1800,
    max_urls: 500,
    max_requests: null,
    used_products: 250,
    used_seconds: 1200,
    used_urls: 260,
    used_requests: 26,
  },
  data_quality: {
    level: "full",
    skipped_lines: 0,
    legacy_reasons: false,
  },
  diagnostics: [],
};

const discoveryFixture: TaskDiscovery = {
  task_id: "web-1",
  task_type: "product",
  available: true,
  declared: {
    entry_url: "https://fixture.test/",
    rule_id: "fixture-rule",
    rule_version: "1",
    sources: [],
    notes: null,
  },
  observed: {
    sources: [],
    totals: {
      navigation_items: 0,
      product_urls: 0,
      processed: 0,
      valid: 0,
      excluded: 0,
      failed: 0,
      pending: 0,
    },
    sitemaps: [],
    samples: [],
  },
  evidence: { items_file: false, requests_file: false, missing: [] },
};

const requestsFixture: TaskRequestPage = {
  task_id: "web-1",
  state: "FINISHED",
  live: false,
  available: true,
  reason: null,
  truncated: false,
  truncated_reason: null,
  skipped_lines: 0,
  quick_counts: { errors: 1, retry: 1, rate_limited: 1 },
  total: 2,
  offset: 0,
  limit: 50,
  items: [
    {
      seq: 1,
      ts: "2026-11-24T10:19:00.123Z",
      attempt: 1,
      engine: "static",
      proxy: "http://127.0.0.1:17404",
      item_type: "product",
      url: "https://fixture.test/p/1",
      status: 200,
      duration_ms: 123.4,
      bytes: 1024,
      error: null,
      retry_after: null,
    },
    {
      seq: 0,
      ts: "2026-11-24T10:18:00.123Z",
      attempt: 2,
      engine: "browser",
      proxy: null,
      item_type: "product",
      url: "https://fixture.test/p/2",
      status: 429,
      duration_ms: 90,
      bytes: 0,
      error: "rate limited",
      retry_after: 2,
    },
  ],
};

const emptyTask: TaskSummary = {
  ...finishedTask,
  counts: { valid_products: 0, failed_products: 2, excluded_products: 0 },
  quality_exceptions: [{ source_url: "https://fixture.test/p/1" }],
};

const discoveryTask: TaskSummary = {
  ...finishedTask,
  task_type: "discovery",
  counts: { discovered_urls: 30, failed_products: 0, excluded_products: 0 },
  plan_id: "fixture-discovery",
};

describe("task detail recovery", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("shows fresh counts and terminal status through polling after the stream drops", async () => {
    vi.useFakeTimers();
    const { getTask, sources, unmount } = openTaskPage();
    try {
      await act(async () => vi.advanceTimersByTimeAsync(50));
      expect(productCount()).toHaveTextContent("有效商品1");
      act(() => sources[0].onopen?.());
      expect(screen.getByText("实时更新")).toBeVisible();
      act(() => sources[0].onerror?.());
      expect(screen.getByText("轮询更新")).toBeVisible();

      getTask.mockReturnValue({
        ...task,
        state: "FINISHED",
        outcome: "COMPLETED",
        counts: { valid_products: 7 },
      });
      await act(async () => vi.advanceTimersByTimeAsync(3100));
      expect(productCount()).toHaveTextContent("有效商品7");
      expect(screen.getByRole("button", { name: "下载 CSV" })).toBeVisible();
      expect(
        screen.queryByRole("button", { name: "暂停运行" }),
      ).not.toBeInTheDocument();
    } finally {
      unmount();
    }
  });

  it("keeps the cancellation dialog retryable when the request fails", async () => {
    const { cancelTask } = openTaskPage();
    const more = await screen.findByRole("button", { name: "更多运行操作" });
    fireEvent.pointerDown(more, { button: 0 });
    fireEvent.click(await screen.findByRole("menuitem", { name: /取消运行/ }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("button", { name: "确认取消运行" }));
    expect(await dialog.findByText("服务暂不可用，请重试")).toBeVisible();
    expect(dialog.getByRole("button", { name: "确认取消运行" })).toBeEnabled();
    expect(screen.queryByText(/取消请求已受理/)).not.toBeInTheDocument();
    expect(cancelTask).toHaveBeenCalledTimes(1);
    fireEvent.click(dialog.getByRole("button", { name: "确认取消运行" }));
    expect(await dialog.findByText("服务暂不可用，请重试")).toBeVisible();
    expect(cancelTask).toHaveBeenCalledTimes(2);
  });

  it("stops the run and starts a rewrite", async () => {
    const events: string[] = [];
    const { cancelTask, fetchMock, rewriteBuild, setTask, unmount } = openTaskPage(
      runningWorkbenchTask,
      "/tasks/web-1",
      analysisFixture,
      {
        builds: [finishedBuild],
        buildRoute: true,
        cancel: () => {
          events.push("cancel");
          return Response.json({ accepted: true, state: "CANCELLED" });
        },
        rewrite: () => {
          events.push("rewrite");
          return Response.json({
            accepted: true,
            build: {
              ...finishedBuild,
              build_id: "build-2",
              state: "QUEUED",
            },
          });
        },
      },
    );
    try {
      const more = await screen.findByRole("button", { name: "更多运行操作" });
      fireEvent.pointerDown(more, { button: 0 });
      const item = await screen.findByRole("menuitem", {
        name: /停止并重写规则/,
      });
      await waitFor(() => expect(item).not.toHaveAttribute("data-disabled"));
      fireEvent.click(item);

      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).getByText(/取消是终态/)).toBeVisible();
      expect(dialog).toHaveTextContent("市场和币种保持不变");
      setTask({ ...task, state: "CANCELLED" });
      fireEvent.click(within(dialog).getByRole("button", { name: "停止并重写" }));

      await waitFor(() => expect(rewriteBuild).toHaveBeenCalledTimes(1));
      expect(events).toEqual(["cancel", "rewrite"]);
      expect(cancelTask).toHaveBeenCalledTimes(1);
      const rewriteCall = fetchMock.mock.calls.find(
        ([url]) => url === "/api/builds/build-1/rewrite",
      );
      expect(rewriteCall).toBeDefined();
      expect(String(rewriteCall?.[1]?.body)).toContain("task-stop-rewrite-");
      expect(await screen.findByText("构建详情")).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("disables stop-and-rewrite without a finished build", async () => {
    const { unmount } = openTaskPage(
      runningWorkbenchTask,
      "/tasks/web-1",
      analysisFixture,
      {
        builds: [],
      },
    );
    try {
      const more = await screen.findByRole("button", { name: "更多运行操作" });
      fireEvent.pointerDown(more, { button: 0 });
      const item = await screen.findByRole("menuitem", {
        name: /停止并重写规则/,
      });
      await waitFor(() => expect(item).toHaveTextContent("无已结束构建"));
      expect(item).toHaveAttribute("data-disabled");
    } finally {
      unmount();
    }
  });

  it("disables stop-and-rewrite while the task build is active", async () => {
    const { unmount } = openTaskPage(
      runningWorkbenchTask,
      "/tasks/web-1",
      analysisFixture,
      {
        builds: [activeBuild, finishedBuild],
      },
    );
    try {
      const more = await screen.findByRole("button", { name: "更多运行操作" });
      fireEvent.pointerDown(more, { button: 0 });
      const item = await screen.findByRole("menuitem", {
        name: /停止并重写规则/,
      });
      await waitFor(() => expect(item).toHaveTextContent("任务构建中"));
      expect(item).toHaveAttribute("data-disabled");
    } finally {
      unmount();
    }
  });

  it("switches task views from the tab bar with result as the default", async () => {
    const { unmount } = openTaskPage();
    try {
      expect(await screen.findByRole("tab", { name: /^结果/ })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(
        await screen.findByRole("heading", { name: "CSV 表格预览" }),
      ).toBeVisible();

      fireEvent.click(screen.getByRole("tab", { name: /^验收/ }));
      expect(await screen.findByRole("heading", { name: "结果验收" })).toBeVisible();

      fireEvent.click(screen.getByRole("tab", { name: "运行分析" }));
      expect(await screen.findByRole("tab", { name: "运行分析" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(await screen.findByRole("heading", { name: "产出与失败" })).toBeVisible();

      fireEvent.click(screen.getByRole("tab", { name: /^诊断/ }));
      fireEvent.click(screen.getByRole("tab", { name: "技术明细" }));
      expect(await screen.findByRole("heading", { name: "技术明细" })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("opens run analysis with request series and the accessible data table", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      expect(await screen.findByRole("tab", { name: "运行分析" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(await screen.findByRole("heading", { name: "产出与失败" })).toBeVisible();
      expect(screen.getByText("98.4%")).toBeVisible();
      expect(screen.getByRole("button", { name: /请求/ })).toBeVisible();

      fireEvent.click(screen.getByRole("button", { name: /^请求/ }));
      const splitToggle = screen.getByRole("button", { name: "分图" });
      expect(splitToggle).not.toBeDisabled();
      fireEvent.click(splitToggle);
      expect(screen.getByRole("button", { name: "分图" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );

      fireEvent.click(screen.getByRole("button", { name: /展开数据表/ }));
      expect(
        await screen.findByRole("table", { name: /运行分析数据表/ }),
      ).toBeVisible();
      expect(screen.getByText("商品数据校验失败")).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("keeps previous analysis visible when a background refresh fails", async () => {
    const { unmount, fetchMock } = openTaskPage(
      finishedTask,
      "/tasks/web-1?view=analysis",
    );
    try {
      expect(await screen.findByRole("heading", { name: "产出与失败" })).toBeVisible();

      const original = fetchMock.getMockImplementation();
      if (!original) throw new Error("fetch mock implementation missing");
      fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
        if (String(url).split("?")[0] === "/api/tasks/web-1/analysis") {
          return Response.json(
            { error: { message: "分析服务暂不可用" } },
            { status: 503 },
          );
        }
        return original(url, init);
      });

      const refreshButtons = screen.getAllByRole("button", { name: "刷新" });
      fireEvent.click(refreshButtons.at(-1)!);

      expect(await screen.findByText("更新运行分析失败")).toBeVisible();
      expect(screen.getByRole("heading", { name: "产出与失败" })).toBeVisible();
      expect(screen.getByText(/当前显示上次读取的数据/)).toBeVisible();

      fetchMock.mockImplementation(original);
    } finally {
      unmount();
    }
  });

  it("offers chart display settings, grouped time ranges and a custom range", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      // 桌面默认展开设置面板（窄屏默认收起），此处不点击切换按钮。
      const panel = document.querySelector("#analysis-chart-settings");
      expect(panel).not.toBeNull();
      expect(panel).not.toHaveAttribute("hidden");
      expect(panel).toHaveAttribute("aria-hidden", "false");
      const settings = within(panel as HTMLElement);
      // 线型快捷分段在工具栏：默认曲线，可切回折线。
      fireEvent.click(screen.getByRole("button", { name: "折线" }));
      expect(screen.getByRole("button", { name: "折线" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      fireEvent.click(settings.getByRole("button", { name: "自适应" }));
      expect(settings.getByRole("button", { name: "自适应" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      // 节点默认开启（参考稿式默认），可关。
      expect(settings.getByLabelText("节点")).toBeChecked();
      fireEvent.click(settings.getByLabelText("节点"));
      expect(settings.getByLabelText("节点")).not.toBeChecked();

      fireEvent.click(screen.getByRole("button", { name: /^时间范围：整次运行/ }));
      const dialog = await screen.findByRole("dialog", { name: "时间范围" });
      const range = within(dialog);
      expect(range.getByRole("tab", { name: "最近" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(range.getByRole("tab", { name: "精确区间" })).toBeVisible();
      for (const group of ["秒", "分钟", "小时", "天"]) {
        expect(range.getByText(group, { selector: "div" })).toBeVisible();
      }
      expect(range.getByText(/自定义时长/)).toBeVisible();
      expect(range.getByText(/当前桶宽约/)).toBeVisible();

      fireEvent.click(range.getByRole("tab", { name: "精确区间" }));
      expect(range.getByRole("tab", { name: "精确区间" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(range.getByText(/数据范围/)).toBeVisible();
      fireEvent.click(range.getByRole("button", { name: "最近 1 小时" }));
      expect(range.getByLabelText("开始时间（本地）")).not.toHaveValue("");
      expect(range.getByLabelText("结束时间（本地）")).not.toHaveValue("");
      fireEvent.click(range.getByRole("button", { name: "应用区间" }));
      expect(
        await screen.findByRole("button", { name: /^时间范围：固定区间/ }),
      ).toBeVisible();
      expect(
        screen.queryByRole("dialog", { name: "时间范围" }),
      ).not.toBeInTheDocument();
    } finally {
      unmount();
    }
  });

  it("locks split view for a single series and allows hiding every series", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      fireEvent.click(screen.getByRole("button", { name: /^有效/ }));
      fireEvent.click(screen.getByRole("button", { name: /^失败/ }));
      expect(screen.getByRole("button", { name: "分图" })).toBeDisabled();
      expect(screen.getByText(/仅 1 条曲线，分图\/合图不生效/)).toBeVisible();
      expect(screen.getByText("1/7")).toBeVisible();
      fireEvent.click(screen.getByRole("button", { name: /^处理/ }));
      expect(screen.getByText(/全部系列已隐藏/)).toBeVisible();
      expect(screen.getByText(/没有可见系列，开启第二条后可使用分图/)).toBeVisible();
      fireEvent.click(screen.getByRole("button", { name: /^处理/ }));
      expect(screen.queryByText(/全部系列已隐藏/)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "分图" })).toBeDisabled();
      fireEvent.click(screen.getByRole("button", { name: /^有效/ }));
      expect(screen.getByRole("button", { name: "分图" })).not.toBeDisabled();
    } finally {
      unmount();
    }
  });

  it("offers a custom window duration with minute or hour unit", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      fireEvent.click(screen.getByRole("button", { name: /^时间范围：整次运行/ }));
      const dialog = await screen.findByRole("dialog", { name: "时间范围" });
      const range = within(dialog);
      const amount = range.getByLabelText("自定义时长数值");
      expect(amount).not.toHaveValue("");
      fireEvent.change(amount, { target: { value: "30" } });
      expect(amount).toHaveValue("30");
      expect(range.getByText(/≈ 30 分钟/)).toBeVisible();
      fireEvent.change(range.getByLabelText("自定义时长单位"), {
        target: { value: "hour" },
      });
      expect(range.getByLabelText("自定义时长数值")).toHaveValue("0.5");
      fireEvent.click(range.getByRole("button", { name: "应用" }));
      expect(
        await screen.findByRole("button", { name: /^时间范围：最近 30 分钟/ }),
      ).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("lets bucket width switch to manual presets, custom values and restore auto", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      const trigger = screen.getByRole("button", {
        name: /^聚合桶宽：1 分钟/,
      });
      fireEvent.click(trigger);
      const dialog = await screen.findByRole("dialog", { name: "聚合桶宽" });
      const bucket = within(dialog);
      expect(bucket.getByRole("button", { name: "1 分钟" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      fireEvent.click(bucket.getByRole("button", { name: "5 分钟" }));
      expect(
        await screen.findByRole("button", { name: /^聚合桶宽：5 分钟/ }),
      ).toBeVisible();
      expect(screen.getByText("手动锁定", { exact: false })).toBeVisible();

      fireEvent.click(screen.getByRole("button", { name: /^聚合桶宽：5 分钟/ }));
      const reopen = await screen.findByRole("dialog", { name: "聚合桶宽" });
      fireEvent.click(within(reopen).getByRole("button", { name: "恢复自动" }));
      expect(
        await screen.findByRole("button", { name: /^聚合桶宽：1 分钟/ }),
      ).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("exposes animation styles, split-axis only in split mode and wheel step", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      const panel = document.querySelector("#analysis-chart-settings");
      const settings = within(panel as HTMLElement);
      expect(settings.queryByLabelText("分图X轴")).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: /^请求/ }));
      fireEvent.click(screen.getByRole("button", { name: "分图" }));
      expect(settings.getByLabelText("分图X轴")).toBeVisible();
      expect(settings.getByRole("button", { name: "落线" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      fireEvent.click(settings.getByRole("button", { name: "绘制" }));
      expect(settings.getByRole("button", { name: "绘制" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      expect(settings.getByText(/绘制：从左向右展开/)).toBeVisible();

      const wheel = settings.getByRole("switch", { name: "滚轮调节窗口" });
      expect(wheel).toHaveAttribute("aria-checked", "false");
      expect(settings.getByLabelText("滚轮每格变化")).toBeDisabled();
      fireEvent.click(wheel);
      expect(settings.getByRole("switch", { name: "滚轮调节窗口" })).toHaveAttribute(
        "aria-checked",
        "true",
      );
      fireEvent.change(settings.getByLabelText("滚轮每格变化"), {
        target: { value: "0.65" },
      });
      expect(settings.getByText("65%")).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("supports select-all indeterminate state and invert for the series legend", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      const all = screen.getByLabelText("全选") as HTMLInputElement;
      expect(all.checked).toBe(false);
      expect(all.indeterminate).toBe(true);

      fireEvent.click(all);
      expect(screen.getByLabelText("全选")).toBeChecked();
      expect(screen.getByText("7/7")).toBeVisible();

      fireEvent.click(screen.getByLabelText("全选"));
      expect(screen.getByText(/全部系列已隐藏/)).toBeVisible();
      expect(screen.getByText("0/7")).toBeVisible();

      fireEvent.click(screen.getByRole("button", { name: "反选" }));
      expect(screen.getByText("7/7")).toBeVisible();
      expect(screen.getByLabelText("全选")).toBeChecked();
    } finally {
      unmount();
    }
  });

  it("collapses the inline settings panel on desktop and reports range errors", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      const panel = document.querySelector("#analysis-chart-settings");
      expect(panel).toHaveAttribute("aria-hidden", "false");
      fireEvent.click(screen.getByRole("button", { name: "收起设置面板" }));
      expect(panel).toHaveAttribute("aria-hidden", "true");
      fireEvent.click(screen.getByRole("button", { name: "高级参数设置" }));
      expect(panel).toHaveAttribute("aria-hidden", "false");

      fireEvent.click(screen.getByRole("button", { name: /^时间范围：整次运行/ }));
      const dialog = await screen.findByRole("dialog", { name: "时间范围" });
      const range = within(dialog);
      fireEvent.change(range.getByLabelText("自定义时长数值"), {
        target: { value: "0" },
      });
      fireEvent.click(range.getByRole("button", { name: "应用" }));
      expect(range.getByRole("alert")).toHaveTextContent("请输入大于 0 的时长。");
      expect(screen.getByRole("button", { name: /^时间范围：整次运行/ })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("shows live tail-bucket progress for an active run and can pause follow", async () => {
    const activeAnalysis: TaskAnalysis = {
      ...analysisFixture,
      observed_at: "2026-11-24T10:02:30Z",
      scope: {
        ...analysisFixture.scope,
        state: "RUNNING",
        finished_at: null,
        last_bucket_at: "2026-11-24T10:02:00Z",
      },
      series: {
        bucket_seconds: 60,
        points: [
          ...analysisFixture.series.points,
          {
            ...analysisFixture.series.points[1],
            start: "2026-11-24T10:02:00Z",
            end: "2026-11-24T10:03:00Z",
            partial: true,
          },
        ],
      },
    };
    const { unmount } = openTaskPage(
      task,
      "/tasks/web-1?view=analysis",
      activeAnalysis,
    );
    try {
      await screen.findByRole("heading", { name: "产出与失败" });
      const progress = screen.getByRole("progressbar", { name: "末桶收集进度" });
      expect(progress).toHaveAttribute("aria-valuenow", "30");
      expect(progress).toHaveAttribute("aria-valuemax", "60");
      expect(progress).toHaveTextContent("30/60");

      fireEvent.click(screen.getByRole("button", { name: "暂停跟随" }));
      expect(
        screen.getAllByRole("button", { name: "继续跟随" }).length,
      ).toBeGreaterThan(0);
      expect(screen.getByText(/已暂停跟随/)).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("explains a legacy run without request telemetry", async () => {
    const legacyAnalysis: TaskAnalysis = {
      ...analysisFixture,
      requests: {
        available: false,
        reason: "legacy",
        truncated: false,
      },
    };
    const { unmount } = openTaskPage(
      finishedTask,
      "/tasks/web-1?view=analysis",
      legacyAnalysis,
    );
    try {
      expect(await screen.findByText("该运行来自旧版本，没有请求记录。")).toBeVisible();
      expect(screen.getByRole("button", { name: /^请求/ })).toHaveAttribute(
        "aria-disabled",
        "true",
      );
    } finally {
      unmount();
    }
  });

  it("maps the retired results view to data detail", async () => {
    const { unmount } = openTaskPage(task, "/tasks/web-1?view=results");
    try {
      expect(await screen.findByRole("tab", { name: /^结果/ })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(
        await screen.findByRole("heading", { name: "CSV 表格预览" }),
      ).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("opens the quality view from a deep link", async () => {
    const { unmount } = openTaskPage(task, "/tasks/web-1?view=quality");
    try {
      expect(await screen.findByRole("tab", { name: /^验收/ })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(await screen.findByRole("heading", { name: "结果验收" })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("offers CSV download and one export package from a finished run", async () => {
    const { unmount } = openTaskPage(finishedTask);
    try {
      expect(await screen.findByRole("button", { name: "下载 CSV" })).toBeVisible();
      const downloadMenu = screen.getByRole("button", { name: "更多下载选项" });
      fireEvent.pointerDown(downloadMenu, { button: 0 });
      expect(
        await screen.findByRole("menuitem", { name: "整包下载（ZIP）" }),
      ).toBeVisible();
      expect(
        screen.getByRole("menuitem", { name: "下载原始采集数据（JSONL）" }),
      ).toBeVisible();
      expect(
        screen.getByRole("menuitem", { name: "下载运行摘要（JSON）" }),
      ).toBeVisible();
      expect(
        screen.getByRole("menuitem", { name: "下载本次运行规则（YAML）" }),
      ).toBeVisible();
      const more = screen.getByRole("button", { name: "更多运行操作" });
      fireEvent.pointerDown(more, { button: 0 });
      expect(screen.queryByRole("menuitem", { name: /导出/ })).not.toBeInTheDocument();
    } finally {
      unmount();
    }
  });

  it("opens the rule drawer in place from the run header", async () => {
    const { unmount } = openTaskPage(workbenchTask);
    try {
      fireEvent.click(await screen.findByRole("button", { name: "规则与修复" }));
      const dialog = await screen.findByRole("dialog", { name: "规则与修复" });
      expect(within(dialog).getByRole("heading", { name: "规则更新" })).toBeVisible();
      expect(screen.getByText("运行详情")).toBeInTheDocument();
    } finally {
      unmount();
    }
  });

  it("shows URL results for discovery tasks in data detail without a product CSV", async () => {
    const { unmount } = openTaskPage(discoveryTask);
    try {
      expect(await screen.findByRole("button", { name: "下载 URL CSV" })).toBeVisible();
      fireEvent.pointerDown(screen.getByRole("button", { name: "更多下载选项" }), {
        button: 0,
      });
      expect(
        await screen.findByRole("menuitem", { name: "整包下载（ZIP）" }),
      ).toBeVisible();
      expect(
        screen.queryByRole("menuitem", { name: /原始采集数据/ }),
      ).not.toBeInTheDocument();
      expect(await screen.findByRole("tab", { name: /^结果/ })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(await screen.findByRole("heading", { name: "运行明细" })).toBeVisible();
      expect(
        screen.queryByRole("heading", { name: "CSV 表格预览" }),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByRole("heading", { name: "已采数据预览" }),
      ).not.toBeInTheDocument();
    } finally {
      unmount();
    }
  });

  it("shows manual run summary and generic records preview", async () => {
    const { unmount } = openTaskPage({
      ...finishedTask,
      task_type: "manual",
      counts: { records: 3, pages: 2, matched: 2, duplicates: 1, conflicts: 0 },
    });
    try {
      const overview = await screen.findByRole("region", { name: "运行概览" });
      expect(within(overview).getByText("通用记录").parentElement).toHaveTextContent(
        "3",
      );
      expect(within(overview).getByText("已扫描页").parentElement).toHaveTextContent(
        "2",
      );
      expect(within(overview).getByText("匹配").parentElement).toHaveTextContent("2");
      expect(
        await screen.findByRole("heading", { name: "通用记录预览" }),
      ).toBeVisible();
      expect(
        screen.queryByRole("heading", { name: "CSV 表格预览" }),
      ).not.toBeInTheDocument();
      fireEvent.pointerDown(screen.getByRole("button", { name: "更多下载选项" }), {
        button: 0,
      });
      expect(
        await screen.findByRole("menuitem", { name: "下载 JSON（通用记录）" }),
      ).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("shows manual record analysis without product yield metrics", async () => {
    const manualTask: TaskSummary = {
      ...finishedTask,
      task_type: "manual",
      counts: { records: 59, pages: 3, matched: 59, duplicates: 0, conflicts: 0 },
    };
    const manualAnalysis: TaskAnalysis = {
      ...analysisFixture,
      scope: { ...analysisFixture.scope, task_type: "manual" },
      summary: {
        ...analysisFixture.summary,
        processed: 59,
        valid: 59,
        excluded: 0,
        failed: 0,
        yield_rate: 1,
        failure_rate: 0,
        average_throughput_per_minute: 1180,
        recent_throughput_per_minute: 1180,
        discovered_urls: 3,
        product_candidates: 59,
        pending_products: 0,
        manual: {
          records: 59,
          pages: 3,
          matched: 59,
          duplicates: 0,
          conflicts: 0,
        },
      },
    };
    const { unmount } = openTaskPage(manualTask, "/tasks/web-1", manualAnalysis);
    try {
      fireEvent.click(await screen.findByRole("tab", { name: "运行分析" }));
      const heading = await screen.findByRole("heading", { name: "通用记录产出" });
      expect(heading).toBeVisible();
      const panel = heading.closest("section")!;
      expect(
        within(panel).getByText("通用记录").closest("div.min-w-0"),
      ).toHaveTextContent("59");
      expect(
        within(panel).getByText("已扫描页").closest("div.min-w-0"),
      ).toHaveTextContent("3");
      expect(screen.queryByText("产出与失败")).not.toBeInTheDocument();
      expect(screen.queryByText("有效率")).not.toBeInTheDocument();
    } finally {
      unmount();
    }
  });

  it("keeps product data detail focused on live data", async () => {
    const { unmount } = openTaskPage(finishedTask);
    try {
      expect(
        await screen.findByRole("heading", { name: "CSV 表格预览" }),
      ).toBeVisible();
      expect(
        screen.queryByRole("heading", { name: "技术明细" }),
      ).not.toBeInTheDocument();
      fireEvent.click(screen.getByRole("tab", { name: /^诊断/ }));
      expect(await screen.findByRole("tab", { name: "请求日志" })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("keeps failed work items reachable from the deep link", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?items=failed");
    try {
      expect(await screen.findByRole("heading", { name: "失败工作项" })).toBeVisible();
      expect(
        screen.queryByRole("heading", { name: "CSV 表格预览" }),
      ).not.toBeInTheDocument();
      expect(screen.getByRole("link", { name: "返回数据明细" })).toHaveAttribute(
        "href",
        "/tasks/web-1?view=data",
      );
    } finally {
      unmount();
    }
  });

  it("opens the request log from the diagnosis sub-tabs", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=requests");
    try {
      expect(await screen.findByRole("tab", { name: /^诊断/ })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(await screen.findByRole("tab", { name: "请求日志" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      expect(await screen.findByRole("heading", { name: "请求日志" })).toBeVisible();
      const table = await screen.findByRole("table", { name: "请求日志" });
      expect(
        within(table).getByRole("link", { name: "https://fixture.test/p/1" }),
      ).toHaveAttribute("href", "https://fixture.test/p/1");
      expect(within(table).getByText("429")).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("keeps empty product results in data detail with the quality tab available", async () => {
    const { unmount } = openTaskPage(emptyTask);
    try {
      expect(
        await screen.findByRole("heading", { name: "CSV 表格预览" }),
      ).toBeVisible();
      expect(await screen.findByText("本次运行没有 CSV 数据。")).toBeVisible();
      fireEvent.click(screen.getByRole("tab", { name: /^验收/ }));
      expect(await screen.findByRole("heading", { name: "结果验收" })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("keeps task list filters on the back link", async () => {
    const { unmount } = openTaskPage(finishedTask, {
      pathname: "/tasks/web-1",
      state: {
        listReturn: {
          href: "/tasks?state=FINISHED&site=fixture.test",
          label: "运行记录",
          scrollTop: 480,
          focusKey: "web-1",
        },
      },
    });
    try {
      const back = await screen.findByRole("link", { name: /返回运行记录/ });
      expect(back).toHaveAttribute("href", "/tasks?state=FINISHED&site=fixture.test");
    } finally {
      unmount();
    }
  });

  it("shows language mismatch marker and evidence", async () => {
    const mismatch: TaskSummary = {
      ...finishedTask,
      outcome: "FAILED",
      stop_reason: "LANGUAGE_MISMATCH",
      stop_detail_code: "language_mismatch",
      stop_detail: "expected language en-GB but page is fr",
      language_check: {
        status: "mismatch",
        expected: "en-GB",
        actual: "fr",
        source: "html_lang",
        suggested_url: "https://fixture.test/en/",
      },
    };
    const { unmount } = openTaskPage(mismatch);
    try {
      expect(await screen.findByText("语言与预期不一致")).toBeVisible();
      expect(screen.getByText(/预期 en-GB · 实际 fr/)).toBeVisible();
      expect(screen.getByText(/可用入口 https:\/\/fixture\.test\/en\//)).toBeVisible();
      expect(screen.getByText(/来源 html_lang/)).toBeVisible();
      expect(screen.queryByText(/HTTP mismatch/)).not.toBeInTheDocument();
      expect(
        screen.getByRole("heading", {
          name: "页面语言与目标不一致，采集已停止",
        }),
      ).toBeVisible();
      expect(screen.getByRole("link", { name: "打开建议入口" })).toHaveAttribute(
        "href",
        "https://fixture.test/en/",
      );
      expect(screen.getByRole("button", { name: /记录语言或市场问题/ })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("opens the feedback form from the next-step deep link", async () => {
    const failed: TaskSummary = {
      ...finishedTask,
      outcome: "FAILED",
      stop_reason: "ACCESS_DENIED",
    };
    const { unmount } = openTaskPage(failed, "/tasks/web-1?view=quality&feedback=new");
    try {
      expect(await screen.findByLabelText("期望结果")).toBeVisible();
      expect(screen.getByRole("button", { name: "提交反馈" })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("starts a new run from the task detail with the current definition", async () => {
    const failed: TaskSummary = {
      ...finishedTask,
      outcome: "FAILED",
      stop_reason: "ACCESS_DENIED",
      counts: { valid_products: 0, failed_products: 3, excluded_products: 0 },
      workbench: {
        node_id: "node-1",
        name: "Fixture task",
        definition: {
          input_url: "https://fixture.test/",
          site_key: "fixture.test",
          task_type: "product",
          collection_mode: "formal",
          rule_id: "fixture-rule",
          rule_version: "2",
          limits: { max_products: 3 },
        },
        active_run: null,
        can_start: true,
        blocked_reason: null,
      },
    };
    const { startNewRun, unmount } = openTaskPage(failed);
    try {
      fireEvent.click(await screen.findByRole("button", { name: "新建运行" }));
      const dialog = await screen.findByRole("dialog");
      expect(await within(dialog).findByText(/fixture-rule@2/)).toBeVisible();
      const confirm = within(dialog).getByRole("button", { name: "新建运行" });
      await waitFor(() => expect(confirm).toBeEnabled());
      fireEvent.click(confirm);
      await waitFor(() => expect(startNewRun).toHaveBeenCalledTimes(1));
    } finally {
      unmount();
    }
  });

  it("shows access stop code and request evidence", async () => {
    const blocked: TaskSummary = {
      ...finishedTask,
      outcome: "FAILED",
      stop_reason: "ACCESS_DENIED",
      stop_detail_code: "http_403",
      stop_detail: "HTTP 403 for https://fixture.test/p1.html",
      stop_evidence: {
        engine: "browser",
        status: 403,
        attempts: 2,
        retry_after: 60,
      },
    };
    const { unmount } = openTaskPage(blocked);
    try {
      expect(await screen.findByText("访问被拒绝（403）")).toBeVisible();
      expect(
        screen.getByText(/引擎 browser · HTTP 403 · 尝试 2 · Retry-After 60s/),
      ).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("moves between primary and diagnosis tabs with arrow keys", async () => {
    const { unmount } = openTaskPage();
    try {
      const result = await screen.findByRole("tab", { name: /^结果/ });
      fireEvent.keyDown(result, { key: "ArrowRight" });
      const quality = await screen.findByRole("tab", { name: /^验收/ });
      expect(quality).toHaveAttribute("aria-selected", "true");

      fireEvent.keyDown(quality, { key: "ArrowRight" });
      const analysis = await screen.findByRole("tab", { name: "运行分析" });
      expect(analysis).toHaveAttribute("aria-selected", "true");

      fireEvent.keyDown(analysis, { key: "ArrowRight" });
      expect(await screen.findByRole("tab", { name: /^诊断/ })).toHaveAttribute(
        "aria-selected",
        "true",
      );
      const requests = await screen.findByRole("tab", { name: "请求日志" });
      expect(requests).toHaveAttribute("aria-selected", "true");

      fireEvent.keyDown(requests, { key: "ArrowRight" });
      expect(await screen.findByRole("tab", { name: "技术明细" })).toHaveAttribute(
        "aria-selected",
        "true",
      );
    } finally {
      unmount();
    }
  });

  it("switches between analysis overview and discovery path", async () => {
    const { unmount } = openTaskPage(finishedTask, "/tasks/web-1?view=analysis");
    try {
      expect(await screen.findByRole("heading", { name: "产出与失败" })).toBeVisible();

      fireEvent.click(screen.getByRole("tab", { name: "采集路径" }));
      expect(await screen.findByRole("heading", { name: "采集路径" })).toBeVisible();
      expect(
        screen.queryByRole("heading", { name: "产出与失败" }),
      ).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole("tab", { name: "分析概览" }));
      expect(await screen.findByRole("heading", { name: "产出与失败" })).toBeVisible();
    } finally {
      unmount();
    }
  });

  it("keeps next-step actions out of the page header", async () => {
    const partial: TaskSummary = {
      ...finishedTask,
      outcome: "PARTIAL",
      stop_reason: "MAX_PRODUCTS",
      counts: { valid_products: 14, failed_products: 6, excluded_products: 0 },
    };
    const { unmount } = openTaskPage(partial);
    try {
      expect(await screen.findByRole("tab", { name: /^结果\s*14$/ })).toBeVisible();
      expect(
        screen.queryByRole("tab", { name: /^结果\s*20$/ }),
      ).not.toBeInTheDocument();
      expect(await screen.findByRole("link", { name: "查看失败项" })).toBeVisible();
      expect(screen.getAllByRole("link", { name: "查看失败项" })).toHaveLength(1);
      expect(
        screen.queryByRole("link", { name: "续采此运行" }),
      ).not.toBeInTheDocument();
    } finally {
      unmount();
    }
  });

  it("shows the build source in technical detail instead of a header strip", async () => {
    const { unmount } = openTaskPage(
      finishedWorkbenchTask,
      "/tasks/web-1?view=detail",
      analysisFixture,
      { builds: [finishedBuild] },
    );
    try {
      expect(await screen.findByRole("heading", { name: "技术明细" })).toBeVisible();
      expect(screen.queryByText("构建 Agent 活动")).not.toBeInTheDocument();
      expect(await screen.findByRole("link", { name: "build-1" })).toHaveAttribute(
        "href",
        "/builds/build-1?view=logs",
      );
    } finally {
      unmount();
    }
  });

  it("shows cleanup markers and the cleanup entry", async () => {
    const { unmount } = openTaskPage({
      ...finishedTask,
      cleanup: {
        details_cleared_at: "2026-11-29T10:00:00Z",
        results_cleared_at: "2026-11-29T10:00:00Z",
        cleared_components: {
          "process.products": "2026-11-29T10:00:00Z",
          "results.csv": "2026-11-29T10:00:00Z",
        },
      },
    });
    try {
      expect(await screen.findByText(/上方统计为清理前结果/)).toBeVisible();
      expect(screen.getByText("（历史）")).toBeVisible();
      const resultTab = screen.getByRole("tab", { name: /^结果/ });
      expect(resultTab).toHaveTextContent("已清理");
      expect(resultTab).not.toHaveTextContent("20");
      expect(
        await screen.findByText(
          "采集结果已清理，CSV 和明细文件已移除；运行摘要仍保留。",
        ),
      ).toBeVisible();
      fireEvent.click(screen.getByText(/其他提示/));
      expect(await screen.findByText(/过程数据已清理/)).toBeVisible();
      expect(screen.getByRole("button", { name: "下载运行摘要" })).toBeVisible();
      fireEvent.pointerDown(screen.getByRole("button", { name: "更多运行操作" }), {
        button: 0,
      });
      expect(await screen.findByRole("menuitem", { name: /清理数据/ })).toBeVisible();
    } finally {
      unmount();
    }
  });
});
