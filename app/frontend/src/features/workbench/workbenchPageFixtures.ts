import { afterEach, beforeEach, vi } from "vitest";
import type {
  RuleCatalog,
  SystemInfo,
  TaskEventHistoryPage,
  TaskSummary,
  WorkbenchNode,
  WorkbenchRecentItem,
  WorkbenchRecentPage,
  WorkbenchRunConfig,
  WorkbenchStartPreview,
  WorkbenchStatePayload,
  WorkbenchTreePayload,
} from "../../lib/api";
import { setWorkbenchTreeCollapsed } from "./workbenchTreeState";

export const date = "2026-11-27T10:00:00Z";

export const task: TaskSummary = {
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

export const definition = {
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

export const nodes: WorkbenchNode[] = [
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
    data_count: 0,
    data_validity: "CURRENT",
    data_exportable: true,
    path: "英国",
  },
];

export const tree: WorkbenchTreePayload = { nodes };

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
export const recent: WorkbenchRecentPage = {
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

export const productItem = {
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

export function setupWorkbenchPage() {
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
}

export interface WorkbenchFetchOptions {
  control?: (
    taskId: string,
    action: "pause" | "resume" | "cancel",
  ) => Response | Promise<Response> | undefined;
  task?: (taskId: string) => Response | Promise<Response> | undefined;
}

function pausedStateFor(current: string, action: "pause" | "resume" | "cancel") {
  if (action === "pause") {
    if (current === "PAUSED" || current === "PAUSING") return current;
    if (current === "QUEUED") return "PAUSED";
    return "PAUSING";
  }
  if (action === "resume") {
    if (current === "QUEUED" || current === "RUNNING") return current;
    return "QUEUED";
  }
  if (current === "CANCELLING" || current === "CANCELLED") return current;
  return current === "RUNNING" || current === "PAUSING" ? "CANCELLING" : "CANCELLED";
}

export function stubFetch(
  systemReadOnly = false,
  recentPage: WorkbenchRecentPage = recent,
  treePage: WorkbenchTreePayload = tree,
  doneItems: Array<typeof productItem> = [productItem],
  previewOverrides: Partial<WorkbenchStartPreview> = {},
  statePage: WorkbenchStatePayload = { revision: `${date}:0`, nodes: [] },
  options: WorkbenchFetchOptions = {},
) {
  let createdGroupCount = 0;
  const controlStates = new Map<string, string>();
  const currentState = (item: WorkbenchRecentItem) =>
    controlStates.get(item.task_id) ?? item.state;
  const currentRecentPage = (): WorkbenchRecentPage => {
    if (!controlStates.size) return recentPage;
    return {
      ...recentPage,
      items: recentPage.items.map((item) => {
        const state = currentState(item);
        return state === item.state ? item : { ...item, state };
      }),
    };
  };
  const currentTreePage = (): WorkbenchTreePayload => {
    if (!controlStates.size) return treePage;
    return {
      ...treePage,
      nodes: treePage.nodes.map((node) => {
        if (node.node_type !== "task") return node;
        const patchRun = <T extends { task_id: string; state: string }>(
          run: T | null | undefined,
        ): T | null | undefined => {
          if (!run) return run;
          const state = controlStates.get(run.task_id) ?? run.state;
          return state === run.state ? run : { ...run, state };
        };
        return {
          ...node,
          current_run: patchRun(node.current_run),
          latest_sample_run: patchRun(node.latest_sample_run),
        };
      }),
    };
  };
  const currentStatePage = (): WorkbenchStatePayload => {
    if (!controlStates.size) return statePage;
    return {
      ...statePage,
      nodes: statePage.nodes.map((node) => {
        const patchRun = (run: typeof node.current_run) => {
          if (!run) return run;
          const state = controlStates.get(run.task_id) ?? run.state;
          return state === run.state ? run : { ...run, state };
        };
        return {
          ...node,
          current_run: patchRun(node.current_run),
          latest_sample_run: patchRun(node.latest_sample_run),
        };
      }),
    };
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const path = url.split("?")[0];
    if (path === "/api/workbench/tree") return Response.json(currentTreePage());
    if (path === "/api/workbench/state") return Response.json(currentStatePage());
    if (path === "/api/workbench/progress") {
      return Response.json({ sampled_at_ms: 0, items: [] });
    }
    if (path === "/api/rules") return Response.json(rules);
    if (path === "/api/system") {
      return Response.json(systemInfo(systemReadOnly));
    }
    if (path === "/api/workbench/recent") return Response.json(currentRecentPage());
    const controlMatch = /^\/api\/tasks\/([^/]+)\/(pause|resume|cancel)$/.exec(path);
    if (controlMatch && init?.method === "POST") {
      const taskId = decodeURIComponent(controlMatch[1]);
      const action = controlMatch[2] as "pause" | "resume" | "cancel";
      const override = options.control?.(taskId, action);
      let response: Response;
      if (override) {
        response = await override;
      } else {
        const item = recentPage.items.find((candidate) => candidate.task_id === taskId);
        const current = item ? currentState(item) : "RUNNING";
        const state = pausedStateFor(current, action);
        response = Response.json({
          accepted: true,
          task_id: taskId,
          state,
          archived_at: null,
        });
        if (response.ok) controlStates.set(taskId, state);
      }
      if (response.ok) {
        try {
          const body = (await response.clone().json()) as {
            accepted?: boolean;
            state?: string;
          };
          if (body.accepted === true && typeof body.state === "string") {
            controlStates.set(taskId, body.state);
          }
        } catch {
          // A malformed receipt is handled by the client validation path.
        }
      }
      return response;
    }
    const taskMatch = /^\/api\/tasks\/([^/]+)$/.exec(path);
    if (taskMatch && (!init?.method || init.method === "GET")) {
      const taskId = decodeURIComponent(taskMatch[1]);
      const override = options.task?.(taskId);
      if (override) return override instanceof Promise ? override : override;
      const item = recentPage.items.find((candidate) => candidate.task_id === taskId);
      if (item) {
        return Response.json({
          ...item,
          state: currentState(item),
        } satisfies TaskSummary);
      }
      return Response.json(
        { error: { code: "NOT_FOUND", message: `unknown task: ${taskId}` } },
        { status: 404 },
      );
    }
    if (path === "/api/workbench/runs/web-1/config") {
      return Response.json(runConfig);
    }
    if (/^\/api\/tasks\/[^/]+\/events\/history$/.test(path)) {
      return Response.json({
        items: [
          { seq: 1, ts: date, event: "task_started", url: "https://fixture.example/" },
        ],
        total: 1,
        has_more: false,
        oldest_seq: 1,
        newest_seq: 1,
      } satisfies TaskEventHistoryPage);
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
    throw new Error(`Unexpected request: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
