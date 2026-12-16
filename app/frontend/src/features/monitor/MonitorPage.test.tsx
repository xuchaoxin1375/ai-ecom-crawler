import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  OrphanProfilePreview,
  SystemMonitor,
  SystemStorageScan,
} from "../../lib/api";
import { systemInfo, systemMetrics } from "../../test/settingsTestUtils";
import { MonitorPage } from "./MonitorPage";

const MB = 1024 * 1024;

function monitorPayload(): SystemMonitor {
  return {
    status: "ok",
    generated_at: "2026-12-09T00:00:00Z",
    processes: {
      available: true,
      sampled_at: "2026-12-09T00:00:00Z",
      pid: 100,
      self: { pid: 100, rss_bytes: 100 * MB, cpu_percent: 5, threads: 9 },
      groups: [
        {
          key: "browser",
          label: "浏览器子进程",
          count: 2,
          rss_bytes: 40 * MB,
          cpu_percent: 25.5,
          pids: [101, 102],
        },
        {
          key: "opencode",
          label: "OpenCode 进程",
          count: 1,
          rss_bytes: 80 * MB,
          cpu_percent: null,
          pids: [103],
        },
      ],
      child_count: 3,
      child_rss_bytes: 120 * MB,
    },
    process_detail: {
      available: true,
      sampled_at: "2026-12-09T00:00:00Z",
      rows: [
        {
          pid: 100,
          group: "self",
          rss_bytes: 100 * MB,
          cpu_percent: 5,
          task_id: null,
          registered: false,
          in_tree: true,
        },
        {
          pid: 101,
          group: "browser",
          rss_bytes: 50 * MB,
          cpu_percent: 25.5,
          task_id: "web-run-1",
          registered: true,
          in_tree: true,
        },
        {
          pid: 999,
          group: "browser",
          rss_bytes: 10 * MB,
          cpu_percent: null,
          task_id: "web-old",
          registered: true,
          in_tree: false,
        },
      ],
    },
    registry: {
      total: 3,
      by_kind: { browser_slot: 1, process: 2 },
      stale_registrations: [
        { task_id: "web-old", resource_id: "process:999", kind: "process", pid: 999 },
      ],
      outside_tree_registrations: [],
      unregistered_browser_count: 1,
    },
    work: {
      tasks_total: 10,
      tasks_active: 2,
      tasks_queued: 1,
      tasks_paused: 0,
      tasks_by_state: { RUNNING: 2, QUEUED: 1, FINISHED: 7 },
      builds_active: 1,
      builds_queued: 0,
      browser_slots_used: 1,
      browser_slots_max: 2,
      stale_leases: 1,
      collection_slots: { next_start: 1, source: "default" },
      build_slots: { next_start: 1, source: "default" },
    },
    hints: [
      {
        key: "stale_leases",
        level: "warning",
        message: "1 个运行中任务租约已过期，等待 worker 接管或结清。",
        target: "/workbench",
      },
    ],
  };
}

function storagePayload(): SystemStorageScan {
  return {
    state: "done",
    scanned_at: "2026-12-09T00:00:00Z",
    duration_ms: 42,
    truncated: false,
    failed_files: 0,
    files_scanned: 4,
    total_bytes: 1000,
    categories: [
      { key: "runs", label: "运行结果", bytes: 700, files: 3 },
      { key: "database", label: "账本数据库", bytes: 300, files: 1 },
    ],
    top_dirs: [
      {
        kind: "run",
        name: "web-run-1",
        path: "web-run-1",
        bytes: 700,
        files: 3,
        updated_at: "2026-12-09T00:00:00Z",
      },
      {
        kind: "build",
        name: "build-1",
        path: "builds/build-1",
        bytes: 200,
        files: 1,
        updated_at: null,
      },
    ],
    top_files: [{ path: "web-run-1/big.ndjson", bytes: 400, updated_at: null }],
    error: null,
  };
}

function orphanPreview(): OrphanProfilePreview {
  return {
    candidates: [
      {
        task_id: "web-run-1",
        dirname: "adapter-browser-profile",
        path: "web-run-1/adapter-browser-profile",
        bytes: 500,
        files: 2,
        truncated: true,
        modified_at: "2026-12-08T00:00:00Z",
      },
    ],
    total_bytes: 500,
    scanned: 3,
    kept: 2,
    min_age_seconds: 86400,
  };
}

function stubMonitorFetch(options: {
  readOnly?: boolean;
  storageState?: SystemStorageScan["state"];
  storageError?: string | null;
  scanStartFails?: boolean;
}) {
  const info = systemInfo();
  if (options.readOnly) {
    info.runtime = { ...info.runtime, read_only: true };
  }
  const metrics = systemMetrics(info);
  metrics.history = {
    ...metrics.history,
    points: metrics.history.points.map((point, index) => ({
      ...point,
      self_rss_bytes: index === 0 ? 150 * MB : 120 * MB,
      browser_rss_bytes: index === 0 ? 50 * MB : 40 * MB,
    })),
  };
  let cleaned = false;
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    const method = init?.method ?? "GET";
    if (path === "/api/system" && method === "GET") return Response.json(info);
    if (path === "/api/system/metrics" && method === "GET") {
      return Response.json(metrics);
    }
    if (path === "/api/system/monitor" && method === "GET") {
      return Response.json(monitorPayload());
    }
    if (path === "/api/system/monitor/storage" && method === "GET") {
      const payload = storagePayload();
      return Response.json({
        ...payload,
        state: options.storageState ?? payload.state,
        error: options.storageError ?? null,
      });
    }
    if (path === "/api/system/monitor/storage-scan" && method === "POST") {
      if (options.scanStartFails) {
        return Response.json(
          { detail: { code: "SCAN_ERROR", message: "扫描启动失败" } },
          { status: 500 },
        );
      }
      return Response.json({ ...storagePayload(), state: "scanning" }, { status: 202 });
    }
    if (path === "/api/system/monitor/orphan-profiles" && method === "GET") {
      return Response.json(
        cleaned
          ? {
              candidates: [],
              total_bytes: 0,
              scanned: 1,
              kept: 1,
              min_age_seconds: 86400,
            }
          : orphanPreview(),
      );
    }
    if (path === "/api/system/monitor/orphan-profiles/cleanup" && method === "POST") {
      cleaned = true;
      return Response.json({
        removed: orphanPreview().candidates,
        failed: [],
        skipped: [],
        bytes_freed: 500,
        files_removed: 2,
        request_id: "orphan-profile-cleanup-test",
      });
    }
    if (path === "/api/system/diagnostics") {
      return new Response("zip", {
        status: 200,
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition":
            'attachment; filename="ai-ecom-crawler-diagnostics-test.zip"',
        },
      });
    }
    throw new Error(`Unexpected request: ${method} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderMonitor() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/monitor"]}>
        <MonitorPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("MonitorPage", () => {
  it("renders all four sections with hints and storage links", async () => {
    stubMonitorFetch({});
    renderMonitor();

    expect(await screen.findByRole("heading", { name: "监视" })).toBeVisible();
    expect(await screen.findByText("服务主进程（PID 100）")).toBeVisible();
    expect(screen.getAllByText("浏览器子进程").length).toBeGreaterThan(0);
    expect(screen.getAllByText("OpenCode 进程").length).toBeGreaterThan(0);
    const processTable = screen.getByRole("table", { name: "进程组占用" });
    // Peak in window (50 MB browser / 150 MB self) comes from history points.
    expect(within(processTable).getByText("150 MB")).toBeVisible();
    expect(within(processTable).getByText("50.0 MB")).toBeVisible();
    expect(
      screen.getByText("1 个运行中任务租约已过期，等待 worker 接管或结清。"),
    ).toBeVisible();
    // Workload summary (overview tab)
    expect(screen.getByText("陈旧租约")).toBeVisible();
    expect(screen.getByRole("link", { name: "查看任务" })).toHaveAttribute(
      "href",
      "/tasks",
    );
    // Per-process drill-down: registered browser pid links to its task.
    const detailTable = screen.getByRole("table", { name: "逐进程明细" });
    expect(within(detailTable).getByText("101")).toBeVisible();
    expect(
      within(detailTable).getByRole("link", { name: "web-run-1" }),
    ).toHaveAttribute("href", "/tasks/web-run-1");
    expect(within(detailTable).getAllByText("未登记").length).toBeGreaterThan(0);

    // Storage lives on its own tab; switching reveals categories and links.
    fireEvent.click(screen.getByRole("tab", { name: "存储占用" }));
    expect(await screen.findByText("运行结果")).toBeVisible();
    expect(screen.getByText("账本数据库")).toBeVisible();
    const topDirsTable = screen.getByRole("table", {
      name: "最大的运行与构建目录",
    });
    const runLink = within(topDirsTable).getByRole("link", { name: "web-run-1" });
    expect(runLink).toHaveAttribute("href", "/tasks/web-run-1");
    const buildLink = within(topDirsTable).getByRole("link", {
      name: "builds/build-1",
    });
    expect(buildLink).toHaveAttribute("href", "/builds/build-1");
    // Numeric column widths render visible drag separators in the header.
    expect(
      screen.getAllByRole("separator", { name: "调整「占用」列宽" }).length,
    ).toBeGreaterThan(0);
  });

  it("sorts storage categories from the ListTable header", async () => {
    stubMonitorFetch({});
    renderMonitor();
    fireEvent.click(await screen.findByRole("tab", { name: "存储占用" }));
    const table = await screen.findByRole("table", { name: "存储构成" });
    // Initial order is by size descending (700 B run output first).
    expect(within(table).getAllByRole("row")[1]).toHaveTextContent("运行结果");
    fireEvent.click(within(table).getByRole("button", { name: "按「占用」排序" }));
    await waitFor(() =>
      expect(within(table).getAllByRole("row")[1]).toHaveTextContent("账本数据库"),
    );
  });

  it("starts a scan once when storage was never scanned", async () => {
    const fetchMock = stubMonitorFetch({ storageState: "never" });
    renderMonitor();
    await screen.findByRole("heading", { name: "监视" });
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([url]) => url === "/api/system/monitor/storage-scan",
        ),
      ).toBe(true),
    );
  });

  it("previews orphan profiles and cleans the selected subset after confirmation", async () => {
    const fetchMock = stubMonitorFetch({});
    renderMonitor();
    await screen.findByRole("heading", { name: "监视" });
    fireEvent.click(screen.getByRole("tab", { name: "清理维护" }));

    fireEvent.click(await screen.findByRole("button", { name: "预览候选" }));
    expect(
      await screen.findByRole("link", {
        name: "web-run-1/adapter-browser-profile",
      }),
    ).toBeVisible();
    // A truncated profile scan reports its byte count as a lower bound.
    expect(screen.getByText("≥ 500 B")).toBeVisible();

    // Batch cleanup is selection-driven: nothing selected, action disabled.
    expect(screen.getByRole("button", { name: "清理所选" })).toBeDisabled();
    fireEvent.click(
      screen.getByRole("checkbox", {
        name: "选择 web-run-1/adapter-browser-profile",
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "清理所选 1 个目录" }));
    const dialog = await screen.findByRole("dialog", {
      name: "清理孤儿浏览器 profile？",
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "删除所选目录" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url]) => url === "/api/system/monitor/orphan-profiles/cleanup",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        confirm: true,
        targets: [{ task_id: "web-run-1", dirname: "adapter-browser-profile" }],
      });
    });
    expect(await screen.findByText(/已清理 1 个目录/)).toBeVisible();
  });

  it("shows an error when starting a storage scan fails", async () => {
    stubMonitorFetch({ storageState: "never", scanStartFails: true });
    renderMonitor();
    expect(await screen.findByText("启动存储扫描失败")).toBeVisible();
    expect(screen.getByText("扫描启动失败")).toBeVisible();
  });

  it("keeps the previous storage result visible when a newer scan fails", async () => {
    stubMonitorFetch({
      storageState: "failed",
      storageError: "PermissionError: access denied",
    });
    renderMonitor();
    await screen.findByRole("heading", { name: "监视" });
    fireEvent.click(screen.getByRole("tab", { name: "存储占用" }));
    expect(await screen.findByText(/PermissionError: access denied/)).toBeVisible();
    expect(screen.getByRole("table", { name: "存储构成" })).toBeVisible();
    expect(screen.getByText("运行结果")).toBeVisible();
  });

  it("read-only hides write actions and does not auto-scan", async () => {
    const fetchMock = stubMonitorFetch({ readOnly: true, storageState: "never" });
    renderMonitor();
    expect(await screen.findByRole("heading", { name: "监视" })).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "重新扫描存储" })).toBeDisabled(),
    );
    fireEvent.click(screen.getByRole("tab", { name: "存储占用" }));
    expect(await screen.findByText(/只读实例不能触发扫描/)).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "清理维护" }));
    expect(screen.getByRole("button", { name: "清理所选" })).toBeDisabled();
    expect(
      fetchMock.mock.calls.some(([url]) => url === "/api/system/monitor/storage-scan"),
    ).toBe(false);
  });
});
