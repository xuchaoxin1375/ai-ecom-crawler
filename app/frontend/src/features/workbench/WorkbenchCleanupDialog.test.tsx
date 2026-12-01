import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type {
  WorkbenchBatchCleanupPreview,
  WorkbenchCleanupComponent,
  WorkbenchCleanupLevelOption,
  WorkbenchDefinitionCleanupPreview,
  WorkbenchGroupCleanupPreview,
  WorkbenchRunCleanupPreview,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchCleanupDialog } from "./WorkbenchCleanupDialog";

afterEach(() => vi.unstubAllGlobals());

function level(
  overrides: Partial<WorkbenchCleanupLevelOption> & {
    level: WorkbenchCleanupLevelOption["level"];
  },
): WorkbenchCleanupLevelOption {
  return {
    available: true,
    frees_bytes: 512,
    frees_files: 1,
    process_bytes: 512,
    process_files: 1,
    trash_bytes: 0,
    trash_files: 0,
    blockers: [],
    requires: [],
    ...overrides,
  };
}

function component(
  overrides: Partial<WorkbenchCleanupComponent> & {
    id: string;
    label: string;
    parent: string;
  },
): WorkbenchCleanupComponent {
  return {
    scope: "run",
    available: true,
    bytes: 0,
    files: 0,
    space_class: "small",
    space_hint: "",
    blocks_continue: false,
    blockers: [],
    requires: [],
    requires_trash: [],
    requires_purge: [],
    forced_with: [],
    deletes: [],
    keeps: [],
    ...overrides,
  };
}

function componentsFor(
  options: {
    taskBlocked?: boolean;
    runPurge?: string[];
    taskPurge?: string[];
    feedback?: number;
    links?: boolean;
  } = {},
): WorkbenchCleanupComponent[] {
  const taskBlocked = options.taskBlocked ?? false;
  return [
    component({
      id: "process.logs",
      label: "日志与事件",
      parent: "process",
      bytes: 512,
      files: 1,
    }),
    component({
      id: "process.products",
      label: "商品流与工作项",
      parent: "process",
      available: false,
    }),
    component({
      id: "process.requests",
      label: "请求记录",
      parent: "process",
      available: false,
    }),
    component({
      id: "process.progress",
      label: "进度与适配器上下文",
      parent: "process",
      available: false,
    }),
    component({
      id: "process.cache",
      label: "浏览器缓存",
      parent: "process",
      bytes: 512,
      files: 1,
      space_class: "large",
    }),
    component({
      id: "results.csv",
      label: "商品 CSV",
      parent: "results",
      bytes: 512,
      files: 1,
      space_class: "deliverable",
      requires: ["accept_unrecoverable"],
    }),
    component({
      id: "results.records",
      label: "明细与 URL",
      parent: "results",
      available: false,
    }),
    component({
      id: "results.export",
      label: "导出文件",
      parent: "results",
      available: false,
    }),
    component({
      id: "results.diagnostics",
      label: "诊断文件",
      parent: "results",
      available: false,
    }),
    component({
      id: "summary.current",
      label: "当前运行摘要",
      parent: "summary",
      available: false,
    }),
    component({
      id: "summary.previous",
      label: "上一次运行摘要",
      parent: "summary",
      available: false,
    }),
    component({
      id: "summary.run",
      label: "运行摘要副本",
      parent: "summary",
      available: false,
    }),
    component({ id: "other", label: "其他文件", parent: "other", available: false }),
    component({
      id: "feedback",
      label: "验收反馈",
      parent: "links",
      available: (options.feedback ?? 0) > 0 && !taskBlocked,
      requires: ["accept_unrecoverable"],
    }),
    component({
      id: "batch_links",
      label: "分组关联",
      parent: "links",
      available: Boolean(options.links) && !taskBlocked,
      requires: ["accept_delivery_impact"],
    }),
    component({
      id: "run_record",
      label: "运行记录",
      parent: "records",
      bytes: 1024,
      files: 2,
      space_class: "total",
      available: !taskBlocked,
      requires_trash: ["accept_trash"],
      requires_purge: options.runPurge ?? ["accept_unrecoverable"],
    }),
    component({
      id: "task_config",
      label: "任务配置和树节点",
      parent: "records",
      scope: "task",
      space_class: "none",
      available: !taskBlocked,
      requires_trash: ["accept_trash"],
      requires_purge: options.taskPurge ?? ["confirm_name"],
    }),
    component({
      id: "rule_files",
      label: "规则文件",
      parent: "rule",
      scope: "shared",
      available: false,
      blockers: ["规则文件清理尚未接入"],
    }),
    component({
      id: "build_workspace",
      label: "构建工作区",
      parent: "build",
      scope: "build",
      available: false,
      blockers: ["构建工作区清理尚未接入"],
    }),
  ];
}

function nodePreview(
  overrides: Partial<WorkbenchDefinitionCleanupPreview> = {},
): WorkbenchDefinitionCleanupPreview {
  return {
    node_id: "n-1",
    name: "fixture.example",
    task_ids: ["web-1"],
    runs: [
      {
        task_id: "web-1",
        plan_id: "fixture",
        plan_version: "2026.11.29-1",
        state: "FINISHED",
        outcome: "COMPLETED",
        archived: false,
        counts: { valid_products: 1 },
        created_at: "2026-11-29T00:00:00Z",
        started_at: "2026-11-29T00:00:01Z",
        finished_at: "2026-11-29T00:01:00Z",
        details_cleared_at: null,
        results_cleared_at: null,
        feedback_count: 0,
        can_continue: false,
        current_delivery: false,
        bytes: 512,
        files: 1,
      },
    ],
    run_count: 1,
    active_count: 0,
    feedback_ids: [],
    feedback_count: 0,
    batch_links: [],
    can_remove_task: true,
    can_delete: true,
    can_purge_runs: true,
    blockers: [],
    bytes: 1024,
    files: 2,
    target_type: "task",
    components: componentsFor({ taskPurge: ["confirm_name", "accept_unrecoverable"] }),
    bytes_by_category: { process: 512, results: 512, summary: 0, other: 0 },
    files_by_category: { process: 1, results: 1, summary: 0, other: 0 },
    levels: [
      level({ level: "details" }),
      level({ level: "results", requires: ["accept_unrecoverable"] }),
      level({
        level: "remove_task",
        frees_bytes: 0,
        frees_files: 0,
        process_bytes: 0,
        process_files: 0,
        trash_bytes: 0,
        trash_files: 0,
        requires: ["confirm_name"],
        requires_trash: ["accept_trash"],
        requires_purge: ["confirm_name"],
      }),
      level({
        level: "delete_task",
        frees_bytes: 1024,
        frees_files: 2,
        process_bytes: 512,
        process_files: 1,
        trash_bytes: 512,
        trash_files: 1,
        requires: ["accept_unrecoverable", "confirm_name"],
        requires_trash: ["accept_trash"],
        requires_purge: ["accept_unrecoverable", "confirm_name"],
      }),
    ],
    ...overrides,
  };
}

function groupPreview(
  overrides: Partial<WorkbenchGroupCleanupPreview> = {},
): WorkbenchGroupCleanupPreview {
  const base = nodePreview();
  return {
    ...base,
    node_id: "g-1",
    name: "法国",
    node_ids: ["n-1", "n-2"],
    task_count: 2,
    task_ids: ["web-1", "web-2"],
    runs: [
      {
        ...base.runs[0],
        node_id: "n-1",
        node_name: "fixture.example",
      },
      {
        ...base.runs[0],
        task_id: "web-2",
        node_id: "n-2",
        node_name: "fixture-copy",
      },
    ],
    run_count: 2,
    target_type: "group",
    ...overrides,
  };
}

function runPreview(
  overrides: Partial<WorkbenchRunCleanupPreview> = {},
): WorkbenchRunCleanupPreview {
  return {
    task_id: "web-1",
    plan_id: "fixture",
    plan_version: "2026.11.29-1",
    state: "FINISHED",
    outcome: "COMPLETED",
    archived: false,
    counts: { valid_products: 1 },
    created_at: "2026-11-29T00:00:00Z",
    started_at: "2026-11-29T00:00:01Z",
    finished_at: "2026-11-29T00:01:00Z",
    details_cleared_at: null,
    results_cleared_at: null,
    feedback_ids: [],
    feedback_count: 0,
    batch_links: [],
    can_purge: true,
    blockers: [],
    bytes: 1024,
    files: 2,
    target_type: "run",
    components: componentsFor({
      feedback: overrides.feedback_count ?? 0,
      links: Boolean(overrides.batch_links?.length),
      runPurge: [
        ...((overrides.feedback_count ?? 0) > 0 ? ["purge_feedback"] : []),
        ...(overrides.batch_links?.length ? ["detach_batch"] : []),
        "accept_unrecoverable",
      ],
    }),
    bytes_by_category: { process: 512, results: 512, summary: 0, other: 0 },
    files_by_category: { process: 1, results: 1, summary: 0, other: 0 },
    can_continue: false,
    current_delivery: false,
    levels: [
      level({ level: "details" }),
      level({ level: "results", requires: ["accept_unrecoverable"] }),
      level({
        level: "delete_run",
        frees_bytes: 1024,
        frees_files: 2,
        process_bytes: 512,
        process_files: 1,
        trash_bytes: 512,
        trash_files: 1,
        requires: ["accept_unrecoverable"],
        requires_trash: ["accept_trash"],
        requires_purge: ["accept_unrecoverable"],
      }),
    ],
    ...overrides,
  };
}

it("cleans process data by default", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/workbench/nodes/n-1/cleanup-preview") {
      return Response.json(nodePreview());
    }
    if (path === "/api/workbench/nodes/n-1/cleanup" && init?.method === "POST") {
      return Response.json({
        cleaned: true,
        level: "details",
        bytes: 512,
        files: 1,
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "node", nodeId: "n-1", name: "fixture.example" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  expect(await screen.findByRole("radio", { name: /清理过程数据/ })).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "清理过程数据" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/workbench/nodes/n-1/cleanup" && init?.method === "POST",
  );
  const body = JSON.parse(String(post?.[1]?.body));
  expect(body).toMatchObject({ level: "details" });
  expect(body.request_id).toMatch(/^cleanup-node-/);
  expect(onCompleted.mock.calls[0][1]).toMatchObject({
    level: "details",
    deleted: false,
  });
});

it("warns before purging a run and includes impact flags", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/tasks/web-1/cleanup-preview") {
      return Response.json(
        runPreview({
          feedback_ids: ["fb-1"],
          feedback_count: 1,
          batch_links: [
            {
              batch_id: "b-1",
              site_key: "fixture.example",
              task_id: "web-1",
              field: "delivery_task_id",
            },
          ],
          current_delivery: true,
          levels: [
            level({ level: "details" }),
            level({
              level: "results",
              requires: [
                "accept_delivery_impact",
                "accept_feedback_impact",
                "accept_unrecoverable",
              ],
            }),
            level({
              level: "delete_run",
              frees_bytes: 1024,
              frees_files: 2,
              process_bytes: 512,
              process_files: 1,
              trash_bytes: 512,
              trash_files: 1,
              requires: ["purge_feedback", "detach_batch", "accept_unrecoverable"],
              requires_trash: ["detach_batch", "accept_trash"],
              requires_purge: [
                "purge_feedback",
                "detach_batch",
                "accept_unrecoverable",
              ],
            }),
          ],
        }),
      );
    }
    if (path === "/api/tasks/web-1/cleanup" && init?.method === "POST") {
      return Response.json({
        purged: true,
        level: "delete_run",
        task_id: "web-1",
        bytes: 1024,
        files: 2,
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "run", taskId: "web-1", name: "fixture.example" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  fireEvent.click(await screen.findByRole("radio", { name: /删除运行记录/ }));
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  expect(screen.getByText("彻底删除后不能恢复。")).toBeVisible();
  expect(screen.getByText(/同时删除 1 条验收反馈/)).toBeVisible();
  expect(screen.getByText(/会解除分组关联/)).toBeVisible();
  expect(
    screen.getByRole("checkbox", { name: "我已了解彻底删除不可恢复" }),
  ).not.toBeChecked();
  expect(screen.getByText("勾选后直接执行；不勾选会先弹出警告确认。")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "彻底删除" }));
  const warning = await screen.findByRole("dialog", { name: /彻底删除「/ });
  expect(within(warning).getByText(/不会进入回收站/)).toBeVisible();
  fireEvent.click(within(warning).getByRole("button", { name: "彻底删除" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/tasks/web-1/cleanup" && init?.method === "POST",
  );
  const body = JSON.parse(String(post?.[1]?.body));
  expect(body).toMatchObject({
    level: "delete_run",
    disposition: "purge",
    purge_feedback: true,
    detach_batch: true,
    accept_unrecoverable: true,
  });
  expect(onCompleted.mock.calls[0][1]).toMatchObject({
    level: "delete_run",
    deleted: true,
  });
});

it("skips the purge warning when the irreversible action is acknowledged", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/workbench/nodes/n-1/cleanup-preview") {
      return Response.json(nodePreview());
    }
    if (path === "/api/workbench/nodes/n-1/cleanup" && init?.method === "POST") {
      return Response.json({
        deleted: true,
        level: "delete_task",
        bytes: 1024,
        files: 2,
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "node", nodeId: "n-1", name: "fixture.example" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  fireEvent.click(await screen.findByRole("radio", { name: /删除任务及全部数据/ }));
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "我已了解彻底删除不可恢复" }));
  fireEvent.click(screen.getByRole("button", { name: "彻底删除" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  expect(screen.queryByRole("dialog", { name: /彻底删除「/ })).not.toBeInTheDocument();
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/workbench/nodes/n-1/cleanup" && init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    level: "delete_task",
    disposition: "purge",
    confirm_name: "fixture.example",
    accept_unrecoverable: true,
  });
});

it("re-arms the purge warning after switching disposition", async () => {
  const fetchMock = vi.fn(async (url: string) => {
    const path = url.split("?")[0];
    if (path === "/api/workbench/nodes/n-1/cleanup-preview") {
      return Response.json(nodePreview());
    }
    throw new Error(`Unexpected request: GET ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "node", nodeId: "n-1", name: "fixture.example" }}
      onOpenChange={() => undefined}
      onCompleted={() => undefined}
    />,
  );

  fireEvent.click(await screen.findByRole("radio", { name: /删除任务及全部数据/ }));
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "我已了解彻底删除不可恢复" }));
  fireEvent.click(screen.getByRole("radio", { name: "移入回收站" }));
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  expect(
    screen.getByRole("checkbox", { name: "我已了解彻底删除不可恢复" }),
  ).not.toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "彻底删除" }));

  expect(await screen.findByRole("dialog", { name: /彻底删除「/ })).toBeVisible();
});

it("warns before purging a task without typing the name", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/workbench/nodes/n-1/cleanup-preview") {
      return Response.json(nodePreview());
    }
    if (path === "/api/workbench/nodes/n-1/cleanup" && init?.method === "POST") {
      return Response.json({
        deleted: true,
        level: "delete_task",
        bytes: 1024,
        files: 2,
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "node", nodeId: "n-1", name: "fixture.example" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  fireEvent.click(await screen.findByRole("radio", { name: /删除任务及全部数据/ }));
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  const confirm = screen.getByRole("button", { name: "彻底删除" });
  expect(confirm).toBeEnabled();
  expect(screen.queryByLabelText(/输入任务名称/)).not.toBeInTheDocument();
  fireEvent.click(confirm);
  const warning = await screen.findByRole("dialog", { name: /彻底删除「/ });
  fireEvent.click(within(warning).getByRole("button", { name: "彻底删除" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/workbench/nodes/n-1/cleanup" && init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    level: "delete_task",
    disposition: "purge",
    confirm_name: "fixture.example",
    accept_unrecoverable: true,
  });
});

it("moves a run to trash by default", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/tasks/web-1/cleanup-preview") {
      return Response.json(runPreview());
    }
    if (path === "/api/tasks/web-1/cleanup" && init?.method === "POST") {
      return Response.json({
        deleted: true,
        disposition: "trash",
        trash_id: "tr-1",
        trash_bytes: 512,
        level: "delete_run",
        task_id: "web-1",
        bytes: 512,
        files: 1,
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "run", taskId: "web-1", name: "fixture.example" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  fireEvent.click(await screen.findByRole("radio", { name: /删除运行记录/ }));
  expect(screen.getByText("删除记录会移入回收站，可在「回收站」还原。")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "移入回收站" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/tasks/web-1/cleanup" && init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    level: "delete_run",
    disposition: "trash",
    accept_trash: true,
  });
  expect(onCompleted.mock.calls[0][1]).toMatchObject({
    level: "delete_run",
    deleted: true,
    trash: true,
    trashBytes: 512,
  });
});

function batchPreview(
  overrides: Partial<WorkbenchBatchCleanupPreview> = {},
): WorkbenchBatchCleanupPreview {
  const base = nodePreview();
  return {
    ...base,
    node_id: undefined,
    name: "2 个运行",
    target_type: "runs",
    components: componentsFor({
      runPurge: ["accept_unrecoverable"],
      taskPurge: ["confirm_phrase", "accept_unrecoverable"],
    }),
    node_ids: [],
    nodes: [],
    task_ids: ["web-1", "web-2"],
    runs: [
      { ...base.runs[0], task_id: "web-1", node_name: "fixture.example" },
      { ...base.runs[0], task_id: "web-2", node_name: "fixture-copy" },
    ],
    run_count: 2,
    levels: [
      level({ level: "details" }),
      level({ level: "results", requires: ["accept_unrecoverable"] }),
      level({
        level: "delete_run",
        frees_bytes: 1024,
        frees_files: 2,
        process_bytes: 512,
        process_files: 1,
        trash_bytes: 512,
        trash_files: 1,
        requires: ["accept_unrecoverable"],
        requires_trash: ["accept_trash"],
        requires_purge: ["confirm_phrase"],
      }),
    ],
    ...overrides,
  };
}

it("moves selected runs to trash in one batch", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/tasks/batch/cleanup-preview") {
      return Response.json(batchPreview());
    }
    if (path === "/api/tasks/batch/cleanup" && init?.method === "POST") {
      return Response.json({
        deleted: true,
        disposition: "trash",
        level: "delete_run",
        task_ids: ["web-1", "web-2"],
        trash_ids: ["tr-1", "tr-2"],
        trash_bytes: 512,
        bytes: 512,
        files: 1,
        results: [
          { task_id: "web-1", status: "DONE" },
          { task_id: "web-2", status: "DONE" },
        ],
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "runs", taskIds: ["web-1", "web-2"], name: "2 个运行" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  fireEvent.click(await screen.findByRole("radio", { name: /删除运行记录/ }));
  fireEvent.click(screen.getByRole("button", { name: "移入回收站" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/tasks/batch/cleanup" && init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    task_ids: ["web-1", "web-2"],
    level: "delete_run",
    disposition: "trash",
    accept_trash: true,
  });
  expect(onCompleted.mock.calls[0][1]).toMatchObject({
    level: "delete_run",
    deleted: true,
    trash: true,
  });
});

it("permanently deletes selected tasks after one click", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/workbench/batch/cleanup-preview") {
      return Response.json(
        batchPreview({
          name: "2 个任务",
          target_type: "tasks",
          node_ids: ["n-1", "n-2"],
          nodes: [
            {
              node_id: "n-1",
              name: "fixture.example",
              task_ids: ["web-1"],
              run_count: 1,
              active_count: 0,
              blockers: [],
            },
            {
              node_id: "n-2",
              name: "fixture-copy",
              task_ids: ["web-2"],
              run_count: 1,
              active_count: 0,
              blockers: [],
            },
          ],
          levels: [
            level({ level: "details" }),
            level({ level: "results", requires: ["accept_unrecoverable"] }),
            level({
              level: "remove_task",
              frees_bytes: 0,
              frees_files: 0,
              process_bytes: 0,
              process_files: 0,
              trash_bytes: 0,
              trash_files: 0,
              requires: ["confirm_name"],
              requires_trash: ["accept_trash"],
              requires_purge: ["confirm_phrase"],
            }),
            level({
              level: "delete_task",
              frees_bytes: 1024,
              frees_files: 2,
              process_bytes: 512,
              process_files: 1,
              trash_bytes: 512,
              trash_files: 1,
              requires: ["accept_unrecoverable", "confirm_name"],
              requires_trash: ["accept_trash"],
              requires_purge: ["confirm_phrase"],
            }),
          ],
        }),
      );
    }
    if (path === "/api/workbench/batch/cleanup" && init?.method === "POST") {
      return Response.json({
        deleted: true,
        disposition: "purge",
        level: "delete_task",
        node_ids: ["n-1", "n-2"],
        task_ids: ["web-1", "web-2"],
        bytes: 1024,
        files: 2,
        results: [
          { node_id: "n-1", status: "DONE" },
          { node_id: "n-2", status: "DONE" },
        ],
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "tasks", nodeIds: ["n-1", "n-2"], name: "2 个任务" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  fireEvent.click(await screen.findByRole("radio", { name: /删除任务及全部数据/ }));
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  const confirm = screen.getByRole("button", { name: "彻底删除" });
  expect(confirm).toBeEnabled();
  expect(
    screen.queryByLabelText("输入「彻底删除」以确认批量删除"),
  ).not.toBeInTheDocument();
  fireEvent.click(confirm);
  const warning = await screen.findByRole("dialog", { name: /彻底删除「/ });
  fireEvent.click(within(warning).getByRole("button", { name: "彻底删除" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/workbench/batch/cleanup" && init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    node_ids: ["n-1", "n-2"],
    level: "delete_task",
    disposition: "purge",
    confirm_phrase: "彻底删除",
  });
});

it("excludes blocked batch targets", async () => {
  const onExcludeBlocked = vi.fn();
  const fetchMock = vi.fn(async (url: string) => {
    const path = url.split("?")[0];
    if (path === "/api/workbench/batch/cleanup-preview") {
      return Response.json(
        batchPreview({
          name: "2 个任务",
          target_type: "tasks",
          node_ids: ["n-1", "n-2"],
          nodes: [
            {
              node_id: "n-1",
              name: "fixture.example",
              task_ids: ["web-1"],
              run_count: 1,
              active_count: 0,
              blockers: [],
            },
            {
              node_id: "n-2",
              name: "fixture-copy",
              task_ids: ["web-2"],
              run_count: 1,
              active_count: 1,
              blockers: ["任务下仍有未结束运行"],
            },
          ],
          blockers: ["fixture-copy：任务下仍有未结束运行"],
          levels: [
            level({
              level: "delete_task",
              available: false,
              blockers: ["fixture-copy：任务下仍有未结束运行"],
              requires_trash: ["accept_trash"],
            }),
          ],
        }),
      );
    }
    throw new Error(`Unexpected request: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "tasks", nodeIds: ["n-1", "n-2"], name: "2 个任务" }}
      onOpenChange={() => undefined}
      onCompleted={() => undefined}
      onExcludeBlocked={onExcludeBlocked}
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "排除阻断项（1）" }));
  expect(onExcludeBlocked).toHaveBeenCalledWith(["n-2"]);
});

it("deletes a directory subtree after one click", async () => {
  const onCompleted = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/workbench/nodes/g-1/cleanup-preview") {
      return Response.json(groupPreview());
    }
    if (path === "/api/workbench/nodes/g-1/cleanup" && init?.method === "POST") {
      return Response.json({
        deleted: true,
        level: "delete_task",
        bytes: 1024,
        files: 2,
        node_ids: ["n-1", "n-2"],
        task_ids: ["web-1", "web-2"],
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <WorkbenchCleanupDialog
      open
      target={{ kind: "group", nodeId: "g-1", name: "法国" }}
      onOpenChange={() => undefined}
      onCompleted={onCompleted}
    />,
  );

  expect(await screen.findByText(/目录下 2 个任务/)).toBeVisible();
  expect(screen.getByText(/嵌套目录中的全部任务/)).toBeVisible();
  fireEvent.click(screen.getByRole("radio", { name: /删除任务及全部数据/ }));
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  const confirm = screen.getByRole("button", { name: "彻底删除" });
  expect(confirm).toBeEnabled();
  expect(screen.queryByLabelText(/输入目录名称/)).not.toBeInTheDocument();
  fireEvent.click(confirm);
  const warning = await screen.findByRole("dialog", { name: /彻底删除「/ });
  fireEvent.click(within(warning).getByRole("button", { name: "彻底删除" }));

  await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/workbench/nodes/g-1/cleanup" && init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    level: "delete_task",
    disposition: "purge",
    confirm_name: "法国",
    accept_unrecoverable: true,
  });
  expect(onCompleted.mock.calls[0][1]).toMatchObject({
    level: "delete_task",
    deleted: true,
    nodeIds: ["n-1", "n-2"],
    taskIds: ["web-1", "web-2"],
  });
});
