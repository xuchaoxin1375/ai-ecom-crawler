import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ManualRecordsPreview } from "./ManualRecordsPreview";

function renderWithQuery(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

function csvRequests(fetchMock: ReturnType<typeof vi.fn>) {
  return fetchMock.mock.calls
    .map(([input]) => new URL(String(input), "http://localhost"))
    .filter((url) => url.pathname.endsWith("/csv"));
}

describe("ManualRecordsPreview", () => {
  it("renders the shared toolbar, filter panel, chips and pagination", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      const q = url.searchParams.get("q");
      return Response.json({
        task_id: "web-manual",
        state: "FINISHED",
        live: false,
        columns: ["标题", "链接", "现价"],
        rows: [
          {
            标题: q ? `Found ${q}` : "Sofa A",
            链接: "https://manual.example/a",
            现价: "1232",
          },
        ],
        total: 59,
        matched_total: q ? 1 : 59,
        facets: { columns: {}, missing: {} },
        source: "manual_records",
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<ManualRecordsPreview taskId="web-manual" live={false} />);
    expect(
      await screen.findByRole("heading", { name: "通用记录预览" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Sofa A")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("共 59 条");
    expect(screen.getByText("第 1–20 条，共 59 条")).toBeInTheDocument();
    expect(csvRequests(fetchMock)[0]?.searchParams.get("limit")).toBe("20");
    expect(csvRequests(fetchMock)[0]?.searchParams.get("offset")).toBe("0");

    const search = screen.getByRole("searchbox", { name: "搜索通用记录" });
    fireEvent.change(search, { target: { value: "sofa" } });
    fireEvent.keyDown(search, { key: "Enter" });
    await waitFor(() =>
      expect(csvRequests(fetchMock).at(-1)?.searchParams.get("q")).toBe("sofa"),
    );
    expect(await screen.findByText("Found sofa")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("匹配 1 / 共 59 条");
    expect(
      screen.getByRole("button", { name: "移除筛选：关键词 sofa" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "清除搜索与筛选" }));
    await waitFor(() =>
      expect(csvRequests(fetchMock).at(-1)?.searchParams.get("q")).toBeNull(),
    );
    expect(
      screen.queryByRole("button", { name: "移除筛选：关键词 sofa" }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^筛选/ }));
    const panel = await screen.findByRole("dialog", { name: "筛选" });
    expect(
      within(panel).getByText(/服务端暂不支持字段范围或缺失筛选/),
    ).toBeInTheDocument();
    fireEvent.change(within(panel).getByRole("searchbox", { name: "关键词" }), {
      target: { value: "gamma" },
    });
    expect(
      csvRequests(fetchMock).some((url) => url.searchParams.get("q") === "gamma"),
    ).toBe(false);
    fireEvent.click(within(panel).getByRole("button", { name: "应用" }));
    await waitFor(() =>
      expect(csvRequests(fetchMock).at(-1)?.searchParams.get("q")).toBe("gamma"),
    );
    expect(screen.queryByRole("dialog", { name: "筛选" })).not.toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "筛选（已应用 1 项）" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "移除筛选：关键词 gamma" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^筛选/ }));
    const reopened = await screen.findByRole("dialog", { name: "筛选" });
    fireEvent.click(within(reopened).getByRole("button", { name: "清除全部" }));
    expect(screen.getByRole("dialog", { name: "筛选" })).toBeInTheDocument();
    await waitFor(() =>
      expect(csvRequests(fetchMock).at(-1)?.searchParams.get("q")).toBeNull(),
    );
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "筛选" })).not.toBeInTheDocument(),
    );
  });

  it("sorts locked output columns on the server and resets to the first page", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      const offset = Number(url.searchParams.get("offset") ?? "0");
      return Response.json({
        task_id: "web-manual",
        state: "FINISHED",
        live: false,
        columns: ["标题", "链接", "现价"],
        rows: [
          {
            标题: `Sofa ${offset}`,
            链接: `https://manual.example/${offset}`,
            现价: "1232",
          },
        ],
        total: 45,
        matched_total: 45,
        facets: { columns: {}, missing: {} },
        source: "manual_records",
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<ManualRecordsPreview taskId="web-manual" live={false} />);
    await screen.findByRole("table", { name: "通用记录预览" });
    fireEvent.click(screen.getByRole("button", { name: "下一页" }));
    await waitFor(() =>
      expect(csvRequests(fetchMock).at(-1)?.searchParams.get("offset")).toBe("20"),
    );
    expect(screen.getByText("第 21–40 条，共 45 条")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "按「标题」排序" }));
    await waitFor(() => {
      const last = csvRequests(fetchMock).at(-1);
      expect(last?.searchParams.get("sort")).toBe("标题");
      expect(last?.searchParams.get("offset")).toBe("0");
    });
    expect(screen.getByText("第 1–20 条，共 45 条")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "按「标题」排序" }));
    await waitFor(() => {
      const last = csvRequests(fetchMock).at(-1);
      expect(last?.searchParams.get("sort")).toBe("标题");
      expect(last?.searchParams.get("order")).toBe("desc");
    });

    const reset = await screen.findByRole("button", { name: "重置排序" });
    fireEvent.click(reset);
    await waitFor(() =>
      expect(csvRequests(fetchMock).at(-1)?.searchParams.get("sort")).toBeNull(),
    );
    expect(screen.queryByRole("button", { name: "重置排序" })).not.toBeInTheDocument();
  });

  it("keeps legacy width keys, preserves hidden prefs and reconciles new dynamic columns", async () => {
    localStorage.setItem(
      "ecom.table.manual-records-web-manual.columns.v1",
      JSON.stringify({ 标题: 250 }),
    );
    localStorage.setItem(
      "ecom.table.manual-records-web-manual.visible.v1",
      JSON.stringify({ 链接: false }),
    );
    let columns = ["标题", "链接", "现价"];
    const fetchMock = vi.fn(async () =>
      Response.json({
        task_id: "web-manual",
        state: "FINISHED",
        live: false,
        columns,
        rows: [
          {
            标题: "Sofa A",
            链接: "https://manual.example/a",
            现价: "1232",
            新列: "新值",
          },
        ],
        total: 1,
        matched_total: 1,
        facets: { columns: {}, missing: {} },
        source: "manual_records",
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<ManualRecordsPreview taskId="web-manual" live={false} />);
    await screen.findByRole("table", { name: "通用记录预览" });
    expect(screen.getByRole("columnheader", { name: /^标题/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: /^链接/ }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: /^现价/ })).toBeInTheDocument();
    expect(screen.getByRole("separator", { name: "调整「标题」列宽" })).toHaveAttribute(
      "aria-valuenow",
      "250",
    );

    columns = ["标题", "链接", "现价", "新列"];
    const search = screen.getByRole("searchbox", { name: "搜索通用记录" });
    fireEvent.change(search, { target: { value: "sofa" } });
    fireEvent.keyDown(search, { key: "Enter" });
    expect(
      await screen.findByRole("columnheader", { name: /^新列/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: /^标题/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: /^链接/ }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "显示选项" }));
    const panel = await screen.findByRole("dialog", { name: "显示选项" });
    expect(within(panel).getByRole("checkbox", { name: "链接" })).not.toBeChecked();
    expect(within(panel).getByRole("checkbox", { name: "新列" })).toBeChecked();
  });

  it("exposes sorting inside 更多操作 instead of an inline card control bar on narrow containers", async () => {
    const descriptor = Object.getOwnPropertyDescriptor(
      HTMLElement.prototype,
      "clientWidth",
    );
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get: () => 400,
    });
    try {
      const fetchMock = vi.fn(async () =>
        Response.json({
          task_id: "web-manual",
          state: "FINISHED",
          live: false,
          columns: ["标题", "链接", "现价"],
          rows: [
            {
              标题: "Sofa A",
              链接: "https://manual.example/a",
              现价: "1232",
            },
          ],
          total: 1,
          matched_total: 1,
          facets: { columns: {}, missing: {} },
          source: "manual_records",
        }),
      );
      vi.stubGlobal("fetch", fetchMock);
      renderWithQuery(<ManualRecordsPreview taskId="web-manual" live={false} />);
      expect(await screen.findByText("Sofa A")).toBeInTheDocument();
      expect(screen.queryByRole("combobox", { name: "排序" })).not.toBeInTheDocument();
      expect(screen.queryByRole("table")).not.toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "更多操作" }));
      const more = await screen.findByRole("dialog", { name: "更多操作" });
      expect(within(more).getByLabelText("排序")).toBeInTheDocument();
      expect(within(more).getByText("显示选项")).toBeInTheDocument();
      fireEvent.change(within(more).getByLabelText("排序"), {
        target: { value: "现价:desc" },
      });
      await waitFor(() =>
        expect(csvRequests(fetchMock).at(-1)?.searchParams.get("sort")).toBe("现价"),
      );
      expect(csvRequests(fetchMock).at(-1)?.searchParams.get("order")).toBe("desc");
    } finally {
      if (descriptor) {
        Object.defineProperty(HTMLElement.prototype, "clientWidth", descriptor);
      } else {
        delete (HTMLElement.prototype as { clientWidth?: unknown }).clientWidth;
      }
    }
  });

  it("explains cleared results instead of showing a table", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({})),
    );
    renderWithQuery(<ManualRecordsPreview taskId="web-manual" live={false} cleared />);
    expect(
      screen.getByText("采集结果已清理，通用记录已移除；运行摘要与运行记录仍保留。"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("table", { name: "通用记录预览" }),
    ).not.toBeInTheDocument();
  });
});
