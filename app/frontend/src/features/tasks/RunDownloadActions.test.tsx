import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TaskSummary } from "../../lib/api";
import { RunDownloadActions } from "./RunDownloadActions";

const task: TaskSummary = {
  task_id: "web-1",
  task_type: "product",
  plan_id: "rule-1",
  plan_version: "2",
  site_key: "fixture.test",
  domain_key: "fixture.test",
  market: "GB",
  state: "FINISHED",
  outcome: "COMPLETED",
  stop_reason: "NATURAL_END",
  counts: { valid_products: 2 },
  rule: {
    rule_id: "rule-1",
    rule_version: "2",
    sha256: "a".repeat(64),
    active_version: "2",
    active_sha256: "a".repeat(64),
    stale: false,
  },
  created_at: "2026-12-03T10:00:00Z",
  updated_at: "2026-12-03T10:00:00Z",
  started_at: "2026-12-03T10:00:00Z",
  finished_at: "2026-12-03T10:05:00Z",
};

function renderActions(overrides: Partial<TaskSummary> = {}) {
  const showToast = vi.fn();
  const view = render(
    <RunDownloadActions
      task={{ ...task, ...overrides }}
      resultsCleared={false}
      readOnly={false}
      showToast={showToast}
    />,
  );
  return { showToast, ...view };
}

function openDownloadMenu() {
  fireEvent.pointerDown(screen.getByRole("button", { name: "更多下载选项" }), {
    button: 0,
  });
}

describe("RunDownloadActions", () => {
  beforeEach(() => {
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      writable: true,
      value: vi.fn(() => "blob:test"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      writable: true,
      value: vi.fn(),
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("downloads the main CSV from the button body", async () => {
    const fetchMock = vi.fn(async () => {
      return new Response("name\nSample\n", {
        status: 200,
        headers: {
          "Content-Type": "text/csv",
          "Content-Disposition": 'attachment; filename="web-1.csv"',
        },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { showToast } = renderActions();

    expect(screen.getByRole("group", { name: "下载运行结果" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "下载 CSV" }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/tasks/web-1/download/csv",
        expect.objectContaining({ credentials: "same-origin" }),
      ),
    );
    expect(showToast).toHaveBeenCalledWith(
      "success",
      expect.stringContaining("web-1.csv"),
    );
  });

  it("downloads a task diagnostics bundle from the menu", async () => {
    const fetchMock = vi.fn(async () => {
      return new Response("zip", {
        status: 200,
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition": 'attachment; filename="web-1-diagnostics.zip"',
        },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { showToast } = renderActions();

    openDownloadMenu();
    fireEvent.click(await screen.findByRole("menuitem", { name: "下载诊断包（ZIP）" }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/system/diagnostics?task_id=web-1",
        expect.objectContaining({ credentials: "same-origin" }),
      ),
    );
    expect(showToast).toHaveBeenCalledWith(
      "success",
      expect.stringContaining("web-1-diagnostics.zip"),
    );
  });

  it("falls back to a readable site-and-run filename", async () => {
    const fetchMock = vi.fn(async () => {
      return new Response("name\nSample\n", {
        status: 200,
        headers: { "Content-Type": "text/csv" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { showToast } = renderActions();

    fireEvent.click(screen.getByRole("button", { name: "下载 CSV" }));

    await waitFor(() =>
      expect(showToast).toHaveBeenCalledWith(
        "success",
        expect.stringContaining("fixture.test-20261203-100000Z-products.csv"),
      ),
    );
  });

  it("lists the fine-grained downloads and opens the ZIP package", async () => {
    const fetchMock = vi.fn(async () => {
      return new Response("zip", {
        status: 200,
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition": 'attachment; filename="web-1.zip"',
        },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const { showToast } = renderActions();

    openDownloadMenu();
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
    expect(screen.getByRole("menuitem", { name: "下载诊断包（ZIP）" })).toBeVisible();
    expect(screen.getByRole("menuitem", { name: "打开运行数据目录" })).toBeVisible();
    expect(screen.getByRole("menuitem", { name: "复制数据目录路径" })).toBeVisible();

    fireEvent.click(screen.getByRole("menuitem", { name: "整包下载（ZIP）" }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/tasks/web-1/export",
        expect.objectContaining({ credentials: "same-origin" }),
      ),
    );
    expect(showToast).toHaveBeenCalledWith(
      "success",
      expect.stringContaining("web-1.zip"),
    );
  });

  it("copies the run data directory path", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    const fetchMock = vi.fn(async () =>
      Response.json({
        task_id: "web-1",
        path: "C:\\data\\web-1",
        exists: true,
        openable: true,
        reason: null,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const { showToast } = renderActions();

    openDownloadMenu();
    fireEvent.click(await screen.findByRole("menuitem", { name: "复制数据目录路径" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith("C:\\data\\web-1"));
    expect(showToast).toHaveBeenCalledWith(
      "success",
      expect.stringContaining("C:\\data\\web-1"),
    );
  });

  it("opens the run data directory on the server host", async () => {
    const fetchMock = vi.fn(async () =>
      Response.json({ opened: true, path: "C:\\data\\web-1" }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const { showToast } = renderActions();

    openDownloadMenu();
    fireEvent.click(await screen.findByRole("menuitem", { name: "打开运行数据目录" }));

    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/tasks/web-1/open-directory",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    expect(showToast).toHaveBeenCalledWith(
      "success",
      expect.stringContaining("C:\\data\\web-1"),
    );
  });

  it("offers manual record downloads without raw JSONL", async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response("[]", {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const { showToast } = renderActions({ task_type: "manual" });

    expect(screen.getByRole("button", { name: "下载 CSV" })).toBeVisible();
    openDownloadMenu();
    expect(
      await screen.findByRole("menuitem", { name: "下载 JSON（通用记录）" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("menuitem", { name: /原始采集数据/ }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("menuitem", { name: "下载 JSON（通用记录）" }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/tasks/web-1/download/json",
        expect.objectContaining({ credentials: "same-origin" }),
      ),
    );
    expect(showToast).toHaveBeenCalledWith(
      "success",
      expect.stringContaining("fixture.test-20261203-100000Z-records.json"),
    );
  });

  it("uses the URL CSV label for discovery runs", async () => {
    const fetchMock = vi.fn(async () => Response.json({ items: [], total: 0 }));
    vi.stubGlobal("fetch", fetchMock);
    renderActions({ task_type: "discovery" });

    expect(screen.getByRole("button", { name: "下载 URL CSV" })).toBeVisible();
    openDownloadMenu();
    expect(
      await screen.findByRole("menuitem", { name: "整包下载（ZIP）" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("menuitem", { name: /原始采集数据/ }),
    ).not.toBeInTheDocument();
  });

  it("switches the main action to the summary when results were cleared", () => {
    render(
      <RunDownloadActions
        task={task}
        resultsCleared
        readOnly={false}
        showToast={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "下载运行摘要" })).toBeVisible();
  });

  it("disables CSV and ZIP while recovery export is pending", async () => {
    renderActions({ recovery_state: "EXPORT_PENDING" });

    expect(screen.getByRole("button", { name: "下载 CSV" })).toBeDisabled();
    openDownloadMenu();
    const zip = await screen.findByRole("menuitem", { name: /整包下载/ });
    expect(zip).toHaveAttribute("aria-disabled", "true");
  });

  it("disables opening the directory for a read-only service", async () => {
    render(
      <RunDownloadActions
        task={task}
        resultsCleared={false}
        readOnly
        showToast={vi.fn()}
      />,
    );

    openDownloadMenu();
    const item = await screen.findByRole("menuitem", {
      name: /打开运行数据目录/,
    });
    expect(item).toHaveAttribute("aria-disabled", "true");
  });
});
