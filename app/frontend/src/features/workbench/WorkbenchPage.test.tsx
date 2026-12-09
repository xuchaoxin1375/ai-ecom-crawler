import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type {
  RuleCatalog,
  SystemInfo,
  TaskSummary,
  WorkbenchNode,
  WorkbenchRecentPage,
  WorkbenchRunConfig,
  WorkbenchStartPreview,
  WorkbenchStatePayload,
  WorkbenchTreePayload,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { PreviewSettingsContext } from "../../lib/previewSettings";
import { WorkbenchPage } from "./WorkbenchPage";
import { setWorkbenchTreeCollapsed } from "./workbenchTreeState";

const date = "2026-11-27T10:00:00Z";

const task: TaskSummary = {
  task_id: "web-1",
  task_type: "product",
  plan_id: "fixture-local",
  plan_version: "2026.11.21-1",
  site_key: "fixture.example",
  domain_key: "fixture.example",
  market: "GB",
  state: "RUNNING",
  outcome: null,
  stop_reason: null,
  counts: {
    processed_products: 12,
    product_candidates: 30,
    valid_products: 10,
    failed_products: 2,
  },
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
};

const definition = {
  input_url: "https://fixture.example/",
  domain: "fixture.example",
  site_key: "fixture.example",
  country: "GB",
  language: "en-GB",
  market: "GB",
  category: "toy",
  task_type: "product",
  collection_mode: "formal",
  rule_id: "fixture-local",
  rule_version: "2026.11.21-1",
  limits: {},
  proxy: null,
  note: null,
};

const nodes: WorkbenchNode[] = [
  {
    node_id: "g-1",
    node_type: "group",
    parent_id: null,
    name: "英国",
    sort_order: 0,
    created_at: date,
    updated_at: date,
    task_count: 1,
    running_count: 1,
  },
  {
    node_id: "n-1",
    node_type: "task",
    parent_id: "g-1",
    name: "fixture.example",
    sort_order: 0,
    created_at: date,
    updated_at: date,
    definition,
    current_run: null,
    path: "英国",
  },
];

const tree: WorkbenchTreePayload = { nodes };

function startPreview(
  overrides: Partial<WorkbenchStartPreview> = {},
): WorkbenchStartPreview {
  return {
    node_id: "n-1",
    name: "fixture.example",
    kind: "production",
    definition,
    rule: {
      task_version: "2026.11.21-1",
      current_version: "2026.11.21-1",
      active_version: "2026.11.21-1",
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
      max_products: 20,
      max_seconds: 180,
      max_attempts: 2,
    },
    limits_source: {
      max_urls: "default",
      max_products: "default",
      max_seconds: "default",
    },
    scope: {
      entry_url: definition.input_url,
      target_entry: definition.input_url,
      max_urls: 100,
      max_products: 20,
      max_seconds: 180,
    },
    warnings: [],
    blockers: [],
    can_start: true,
    requires_confirmation: false,
    acknowledge: { stale_rule: false, unlimited_limits: false },
    onboarding: null,
    ...overrides,
  };
}
const recent: WorkbenchRecentPage = {
  total: 1,
  counts: { recent: 1, running: 1, queued: 0, removed: 0 },
  items: [
    {
      ...task,
      node_id: "n-1",
      path: "英国",
      definition_name: "fixture.example",
      definition,
      dismissed: false,
      can_dismiss: false,
      requests: {
        available: true,
        total: 345,
        recent_per_minute: 22.5,
        last_request_at: date,
        window_seconds: 60,
      },
    },
  ],
};
const runConfig: WorkbenchRunConfig = {
  task_id: "web-1",
  task_type: "product",
  collection_mode: "formal",
  state: "RUNNING",
  outcome: null,
  stop_reason: null,
  stop_detail: null,
  counts: {
    processed_products: 12,
    product_candidates: 30,
    pending_products: 18,
    valid_products: 10,
    failed_products: 2,
  },
  limits: {
    max_urls: null,
    max_products: 10000,
    max_seconds: 3600,
    max_attempts: 2,
    max_navigation: 100,
    max_sitemaps: null,
    concurrency: 1,
    per_domain_rps: null,
    delay_ms: 0,
  },
  proxy: null,
  definition: {
    node_id: "n-1",
    name: "fixture.example",
    collection_mode: "formal",
    limits: {},
  },
  rule_limits: { max_navigation: 100, max_sitemaps: 4 },
  site_rate_policy: { concurrency: 4, per_domain_rps: 4 },
  rate_defaults: { concurrency: 1, per_domain_rps: 1, delay_ms: 0 },
  can_continue: false,
  continue_hint: null,
  reset_discovery: false,
  pending_products: 18,
  pending_navigation: 0,
  discovery_truncated: false,
};

function systemInfo(readOnly = false): SystemInfo {
  return {
    status: "ok",
    version: "0.1.0",
    started_at: date,
    uptime_seconds: 3600,
    server: {
      host: "127.0.0.1",
      port: 8877,
      lan_capable: false,
      lan_enabled: false,
      auth_required: false,
      token_configured: false,
      token_updated_at: null,
      dev_no_auth_setting: false,
      dev_no_auth_active: false,
      dev_no_auth_forced: false,
      session_ttl_seconds: 30 * 24 * 60 * 60,
      allowed_hosts: [],
      urls: ["http://127.0.0.1:8877/workbench"],
    },
    runtime: {
      worker: "external",
      max_tasks: null,
      max_browser_tasks: null,
      per_domain_rps: null,
      collection_slots: null,
      max_builds: null,
      build_slots: null,
      read_only: readOnly,
      builds_available: false,
      builds_disabled: false,
      rules_configured: true,
      python: "3.13.13",
      platform: "Windows-11",
      threads: 5,
    },
    work: {
      tasks_total: 1,
      tasks_active: 1,
      tasks_queued: 0,
      tasks_paused: 0,
      tasks_by_state: { RUNNING: 1 },
      builds_active: 0,
      builds_queued: 0,
    },
    resources: {
      available: true,
      cpu_percent: 18.4,
      cpu_count: 8,
      cpu_window_ms: 15_000,
      memory_used_bytes: 8 * 1024 * 1024 * 1024,
      memory_total_bytes: 16 * 1024 * 1024 * 1024,
      memory_percent: 50,
      process_rss_bytes: 256 * 1024 * 1024,
      sampled_at: date,
    },
    storage: {
      db_bytes: 1024 * 1024,
      disk_total_bytes: 500 * 1024 * 1024 * 1024,
      disk_used_bytes: 200 * 1024 * 1024 * 1024,
      disk_free_bytes: 300 * 1024 * 1024 * 1024,
      disk_path: "C:/out",
    },
    paths: {
      db: "~/tasks.db",
      out_root: "~/out",
      rules_dir: "~/rules",
      log_dir: "~/logs",
    },
    logs: {
      dir: "~/logs",
      app: "~/logs/app.log",
      access: "~/logs/access.log",
      startup: "~/logs/startup.ndjson",
      file_logging: true,
    },
  };
}

const rules: RuleCatalog = {
  configured: true,
  items: [
    {
      path: "fixture.yaml",
      rule_id: "fixture-local",
      rule_version: "2026.11.21-1",
      sha256: "abc",
      task_types: ["product"],
      site: "Fixture",
      domains: ["fixture.example"],
      status: "verified",
      market: "GB",
      locale: "en-GB",
      currency: "GBP",
      valid: true,
      errors: [],
    },
  ],
};

const productItem = {
  item_id: "item-1",
  item_type: "product",
  url: "https://fixture.example/p/1",
  state: "DONE",
  occurred_at: date,
  attempts: 1,
  failure_class: null,
  result: {
    product_preview: {
      name: "Fixture product",
      price_amount: 12.5,
      price_currency: "GBP",
      brand: "Fixture",
      category: "toy",
      primary_image_url: "https://images.example.test/fixture.jpg",
      description_html: "<p>Soft cotton fabric for the fixture preview.</p>",
      description_status: "complete",
      attributes: "Taille#S|M",
    },
  },
};

const pendingItem = {
  ...productItem,
  item_id: "item-pending",
  state: "PENDING",
  result: {},
};

beforeEach(() => {
  setWorkbenchTreeCollapsed(false);
  vi.stubGlobal(
    "EventSource",
    class {
      addEventListener() {}
      close() {}
    },
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

it("selects tasks in the tree for batch actions", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "选择任务" }));
  const checkbox = await screen.findByRole("checkbox", {
    name: "选择任务 fixture.example",
  });
  fireEvent.click(checkbox);
  expect(screen.getByText(/已选/)).toHaveTextContent("1");
  expect(screen.getByRole("button", { name: "清理数据…" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "退出选择模式" })).toBeInTheDocument();
});

it("promotes selected tasks to formal collection without starting a run", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "选择任务" }));
  fireEvent.click(
    await screen.findByRole("checkbox", { name: "选择任务 fixture.example" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "转为正式采集" }));

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks/n-1") && init?.method === "PATCH",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      collection_mode: "formal",
      limits: {
        max_urls: null,
        max_products: null,
        max_seconds: null,
      },
    });
  });
  expect(
    fetchMock.mock.calls.some(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks/n-1/start") &&
        init?.method === "POST",
    ),
  ).toBe(false);
});

it("warns that an active trial run keeps its mode when promoting to formal", async () => {
  const treeWithTrial: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        definition: { ...definition, collection_mode: "sample" },
        run_count: 1,
        running_count: 1,
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: task.counts,
          started_at: date,
          updated_at: date,
          collection_mode: "sample",
          can_continue: false,
        },
      },
    ],
  };
  stubFetch(false, recent, treeWithTrial);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "选择任务" }));
  fireEvent.click(
    await screen.findByRole("checkbox", { name: "选择任务 fixture.example" }),
  );

  expect(await screen.findByText(/当前运行仍按试采完成/)).toBeVisible();
});

it("warns in the task editor when switching an active trial run to formal", async () => {
  const treeWithTrial: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        definition: { ...definition, collection_mode: "sample" },
        run_count: 1,
        running_count: 1,
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: task.counts,
          started_at: date,
          updated_at: date,
          collection_mode: "sample",
          can_continue: false,
        },
      },
    ],
  };
  stubFetch(false, recent, treeWithTrial);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  fireEvent.change(await screen.findByLabelText("采集模式"), {
    target: { value: "formal" },
  });

  expect(await screen.findByText(/当前试采运行仍按试采完成/)).toBeVisible();
});

it("shows build status for a task that already has a rule", async () => {
  const treeWithBuild: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? {
            ...node,
            build: {
              build_id: "build-repair",
              state: "FINISHED",
              outcome: "failed",
            },
          }
        : node,
    ),
  };
  stubFetch(false, recent, treeWithBuild);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText("构建失败")).toBeVisible();
  expect(
    screen.getByRole("link", { name: "查看「fixture.example」的构建" }),
  ).toBeVisible();
});

it("does not mark an already active successful build as pending", async () => {
  const treeWithBuild: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? {
            ...node,
            active_rule_version: "2026.11.21-1",
            build: {
              build_id: "build-active",
              state: "FINISHED",
              outcome: "succeeded",
              rule_version: "2026.11.21-1",
            },
          }
        : node,
    ),
  };
  stubFetch(false, recent, treeWithBuild);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText("未开始")).toBeVisible();
  expect(screen.queryByText("待激活")).not.toBeInTheDocument();
});

it("offers batch cleanup from the recent runs selection bar", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("checkbox", { name: "选择运行 web-1" }));
  expect(screen.getByRole("button", { name: "清理所选…" })).toBeEnabled();
});

it("uses the live snapshot when the old tree arrives after it", async () => {
  const running = {
    task_id: "web-1",
    state: "RUNNING",
    outcome: null,
    stop_reason: null,
    counts: { processed_products: 1, product_candidates: 2 },
    started_at: date,
    updated_at: date,
  };
  const oldTree = {
    nodes: tree.nodes.map((node) =>
      node.node_id === "n-1" ? { ...node, current_run: running } : node,
    ),
  };
  let releaseTree!: (response: Response) => void;
  const firstTree = new Promise<Response>((resolve) => {
    releaseTree = resolve;
  });
  const readState = vi.fn(() =>
    Response.json({
      revision: `${date}:1`,
      nodes: [
        {
          node_id: "n-1",
          parent_id: "g-1",
          current_run: { ...running, state: "FINISHED", outcome: "COMPLETED" },
          latest_sample_run: null,
          build: null,
        },
      ],
    }),
  );
  const fetchMock = stubFetch();
  const fallback = fetchMock.getMockImplementation()!;
  let treeReads = 0;
  fetchMock.mockImplementation(async (input, init) => {
    const url = String(input);
    if (url === "/api/workbench/state") return readState();
    if (url === "/api/workbench/tree") {
      treeReads += 1;
      return treeReads === 1 ? firstTree : Response.json(oldTree);
    }
    return fallback(input, init);
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  await waitFor(() => expect(readState).toHaveBeenCalled());
  releaseTree(Response.json(oldTree));
  const panel = await screen.findByLabelText("任务目录");
  expect(await within(panel).findByText("完成")).toBeVisible();
  await waitFor(() => expect(treeReads).toBe(2));
  expect(within(panel).getByText("完成")).toBeVisible();
});

it("requests progress only for runs in open or searched branches", async () => {
  const active = {
    task_id: "web-1",
    state: "RUNNING",
    outcome: null,
    stop_reason: null,
    counts: { processed_products: 1, product_candidates: 10 },
    started_at: date,
    updated_at: date,
  };
  const withProgress = {
    progress_sampled_at_ms: 10,
    nodes: [
      nodes[0],
      { ...nodes[1], current_run: active },
      {
        ...nodes[1],
        node_id: "n-2",
        parent_id: null,
        name: "root task",
        definition: { ...definition, domain: "other.example" },
        current_run: { ...active, task_id: "web-2" },
      },
    ],
  };
  const fetchMock = stubFetch(false, recent, withProgress);
  const fallback = fetchMock.getMockImplementation()!;
  const requests: string[][] = [];
  fetchMock.mockImplementation(async (input, init) => {
    const url = new URL(String(input), "http://localhost");
    if (url.pathname !== "/api/workbench/progress") return fallback(input, init);
    const ids = url.searchParams.getAll("task_id");
    requests.push(ids);
    return Response.json({
      sampled_at_ms: 20,
      items: ids.map((task_id) => ({
        task_id,
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 4, product_candidates: 10 },
      })),
    });
  });
  renderPage("/workbench", "/workbench", <WorkbenchPage />);

  const panel = await screen.findByLabelText("任务目录");
  await waitFor(() => expect(requests.at(-1)).toEqual(["web-1", "web-2"]));
  expect((await within(panel).findAllByText("4 / 10")).length).toBeGreaterThan(0);
  fireEvent.click(within(panel).getByRole("button", { name: "收起目录" }));
  await waitFor(() => expect(requests.at(-1)).toEqual(["web-2"]));
  expect(within(panel).getByTitle("1 个任务运行中")).toBeVisible();

  fireEvent.change(within(panel).getByRole("searchbox", { name: "搜索任务树" }), {
    target: { value: "fixture" },
  });
  await waitFor(() => expect(requests.at(-1)).toEqual(["web-1"]));
  expect(await within(panel).findByText("fixture.example")).toBeVisible();
});

function stubFetch(
  systemReadOnly = false,
  recentPage: WorkbenchRecentPage = recent,
  treePage: WorkbenchTreePayload = tree,
  doneItems: Array<typeof productItem> = [productItem],
  previewOverrides: Partial<WorkbenchStartPreview> = {},
  statePage: WorkbenchStatePayload = { revision: `${date}:0`, nodes: [] },
) {
  let createdGroupCount = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const path = url.split("?")[0];
    if (path === "/api/workbench/tree") return Response.json(treePage);
    if (path === "/api/workbench/state") return Response.json(statePage);
    if (path === "/api/workbench/progress") {
      return Response.json({ sampled_at_ms: 0, items: [] });
    }
    if (path === "/api/rules") return Response.json(rules);
    if (path === "/api/system") {
      return Response.json(systemInfo(systemReadOnly));
    }
    if (path === "/api/workbench/recent") return Response.json(recentPage);
    if (path === "/api/workbench/runs/web-1/config") {
      return Response.json(runConfig);
    }
    if (/^\/api\/tasks\/[^/]+\/events\/history$/.test(path)) {
      return Response.json({
        items: [{ ts: date, event: "task_started", url: "https://fixture.example/" }],
        total: 1,
      });
    }
    if (path === "/api/tasks/web-1/items") {
      const params = new URL(url, "http://localhost").searchParams;
      if (params.get("state") !== "DONE") {
        return Response.json({ total: 1, items: [pendingItem] });
      }
      const limit = Number(params.get("limit") ?? 50);
      const offset = Number(params.get("offset") ?? 0);
      return Response.json({
        total: doneItems.length,
        items: doneItems.slice(offset, offset + limit),
      });
    }
    if (
      path === "/api/workbench/defaults/attach-unassigned" &&
      init?.method === "POST"
    ) {
      return Response.json({
        default_group: {
          node_id: "g-default",
          name: "Default",
          created: true,
        },
        processed: 1,
        attached: [
          {
            task_id: "web-1",
            node_id: "n-default",
            created: true,
            attached: true,
            site_key: "fixture.example",
          },
        ],
        skipped: [],
      });
    }
    if (path === "/api/workbench/groups" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as {
        name: string;
        parent_id?: string | null;
      };
      createdGroupCount += 1;
      return Response.json({
        node: {
          node_id: `g-created-${createdGroupCount}`,
          node_type: "group",
          parent_id: body.parent_id ?? null,
          name: body.name,
          sort_order: 0,
          created_at: date,
          updated_at: date,
        },
      });
    }
    if (path === "/api/workbench/tasks" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as {
        name?: string | null;
        parent_id?: string | null;
      };
      return Response.json({
        node: {
          node_id: "n-created",
          node_type: "task",
          parent_id: body.parent_id ?? null,
          name: body.name ?? "fixture.example",
          sort_order: 0,
          created_at: date,
          updated_at: date,
        },
        definition: { ...definition, ...body },
      });
    }
    if (path === "/api/workbench/tasks/n-1" && init?.method === "PATCH") {
      return Response.json({
        definition: { ...definition, market: "FR", category: "textile" },
      });
    }
    if (path === "/api/workbench/runs/web-1/attach" && init?.method === "POST") {
      return Response.json({
        task_id: "web-1",
        node_id: "n-attached",
        created: true,
        attached: true,
      });
    }
    if (path === "/api/workbench/nodes/g-1/cleanup-preview") {
      return Response.json({
        node_id: "g-1",
        name: "英国",
        node_ids: ["n-1"],
        task_count: 1,
        task_ids: ["web-1"],
        runs: [
          {
            task_id: "web-1",
            node_id: "n-1",
            node_name: "fixture.example",
            plan_id: "fixture",
            plan_version: "2026.11.29-1",
            state: "RUNNING",
            outcome: null,
            archived: false,
            counts: {},
            created_at: date,
            started_at: date,
            finished_at: null,
            details_cleared_at: null,
            results_cleared_at: null,
            feedback_count: 0,
            can_continue: false,
            bytes: 100,
            files: 1,
          },
        ],
        run_count: 1,
        active_count: 1,
        feedback_ids: [],
        feedback_count: 0,
        blockers: ["目录下仍有未结束运行，请先取消或等待结束: web-1"],
        bytes: 100,
        files: 1,
        target_type: "group",
        levels: [],
      });
    }
    if (path === "/api/workbench/tasks/n-1/start-preview") {
      return Response.json(startPreview(previewOverrides));
    }
    if (path === "/api/workbench/tasks/n-1/start" && init?.method === "POST") {
      return Response.json({ created: true, node_id: "n-1", task });
    }
    if (path === "/api/workbench/tasks/n-1/export") {
      return Response.json(
        {
          error: {
            code: "TASK_EXPORT_NOT_READY",
            message: "task has no exportable production run",
            details: { node_id: "n-1" },
          },
        },
        { status: 409 },
      );
    }
    if (path === "/api/tasks/web-1/pause" && init?.method === "POST") {
      return Response.json({ accepted: true });
    }
    if (path === "/api/tasks/web-1/resume" && init?.method === "POST") {
      return Response.json({ accepted: true });
    }
    throw new Error(`Unexpected request: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

it("renders the task tree, recent run and structured events", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  expect(await within(treePanel).findByText("fixture.example")).toBeInTheDocument();
  const recentSection = screen.getByLabelText("最近运行");
  fireEvent.click(within(recentSection).getByText(/web-1/));
  expect((await screen.findAllByText("task_started")).length).toBeGreaterThan(0);
  expect(screen.getByRole("button", { name: "暂停 web-1" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /更多 web-1 操作/ })).toBeInTheDocument();
});

it("auto-selects the first unfinished run including paused, skipping finished runs", async () => {
  const finished = {
    ...recent.items[0],
    task_id: "web-2",
    definition_name: "done.example",
    state: "FINISHED",
    outcome: "COMPLETED",
  };
  const paused = {
    ...recent.items[0],
    task_id: "web-1",
    state: "PAUSED",
    outcome: null,
  };
  stubFetch(false, { ...recent, total: 2, items: [finished, paused] });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect((await screen.findAllByText("task_started")).length).toBeGreaterThan(0);
  expect(screen.queryByText("未选择运行")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
  expect(within(summary).getByText("web-1")).toBeInTheDocument();
  expect(
    within(summary).getByRole("button", { name: "导出任务结果" }),
  ).toBeInTheDocument();
});

it("leaves the bottom panel unselected when every run has finished and there are several", async () => {
  const finished = (taskId: string) => ({
    ...recent.items[0],
    task_id: taskId,
    state: "FINISHED",
    outcome: "COMPLETED",
  });
  stubFetch(false, {
    ...recent,
    total: 2,
    items: [finished("web-2"), finished("web-3")],
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(
    await screen.findByText("从左侧或最近运行选择一条运行，查看运行日志。"),
  ).toBeInTheDocument();
  expect(screen.getByText("未选择运行")).toBeInTheDocument();
});

it("auto-selects the sole run when it is the only item even though it finished", async () => {
  const finished = {
    ...recent.items[0],
    state: "FINISHED",
    outcome: "COMPLETED",
  };
  stubFetch(false, { ...recent, items: [finished] });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect((await screen.findAllByText("task_started")).length).toBeGreaterThan(0);
  expect(screen.queryByText("未选择运行")).not.toBeInTheDocument();
});

it("keeps an explicit task url selection instead of auto-selecting", async () => {
  const finished = {
    ...recent.items[0],
    task_id: "web-2",
    definition_name: "done.example",
    state: "FINISHED",
    outcome: "COMPLETED",
  };
  stubFetch(false, { ...recent, total: 2, items: [recent.items[0], finished] });
  renderPage(
    "/workbench",
    { pathname: "/workbench", search: "?task=web-2" },
    <WorkbenchPage />,
  );

  await screen.findByLabelText("最近运行");
  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
  await waitFor(() => expect(within(summary).getByText("web-2")).toBeInTheDocument());
  expect(within(summary).queryByText("web-1")).not.toBeInTheDocument();
});

it("does not bounce back after manually selecting a tree task without a run", async () => {
  stubFetch();
  const { container } = renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
  );

  expect((await screen.findAllByText("task_started")).length).toBeGreaterThan(0);
  const treeSelect = container.querySelector(
    '[data-tree-node-id="n-1"] [data-tree-select]',
  );
  expect(treeSelect).toBeTruthy();
  fireEvent.click(treeSelect!);

  expect(
    await screen.findByText("从左侧或最近运行选择一条运行，查看运行日志。"),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  expect(within(dialog).getByLabelText("目标目录")).toHaveValue("g-1");
});

it("shows request totals and live speed in the recent run list", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  expect(row).toHaveTextContent("345");
  expect(row).toHaveTextContent("22.5/分");
});

it("colours the recent run progress bar by status", async () => {
  const paused = {
    ...recent.items[0],
    task_id: "web-2",
    node_id: null,
    state: "PAUSED",
    outcome: null,
    stop_reason: null,
  };
  const page: WorkbenchRecentPage = {
    ...recent,
    total: 2,
    counts: { ...recent.counts, recent: 2 },
    items: [recent.items[0], paused],
  };
  stubFetch(false, page);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const barTone = (row: HTMLElement) =>
    within(row).getByText("12 / 30").parentElement?.querySelector("span > span")
      ?.className;

  const runningRow = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  const pausedRow = await screen.findByRole("row", { name: "运行 web-2，已暂停" });
  expect(barTone(runningRow)).toContain("bg-info");
  expect(barTone(pausedRow)).toContain("bg-warning");
});

it("shows the task proxy in the recent run list without credentials", async () => {
  const proxied: WorkbenchRecentPage = {
    ...recent,
    items: [
      {
        ...recent.items[0],
        definition: {
          ...definition,
          proxy: "http://user:secret@127.0.0.1:17397",
        },
      },
    ],
  };
  stubFetch(false, proxied);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  expect(row).toHaveTextContent("http://***@127.0.0.1:17397");
  expect(row).not.toHaveTextContent("secret");
});

it("shows grouped request count, speed and egress in the run summary", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  fireEvent.click(within(row).getByText(/web-1/));
  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));

  const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
  expect(within(summary).getByRole("heading", { name: "运行" })).toBeInTheDocument();
  expect(
    within(summary).getByRole("heading", { name: "采集结果" }),
  ).toBeInTheDocument();
  expect(
    within(summary).getByRole("heading", { name: "请求与出口" }),
  ).toBeInTheDocument();
  expect(within(summary).getByText("345")).toBeInTheDocument();
  expect(within(summary).getByText("次")).toBeInTheDocument();
  expect(within(summary).getByText("22.5")).toBeInTheDocument();
  expect(within(summary).getByText("请求/分钟")).toBeInTheDocument();
  expect(within(summary).getByText("直连")).toBeInTheDocument();
});

it("shows task mode and run count in the row hint without tree run subrows", async () => {
  const treeWithRuns: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1" ? { ...node, run_count: 2, running_count: 1 } : node,
    ),
  };
  stubFetch(false, recent, treeWithRuns);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  expect(await within(treePanel).findByText("fixture.example")).toBeInTheDocument();
  const rowLabel = within(treePanel).getByText("fixture.example");
  expect(rowLabel.closest("button")).toHaveAttribute(
    "title",
    expect.stringContaining("正式 · 2 次运行"),
  );
  expect(
    within(treePanel).queryByRole("button", {
      name: /展开 fixture.example 的运行/,
    }),
  ).not.toBeInTheDocument();
  expect(
    within(treePanel).queryByRole("button", {
      name: /收起 fixture.example 的运行/,
    }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("group", { name: "fixture.example 的运行" }),
  ).not.toBeInTheDocument();
});

it("opens the task detail page when a recent run is double-clicked", async () => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  fireEvent.doubleClick(within(row).getByText(/web-1/));

  expect(await screen.findByText("运行详情页")).toBeInTheDocument();
});

it("sorts recent runs from the table header and updates the sort badge", async () => {
  const second = {
    ...recent.items[0],
    task_id: "web-2",
    node_id: null,
    definition_name: "Alpha atelier",
    site_key: "alpha.example",
    path: "法国",
    started_at: "2026-01-01T00:00:00Z",
  };
  const page: WorkbenchRecentPage = {
    ...recent,
    total: 2,
    counts: { ...recent.counts, recent: 2 },
    items: [recent.items[0], second],
  };
  stubFetch(false, page);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const table = await screen.findByRole("table", { name: "最近运行列表" });
  const dataRows = () => within(table).getAllByRole("row").slice(1);
  await waitFor(() => expect(dataRows()[0]).toHaveTextContent("fixture.example"));

  fireEvent.click(within(table).getByRole("button", { name: "按「任务」排序" }));

  expect(dataRows()[0]).toHaveTextContent("Alpha atelier");
  expect(dataRows()[1]).toHaveTextContent("fixture.example");
  expect(screen.getByText("任务 ↑")).toBeInTheDocument();
});

it("switches recent runs to the field view with separate single-line columns", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "字段" }));

  const table = await screen.findByRole("table", { name: "最近运行列表" });
  expect(
    within(table).getByRole("button", { name: "按「模式」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「目录」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「运行」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「已处理」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「候选」排序" }),
  ).toBeInTheDocument();
  expect(
    screen.getByTitle("字段视图：单行、按字段拆列；左右滚动查看更多字段"),
  ).toBeInTheDocument();

  const row = within(table).getAllByRole("row")[1];
  expect(row).toHaveTextContent("产品 · 正式");
  expect(row).toHaveTextContent("英国");
  expect(row).toHaveTextContent("web-1");
  expect(row).toHaveTextContent("12");
  expect(row).toHaveTextContent("30");
  expect(row).toHaveTextContent("10");
  expect(row).toHaveTextContent("2");
  expect(window.localStorage.getItem("ecom.table.workbench-recent.view.v1")).toBe(
    "fields",
  );

  fireEvent.click(screen.getByRole("button", { name: "标准" }));
  expect(
    screen.queryByRole("button", { name: "按「模式」排序" }),
  ).not.toBeInTheDocument();
});

it("selects recent runs and switches the bottom pane tabs", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const checkbox = await screen.findByRole("checkbox", {
    name: "选择运行 web-1",
  });
  fireEvent.click(checkbox);
  expect(screen.getByText(/已选/)).toHaveTextContent("已选 1 个运行");
  expect(screen.getByRole("button", { name: "从最近隐藏" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "暂停所选" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "清除选择" }));
  expect(screen.queryByText(/已选/)).not.toBeInTheDocument();
  fireEvent.click(within(screen.getByLabelText("最近运行")).getByText(/web-1/));

  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  expect(screen.getByText("规则")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "文件与导出" }));
  expect(screen.getByRole("link", { name: /下载当前运行导出包/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "运行配置" }));
  const budgetToggle = await screen.findByRole("checkbox", {
    name: "启用有限预算",
  });
  expect(budgetToggle).not.toBeChecked();
  fireEvent.click(budgetToggle);
  expect(await screen.findByLabelText("最大商品数")).toHaveValue(10000);
  expect(screen.getByText(/待采/)).toHaveTextContent("待采 18");
});

it("opens run config from the recent run menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const more = await screen.findByRole("button", { name: /更多 web-1 操作/ });
  fireEvent.pointerDown(more, { button: 0, ctrlKey: false });
  fireEvent.click(await screen.findByRole("menuitem", { name: "运行配置" }));
  expect(screen.getByRole("tab", { name: "运行配置" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  const budgetToggle = await screen.findByRole("checkbox", {
    name: "启用有限预算",
  });
  expect(budgetToggle).not.toBeChecked();
  fireEvent.click(budgetToggle);
  expect(await screen.findByLabelText("最大商品数")).toHaveValue(10000);
});

it("clears workbench search inputs from the inline button", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treeSearch = await screen.findByRole("searchbox", {
    name: "搜索任务树",
  });
  fireEvent.change(treeSearch, { target: { value: "fixture" } });
  fireEvent.click(await screen.findByRole("button", { name: "清除任务树搜索" }));
  expect(treeSearch).toHaveValue("");
  expect(treeSearch).toHaveFocus();

  const recentSearch = screen.getByRole("searchbox", {
    name: "搜索最近运行",
  });
  fireEvent.change(recentSearch, { target: { value: "web" } });
  fireEvent.click(await screen.findByRole("button", { name: "清除最近运行搜索" }));
  expect(recentSearch).toHaveValue("");
  expect(recentSearch).toHaveFocus();
});

it("resizes and collapses the workbench panels", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  const treeSplitter = screen.getByRole("separator", {
    name: "调整任务目录宽度",
  });
  expect(treeSplitter).toHaveAttribute("aria-valuenow", "320");
  fireEvent.keyDown(treeSplitter, { key: "ArrowRight" });
  expect(treeSplitter).toHaveAttribute("aria-valuenow", "336");

  fireEvent.click(screen.getByRole("button", { name: "收起任务目录" }));
  expect(treePanel).toHaveClass("xl:hidden");
  fireEvent.click(screen.getByRole("button", { name: "展开任务目录" }));
  expect(treePanel).not.toHaveClass("xl:hidden");

  const bottomSplitter = screen.getByRole("separator", {
    name: "调整上下窗格高度",
  });
  expect(bottomSplitter).toHaveAttribute("aria-valuenow", "58");
  fireEvent.keyDown(bottomSplitter, { key: "ArrowDown" });
  expect(bottomSplitter).toHaveAttribute("aria-valuenow", "62");

  fireEvent.click(screen.getByRole("button", { name: "收起运行信息" }));
  expect(
    screen.queryByRole("separator", { name: "调整上下窗格高度" }),
  ).not.toBeInTheDocument();
  expect(screen.queryByRole("tabpanel", { name: "运行日志" })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  expect(screen.getByRole("tabpanel", { name: "运行摘要" })).toBeInTheDocument();
  expect(screen.getByRole("separator", { name: "调整上下窗格高度" })).toHaveAttribute(
    "aria-valuenow",
    "62",
  );
});

it("uses the configured realtime preview limit", async () => {
  const fetchMock = stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <PreviewSettingsContext.Provider
      value={{
        thumbnailsEnabled: true,
        realtimeLimit: 137,
        realtimeBatchSize: 50,
        sourceLinkMode: "window",
        ready: true,
      }}
    >
      <WorkbenchPage />
    </PreviewSettingsContext.Provider>,
  );

  const recentSection = await screen.findByLabelText("最近运行");
  fireEvent.click(await within(recentSection).findByText(/web-1/));
  fireEvent.click(screen.getByRole("tab", { name: "实时数据" }));
  expect(await screen.findByText("Fixture product")).toBeInTheDocument();

  const itemsCall = fetchMock.mock.calls.find(([url]) =>
    String(url).startsWith("/api/tasks/web-1/items?"),
  );
  expect(itemsCall).toBeDefined();
  const params = new URL(String(itemsCall?.[0]), "http://localhost").searchParams;
  expect(params.get("limit")).toBe("137");
  expect(params.get("include_description")).toBe("true");
});

it("shows the image link in its own column and opens fullscreen realtime data", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentSection = await screen.findByLabelText("最近运行");
  fireEvent.click(await within(recentSection).findByText(/web-1/));
  fireEvent.click(screen.getByRole("tab", { name: "实时数据" }));
  expect(await screen.findByText("Fixture product")).toBeInTheDocument();

  expect(screen.getByRole("columnheader", { name: /^图片链接/ })).toBeInTheDocument();
  expect(
    screen.getByRole("separator", { name: "调整「图片链接」列宽" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "复制图片链接：Fixture product" }),
  ).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "全屏查看实时数据" }));
  const dialog = await screen.findByRole("dialog", { name: "实时数据" });
  expect(
    within(dialog).getByRole("table", { name: "实时数据商品列表" }),
  ).toBeInTheDocument();
  expect(within(dialog).getByText("Fixture product")).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole("button", { name: "关闭全屏实时数据" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "实时数据" })).not.toBeInTheDocument(),
  );
  expect(screen.getByText("Fixture product")).toBeInTheDocument();
});

it("splits realtime product fields into independent columns and shows the product URL", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentSection = await screen.findByLabelText("最近运行");
  fireEvent.click(await within(recentSection).findByText(/web-1/));
  fireEvent.click(screen.getByRole("tab", { name: "实时数据" }));
  expect(await screen.findByText("Fixture product")).toBeInTheDocument();

  for (const header of [
    "商品图",
    "商品名称",
    "品牌",
    "分类",
    "描述",
    "描述状态",
    "价格",
    "属性",
    "采集时间",
    "商品页链接",
  ]) {
    expect(
      screen.getByRole("columnheader", {
        name: new RegExp(`^${header}(?: |$)`),
      }),
    ).toBeInTheDocument();
  }

  expect(screen.getByText("Fixture", { exact: true })).toBeInTheDocument();
  expect(screen.getByText("toy", { exact: true })).toBeInTheDocument();
  const region = screen.getByRole("region", { name: "实时数据商品列表" });
  expect(within(region).getByText("完整")).toBeInTheDocument();
  expect(
    screen.getByRole("link", { name: "https://fixture.example/p/1" }),
  ).toHaveAttribute("href", "https://fixture.example/p/1");
});

it("loads older products on wheel and returns to the live tail", async () => {
  const doneItems = Array.from({ length: 6 }, (_, index) => ({
    ...productItem,
    item_id: `item-${index + 1}`,
    url: `https://fixture.example/p/${index + 1}`,
    result: {
      ...productItem.result,
      product_preview: {
        ...productItem.result.product_preview,
        name: `Fixture product ${index + 1}`,
      },
    },
  }));
  const fetchMock = stubFetch(false, recent, tree, doneItems);
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <PreviewSettingsContext.Provider
      value={{
        thumbnailsEnabled: true,
        realtimeLimit: 5,
        realtimeBatchSize: 50,
        sourceLinkMode: "window",
        ready: true,
      }}
    >
      <WorkbenchPage />
    </PreviewSettingsContext.Provider>,
  );

  const recentSection = await screen.findByLabelText("最近运行");
  fireEvent.click(await within(recentSection).findByText(/web-1/));
  fireEvent.click(screen.getByRole("tab", { name: "实时数据" }));
  expect(await screen.findByText("Fixture product 1")).toBeInTheDocument();
  expect(screen.queryByText("Fixture product 6")).not.toBeInTheDocument();

  fireEvent.wheel(screen.getByRole("region", { name: "实时数据商品列表" }), {
    deltaY: 120,
  });
  expect(await screen.findByText("Fixture product 6")).toBeInTheDocument();
  expect(screen.getByRole("tabpanel", { name: "实时数据" }).textContent).toContain(
    "已加载 6 / 6 条",
  );

  const olderCall = fetchMock.mock.calls.find(([url]) => {
    const text = String(url);
    return text.includes("/api/tasks/web-1/items?") && text.includes("offset=5");
  });
  expect(olderCall).toBeDefined();
  const params = new URL(String(olderCall?.[0]), "http://localhost").searchParams;
  expect(params.get("limit")).toBe("50");
  expect(params.get("include_description")).toBe("true");

  fireEvent.click(screen.getByRole("button", { name: /回到最新/ }));
  await waitFor(() =>
    expect(screen.queryByText("Fixture product 6")).not.toBeInTheDocument(),
  );
  expect(screen.getByText("Fixture product 1")).toBeInTheDocument();
});

it("shows live product data and runtime log lines", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentSection = await screen.findByLabelText("最近运行");
  fireEvent.click(await within(recentSection).findByText(/web-1/));
  fireEvent.click(screen.getByRole("tab", { name: "实时数据" }));
  expect(await screen.findByText("Fixture product")).toBeInTheDocument();
  expect(screen.getByText("Fixture", { exact: true })).toBeInTheDocument();
  expect(screen.getByText("toy", { exact: true })).toBeInTheDocument();
  expect(
    screen.getByText("Soft cotton fabric for the fixture preview."),
  ).toBeInTheDocument();
  expect(screen.getByText("Taille#S|M")).toBeInTheDocument();

  const attributeTrigger = screen.getByRole("button", {
    name: "查看属性：Fixture product",
  });
  fireEvent.click(attributeTrigger);
  const attributesDialog = await screen.findByRole("dialog", { name: "属性详情" });
  expect(within(attributesDialog).getByText("Taille")).toBeInTheDocument();
  expect(
    within(attributesDialog).getByRole("region", { name: "属性 JSON 代码" }),
  ).toHaveTextContent('"name": "Taille"');
  fireEvent.click(
    within(attributesDialog).getByRole("button", { name: "关闭属性详情" }),
  );
  await waitFor(() => expect(attributeTrigger).toHaveFocus());

  expect(
    screen.getByRole("button", { name: "预览设置：图片、网页与列表" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "换行" }));
  expect(screen.getByRole("button", { name: "换行" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  fireEvent.click(
    screen.getByRole("button", { name: "查看完整描述：Fixture product" }),
  );
  const descriptionDialog = await screen.findByRole("dialog");
  expect(
    within(descriptionDialog).getByRole("tab", { name: "完整描述" }),
  ).toHaveAttribute("aria-selected", "true");
  expect(
    within(descriptionDialog).getByText("Soft cotton fabric for the fixture preview."),
  ).toBeInTheDocument();
  fireEvent.click(
    within(descriptionDialog).getByRole("button", { name: "关闭商品预览" }),
  );

  const thumb = screen.getByTitle("查看大图：Fixture product");
  const thumbSrc = thumb.querySelector("img")?.getAttribute("src") ?? "";
  expect(thumbSrc.startsWith("/api/media/image?")).toBe(true);
  expect(
    screen.getByText("https://images.example.test/fixture.jpg"),
  ).toBeInTheDocument();
  expect(new URLSearchParams(thumbSrc.split("?")[1]).get("task_id")).toBe("web-1");

  fireEvent.click(thumb);
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("Fixture product")).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole("button", { name: "关闭商品预览" }));

  fireEvent.click(screen.getByRole("tab", { name: "运行日志" }));
  const logPanel = screen.getByRole("tabpanel", { name: "运行日志" });
  expect((await within(logPanel).findAllByText("task_started")).length).toBeGreaterThan(
    0,
  );
  expect(within(logPanel).getByText(/已加载/)).toHaveTextContent("1");
  const followSwitch = within(logPanel).getByRole("switch", { name: "自动跟随" });
  expect(followSwitch).toBeChecked();
  const orderSelect = within(logPanel).getByLabelText("日志排序");
  expect(orderSelect).toHaveValue("newest");
  fireEvent.change(orderSelect, { target: { value: "oldest" } });
  expect(window.localStorage.getItem("ecom.workbench.log-order.v1")).toBe("oldest");
  expect(within(logPanel).getByText(/^\d{2}:\d{2}:\d{2}$/)).toBeInTheDocument();
  const dateToggle = within(logPanel).getByRole("checkbox", {
    name: "显示日期",
  });
  expect(dateToggle).not.toBeChecked();
  fireEvent.click(dateToggle);
  expect(
    within(logPanel).getByText(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/),
  ).toBeInTheDocument();

  const eventRow = within(logPanel)
    .getAllByRole("row")
    .find((row) => row.textContent?.includes("task_started"));
  expect(eventRow).toBeTruthy();
  fireEvent.click(eventRow!);
  const eventDialog = await screen.findByRole("dialog", { name: "事件详情" });
  expect(
    within(eventDialog).getByRole("region", { name: "事件原始 JSON" }),
  ).toHaveTextContent('"event": "task_started"');
  fireEvent.click(within(eventDialog).getByRole("button", { name: "关闭事件详情" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "事件详情" })).not.toBeInTheDocument(),
  );
});

it("runs header bulk actions and exports the selected run", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const start = await screen.findByRole("button", { name: "开始采集可采任务" });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/tasks/n-1/start"),
      ),
    ).toBe(true),
  );

  const exportButton = screen.getByRole("button", { name: "导出本次运行" });
  // 首次加载已自动选中最近的未结束运行，导出无需先手动点选。
  await waitFor(() => expect(exportButton).toBeEnabled());
  fireEvent.click(within(await screen.findByLabelText("最近运行")).getByText(/web-1/));
  await waitFor(() => expect(exportButton).toBeEnabled());

  const pause = screen.getByRole("button", { name: "暂停运行中" });
  expect(pause).toBeEnabled();
  fireEvent.click(pause);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/tasks/web-1/pause"),
      ),
    ).toBe(true),
  );
});

it("requires bulk confirmation before starting an unlimited formal task", async () => {
  const fetchMock = stubFetch(false, recent, tree, [productItem], {
    warnings: [
      {
        code: "FORMAL_UNLIMITED",
        message: "正式采集未设置上限。",
        requires_ack: true,
      },
    ],
    requires_confirmation: true,
    acknowledge: { stale_rule: false, unlimited_limits: true },
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const start = await screen.findByRole("button", { name: "开始采集可采任务" });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);

  const dialog = await screen.findByRole("dialog", { name: "批量启动前确认" });
  const confirm = within(dialog).getByRole("button", {
    name: "启动 1 个任务",
  });
  expect(confirm).toBeDisabled();
  fireEvent.click(
    within(dialog).getByRole("checkbox", {
      name: /正式模式下使用未设置的上限/,
    }),
  );
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).includes("/api/workbench/tasks/n-1/start") &&
        init?.method === "POST",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      acknowledge_unlimited: true,
    });
  });
});

it("bulk imports tasks into a new directory without creating a batch", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  expect(
    screen.queryByRole("menuitem", { name: "添加已有分组" }),
  ).not.toBeInTheDocument();
  expect(screen.queryByRole("menuitem", { name: "新建分组" })).not.toBeInTheDocument();
  fireEvent.click(await screen.findByRole("menuitem", { name: "批量创建" }));

  const dialog = await screen.findByRole("dialog", { name: "批量创建同类任务" });
  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "202612 法国纺织" },
  });
  fireEvent.change(within(dialog).getByLabelText(/采集模式/), {
    target: { value: "formal" },
  });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: {
      value: "https://one.example/\ntwo.example\nnot a url\none.example",
    },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录并创建任务" }));

  await waitFor(() => {
    const groupCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/groups") && init?.method === "POST",
    );
    expect(groupCall).toBeTruthy();
    expect(JSON.parse(String(groupCall?.[1]?.body))).toEqual({
      name: "202612 法国纺织",
      parent_id: null,
    });
  });

  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks") && init?.method === "POST",
    );
    expect(taskCalls).toHaveLength(2);
    expect(taskCalls.map(([, init]) => JSON.parse(String(init?.body)))).toEqual([
      expect.objectContaining({
        input_url: "https://one.example/",
        parent_id: "g-created-1",
        collection_mode: "formal",
        country: "FR",
        language: "fr",
        market: "FR",
        category: "纺织",
        limits: {
          max_urls: null,
          max_products: null,
          max_seconds: null,
        },
      }),
      expect.objectContaining({
        input_url: "https://two.example/",
        parent_id: "g-created-1",
      }),
    ]);
  });

  expect(
    fetchMock.mock.calls.some(([url]) => String(url).includes("/api/batches")),
  ).toBe(false);
  expect(
    fetchMock.mock.calls.some(([url]) =>
      String(url).includes("/api/workbench/import-batch"),
    ),
  ).toBe(false);

  const result = await screen.findByRole("dialog", { name: "批量创建结果" });
  expect(within(result).getByText(/成功创建 2 个任务/)).toBeInTheDocument();
  expect(within(result).getByText(/目录「202612 法国纺织」已创建/)).toBeInTheDocument();
});

it("uses trial limits when bulk importing in sample mode", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "批量创建" }));
  const dialog = await screen.findByRole("dialog", { name: "批量创建同类任务" });
  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "试采目录" },
  });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "sample.example" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录并创建任务" }));

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks") && init?.method === "POST",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      input_url: "https://sample.example/",
      collection_mode: "sample",
      limits: {
        max_urls: 100,
        max_products: 20,
        max_seconds: 180,
      },
    });
  });
});

it("edits a task definition from the tree menu", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  const dialog = await screen.findByRole("dialog", { name: "编辑任务" });
  fireEvent.change(within(dialog).getByLabelText(/市场/), {
    target: { value: "FR" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存任务" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/workbench/tasks/n-1") && init?.method === "PATCH",
      ),
    ).toBe(true),
  );
});

it("edits name, URL and parent from the task menu", async () => {
  const editableTree: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        definition: { ...definition, rule_version: "" },
      },
      {
        node_id: "g-2",
        node_type: "group",
        parent_id: null,
        name: "新目录",
        sort_order: 1,
        created_at: date,
        updated_at: date,
        task_count: 0,
        running_count: 0,
      },
    ],
  };
  const fetchMock = stubFetch(false, recent, editableTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  const dialog = await screen.findByRole("dialog", { name: "编辑任务" });
  const urlInput = within(dialog).getByLabelText(/站点 URL/);
  expect(urlInput).toBeEnabled();
  fireEvent.change(within(dialog).getByLabelText(/显示名称/), {
    target: { value: "新名称" },
  });
  fireEvent.change(urlInput, {
    target: { value: "https://new.example/shop/" },
  });
  fireEvent.change(within(dialog).getByLabelText("目标目录"), {
    target: { value: "" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存任务" }));
  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).includes("/api/workbench/tasks/n-1") && init?.method === "PATCH",
    );
    expect(call).toBeTruthy();
    const body = JSON.parse(String(call?.[1]?.body));
    expect(body.name).toBe("新名称");
    expect(body.input_url).toBe("https://new.example/shop/");
    expect(body.parent_id).toBeNull();
  });
});

it("locks URL editing once a task has a rule", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  const dialog = await screen.findByRole("dialog", { name: "编辑任务" });
  expect(within(dialog).getByLabelText(/站点 URL/)).toBeDisabled();
  expect(within(dialog).getByText(/URL 已锁定/)).toBeInTheDocument();
});

it("offers data cleanup from the tree task menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  const menu = await screen.findByRole("menu");
  expect(within(menu).getByRole("menuitem", { name: /清理数据/ })).toBeVisible();
});

it("offers data cleanup from the recent run menu", async () => {
  const finished: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [
      {
        ...recent.items[0],
        state: "FINISHED",
        outcome: "COMPLETED",
        can_dismiss: true,
      },
    ],
  };
  stubFetch(false, finished);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentPanel = await screen.findByLabelText("最近运行");
  const row = (await within(recentPanel).findByText(/web-1/)).closest("tr");
  expect(row).not.toBeNull();
  fireEvent.contextMenu(row!);
  const menu = await screen.findByRole("menu", { name: "最近运行操作" });
  expect(within(menu).getByRole("menuitem", { name: /清理数据/ })).toBeVisible();
});

it("continues a paused run from the recent task context menu", async () => {
  const paused: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [{ ...recent.items[0], state: "PAUSED" }],
  };
  const fetchMock = stubFetch(false, paused);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentPanel = await screen.findByLabelText("最近运行");
  const row = (await within(recentPanel).findByText(/web-1/)).closest("tr");
  expect(row).not.toBeNull();
  fireEvent.contextMenu(row!);

  const menu = await screen.findByRole("menu", { name: "最近运行操作" });
  fireEvent.click(within(menu).getByRole("menuitem", { name: "继续运行" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/tasks/web-1/resume") && init?.method === "POST",
      ),
    ).toBe(true),
  );
});

it("starts a finished task from the recent task context menu", async () => {
  const finished: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [
      {
        ...recent.items[0],
        state: "FINISHED",
        outcome: "COMPLETED",
        can_dismiss: true,
      },
    ],
  };
  const fetchMock = stubFetch(false, finished);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentPanel = await screen.findByLabelText("最近运行");
  const row = (await within(recentPanel).findByText(/web-1/)).closest("tr");
  expect(row).not.toBeNull();
  fireEvent.contextMenu(row!);

  const menu = await screen.findByRole("menu", { name: "最近运行操作" });
  fireEvent.click(within(menu).getByRole("menuitem", { name: /新建运行/ }));
  const dialog = await screen.findByRole("dialog");
  const confirm = within(dialog).getByRole("button", { name: "开始采集" });
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/workbench/tasks/n-1/start") &&
          init?.method === "POST",
      ),
    ).toBe(true),
  );
});

it("opens the existing run configuration from the budget stop action", async () => {
  const stopped: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [
      {
        ...recent.items[0],
        state: "FINISHED",
        outcome: "PARTIAL",
        stop_reason: "BUDGET_EXHAUSTED",
        stop_detail: "任务时长达到入队时的上限 3600 秒（1 小时）",
        can_continue: true,
      },
    ],
  };
  const fetchMock = stubFetch(false, stopped);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
  expect(await screen.findByText("可续采")).toBeInTheDocument();
  expect(screen.queryByText(/任务时长达到/)).not.toBeInTheDocument();

  const info = screen.getByRole("button", {
    name: "查看运行 web-1 的可续采说明",
  });
  fireEvent.mouseEnter(info);
  expect(await screen.findByRole("tooltip")).toHaveTextContent(
    "任务时长达到入队时的上限",
  );
  fireEvent.mouseLeave(info);
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "续采此运行 web-1" }));
  await screen.findByRole("tabpanel", { name: "运行配置" });
  expect(
    fetchMock.mock.calls.some(
      ([url, init]) =>
        String(url).includes("/api/workbench/tasks/n-1/start") &&
        init?.method === "POST",
    ),
  ).toBe(false);
});

it("opens task details by double-clicking a started tree task", async () => {
  const treeWithRun: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1" ? { ...node, current_run: task } : node,
    ),
  };
  stubFetch(false, recent, treeWithRun);
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
    <Route path="/workbench/tasks/:nodeId" element={<div>任务详情页</div>} />,
  );

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.doubleClick(await within(treePanel).findByText("fixture.example"));
  expect(await screen.findByText("任务详情页")).toBeInTheDocument();
});

it("opens task details for an unstarted tree task", async () => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
    <Route path="/workbench/tasks/:nodeId" element={<div>任务详情页</div>} />,
  );

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.doubleClick(await within(treePanel).findByText("fixture.example"));
  expect(await screen.findByText("任务详情页")).toBeInTheDocument();
});

it("attaches an unlinked run to the task tree", async () => {
  const unlinked: WorkbenchRecentPage = {
    ...recent,
    items: [
      {
        ...recent.items[0],
        node_id: null,
        path: null,
        definition_name: null,
        definition: null,
      },
    ],
  };
  const fetchMock = stubFetch(false, unlinked);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const more = await screen.findByRole("button", { name: /更多 web-1 操作/ });
  fireEvent.pointerDown(more, { button: 0, ctrlKey: false });
  fireEvent.click(await screen.findByRole("menuitem", { name: "加入任务树" }));
  const dialog = await screen.findByRole("dialog", { name: "加入任务树" });
  fireEvent.click(within(dialog).getByRole("button", { name: "加入任务树" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/runs/web-1/attach"),
      ),
    ).toBe(true),
  );
});

it("offers a confirmed one-time move of unassigned runs into Default", async () => {
  const unlinked: WorkbenchRecentPage = {
    ...recent,
    unassigned_total: 1,
    items: [{ ...recent.items[0], node_id: null, path: null }],
  };
  const fetchMock = stubFetch(false, unlinked);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText(/个运行未加入任务树/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "归入 Default" }));
  const dialog = await screen.findByRole("dialog", { name: "归入 Default 目录" });
  expect(within(dialog).getByText(/当前有/)).toHaveTextContent(
    "当前有 1 条未加入任务树的运行",
  );
  fireEvent.click(within(dialog).getByRole("button", { name: "归入 Default" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/defaults/attach-unassigned"),
      ),
    ).toBe(true),
  );
  await waitFor(() =>
    expect(within(dialog).getByText(/已处理/)).toHaveTextContent(
      /已处理 1 条：\s*归入 1 条，跳过 0 条/,
    ),
  );
  expect(within(dialog).getByText("关闭")).toBeInTheDocument();
});

it("defaults new tasks to the Default directory when available", async () => {
  const defaultTree: WorkbenchTreePayload = {
    nodes: [
      ...nodes,
      {
        node_id: "g-default",
        node_type: "group",
        parent_id: null,
        name: "Default",
        sort_order: 1,
        created_at: date,
        updated_at: date,
      },
    ],
  };
  stubFetch(false, recent, defaultTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  await within(treePanel).findByText("Default");
  fireEvent.click(screen.getByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  expect(within(dialog).getByLabelText("目标目录")).toHaveValue("g-default");
});

it("starts a task definition and opens the create dialogs", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const start = await screen.findByRole("button", {
    name: "启动 fixture.example",
  });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);
  const startDialog = await screen.findByRole("dialog");
  const confirm = within(startDialog).getByRole("button", {
    name: "开始采集",
  });
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);
  await waitFor(() => {
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/tasks/n-1/start"),
      ),
    ).toBe(true);
  });

  fireEvent.click(screen.getByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建目录" }));
  expect(await screen.findByRole("dialog", { name: "新建目录" })).toBeInTheDocument();
});

it("creates nested groups from a slash-separated name", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建目录" }));
  const dialog = await screen.findByRole("dialog", { name: "新建目录" });
  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "法国 / 纺织 / 2026-11" },
  });
  expect(
    within(dialog).getByText(/将创建：法国 \/ 纺织 \/ 2026-11/),
  ).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录" }));
  await waitFor(() => {
    const groupCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/groups",
    );
    expect(groupCalls).toHaveLength(3);
  });
  const bodies = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/groups")
    .map(([, init]) => JSON.parse(String(init?.body)));
  expect(bodies).toEqual([
    { name: "法国", parent_id: null },
    { name: "纺织", parent_id: "g-created-1" },
    { name: "2026-11", parent_id: "g-created-2" },
  ]);
});

it("creates intermediate groups for a nested task name", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://fixture.example/" },
  });
  fireEvent.change(within(dialog).getByLabelText("显示名称"), {
    target: { value: "法国/纺织/fixture.example" },
  });
  expect(
    within(dialog).getByText(/将创建：法国 \/ 纺织 \/ fixture\.example/),
  ).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));
  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/tasks",
    );
    expect(taskCalls).toHaveLength(1);
  });
  const bodies = fetchMock.mock.calls
    .filter(
      ([url]) =>
        String(url) === "/api/workbench/groups" ||
        String(url) === "/api/workbench/tasks",
    )
    .map(([, init]) => JSON.parse(String(init?.body)));
  expect(bodies[0]).toEqual({ name: "法国", parent_id: null });
  expect(bodies[1]).toEqual({ name: "纺织", parent_id: "g-created-1" });
  expect(bodies[2]).toEqual(
    expect.objectContaining({
      name: "fixture.example",
      parent_id: "g-created-2",
    }),
  );
  expect(bodies[2]).not.toHaveProperty("rule_id");
});

it("creates a pending task without a rule or group", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://unknown.example/" },
  });

  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));
  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/tasks",
    );
    expect(taskCalls).toHaveLength(1);
  });
  const body = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/tasks")
    .map(([, init]) => JSON.parse(String(init?.body)))[0];
  expect(body).toEqual(
    expect.objectContaining({
      input_url: "https://unknown.example/",
      parent_id: null,
      collection_mode: "sample",
    }),
  );
  expect(body).not.toHaveProperty("rule_id");
  expect(body).not.toHaveProperty("rule_version");
});

it("submits the headful browser permission when creating a task", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://assist.example/" },
  });
  fireEvent.click(within(dialog).getByRole("checkbox", { name: /允许有头浏览器/ }));
  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));

  await waitFor(() => {
    expect(
      fetchMock.mock.calls.some(([url]) => String(url) === "/api/workbench/tasks"),
    ).toBe(true);
  });
  const body = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/tasks")
    .map(([, init]) => JSON.parse(String(init?.body)))[0];
  expect(body).toEqual(
    expect.objectContaining({
      input_url: "https://assist.example/",
      browser_assist: true,
    }),
  );
});

it("creates a formal task with unlimited defaults", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://production.example/" },
  });
  fireEvent.change(within(dialog).getByLabelText("采集模式"), {
    target: { value: "formal" },
  });
  expect(within(dialog).getByLabelText("最大商品")).toHaveValue(null);
  expect(within(dialog).getByLabelText("最大秒数")).toHaveValue(null);
  expect(within(dialog).getByLabelText("最大 URL")).toHaveValue(null);

  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));
  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/tasks",
    );
    expect(taskCalls).toHaveLength(1);
  });
  const body = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/tasks")
    .map(([, init]) => JSON.parse(String(init?.body)))[0];
  expect(body.collection_mode).toBe("formal");
  expect(body.limits).toEqual(
    expect.objectContaining({
      max_products: null,
      max_seconds: null,
      max_urls: null,
    }),
  );
});

it("shows task rule version, stale markers and sample-only state", async () => {
  const sampleRun = {
    ...task,
    task_id: "web-sample",
    sample_url: "https://fixture.example/p1.html",
    sample_baseline_task_id: null,
  };
  const customTree: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        active_rule_version: "2026.11.29-1",
        needs_update: true,
        result_stale: true,
        latest_sample_run: sampleRun,
      },
    ],
  };
  stubFetch(false, recent, customTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText("仅有样本")).toBeInTheDocument();
  expect(screen.getByText("规则更新")).toBeInTheDocument();
  expect(screen.getByText("旧数据")).toBeInTheDocument();
  const treePanel = screen.getByRole("complementary", { name: "任务目录" });
  expect(
    within(treePanel).getByText("fixture.example").closest("button"),
  ).toHaveAttribute("title", expect.stringContaining("规则 v2026.11.21-1"));
});

it("shows a task export error without leaving the workbench", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.click(
    await within(treePanel).findByRole("button", {
      name: "fixture.example 操作",
    }),
  );
  fireEvent.click(await screen.findByRole("menuitem", { name: "导出任务结果" }));
  expect(await screen.findByText(/导出任务结果失败/)).toBeInTheDocument();
  expect(
    fetchMock.mock.calls.some(
      ([url]) => String(url) === "/api/workbench/tasks/n-1/export",
    ),
  ).toBe(true);
});

it("opens create actions from a tree node context menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  expect(await screen.findByRole("menu", { name: "任务目录操作" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("menuitem", { name: "新建任务" }));
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
});

it("opens create dialogs from new query parameters", async () => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench", search: "?new=task" },
    <WorkbenchPage />,
  );
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
});

it.each([
  ["group", "新建目录"],
  ["bulk", "批量创建同类任务"],
])("opens the %s dialog from its new query parameter", async (mode, title) => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench", search: `?new=${mode}` },
    <WorkbenchPage />,
  );
  expect(await screen.findByRole("dialog", { name: title })).toBeInTheDocument();
});

it("reopens a create dialog after the new parameter is cleared", async () => {
  function NewTaskTrigger() {
    const navigate = useNavigate();
    return (
      <button type="button" onClick={() => navigate("/workbench?new=task")}>
        再次新建
      </button>
    );
  }

  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <>
      <WorkbenchPage />
      <NewTaskTrigger />
    </>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "再次新建" }));
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "关闭新建任务" }));
  await waitFor(() =>
    expect(
      screen.queryByRole("dialog", { name: "新建单个任务" }),
    ).not.toBeInTheDocument(),
  );

  fireEvent.click(screen.getByRole("button", { name: "再次新建" }));
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
});

it("does not open create dialogs on a read-only instance", async () => {
  stubFetch(true);
  renderPage(
    "/workbench",
    { pathname: "/workbench", search: "?new=task" },
    <WorkbenchPage />,
  );

  expect(
    await screen.findByText("当前为只读实例，不能新建任务、目录或批量创建。"),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("dialog", { name: "新建单个任务" }),
  ).not.toBeInTheDocument();
});

it("opens the directory cleanup dialog from a group menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  fireEvent.click(await screen.findByRole("menuitem", { name: /清理数据/ }));
  expect(
    await screen.findByRole("dialog", { name: /清理数据 · 英国（目录）/ }),
  ).toBeInTheDocument();
  expect(await screen.findByText(/目录下 1 个任务/)).toBeVisible();
  expect(screen.getByText(/嵌套目录中的全部任务/)).toBeVisible();
});

it("opens rename and dissolve dialogs from tree menus", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "重命名" }));
  const input = await screen.findByLabelText(/显示名称/);
  expect(input).toHaveValue("英国");
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "重命名" })).not.toBeInTheDocument(),
  );

  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "解散目录" }));
  expect(
    await screen.findByRole("dialog", { name: /解散「英国」/ }),
  ).toBeInTheDocument();
});

it("shows a rule-less task as a direct draft node with an onboard action", async () => {
  const draftTree: WorkbenchTreePayload = {
    nodes: [
      { ...nodes[0], task_count: 1, running_count: 0 },
      {
        ...nodes[1],
        definition: { ...definition, rule_id: "", rule_version: "" },
        current_run: null,
      },
    ],
  };
  stubFetch(false, recent, draftTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  expect(await within(treePanel).findByText("待接入")).toBeInTheDocument();
  expect(
    within(treePanel).getByRole("button", {
      name: "接入并生成规则 fixture.example",
    }),
  ).toBeInTheDocument();
});

it("switches the task tree between standard and compact views", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  const standard = await within(treePanel).findByRole("button", {
    name: "标准视图",
  });
  const compact = within(treePanel).getByRole("button", { name: "紧凑视图" });
  expect(standard).toHaveAttribute("aria-pressed", "true");
  expect(compact).toHaveAttribute("aria-pressed", "false");

  fireEvent.click(compact);
  expect(compact).toHaveAttribute("aria-pressed", "true");
  expect(window.localStorage.getItem("ecom.workbench.tree-density.v1")).toBe("compact");

  fireEvent.click(standard);
  expect(standard).toHaveAttribute("aria-pressed", "true");
  expect(window.localStorage.getItem("ecom.workbench.tree-density.v1")).toBe(
    "standard",
  );
});

it("restores the compact tree view from the stored preference", async () => {
  window.localStorage.setItem("ecom.workbench.tree-density.v1", "compact");
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  expect(
    await within(treePanel).findByRole("button", { name: "紧凑视图" }),
  ).toHaveAttribute("aria-pressed", "true");
});

it("shows directory task, running and attention counts", async () => {
  const withCounts: WorkbenchTreePayload = {
    nodes: [
      { ...nodes[0], task_count: 3, running_count: 1 },
      {
        ...nodes[1],
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: { processed_products: 5, product_candidates: 20 },
          started_at: date,
          updated_at: date,
        },
      },
      {
        node_id: "n-2",
        node_type: "task",
        parent_id: "g-1",
        name: "draft.example",
        sort_order: 1,
        created_at: date,
        updated_at: date,
        definition: { ...definition, rule_id: "", rule_version: "" },
        current_run: null,
        path: "英国",
      },
    ],
  };
  stubFetch(false, recent, withCounts);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  const group = await within(treePanel).findByText("英国");
  const groupButton = group.closest("button");
  expect(within(groupButton!).getByTitle("3 个任务")).toBeInTheDocument();
  expect(within(groupButton!).getByTitle("1 个任务运行中")).toBeInTheDocument();
  expect(within(groupButton!).getByTitle("1 个任务需关注")).toBeInTheDocument();
});

it("groups the task row menu into run, edit and data sections", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  const menu = await screen.findByRole("menu", { name: "任务目录操作" });
  const titles = within(menu)
    .getAllByText(/^(运行|编辑|数据)$/)
    .map((element) => element.textContent);
  expect(titles).toEqual(["运行", "编辑", "数据"]);
  expect(within(menu).getByRole("menuitem", { name: "打开任务详情" })).toBeVisible();
  expect(within(menu).getByRole("menuitem", { name: "编辑任务" })).toBeVisible();
  expect(within(menu).getByRole("menuitem", { name: "导出任务结果" })).toBeVisible();
});

it("disables write actions in a read-only preview", async () => {
  stubFetch(true);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText(/只读预览/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "新建" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "启动 fixture.example" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "暂停 web-1" })).toBeDisabled();
});
