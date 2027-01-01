import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PreviewSettingsContext } from "../../lib/previewSettings";
import { TaskCsvPreview } from "./TaskCsvPreview";

function renderWithQuery(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

function renderWithRouter(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>{ui}</QueryClientProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("TaskCsvPreview", () => {
  it("explains cleared results instead of an empty CSV", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: [],
          rows: [],
          total: 0,
          source: null,
        }),
      ),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} cleared />);

    expect(
      await screen.findByText("采集结果已清理，CSV 和明细文件已移除；运行摘要仍保留。"),
    ).toBeVisible();
  });

  it("uses the shared product preview dialog for the image column", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: [
            "name",
            "price_amount",
            "price_currency",
            "primary_image_url",
            "description_html",
            "category",
            "brand",
            "attributes",
            "source_url",
          ],
          rows: [
            {
              name: "CSV 商品",
              price_amount: "12.50",
              price_currency: "EUR",
              primary_image_url: "https://images.example.test/csv.jpg",
              description_html: "<p>CSV 描述</p>",
              category: "tissu",
              brand: "Fixture",
              attributes: "",
              source_url: "https://example.test/p/1",
            },
          ],
          total: 1,
          source: "products.csv",
        }),
      ),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);

    expect(await screen.findByRole("button", { name: "显示选项" })).toBeInTheDocument();

    const thumb = await screen.findByRole("button", {
      name: "查看大图：CSV 商品",
    });
    const imageSrc = thumb.querySelector("img")?.getAttribute("src") ?? "";
    expect(imageSrc.startsWith("/api/media/image?")).toBe(true);
    const imageParams = new URLSearchParams(imageSrc.split("?")[1]);
    expect(imageParams.get("url")).toBe("https://images.example.test/csv.jpg");
    expect(imageParams.get("task_id")).toBe("web-1");

    fireEvent.click(thumb);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("CSV 商品")).toBeInTheDocument();
    expect(within(dialog).getByText(/12\.50 EUR/)).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("tab", { name: "完整描述" }));
    expect(within(dialog).getByText("CSV 描述")).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: /打开来源页/ })).toHaveAttribute(
      "href",
      "https://example.test/p/1",
    );
  });

  it("opens the attribute structure and JSON from the attributes column", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: ["name", "attributes", "source_url"],
          rows: [
            {
              name: "CSV 商品",
              attributes: "Taille#S|M~Couleur#Rouge|Bleu",
              source_url: "https://example.test/p/1",
            },
          ],
          total: 1,
          source: "products.csv",
        }),
      ),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);

    fireEvent.click(await screen.findByRole("button", { name: "查看属性：CSV 商品" }));
    const dialog = await screen.findByRole("dialog", { name: "属性详情" });
    expect(within(dialog).getByText("Taille")).toBeInTheDocument();
    expect(within(dialog).getByText("Bleu")).toBeInTheDocument();
    expect(
      within(dialog).getByRole("region", { name: "属性 JSON 代码" }),
    ).toHaveTextContent('"name": "Couleur"');
    fireEvent.click(within(dialog).getByRole("button", { name: "关闭属性详情" }));
  });

  it("toggles description wrapping and opens the full description on click", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: [
            "name",
            "price_amount",
            "price_currency",
            "primary_image_url",
            "description_html",
            "source_url",
          ],
          rows: [
            {
              name: "CSV 商品",
              price_amount: "12.50",
              price_currency: "EUR",
              primary_image_url: "https://images.example.test/csv.jpg",
              description_html: "<p>CSV 描述第一段</p><p>CSV 描述第二段</p>",
              source_url: "https://example.test/p/1",
            },
          ],
          total: 1,
          source: "products.csv",
        }),
      ),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);

    await screen.findByRole("table", { name: "运行 CSV 预览" });
    fireEvent.click(screen.getByRole("button", { name: "更多操作" }));
    const more = await screen.findByRole("dialog", { name: "更多操作" });
    const wrap = within(more).getByRole("button", { name: "换行" });
    expect(wrap).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(wrap);
    expect(wrap).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem("ecom.csv-description-mode")).toBe("wrap");
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "更多操作" }),
      ).not.toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: "查看完整描述：CSV 商品" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("tab", { name: "完整描述" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(within(dialog).getByText(/CSV 描述第一段/)).toBeInTheDocument();
  });

  it("shows placeholders and an image link when list thumbnails are disabled", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: ["name", "primary_image_url", "description_html", "source_url"],
          rows: [
            {
              name: "CSV 商品",
              primary_image_url: "https://images.example.test/csv.jpg",
              description_html: "<p>CSV 描述</p>",
              source_url: "https://example.test/p/1",
            },
          ],
          total: 1,
          source: "products.csv",
        }),
      ),
    );

    const client = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: Infinity } },
    });
    render(
      <QueryClientProvider client={client}>
        <PreviewSettingsContext.Provider
          value={{
            thumbnailsEnabled: false,
            realtimeLimit: 50,
            realtimeBatchSize: 50,
            sourceLinkMode: "window",
            ready: true,
          }}
        >
          <TaskCsvPreview taskId="web-1" live={false} />
        </PreviewSettingsContext.Provider>
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("img", { name: "缩略图已关闭，点击查看大图" }),
    ).toBeInTheDocument();
    expect(document.querySelector("table img")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "预览图片：CSV 商品" }));
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).queryByRole("group", { name: "商品缩略图" }),
    ).not.toBeInTheDocument();
    expect(within(dialog).getByText("CSV 商品")).toBeInTheDocument();
  });

  it("keeps the image URL in its own column and opens the fullscreen table", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: ["name", "primary_image_url", "description_html", "source_url"],
          rows: [
            {
              name: "CSV 商品",
              primary_image_url: "https://images.example.test/csv.jpg",
              description_html: "<p>CSV 描述</p>",
              source_url: "https://example.test/p/1",
            },
          ],
          total: 1,
          source: "products.csv",
        }),
      ),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);

    expect(
      await screen.findByRole("columnheader", { name: /^商品图/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: /^图片链接/ })).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: /^商品页链接/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", {
        name: "https://images.example.test/csv.jpg",
      }),
    ).toHaveAttribute("href", "https://images.example.test/csv.jpg");
    expect(
      screen.getByRole("link", {
        name: "https://example.test/p/1",
      }),
    ).toHaveAttribute("href", "https://example.test/p/1");
    expect(
      within(screen.getByRole("table", { name: "运行 CSV 预览" })).queryByText(
        "来源页",
      ),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "复制图片链接：CSV 商品" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("separator", { name: "调整「图片链接」列宽" }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "全屏查看 CSV 表格预览" }));
    const dialog = await screen.findByRole("dialog", { name: "CSV 表格预览" });
    expect(
      within(dialog).getByRole("table", { name: "运行 CSV 预览" }),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("link", {
        name: "https://images.example.test/csv.jpg",
      }),
    ).toHaveAttribute("href", "https://images.example.test/csv.jpg");

    fireEvent.click(
      within(dialog).getByRole("button", { name: "关闭全屏 CSV 表格预览" }),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "CSV 表格预览" }),
      ).not.toBeInTheDocument(),
    );
    expect(screen.getByRole("table", { name: "运行 CSV 预览" })).toBeInTheDocument();
  });

  it("searches, filters, sorts and clears the CSV query", async () => {
    const labels = ["name", "price_amount", "source_url"];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      if (url.pathname.endsWith("/url-status")) {
        return Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          url: "",
          normalized_url: "",
          status: "not_found",
          notes: [],
          csv: { available: true, source: "products.csv", match_total: 0, matches: [] },
          items: { available: true, match_total: 0, matches: [] },
        });
      }
      const query = url.searchParams.get("q");
      return Response.json({
        task_id: "web-1",
        state: "FINISHED",
        live: false,
        columns: labels,
        rows: [
          {
            name: query === "robe" ? "Robe été" : "Écharpe",
            price_amount: "20",
            source_url: "https://example.test/p/1",
          },
        ],
        total: 2,
        matched_total: query === "robe" ? 1 : 2,
        facets: {
          missing_image: 1,
          missing_price: 1,
          missing_description: 0,
        },
        source: "products.csv",
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);
    expect(
      await screen.findByRole("table", { name: "运行 CSV 预览" }),
    ).toBeInTheDocument();

    const search = screen.getByRole("searchbox", { name: "搜索 CSV 商品" });
    fireEvent.change(search, { target: { value: "robe" } });
    fireEvent.keyDown(search, { key: "Enter" });
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes("q=robe")),
      ).toBe(true),
    );
    expect(await screen.findByText(/匹配 1 \/ 共 2 行/)).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: /^筛选/ }));
    const filterPanel = await screen.findByRole("dialog", { name: "筛选" });
    fireEvent.click(within(filterPanel).getByRole("checkbox", { name: /缺价格/ }));
    fireEvent.click(within(filterPanel).getByRole("button", { name: "应用" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes("missing=price")),
      ).toBe(true),
    );

    fireEvent.click(screen.getByRole("button", { name: "按「价格」排序" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => {
          const request = String(input);
          return (
            request.includes("sort=price_amount") && !request.includes("order=desc")
          );
        }),
      ).toBe(true),
    );

    fireEvent.click(screen.getByRole("button", { name: "按「价格」排序" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([input]) =>
            String(input).includes("sort=price_amount") &&
            String(input).includes("order=desc"),
        ),
      ).toBe(true),
    );

    fireEvent.click(screen.getByRole("button", { name: "清空 CSV 搜索" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => {
          const request = String(input);
          return request.includes("missing=price") && !request.includes("q=");
        }),
      ).toBe(true),
    );
  });

  it("looks up a complete URL and shows CSV and work-item status", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      if (url.pathname.endsWith("/url-status")) {
        return Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          url: "https://example.test/p/1",
          normalized_url: "https://example.test/p/1",
          status: "failed",
          notes: [],
          csv: {
            available: true,
            source: "products.csv",
            match_total: 0,
            matches: [],
          },
          items: {
            available: true,
            match_total: 1,
            matches: [
              {
                item_id: "p-1",
                item_type: "product",
                url: "https://example.test/p/1",
                state: "FAILED",
                attempts: 2,
                failure_class: "permanent",
                discovered_from: "listing",
                parent_url: "https://example.test/c/1",
                updated_at: "2026-12-05T00:00:00+00:00",
                reason: "validation_error",
                reasons: ["missing_price"],
                name: null,
                price_amount: null,
                price_currency: null,
                status: null,
                links: null,
                added: null,
                error: null,
              },
            ],
          },
        });
      }
      return Response.json({
        task_id: "web-1",
        state: "FINISHED",
        live: false,
        columns: ["name", "source_url"],
        rows: [],
        total: 0,
        matched_total: 0,
        facets: {
          missing_image: 0,
          missing_price: 0,
          missing_description: 0,
        },
        source: "products.csv",
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithRouter(<TaskCsvPreview taskId="web-1" live={false} />);
    const search = await screen.findByRole("searchbox", {
      name: "搜索 CSV 商品",
    });
    fireEvent.change(search, {
      target: { value: "https://example.test/p/1" },
    });
    fireEvent.keyDown(search, { key: "Enter" });

    expect(await screen.findByText("采集失败")).toBeVisible();
    expect(screen.getByText("CSV 0 · 工作项 1")).toBeVisible();
    fireEvent.click(screen.getByText("核查明细"));
    expect(await screen.findByText("validation_error · missing_price")).toBeVisible();
    expect(
      screen.getByRole("link", { name: "查看失败工作项" }).getAttribute("href"),
    ).toContain("items=failed");
  });

  it("copies the source URL from the row action menu", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: ["name", "price_amount", "source_url"],
          rows: [
            {
              name: "CSV 商品",
              price_amount: "20",
              source_url: "https://example.test/p/1",
            },
          ],
          total: 1,
          matched_total: 1,
          facets: {
            missing_image: 0,
            missing_price: 0,
            missing_description: 0,
          },
          source: "products.csv",
        }),
      ),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);
    fireEvent.pointerDown(
      await screen.findByRole("button", { name: "复制：CSV 商品" }),
      { button: 0 },
    );
    fireEvent.click(await screen.findByRole("menuitem", { name: "复制商品页链接" }));

    await waitFor(() =>
      expect(writeText).toHaveBeenCalledWith("https://example.test/p/1"),
    );
    expect(await screen.findByText("已复制商品页链接")).toBeInTheDocument();
  });

  it("uses the full display panel, persists visible columns and keeps legacy width keys", async () => {
    localStorage.setItem(
      "ecom.table.task-csv-preview.columns.v1",
      JSON.stringify({ name: 240 }),
    );
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: ["name", "brand", "source_url"],
          rows: [
            {
              name: "CSV 商品",
              brand: "Fixture",
              source_url: "https://example.test/p/1",
            },
          ],
          total: 1,
          matched_total: 1,
          facets: {
            missing_image: 0,
            missing_price: 0,
            missing_description: 0,
          },
          source: "products.csv",
        }),
      ),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);
    expect(
      await screen.findByRole("columnheader", { name: /^品牌/ }),
    ).toBeInTheDocument();
    const handle = screen.getByRole("separator", { name: "调整「商品名」列宽" });
    expect(handle).toHaveAttribute("aria-valuenow", "240");

    fireEvent.click(screen.getByRole("button", { name: "显示选项" }));
    const panel = await screen.findByRole("dialog", { name: "显示选项" });
    expect(within(panel).getByRole("tab", { name: "显示列" })).toBeInTheDocument();
    expect(within(panel).getByRole("tab", { name: "列顺序" })).toBeInTheDocument();
    expect(within(panel).getByRole("tab", { name: "列宽" })).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("checkbox", { name: "品牌" }));
    expect(
      screen.queryByRole("columnheader", { name: /^品牌/ }),
    ).not.toBeInTheDocument();
    expect(
      JSON.parse(
        localStorage.getItem("ecom.table.task-csv-preview.visible.v1") ?? "{}",
      ),
    ).toMatchObject({ brand: false });

    fireEvent.click(within(panel).getByRole("button", { name: "恢复全部默认" }));
    expect(screen.getByRole("columnheader", { name: /^品牌/ })).toBeInTheDocument();
    expect(
      screen.getByRole("separator", { name: "调整「商品名」列宽" }),
    ).toHaveAttribute("aria-valuenow", "200");
    expect(localStorage.getItem("ecom.table.task-csv-preview.columns.v1")).toBeNull();
  });

  it("applies CSV filters from the on-demand panel with removable chips and clear-in-place", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      if (url.pathname.endsWith("/url-status")) {
        return Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          url: "",
          normalized_url: "",
          status: "not_found",
          notes: [],
          csv: { available: true, source: "products.csv", match_total: 0, matches: [] },
          items: { available: true, match_total: 0, matches: [] },
        });
      }
      return Response.json({
        task_id: "web-1",
        state: "FINISHED",
        live: false,
        columns: ["name", "price_amount", "source_url"],
        rows: [
          {
            name: "CSV 商品",
            price_amount: "20",
            source_url: "https://example.test/p/1",
          },
        ],
        total: 2,
        matched_total: 1,
        facets: {
          missing_image: 2,
          missing_price: 1,
          missing_description: 0,
        },
        source: "products.csv",
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);
    await screen.findByRole("table", { name: "运行 CSV 预览" });
    expect(screen.queryByRole("checkbox", { name: /缺价格/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^筛选/ }));
    const panel = await screen.findByRole("dialog", { name: "筛选" });
    const missingPrice = within(panel).getByRole("checkbox", { name: /缺价格/ });
    expect(within(panel).getByText("(1)")).toBeInTheDocument();
    fireEvent.click(missingPrice);
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes("missing=price")),
      ).toBe(false),
    );
    fireEvent.click(within(panel).getByRole("button", { name: "应用" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes("missing=price")),
      ).toBe(true),
    );
    expect(screen.queryByRole("dialog", { name: "筛选" })).not.toBeInTheDocument();
    const chip = screen.getByRole("button", { name: "移除筛选：缺价格" });
    expect(chip).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "筛选（已应用 1 项）" }),
    ).toBeInTheDocument();

    fireEvent.click(chip);
    await waitFor(() =>
      expect(
        fetchMock.mock.calls
          .slice(1)
          .some(
            ([input]) =>
              !String(input).includes("missing=price") &&
              !String(input).includes("url-status"),
          ),
      ).toBe(true),
    );
    expect(
      screen.queryByRole("button", { name: "移除筛选：缺价格" }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^筛选/ }));
    const reopened = await screen.findByRole("dialog", { name: "筛选" });
    fireEvent.click(within(reopened).getByRole("checkbox", { name: /缺图片/ }));
    fireEvent.click(within(reopened).getByRole("button", { name: "清除全部" }));
    expect(screen.getByRole("dialog", { name: "筛选" })).toBeInTheDocument();
    expect(
      within(reopened).getByRole("checkbox", { name: /缺图片/ }),
    ).not.toBeChecked();
    expect(
      fetchMock.mock.calls.some(([input]) => String(input).includes("missing=image")),
    ).toBe(false);

    fireEvent.change(within(reopened).getByLabelText("搜索范围"), {
      target: { value: "name" },
    });
    fireEvent.change(within(reopened).getByRole("searchbox", { name: "关键词" }), {
      target: { value: "robe" },
    });
    fireEvent.click(within(reopened).getByRole("button", { name: "应用" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => {
          const request = new URL(String(input), "http://localhost");
          return (
            request.searchParams.get("q") === "robe" &&
            request.searchParams.get("field") === "name"
          );
        }),
      ).toBe(true),
    );
    expect(
      screen.getByRole("button", { name: "移除筛选：关键词 robe" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "移除筛选：范围 商品名" }),
    ).toBeInTheDocument();
  });

  it("paginates with the shared footer, supports page-size changes and resets page on change", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      const limit = Number(url.searchParams.get("limit") ?? "20");
      const offset = Number(url.searchParams.get("offset") ?? "0");
      return Response.json({
        task_id: "web-1",
        state: "FINISHED",
        live: false,
        columns: ["name", "source_url"],
        rows: [
          {
            name: `Row ${offset}`,
            source_url: `https://example.test/p/${offset}`,
          },
        ],
        total: 45,
        matched_total: 45,
        facets: {
          missing_image: 0,
          missing_price: 0,
          missing_description: 0,
        },
        source: "products.csv",
        __limit: limit,
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);
    await screen.findByRole("table", { name: "运行 CSV 预览" });
    expect(screen.getByText("第 1–20 行，共 45 行")).toBeInTheDocument();
    const firstCsvCall = () =>
      fetchMock.mock.calls
        .map(([input]) => new URL(String(input), "http://localhost"))
        .filter((url) => url.pathname.endsWith("/csv"));
    expect(firstCsvCall()[0]?.searchParams.get("limit")).toBe("20");
    expect(firstCsvCall()[0]?.searchParams.get("offset")).toBe("0");

    fireEvent.click(screen.getByRole("button", { name: "下一页" }));
    await waitFor(() =>
      expect(firstCsvCall().at(-1)?.searchParams.get("offset")).toBe("20"),
    );
    expect(screen.getByText("第 21–40 行，共 45 行")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("每页条数"), {
      target: { value: "50" },
    });
    await waitFor(() =>
      expect(firstCsvCall().at(-1)?.searchParams.get("limit")).toBe("50"),
    );
    expect(firstCsvCall().at(-1)?.searchParams.get("offset")).toBe("0");
    expect(screen.getByText("第 1–45 行，共 45 行")).toBeInTheDocument();
  });

  it("shares toolbar, filters, page state and footer with fullscreen while mounting one table", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://localhost");
      const offset = Number(url.searchParams.get("offset") ?? "0");
      return Response.json({
        task_id: "web-1",
        state: "FINISHED",
        live: false,
        columns: ["name", "source_url"],
        rows: [
          {
            name: `Row ${offset}`,
            source_url: `https://example.test/p/${offset}`,
          },
        ],
        total: 45,
        matched_total: 45,
        facets: {
          missing_image: 0,
          missing_price: 0,
          missing_description: 0,
        },
        source: "products.csv",
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);
    await screen.findByRole("table", { name: "运行 CSV 预览" });
    fireEvent.click(screen.getByRole("button", { name: "全屏查看 CSV 表格预览" }));
    const dialog = await screen.findByRole("dialog", { name: "CSV 表格预览" });
    expect(screen.getAllByRole("table", { name: "运行 CSV 预览" })).toHaveLength(1);
    expect(
      within(dialog).getByRole("searchbox", { name: "搜索 CSV 商品" }),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "显示选项" }),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: /^筛选/ })).toBeInTheDocument();
    expect(within(dialog).getByLabelText("每页条数")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "全屏查看 CSV 表格预览" }),
    ).not.toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "下一页" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => String(input).includes("offset=20")),
      ).toBe(true),
    );
    const callsBeforeClose = fetchMock.mock.calls.length;
    fireEvent.click(
      within(dialog).getByRole("button", { name: "关闭全屏 CSV 表格预览" }),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "CSV 表格预览" }),
      ).not.toBeInTheDocument(),
    );
    expect(screen.getByRole("table", { name: "运行 CSV 预览" })).toBeInTheDocument();
    expect(screen.getByText("第 21–40 行，共 45 行")).toBeInTheDocument();
    expect(fetchMock.mock.calls.length).toBe(callsBeforeClose);
  });

  it("opens preview settings from the more menu", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith("/api/system/preview-settings")) {
          return Response.json({
            thumbnails_enabled: true,
            realtime_limit: 5,
            realtime_batch_size: 50,
            source_link_mode: "window",
          });
        }
        if (url.startsWith("/api/system/image-proxy")) {
          return Response.json({
            mode: "auto",
            proxy: null,
            service_proxy_configured: false,
          });
        }
        return Response.json({
          task_id: "web-1",
          state: "FINISHED",
          live: false,
          columns: ["name", "source_url"],
          rows: [{ name: "CSV 商品", source_url: "https://example.test/p/1" }],
          total: 1,
          matched_total: 1,
          facets: {
            missing_image: 0,
            missing_price: 0,
            missing_description: 0,
          },
          source: "products.csv",
        });
      }),
    );

    renderWithQuery(<TaskCsvPreview taskId="web-1" live={false} />);
    await screen.findByRole("table", { name: "运行 CSV 预览" });
    fireEvent.click(screen.getByRole("button", { name: "更多操作" }));
    const more = await screen.findByRole("dialog", { name: "更多操作" });
    fireEvent.click(within(more).getByRole("button", { name: /预览设置/ }));
    await waitFor(() =>
      expect(
        screen.getByText(/调整商品图片和原网页源码抓取的出口/),
      ).toBeInTheDocument(),
    );
    expect(screen.getByRole("button", { name: "关闭预览设置" })).toBeInTheDocument();
  });
});
