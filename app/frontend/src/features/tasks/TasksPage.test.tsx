import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TaskSummary, WorkbenchBulkCleanupPreview } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { TasksPage } from "./TasksPage";

function makeTask(
  taskId: string,
  state: string,
  overrides: Partial<TaskSummary> = {},
): TaskSummary {
  return {
    task_id: taskId,
    task_type: "product",
    plan_id: "fixture-rule",
    plan_version: "1",
    site_key: "fixture.test",
    domain_key: "fixture.test",
    market: "GB",
    state,
    outcome: state === "FINISHED" ? "COMPLETED" : null,
    stop_reason: state === "FINISHED" ? "NATURAL_END" : null,
    counts: {
      valid_products: 3,
      failed_products: 0,
      excluded_products: 0,
    },
    coverage: { status: "COMPLETE", covered: 3, denominator: 3 },
    quality_exceptions: [],
    created_at: "2026-11-30T09:00:00Z",
    updated_at: "2026-11-30T10:00:00Z",
    started_at: null,
    finished_at: state === "FINISHED" ? "2026-11-30T10:00:00Z" : null,
    ...overrides,
  };
}

const cleanupPreview: WorkbenchBulkCleanupPreview = {
  name: "所选 1 个运行",
  task_ids: ["web-1"],
  runs: [
    {
      task_id: "web-1",
      plan_id: "fixture-rule",
      plan_version: "1",
      state: "FINISHED",
      outcome: "COMPLETED",
      archived: false,
      counts: { valid_products: 3 },
      created_at: "2026-11-30T09:00:00Z",
      started_at: null,
      finished_at: "2026-11-30T10:00:00Z",
      details_cleared_at: null,
      results_cleared_at: null,
      feedback_count: 0,
      bytes: 1024,
      files: 2,
    },
  ],
  run_count: 1,
  active_count: 0,
  feedback_ids: [],
  feedback_count: 0,
  can_delete: true,
  can_purge_runs: true,
  blockers: [],
  bytes: 1024,
  files: 2,
  levels: [
    {
      level: "details",
      available: true,
      frees_bytes: 512,
      frees_files: 1,
      blockers: [],
      requires: [],
    },
    {
      level: "results",
      available: true,
      frees_bytes: 1024,
      frees_files: 2,
      blockers: [],
      requires: [],
    },
    {
      level: "delete_run",
      available: true,
      frees_bytes: 1024,
      frees_files: 2,
      trash_bytes: 1024,
      trash_files: 2,
      blockers: [],
      requires: [],
      requires_trash: [],
      requires_purge: ["confirm_phrase"],
    },
  ],
  target_type: "runs",
  node_ids: [],
  nodes: [],
};

function installFetch(tasks: TaskSummary[]) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const parsed = new URL(String(url), "http://127.0.0.1:8765");
    const path = parsed.pathname;
    if (path === "/api/tasks" && (!init?.method || init.method === "GET")) {
      return Response.json({ total: tasks.length, items: tasks });
    }
    if (path === "/api/tasks/bulk/control" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as {
        action: "pause" | "resume" | "cancel";
        task_ids: string[];
      };
      const items = body.task_ids.map((taskId) => ({
        task_id: taskId,
        ok: true,
        state:
          body.action === "pause"
            ? "PAUSED"
            : body.action === "resume"
              ? "QUEUED"
              : "CANCELLED",
        outcome: null,
        updated_at: "2026-11-30T10:05:00Z",
      }));
      return Response.json({
        action: body.action,
        items,
        succeeded: items.length,
        skipped: 0,
        failed: 0,
      });
    }
    if (path === "/api/tasks/bulk/cleanup-preview" && init?.method === "POST") {
      return Response.json(cleanupPreview);
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function bodyOf(call: unknown[]): Record<string, unknown> {
  return JSON.parse(String((call[1] as RequestInit | undefined)?.body ?? "{}"));
}

describe("Agent 运行记录", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders the renamed page and the dense table", async () => {
    installFetch([makeTask("web-1", "QUEUED"), makeTask("web-2", "FINISHED")]);
    renderPage("/tasks", "/tasks", <TasksPage />);

    expect(
      await screen.findByRole("heading", { name: "Agent 运行记录" }),
    ).toBeVisible();
    expect(screen.getByRole("columnheader", { name: /站点 \/ 运行/ })).toBeVisible();
    expect(screen.getByRole("columnheader", { name: /状态/ })).toBeVisible();
    expect(screen.getByLabelText("选择当前页全部运行")).toBeInTheDocument();
    expect(await screen.findByText("web-1")).toBeInTheDocument();
    expect(screen.getByText("web-2")).toBeInTheDocument();
  });

  it("shows manual record counts instead of product counters", async () => {
    installFetch([
      makeTask("web-manual", "FINISHED", {
        task_type: "manual",
        counts: {
          records: 59,
          pages: 3,
          matched: 59,
          duplicates: 0,
          conflicts: 0,
        },
        coverage: { status: "UNKNOWN" },
      }),
    ]);
    renderPage("/tasks", "/tasks", <TasksPage />);

    expect(
      await screen.findByLabelText("通用记录 59 条，失败 0，重复 0，冲突 0"),
    ).toHaveTextContent("59 条记录 · 失败 0 · 重复 0");
    expect(screen.getByText("不适用")).toBeVisible();
    expect(screen.queryByText("0 / 0 / 0")).not.toBeInTheDocument();
  });

  it("marks cleared results instead of showing stale counts", async () => {
    installFetch([
      makeTask("web-1", "FINISHED", {
        counts: { valid_products: 2172, failed_products: 0, excluded_products: 2 },
        cleanup: {
          details_cleared_at: "2026-11-30T03:48:34Z",
          results_cleared_at: "2026-11-30T03:48:34Z",
          cleared_components: {
            "process.products": "2026-11-30T03:48:34Z",
            "results.csv": "2026-11-30T03:48:34Z",
          },
        },
      }),
    ]);
    renderPage("/tasks", "/tasks", <TasksPage />);

    expect(await screen.findByText("已清理")).toBeVisible();
    expect(screen.queryByText("2,172 / 0 / 2")).not.toBeInTheDocument();
  });

  it("selects the current page and pauses only eligible runs", async () => {
    const fetchMock = installFetch([
      makeTask("web-1", "QUEUED"),
      makeTask("web-2", "PAUSED"),
    ]);
    renderPage("/tasks", "/tasks", <TasksPage />);

    fireEvent.click(await screen.findByLabelText("选择运行 web-1"));
    fireEvent.click(screen.getByLabelText("选择运行 web-2"));

    const bar = screen.getByRole("region", { name: "批量操作" });
    expect(bar).toHaveTextContent("已选 2 个运行");
    expect(within(bar).getByRole("button", { name: "暂停（1）" })).toBeVisible();
    expect(within(bar).getByRole("button", { name: "继续（1）" })).toBeVisible();

    fireEvent.click(within(bar).getByRole("button", { name: "暂停（1）" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([url]) =>
        String(url).includes("/api/tasks/bulk/control"),
      );
      expect(call).toBeTruthy();
      expect(bodyOf(call!)).toEqual({
        action: "pause",
        task_ids: ["web-1"],
      });
    });

    expect(await screen.findByText("批量暂停已完成")).toBeVisible();
    expect(screen.getByText(/成功 1 个，跳过 0 个，失败 0 个/)).toBeVisible();
    expect(screen.getByRole("region", { name: "批量操作" })).toHaveTextContent(
      "已选 1 个运行",
    );
    expect(screen.getAllByText("已暂停").length).toBeGreaterThan(0);
  });

  it("clears selection when the query changes", async () => {
    installFetch([makeTask("web-1", "QUEUED"), makeTask("web-2", "PAUSED")]);
    renderPage("/tasks", "/tasks", <TasksPage />);

    fireEvent.click(await screen.findByLabelText("选择运行 web-1"));
    expect(screen.getByRole("region", { name: "批量操作" })).toHaveTextContent(
      "已选 1 个运行",
    );

    const search = screen.getByLabelText("搜索站点、运行编号或任务");
    fireEvent.change(search, { target: { value: "fixture" } });
    fireEvent.keyDown(search, { key: "Enter" });

    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: "批量操作" }),
      ).not.toBeInTheDocument();
    });
  });

  it("confirms a bulk cancel and reports the result", async () => {
    const fetchMock = installFetch([
      makeTask("web-1", "QUEUED"),
      makeTask("web-2", "PAUSED"),
    ]);
    renderPage("/tasks", "/tasks", <TasksPage />);

    fireEvent.click(await screen.findByLabelText("选择运行 web-1"));
    fireEvent.click(screen.getByLabelText("选择运行 web-2"));
    const bar = screen.getByRole("region", { name: "批量操作" });
    fireEvent.click(within(bar).getByRole("button", { name: "取消（2）" }));

    expect(screen.getByRole("heading", { name: "取消所选 2 个运行？" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "确认取消 2 个运行" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([url]) =>
        String(url).includes("/api/tasks/bulk/control"),
      );
      expect(bodyOf(call!)).toEqual({
        action: "cancel",
        task_ids: ["web-1", "web-2"],
      });
    });
    expect(await screen.findByText("批量取消已完成")).toBeVisible();
  });

  it("opens the shared cleanup dialog for the selected runs", async () => {
    const fetchMock = installFetch([makeTask("web-1", "FINISHED")]);
    renderPage("/tasks", "/tasks", <TasksPage />);

    fireEvent.click(await screen.findByLabelText("选择运行 web-1"));
    fireEvent.click(
      within(screen.getByRole("region", { name: "批量操作" })).getByRole("button", {
        name: "清理数据…",
      }),
    );

    expect(
      await screen.findByRole("heading", {
        name: "清理数据 · 所选 1 个运行",
      }),
    ).toBeVisible();
    const call = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/api/tasks/bulk/cleanup-preview"),
    );
    expect(bodyOf(call!)).toEqual({ task_ids: ["web-1"] });
  });
});
