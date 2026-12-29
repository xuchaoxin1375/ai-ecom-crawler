import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, focusManager } from "@tanstack/react-query";
import { Link, Route } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type {
  BuildAttributeAudit as AttributeAudit,
  BuildVisualEvidence as VisualEvidence,
  WorkbenchNode,
  WorkbenchStartPreview,
  WorkbenchTaskDetail,
  WorkbenchTaskRulesResponse,
  WorkbenchTaskRun,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchTaskDetailPage } from "./WorkbenchTaskDetailPage";

const date = "2026-11-29T10:00:00Z";

function run(
  overrides: Partial<WorkbenchTaskRun> & { task_id: string },
): WorkbenchTaskRun {
  const { task_id, ...rest } = overrides;
  return {
    task_id,
    run_kind: "production",
    state: "FINISHED",
    outcome: "COMPLETED",
    stop_reason: "NATURAL_END",
    stop_detail: null,
    counts: { valid_products: 12, failed_products: 1 },
    rule_id: "fixture-local",
    rule_version: "2026.11.21-1",
    collection_mode: "formal",
    result_validity: "CURRENT",
    result_validity_reason: null,
    started_at: date,
    finished_at: date,
    created_at: date,
    updated_at: date,
    can_continue: false,
    is_delivery: false,
    sample_url: null,
    sample_baseline_task_id: null,
    feedback_id: null,
    ...rest,
  };
}

function detail(overrides: Partial<WorkbenchTaskDetail> = {}): WorkbenchTaskDetail {
  const production = run({ task_id: "web-1", is_delivery: true });
  const sample = run({
    task_id: "web-sample",
    run_kind: "sample",
    outcome: "PARTIAL",
    result_validity: "CURRENT",
    counts: { valid_products: 1, failed_products: 0 },
    sample_url: "https://fixture.example/p1.html",
    sample_baseline_task_id: "web-1",
  });
  return {
    node: {
      node_id: "n-1",
      name: "fixture.example",
      parent_id: "g-1",
      path: "英国 / fixture.example",
      created_at: date,
      updated_at: date,
    },
    definition: {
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
      limits: {
        max_urls: 100,
        max_products: 20,
        max_seconds: 180,
        max_attempts: 2,
      },
      proxy: null,
      note: "任务备注",
    },
    build: null,
    rule: {
      rule_id: "fixture-local",
      active_version: "2026.11.22-2",
      task_version: "2026.11.21-1",
      task_status: "superseded",
      candidate_count: 1,
      needs_update: true,
      result_stale: false,
    },
    data: {
      validity: "CURRENT",
      current: {
        task_id: "web-1",
        state: "FINISHED",
        outcome: "COMPLETED",
        run_scope: "full",
        collection_mode: "formal",
        rule_version: "2026.11.21-1",
        created_at: date,
        finished_at: date,
        counts: { valid_products: 12, failed_products: 1 },
      },
      latest_run: null,
      export_run_id: "web-1",
      stale_export_run_id: null,
      exportable: true,
      reset_at: null,
      auxiliary: {
        trial: null,
        targeted: null,
        sample: {
          task_id: "web-sample",
          state: "FINISHED",
          outcome: "PARTIAL",
          run_scope: "sample",
          collection_mode: "formal",
          rule_version: "2026.11.21-1",
          created_at: date,
          finished_at: date,
          counts: { valid_products: 1, failed_products: 0 },
        },
      },
    },
    actions: {
      can_start: true,
      needs_onboarding: false,
      blocked_reason: null,
      can_edit: true,
      export_run_id: "web-1",
      export_source: "latest_production",
    },
    runs: [sample, production],
    run_total: 2,
    production_run_total: 1,
    sample_run_total: 1,
    latest_production_run: production,
    latest_sample_run: sample,
    ...overrides,
  };
}

function taskRules(value: WorkbenchTaskDetail): WorkbenchTaskRulesResponse {
  return {
    node_id: value.node.node_id,
    rule_id: value.definition.rule_id,
    current: {
      rule_id: value.definition.rule_id,
      rule_version: value.definition.rule_version,
      sha256: "a".repeat(64),
      path: "fixture.yaml",
      activated_at: date,
      created_at: date,
      source_build_id: null,
    },
    pending_update: null,
    latest_candidate: null,
    previous: null,
    can_restore: false,
    versions: [
      {
        rule_id: value.definition.rule_id,
        rule_version: value.definition.rule_version,
        sha256: "a".repeat(64),
        parent_version: null,
        status: "active",
        source_build_id: null,
        source_feedback_id: null,
        path: "fixture.yaml",
        created_at: date,
        activated_at: date,
        activated_by: "test",
        reviewed_by: null,
        reviewed_at: null,
        notes: null,
        is_current: true,
        validation_status: "PASSED",
        origin_task_id: value.node.node_id,
      },
    ],
    version_total: 1,
    candidates: [],
    activations: [],
    needs_update: false,
    result_stale: false,
  };
}

function startPreview(
  overrides: Partial<WorkbenchStartPreview> = {},
): WorkbenchStartPreview {
  const value = detail();
  return {
    node_id: value.node.node_id,
    name: value.node.name,
    kind: "production",
    definition: value.definition!,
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
      max_urls: "task",
      max_products: "task",
      max_seconds: "task",
    },
    scope: {
      entry_url: "https://fixture.example/",
      target_entry: "https://fixture.example/",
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

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubFetch(
  value: WorkbenchTaskDetail,
  options: {
    readOnly?: boolean;
    startTaskId?: string;
    startPreviewPayload?: WorkbenchStartPreview;
    buildPayload?: unknown;
    buildState?: string;
    builds?: unknown[];
    ruleSource?: unknown;
    rulesPayload?: WorkbenchTaskRulesResponse;
    messagesPayload?: Record<string, unknown>;
    ruleCleanupPreview?: Record<string, unknown>;
    ruleRunsPreview?: Record<string, unknown>;
    ruleBatchPreview?: Record<string, unknown>;
    analysis?: (url: string) => Response;
    exportResponse?: (url: string) => Response;
  } = {},
) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/analysis")) {
      if (options.analysis) return options.analysis(url);
      throw new Error(`unexpected fetch: ${url}`);
    }
    if (url.includes("/api/system")) {
      return json({
        runtime: { read_only: Boolean(options.readOnly) },
      });
    }
    if (url.includes("/api/workbench/state")) {
      return json({ revision: `${date}:0`, nodes: [] });
    }
    if (url.includes("/api/workbench/tree")) {
      const node: WorkbenchNode = {
        node_id: value.node.node_id,
        node_type: "task",
        parent_id: value.node.parent_id,
        name: value.node.name,
        sort_order: 0,
        created_at: date,
        updated_at: date,
        definition: value.definition,
        build: value.build,
        url_lock_reason: "",
      };
      return json({
        nodes: [
          {
            node_id: "g-1",
            node_type: "group",
            parent_id: null,
            name: "英国",
            sort_order: 0,
            created_at: date,
            updated_at: date,
            task_count: 1,
            running_count: 0,
          },
          node,
        ],
      });
    }
    if (url.includes("/api/builds?") && init?.method !== "POST") {
      if (options.builds) return json({ builds: options.builds });
      return json({
        builds: [
          {
            build_id: "build-1",
            site_key: "fixture.example",
            state: options.buildState ?? "FINISHED",
            outcome: "succeeded",
            mode: "build",
            session_id: "ses-1",
            workspace: "C:/tmp/build-1",
            reasoning_capture_enabled: true,
            rule: {
              rule_id: "fixture-local",
              rule_version: "2026.11.21-1",
              path: "fixture.yaml",
            },
            source_rule: null,
            candidate_rule: null,
            validation: { status: "PASSED" },
            error: null,
            created_at: date,
            updated_at: date,
            started_at: date,
            finished_at: date,
          },
          {
            build_id: "build-0",
            site_key: "fixture.example",
            state: options.buildState ?? "FINISHED",
            outcome: "failed",
            mode: "build",
            session_id: "ses-0",
            workspace: "C:/tmp/build-0",
            reasoning_capture_enabled: false,
            rule: {
              rule_id: "fixture-local",
              rule_version: "2026.11.20-1",
              path: "fixture.yaml",
            },
            source_rule: null,
            candidate_rule: null,
            validation: { status: "FAILED" },
            error: null,
            created_at: date,
            updated_at: date,
            started_at: date,
            finished_at: date,
          },
        ],
      });
    }
    if (url.includes("/messages")) {
      return json({
        build_id: "build-1",
        state: "FINISHED",
        live: false,
        messages: [],
        reasoning: [{ created_at: date, text: "先检查首页和商品页" }],
        reasoning_retained: true,
        timeline: [
          {
            kind: "reasoning",
            created_at: date,
            text: "先检查首页和商品页",
          },
        ],
        timeline_truncated: false,
        truncated: false,
        ...options.messagesPayload,
      });
    }
    if (url.includes("/api/builds/") && !url.includes("/messages")) {
      const state = options.buildState ?? "FINISHED";
      return json({
        build: options.buildPayload ?? {
          build_id: "build-1",
          site_key: "fixture.example",
          state,
          outcome: state === "FINISHED" ? "succeeded" : null,
          mode: "build",
          session_id: "ses-1",
          workspace: "C:/tmp/build-1",
          reasoning_capture_enabled: true,
          rule: {
            rule_id: "fixture-local",
            rule_version: "2026.11.21-1",
            path: "fixture.yaml",
          },
          source_rule: null,
          candidate_rule: null,
          validation: null,
          error: null,
          created_at: date,
          updated_at: date,
          started_at: date,
          finished_at: state === "FINISHED" ? date : null,
          events: [],
          pending_permissions: [],
          pending_dependencies: [],
          repairs: [],
          continuations: [],
          archive: null,
          archive_stats: null,
          catalog: null,
          trace_available: false,
          reasoning_live: false,
          reasoning_retained: false,
          repair_limit: 0,
          repair_round: 0,
        },
      });
    }
    if (url.includes(`/api/workbench/tasks/${value.node.node_id}/start-preview`)) {
      return json(options.startPreviewPayload ?? startPreview());
    }
    if (
      url.includes(`/api/workbench/tasks/${value.node.node_id}/start`) &&
      init?.method === "POST"
    ) {
      return json(
        {
          created: true,
          node_id: value.node.node_id,
          task: {
            task_id: options.startTaskId || "web-new",
            state: "QUEUED",
          },
        },
        202,
      );
    }
    if (url.includes("/versions/batch-cleanup-preview")) {
      return json(
        options.ruleBatchPreview ?? {
          rule_id: value.definition.rule_id,
          versions: ["2026.11.20-1"],
          items: [],
          blockers: {},
          warnings: {},
          deletable_versions: ["2026.11.20-1"],
          can_proceed: true,
          total_bytes: 1024,
        },
      );
    }
    if (url.includes("/versions/batch-cleanup") && init?.method === "POST") {
      return json({
        cleanup_id: "cln-batch",
        rule_id: value.definition.rule_id,
        versions: ["2026.11.19-1", "2026.11.20-1"],
        disposition: "trash",
        status: "DONE",
        total_bytes: 2048,
        moved_to_trash: true,
        trash_ids: ["tr-batch-1", "tr-batch-2"],
        residual_paths: [],
        results: [],
        run_cleanup: null,
      });
    }
    if (
      url.includes("/versions/") &&
      url.includes("/cleanup") &&
      init?.method === "POST"
    ) {
      return json({
        purged: false,
        moved_to_trash: true,
        cleanup_id: "rc-1",
        rule_id: value.definition.rule_id,
        rule_version: "2026.11.20-1",
        sha256: "b".repeat(64),
        path: "tasks/n-1/2026.11.20-1.yaml",
        bytes: 1024,
        file_removed: false,
        residual_path: null,
        disposition: "trash",
        trash_id: "tr-1",
        references: {
          tasks: 1,
          builds: 0,
          builds_active: 0,
          feedback: 0,
          site_rules: 0,
          workbench_defs: 0,
          activations: 1,
          child_versions: 0,
          samples: {},
        },
        run_cleanup: null,
      });
    }
    if (url.includes("/versions/runs-preview")) {
      return json(
        options.ruleRunsPreview ?? {
          rule_id: value.definition.rule_id,
          versions: ["2026.11.20-1"],
          run_ids: ["web-old"],
          run_count: 1,
          total_bytes: 1024,
          can_proceed: true,
          items: [
            {
              task_id: "web-old",
              state: "FINISHED",
              outcome: "COMPLETED",
              created_at: date,
              finished_at: date,
              bytes: 1024,
              files: 3,
              feedback_count: 0,
              active_builds: [],
              can_purge: true,
              blockers: [],
            },
          ],
        },
      );
    }
    if (url.includes("/versions/") && url.includes("/cleanup-preview")) {
      return json(
        options.ruleCleanupPreview ?? {
          rule_id: value.definition.rule_id,
          rule_version: "2026.11.20-1",
          sha256: "b".repeat(64),
          status: "superseded",
          path: "tasks/n-1/2026.11.20-1.yaml",
          file_exists: true,
          bytes: 1024,
          references: {
            tasks: 1,
            builds: 0,
            builds_active: 0,
            feedback: 0,
            site_rules: 0,
            workbench_defs: 0,
            activations: 1,
            child_versions: 0,
            samples: {},
          },
          blockers: [],
          warnings: [],
          can_purge: true,
          can_trash: true,
        },
      );
    }
    if (url.includes(`/api/workbench/tasks/${value.node.node_id}/rules`)) {
      return json(options.rulesPayload ?? taskRules(value));
    }
    if (
      url.includes(`/api/workbench/tasks/${value.node.node_id}/rule/activate`) &&
      init?.method === "POST"
    ) {
      return json({ activated: true });
    }
    if (url.includes(`/api/workbench/tasks/${value.node.node_id}/rule-source`)) {
      return json(
        options.ruleSource ?? {
          rule_id: "fixture-local",
          rule_version: "2026.11.21-1",
          sha256: "a".repeat(64),
          actual_sha256: "a".repeat(64),
          sha256_matches: true,
          status: "active",
          path: "fixture.yaml",
          content: 'rule_id: "fixture-local"\nrule_version: "2026.11.21-1"\n',
          format: "yaml",
          kind: "current",
          empty: false,
        },
      );
    }
    if (
      url.includes(`/api/workbench/tasks/${value.node.node_id}`) &&
      init?.method === "PATCH"
    ) {
      return json({
        definition: value.definition,
        node: {
          node_id: value.node.node_id,
          node_type: "task",
          parent_id: value.node.parent_id,
          name: value.node.name,
          sort_order: 0,
        },
        url_changed: false,
      });
    }
    if (url.includes(`/api/workbench/tasks/${value.node.node_id}/export`)) {
      if (options.exportResponse) return options.exportResponse(url);
      return new Response("zip", {
        status: 200,
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition": 'attachment; filename="task-export.zip"',
        },
      });
    }
    if (url.includes(`/api/workbench/tasks/${value.node.node_id}`)) {
      return json(value);
    }
    throw new Error(`unexpected fetch: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("shows task current data and auxiliary data", async () => {
  stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  expect(await screen.findByRole("heading", { name: "fixture.example" })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: "数据" }));
  expect(await screen.findByRole("heading", { name: "任务当前数据" })).toBeVisible();
  expect(screen.getByRole("button", { name: "导出当前数据" })).toBeVisible();
  expect(screen.getByText("当前数据")).toBeVisible();
  expect(screen.getByText("单商品样本")).toBeVisible();
  expect(screen.getByText("web-sample")).toBeVisible();
  expect(screen.getByRole("heading", { name: "数据维护" })).toBeVisible();
  expect(screen.getByRole("button", { name: "清空当前数据…" })).toBeVisible();
  expect(screen.getByRole("button", { name: "清理磁盘数据…" })).toBeVisible();
});

it("renders task configuration, production history and samples", async () => {
  stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  expect(await screen.findByRole("heading", { name: "fixture.example" })).toBeVisible();
  expect(screen.getByText(/英国 \/ fixture\.example/)).toBeVisible();
  expect(screen.getByText("当前规则 2026.11.22-2")).toBeVisible();
  expect(screen.getByText("规则更新待确认")).toBeVisible();
  expect(screen.getAllByText("web-1").length).toBeGreaterThan(0);
  expect(screen.getByText("默认导出")).toBeVisible();
  expect(screen.getByText("最近样本")).toBeVisible();
  expect(screen.getByText("https://fixture.example/p1.html")).toBeVisible();
  expect(screen.getByText("web-sample")).toBeVisible();
  expect(screen.getByText("任务备注")).toBeVisible();
  expect(
    screen
      .getAllByRole("link", { name: "web-1" })
      .some((link) => link.getAttribute("href") === "/tasks/web-1"),
  ).toBe(true);
  expect(
    screen.queryByRole("region", { name: "当前规则源码 YAML" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "查看当前规则源码" }));
  const sourceRegion = await screen.findByRole("region", {
    name: "当前规则源码 YAML",
  });
  await waitFor(() =>
    expect(sourceRegion).toHaveTextContent('rule_id: "fixture-local"'),
  );
});

it("opens the rules tab in place instead of navigating to the workbench", async () => {
  stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <>
      <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />
      <Route path="/workbench" element={<div>工作台页</div>} />
    </>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "规则与修复" }));
  expect(await screen.findByRole("heading", { name: "当前规则" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "规则版本" })).toBeVisible();
  expect(screen.getByRole("table")).toBeVisible();
  expect(screen.getByText("任务详情")).toBeInTheDocument();
  expect(screen.queryByText("工作台页")).not.toBeInTheDocument();
  expect(screen.getByRole("tab", { name: /规则/ })).toHaveAttribute(
    "aria-selected",
    "true",
  );
});

it("invalidates task feedback after applying a pending rule update", async () => {
  const base = detail();
  const rules = taskRules(base);
  const pending = {
    ...rules.versions[0]!,
    rule_version: "2026.11.22-2",
    sha256: "d".repeat(64),
    path: "fixture-2026.11.22-2.yaml",
    created_at: date,
    activated_at: null,
    status: "candidate" as const,
    source_build_id: "build-1",
    is_current: false,
    validation_status: "PASSED",
    origin_task_id: base.node.node_id,
  };
  const rulesPayload: WorkbenchTaskRulesResponse = {
    ...rules,
    pending_update: pending,
    latest_candidate: pending,
    candidates: [pending],
    versions: [...rules.versions, pending],
    version_total: rules.versions.length + 1,
    needs_update: true,
  };
  const fetchMock = stubFetch(base, { rulesPayload });
  const invalidate = vi.spyOn(QueryClient.prototype, "invalidateQueries");
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "规则与修复" }));
  fireEvent.click(await screen.findByRole("button", { name: "更新任务规则" }));
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/api/workbench/tasks/n-1/rule/activate"),
      expect.objectContaining({ method: "POST" }),
    );
  });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["task-feedback"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["site-feedback"] });
});

it("edits task basics from the detail header", async () => {
  const fetchMock = stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "编辑任务" }));
  const dialog = await screen.findByRole("dialog", { name: "编辑任务" });
  fireEvent.change(within(dialog).getByLabelText(/显示名称/), {
    target: { value: "fixture.example 新" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存任务" }));
  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).includes("/api/workbench/tasks/n-1") && init?.method === "PATCH",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body)).name).toBe("fixture.example 新");
  });
});

it("switches the current rule to a selected historical version", async () => {
  const base = detail();
  const rules = taskRules(base);
  const superseded = {
    ...rules.versions[0],
    rule_version: "2026.11.20-1",
    status: "superseded" as const,
    is_current: false,
    activated_at: date,
    created_at: date,
    validation_status: "PASSED",
  };
  const fetchMock = stubFetch(base, {
    rulesPayload: {
      ...rules,
      versions: [...rules.versions, superseded],
      version_total: 2,
    },
  });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  expect(await screen.findByRole("heading", { name: "当前规则" })).toBeVisible();
  const supersededCell = await screen.findByText("2026.11.20-1");
  const supersededRow = supersededCell.closest("tr");
  expect(supersededRow).not.toBeNull();
  fireEvent.click(
    within(supersededRow as HTMLElement).getByRole("button", {
      name: "设为当前",
    }),
  );
  expect(await screen.findByText("切换到规则 2026.11.20-1？")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "切换当前规则" }));

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).includes("/api/workbench/tasks/n-1/rule/switch-current") &&
        init?.method === "POST",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      rule_version: "2026.11.20-1",
      expected_current_version: "2026.11.21-1",
    });
  });
});

it("runs a selected historical rule version without moving the current rule", async () => {
  const base = detail();
  const rules = taskRules(base);
  const superseded = {
    ...rules.versions[0],
    rule_version: "2026.11.20-1",
    status: "superseded" as const,
    is_current: false,
    activated_at: date,
    created_at: date,
    validation_status: "PASSED",
  };
  const historicalPreview: WorkbenchStartPreview = startPreview({
    rule: {
      task_version: "2026.11.20-1",
      current_version: "2026.11.21-1",
      active_version: "2026.11.21-1",
      is_current: false,
      historical: true,
      status: "superseded",
      validation_status: "PASSED",
      needs_update: false,
      task_status: "active",
    },
    warnings: [
      {
        code: "HISTORICAL_RULE",
        message: "本次运行使用历史规则，结果会标记 STALE_RULE。",
        requires_ack: true,
      },
    ],
    requires_confirmation: true,
    requires_historical_ack: true,
    acknowledge: {
      stale_rule: false,
      historical_rule: true,
      unlimited_limits: false,
    },
  });
  const fetchMock = stubFetch(base, {
    rulesPayload: {
      ...rules,
      versions: [...rules.versions, superseded],
      version_total: 2,
    },
    startPreviewPayload: historicalPreview,
  });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  const supersededCell = await screen.findByText("2026.11.20-1");
  const supersededRow = supersededCell.closest("tr");
  expect(supersededRow).not.toBeNull();
  fireEvent.click(
    within(supersededRow as HTMLElement).getByRole("button", {
      name: "用此版本运行",
    }),
  );

  expect(
    await screen.findByText(
      "我确认使用历史规则启动，结果会标记 STALE_RULE，且不替换任务当前数据。",
    ),
  ).toBeVisible();
  expect(screen.getByText(/本次运行使用历史规则，结果会标记 STALE_RULE/)).toBeVisible();
  const previewCall = fetchMock.mock.calls.find(([url]) =>
    String(url).includes("start-preview"),
  );
  expect(String(previewCall?.[0])).toContain("rule_version=2026.11.20-1");
  expect(screen.getByText("fixture-local@2026.11.20-1")).toBeVisible();

  const confirm = await screen.findByRole("button", { name: "开始采集" });
  await waitFor(() => expect(confirm).toBeDisabled());
  fireEvent.click(screen.getByRole("checkbox", { name: /我确认使用历史规则启动/ }));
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
      rule_version: "2026.11.20-1",
      acknowledge_historical: true,
    });
  });
});

it("switches the rule list between table and card views", async () => {
  const base = detail();
  const rules = taskRules(base);
  const superseded = {
    ...rules.versions[0],
    rule_version: "2026.11.20-1",
    status: "superseded" as const,
    is_current: false,
    activated_at: date,
    created_at: date,
    validation_status: "PASSED",
  };
  stubFetch(base, {
    rulesPayload: {
      ...rules,
      versions: [...rules.versions, superseded],
      version_total: 2,
    },
  });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  expect(await screen.findByRole("table")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "卡片" }));
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  const sort = screen.getByLabelText("规则版本排序字段") as HTMLSelectElement;
  expect(sort.value).toBe("version");
  expect(screen.getByRole("button", { name: "降序" })).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "查看源码" }).length).toBeGreaterThan(0);
  fireEvent.change(sort, { target: { value: "status" } });
  expect(sort.value).toBe("status");
  fireEvent.click(screen.getByRole("button", { name: "降序" }));
  expect(screen.getByRole("button", { name: "升序" })).toBeInTheDocument();
  expect(
    window.localStorage.getItem("ecom.table.workbench-rule-versions.view.v1"),
  ).toBe("cards");

  fireEvent.click(screen.getByRole("button", { name: "表格" }));
  expect(await screen.findByRole("table")).toBeVisible();
});

it("deletes a single rule version after confirming the cleanup", async () => {
  const base = detail();
  const rules = taskRules(base);
  const superseded = {
    ...rules.versions[0],
    rule_version: "2026.11.20-1",
    status: "superseded" as const,
    is_current: false,
    activated_at: date,
    created_at: date,
    validation_status: "PASSED",
  };
  const fetchMock = stubFetch(base, {
    rulesPayload: {
      ...rules,
      versions: [...rules.versions, superseded],
      version_total: 2,
    },
  });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  const supersededCell = await screen.findByText("2026.11.20-1");
  const supersededRow = supersededCell.closest("tr");
  expect(supersededRow).not.toBeNull();
  fireEvent.click(
    within(supersededRow as HTMLElement).getByRole("button", {
      name: "删除规则版本 2026.11.20-1",
    }),
  );

  expect(await screen.findByText("删除规则版本")).toBeVisible();
  expect(await screen.findByText(/同时彻底删除关联运行（1 个）/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "移入回收站" }));

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).includes(
          "/api/rules/fixture-local/versions/2026.11.20-1/cleanup",
        ) && init?.method === "POST",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      disposition: "trash",
      accept_trash: true,
    });
  });
});

it("deletes selected rule versions in one batch", async () => {
  const base = detail();
  const rules = taskRules(base);
  const first = {
    ...rules.versions[0],
    rule_version: "2026.11.20-1",
    status: "superseded" as const,
    is_current: false,
    activated_at: date,
    created_at: date,
    validation_status: "PASSED",
  };
  const second = {
    ...rules.versions[0],
    rule_version: "2026.11.19-1",
    status: "rejected" as const,
    is_current: false,
    activated_at: null,
    created_at: date,
    validation_status: "FAILED",
  };
  const fetchMock = stubFetch(base, {
    rulesPayload: {
      ...rules,
      versions: [...rules.versions, first, second],
      version_total: 3,
    },
    ruleBatchPreview: {
      rule_id: "fixture-local",
      versions: ["2026.11.19-1", "2026.11.20-1"],
      items: [],
      blockers: {},
      warnings: {},
      deletable_versions: ["2026.11.19-1", "2026.11.20-1"],
      can_proceed: true,
      total_bytes: 2048,
    },
  });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  await screen.findByText("2026.11.20-1");
  fireEvent.click(screen.getByRole("checkbox", { name: "选择规则版本 2026.11.20-1" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "选择规则版本 2026.11.19-1" }));
  expect(await screen.findByText(/已选/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /删除所选（2）/ }));

  expect(
    await screen.findByRole("heading", { name: "删除所选规则版本" }),
  ).toBeVisible();
  const confirm = await screen.findByRole("button", {
    name: "删除 2 个版本",
  });
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/api/rules/fixture-local/versions/batch-cleanup") &&
        init?.method === "POST",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      versions: ["2026.11.19-1", "2026.11.20-1"],
      disposition: "trash",
    });
  });
});

it("C-3 refetches the current run analysis once when visibility returns", async () => {
  const current = run({
    task_id: "web-current",
    state: "RUNNING",
    outcome: null,
    result_validity: "PENDING",
    is_delivery: false,
  });
  let analysisCalls = 0;
  stubFetch(
    detail({
      runs: [current],
      production_run_total: 1,
      current_run: current,
      latest_production_run: current,
    }),
    {
      analysis: () => {
        analysisCalls += 1;
        return json({
          task_id: "web-current",
          runtime: null,
          scope: { state: "RUNNING" },
          requests: {
            available: false,
            total: 0,
            recent_per_minute: null,
            average_per_minute: 0,
            recent_window_seconds: 60,
            last_request_at: null,
          },
        });
      },
    },
  );
  focusManager.setFocused(true);
  try {
    renderPage(
      "/workbench/tasks/:nodeId",
      { pathname: "/workbench/tasks/n-1" },
      <WorkbenchTaskDetailPage />,
      <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
    );
    await waitFor(() => expect(analysisCalls).toBe(1));
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await waitFor(() => expect(analysisCalls).toBe(2));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 40));
    });
    expect(analysisCalls).toBe(2);
  } finally {
    focusManager.setFocused(undefined);
  }
});

it("separates the current run from history and the current result", async () => {
  const base = detail();
  const current = run({
    task_id: "web-current",
    state: "RUNNING",
    outcome: null,
    result_validity: "PENDING",
    is_delivery: false,
  });
  const currentResult = run({ task_id: "web-result", is_delivery: true });
  stubFetch(
    detail({
      runs: [current, currentResult],
      production_run_total: 2,
      current_run: current,
      current_result_run: currentResult,
      latest_production_run: current,
      actions: {
        ...base.actions,
        export_run_id: "web-result",
        export_source: "latest_production",
      },
    }),
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  const currentHeading = await screen.findByRole("heading", { name: "当前运行" });
  const currentSection = currentHeading.closest("section");
  expect(currentSection).not.toBeNull();
  const currentRow = within(currentSection!).getByText("web-current").closest("li");
  expect(currentRow).not.toBeNull();
  expect(within(currentRow!).getByText("当前")).toBeVisible();

  const historyHeading = screen.getByRole("heading", { name: "历史运行" });
  const historySection = historyHeading.closest("section");
  expect(historySection).not.toBeNull();
  const historyRow = within(historySection!).getByText("web-result").closest("li");
  expect(historyRow).not.toBeNull();
  expect(within(historyRow!).queryByText("当前")).not.toBeInTheDocument();
  expect(within(currentSection!).getByText(/当前导出结果来自/)).toBeVisible();
});

it("shows the empty task template before a rule is built", async () => {
  const base = detail();
  stubFetch(
    detail({
      definition: { ...base.definition, rule_id: "task-n-test", rule_version: "" },
      build: null,
      rule: {
        rule_id: "task-n-test",
        active_version: null,
        task_version: null,
        task_status: null,
        candidate_count: 0,
        needs_update: false,
        result_stale: false,
      },
      actions: {
        ...base.actions,
        needs_onboarding: true,
        export_run_id: null,
        export_source: null,
      },
      runs: [],
      run_total: 0,
      production_run_total: 0,
      sample_run_total: 0,
      current_run: null,
      current_result_run: null,
      latest_production_run: null,
      latest_sample_run: null,
    }),
    {
      ruleSource: {
        rule_id: "",
        rule_version: "",
        sha256: null,
        actual_sha256: null,
        sha256_matches: null,
        status: "draft",
        path: null,
        content: "# 空采集任务模板\ndiscovery: []\n",
        format: "yaml",
        kind: "template",
        empty: true,
      },
    },
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  expect(await screen.findByRole("heading", { name: "空采集任务模板" })).toBeVisible();
  expect(
    screen.queryByRole("region", { name: "空采集任务模板 YAML" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "查看空模板" }));
  const templateRegion = await screen.findByRole("region", {
    name: "空采集任务模板 YAML",
  });
  await waitFor(() => expect(templateRegion).toHaveTextContent("# 空采集任务模板"));
});

it("does not render build Agent activity on task detail", async () => {
  stubFetch(
    detail({
      build: { build_id: "build-1", state: "FINISHED", outcome: "succeeded" },
    }),
    {
      buildPayload: {
        build_id: "build-1",
        state: "FINISHED",
        outcome: "succeeded",
        reasoning_capture_enabled: true,
        updated_at: date,
      },
    },
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByRole("heading", { name: "fixture.example" })).toBeVisible();
  expect(screen.queryByText("Agent 活动摘要")).not.toBeInTheDocument();
  expect(
    screen.queryByText("先检查首页和商品页，再选择 stealth 引擎。"),
  ).not.toBeInTheDocument();
});

it("shows manual rule identity and draft entry on task overview", async () => {
  const manual = detail({
    rule: { ...detail().rule, rule_kind: "manual" },
  });
  stubFetch(manual);
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText("通用采集规则")).toBeVisible();
  expect(screen.getByRole("button", { name: "管理通用采集草稿" })).toBeVisible();
});

it("explains manual rules in the empty agent activity view", async () => {
  const manual = detail({
    rule: { ...detail().rule, rule_kind: "manual" },
  });
  stubFetch(manual, { builds: [] });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=agent" },
    <WorkbenchTaskDetailPage />,
  );

  expect(
    await screen.findByText(
      "当前任务使用通用采集规则，由通用采集编辑器和 manual 运行产生结果，不经过构建 Agent。",
    ),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "查看通用采集规则" })).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "接入并生成规则" }),
  ).not.toBeInTheDocument();
});

it("does not offer onboarding when an existing rule has no build records", async () => {
  stubFetch(detail(), { builds: [] });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=agent" },
    <WorkbenchTaskDetailPage />,
  );

  expect(
    await screen.findByText("任务已有生效规则，但没有可查看的构建记录。"),
  ).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "接入并生成规则" }),
  ).not.toBeInTheDocument();
});

it("keeps onboarding for a task without a rule", async () => {
  const base = detail();
  const noRule = detail({
    definition: { ...base.definition, rule_id: "", rule_version: "" },
    rule: {
      ...base.rule,
      rule_id: "",
      active_version: null,
      task_version: null,
      task_status: null,
      rule_kind: null,
      candidate_count: 0,
      needs_update: false,
      result_stale: false,
    },
    actions: { ...base.actions, can_start: true, needs_onboarding: true },
  });
  stubFetch(noRule, { builds: [] });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=agent" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByRole("button", { name: "接入并生成规则" })).toBeVisible();
  expect(
    screen.queryByRole("button", { name: "查看通用采集规则" }),
  ).not.toBeInTheDocument();
});

it("shows the agent activity timeline from task builds", async () => {
  stubFetch(
    detail({
      build: { build_id: "build-1", state: "FINISHED", outcome: "succeeded" },
    }),
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=agent" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText("Agent 对话")).toBeVisible();
  expect(await screen.findByText("先检查首页和商品页")).toBeVisible();
  expect(screen.getAllByText(/规则 2026\.11\.21-1/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/规则 2026\.11\.20-1/).length).toBeGreaterThan(0);
});

it("shows validating state in the agent build selector and composer", async () => {
  stubFetch(
    detail({
      build: { build_id: "build-1", state: "VALIDATING", outcome: null },
    }),
    { buildState: "VALIDATING" },
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=agent" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText(/build-1 · .* · 验证中/)).toBeVisible();
  expect(await screen.findByText(/Agent 已完成，主机验证中/)).toBeVisible();
  expect(screen.queryByText("实时")).not.toBeInTheDocument();
});

it("opens attribute audit and visual evidence in agent activity tabs", async () => {
  const audit: AttributeAudit = {
    available: true,
    status: "complete",
    groups: [
      {
        label: "Talla",
        kind: "option",
        values: ["S", "M"],
        extracted_values: ["S", "M"],
        status: "complete",
      },
    ],
  };
  const visual: VisualEvidence = {
    available: true,
    status: "complete",
    items: [
      {
        kind: "screenshot",
        name: "product-viewport.png",
        url: "/api/builds/build-1/visual/product-viewport.png",
        bytes: 1200,
        content_type: "image/png",
      },
    ],
  };
  stubFetch(
    detail({
      build: { build_id: "build-1", state: "FINISHED", outcome: "succeeded" },
    }),
    { messagesPayload: { attribute_audit: audit, visual_evidence: visual } },
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=agent" },
    <WorkbenchTaskDetailPage />,
  );

  fireEvent.click(await screen.findByRole("tab", { name: "属性审阅" }));
  expect(
    within(screen.getByRole("tabpanel", { name: "属性审阅" })).getByText("Talla"),
  ).toBeVisible();

  fireEvent.click(screen.getByRole("tab", { name: "视觉证据" }));
  expect(
    within(screen.getByRole("tabpanel", { name: "视觉证据" })).getByRole("button", {
      name: "查看商品页截图：product-viewport.png",
    }),
  ).toBeVisible();
});

it("starts a new run from the task detail page", async () => {
  const fetchMock = stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "新建运行" }));
  const dialog = await screen.findByRole("dialog");
  expect(await within(dialog).findByText("fixture-local@2026.11.21-1")).toBeVisible();
  const confirm = within(dialog).getByRole("button", { name: "开始采集" });
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);
  expect(await screen.findByText("运行详情页")).toBeInTheDocument();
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

it("disables start with a blocked reason", async () => {
  stubFetch(
    detail({
      actions: {
        can_start: false,
        needs_onboarding: false,
        blocked_reason: "任务已有运行在运行中：web-active",
        can_edit: true,
        export_run_id: "web-1",
        export_source: "latest_production",
      },
    }),
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText("任务已有运行在运行中：web-active")).toBeVisible();
  expect(screen.getByRole("button", { name: "新建运行" })).toBeDisabled();
});

it("loads current data and enables actions when the same run finishes", async () => {
  const completedRun = run({ task_id: "web-1", is_delivery: true });
  const running = run({
    task_id: "web-1",
    state: "RUNNING",
    outcome: null,
    finished_at: null,
    result_validity: null,
  });
  const completed = detail({
    current_run: completedRun,
    latest_production_run: completedRun,
    latest_sample_run: null,
    runs: [completedRun],
  });
  const active = detail({
    current_run: running,
    latest_production_run: running,
    latest_sample_run: null,
    runs: [running],
    data: {
      ...completed.data!,
      validity: "EMPTY",
      current: null,
      export_run_id: null,
      exportable: false,
    },
    actions: {
      ...completed.actions,
      can_start: false,
      blocked_reason: "任务已有运行在运行中：web-1",
      export_run_id: null,
      export_source: null,
    },
  });
  let finished = false;
  const fetchMock = stubFetch(active);
  const fallback = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (input, init) => {
    const url = String(input);
    if (url === "/api/workbench/state?node_id=n-1") {
      const current = finished ? completedRun : running;
      return json({
        revision: `${date}:1`,
        nodes: [
          {
            node_id: "n-1",
            parent_id: "g-1",
            current_run: {
              task_id: current.task_id,
              state: current.state,
              outcome: current.outcome,
              updated_at: date,
            },
            latest_sample_run: null,
            build: null,
          },
        ],
      });
    }
    if (url.split("?")[0] === "/api/workbench/tasks/n-1") {
      return json(finished ? completed : active);
    }
    return fallback(input, init);
  });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  const start = await screen.findByRole("button", { name: "新建运行" });
  const exportButton = screen.getByRole("button", { name: "导出任务结果" });
  expect(start).toBeDisabled();
  expect(exportButton).toBeDisabled();
  finished = true;

  await waitFor(() => expect(start).toBeEnabled(), { timeout: 3_500 });
  expect(exportButton).toBeEnabled();
  fireEvent.click(screen.getByRole("tab", { name: "数据" }));
  expect(await screen.findByRole("button", { name: "导出当前数据" })).toBeEnabled();
});

it("enables default export for current partial data and keeps explicit run export", async () => {
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    writable: true,
    value: vi.fn(() => "blob:export"),
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    writable: true,
    value: vi.fn(),
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const base = detail();
  const partialRun = run({
    task_id: "web-partial",
    outcome: "PARTIAL",
    is_delivery: true,
    result_validity: "PARTIAL",
  });
  const exportUrls: string[] = [];
  stubFetch(
    detail({
      data: {
        validity: "PARTIAL",
        current: {
          task_id: "web-partial",
          state: "FINISHED",
          outcome: "PARTIAL",
          run_scope: "full",
          collection_mode: "formal",
          rule_version: "2026.11.21-1",
          created_at: date,
          finished_at: date,
          counts: { valid_products: 12, failed_products: 1 },
        },
        latest_run: null,
        export_run_id: "web-partial",
        stale_export_run_id: null,
        exportable: true,
        reset_at: null,
        auxiliary: { trial: null, targeted: null, sample: null },
      },
      actions: {
        ...base.actions,
        export_run_id: "web-partial",
        export_source: "latest_production",
      },
      runs: [partialRun],
      run_total: 1,
      production_run_total: 1,
      sample_run_total: 0,
      latest_production_run: partialRun,
      latest_sample_run: null,
      current_run: partialRun,
      current_result_run: partialRun,
    }),
    {
      exportResponse: (url) => {
        exportUrls.push(url);
        return new Response("zip", {
          status: 200,
          headers: {
            "Content-Type": "application/zip",
            "Content-Disposition": 'attachment; filename="task-export.zip"',
          },
        });
      },
    },
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  const headerExport = await screen.findByRole("button", { name: "导出任务结果" });
  expect(headerExport).toBeEnabled();
  fireEvent.click(headerExport);
  await waitFor(() => expect(exportUrls).toEqual(["/api/workbench/tasks/n-1/export"]));
  await waitFor(() => expect(headerExport).toBeEnabled());
  fireEvent.click(screen.getByRole("tab", { name: "数据" }));
  const partialExport = await screen.findByRole("button", {
    name: "导出部分数据",
  });
  await waitFor(() => expect(partialExport).toBeEnabled());
  fireEvent.click(partialExport);
  await waitFor(() =>
    expect(exportUrls).toEqual([
      "/api/workbench/tasks/n-1/export",
      "/api/workbench/tasks/n-1/export?partial=true&run_id=web-partial",
    ]),
  );
});

it("disables header default export for stale rule data and points to the data tab", async () => {
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    writable: true,
    value: vi.fn(() => "blob:export"),
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    writable: true,
    value: vi.fn(),
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const base = detail();
  const staleRun = run({
    task_id: "web-old",
    result_validity: "STALE_RULE",
  });
  const exportUrls: string[] = [];
  const fetchMock = stubFetch(
    detail({
      data: {
        validity: "STALE_RULE",
        current: {
          ...base.data!.current!,
          task_id: "web-old",
        },
        latest_run: null,
        export_run_id: null,
        stale_export_run_id: "web-old",
        exportable: true,
        reset_at: null,
        auxiliary: { trial: null, targeted: null, sample: null },
      },
      actions: {
        ...base.actions,
        export_run_id: null,
        export_source: null,
      },
      runs: [staleRun],
      run_total: 1,
      production_run_total: 1,
      sample_run_total: 0,
      latest_production_run: staleRun,
      latest_sample_run: null,
      current_run: staleRun,
      current_result_run: staleRun,
    }),
    {
      exportResponse: (url) => {
        exportUrls.push(url);
        return new Response("zip", {
          status: 200,
          headers: {
            "Content-Type": "application/zip",
            "Content-Disposition": 'attachment; filename="task-export.zip"',
          },
        });
      },
    },
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  const headerExport = await screen.findByRole("button", { name: "导出任务结果" });
  expect(headerExport).toBeDisabled();
  expect(headerExport).toHaveAttribute(
    "title",
    "当前数据来自旧规则；请到「数据」页签导出旧规则数据。",
  );
  fireEvent.click(headerExport);
  expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/export"))).toBe(
    false,
  );
  fireEvent.click(screen.getByRole("tab", { name: "数据" }));
  const staleExport = await screen.findByRole("button", { name: "导出旧规则数据" });
  fireEvent.click(staleExport);
  await waitFor(() =>
    expect(exportUrls).toEqual(["/api/workbench/tasks/n-1/export?run_id=web-old"]),
  );
});

it("disables start in read-only mode", async () => {
  stubFetch(detail(), { readOnly: true });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText(/当前是只读服务/)).toBeVisible();
  expect(screen.getByRole("button", { name: "新建运行" })).toBeDisabled();
});

it("opens the start dialog from the activation return context without starting", async () => {
  const fetchMock = stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?start=1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByRole("dialog", { name: "开始采集？" })).toBeVisible();
  expect(
    fetchMock.mock.calls.some(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks/n-1/start") &&
        init?.method === "POST",
    ),
  ).toBe(false);
});

it("opens the start dialog when in-place navigation adds start=1", async () => {
  const fetchMock = stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
    <>
      <WorkbenchTaskDetailPage />
      <Link to="/workbench/tasks/n-1?start=1">返回任务启动</Link>
    </>,
  );

  expect(await screen.findByRole("heading", { name: "当前规则" })).toBeVisible();
  fireEvent.click(screen.getByRole("link", { name: "返回任务启动" }));
  expect(await screen.findByRole("dialog", { name: "开始采集？" })).toBeVisible();
  expect(
    fetchMock.mock.calls.some(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks/n-1/start") &&
        init?.method === "POST",
    ),
  ).toBe(false);
});
