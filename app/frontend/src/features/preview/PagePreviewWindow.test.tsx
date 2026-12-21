import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  getPagePreview,
  testTaskRule,
  type PagePreviewResult,
  type RuleTrialResult,
} from "../../lib/api";
import { PreviewSettingsContext } from "../../lib/previewSettings";
import { PagePreviewLink, PagePreviewProvider } from "./PagePreviewProvider";
import { PagePreviewWindow } from "./PagePreviewWindow";

vi.mock("../../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../lib/api")>();
  return { ...actual, getPagePreview: vi.fn(), testTaskRule: vi.fn() };
});

const mockGetPagePreview = vi.mocked(getPagePreview);
const mockTestTaskRule = vi.mocked(testTaskRule);
const TARGET = { url: "https://1.1.1.1/item", taskId: "task-1" };
const SAMPLE_TIME = "2026-11-29T10:32:00Z";
const SAMPLE_HASH = "a".repeat(64);

function archivedPreview(taskId = TARGET.taskId) {
  return preview({
    strategy: "source",
    origin: "archive",
    frame_allowed: false,
    archive_available: true,
    archive: {
      fetched_at: SAMPLE_TIME,
      status: 200,
      task_id: taskId,
      sha256: SAMPLE_HASH,
    },
  });
}

function preview(overrides: Partial<PagePreviewResult> = {}): PagePreviewResult {
  return {
    url: "https://1.1.1.1/item",
    final_url: "https://1.1.1.1/item",
    title: "示例商品",
    strategy: "frame",
    origin: "live",
    frame_allowed: true,
    frame_block_reason: null,
    http_status: 200,
    content_type: "text/html",
    proxy_route: "direct",
    fetched_at: "2026-11-29T10:32:00Z",
    bytes: 1234,
    html: "<html><body>源码内容</body></html>",
    archive_available: false,
    archive: null,
    ...overrides,
  };
}

function newClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
}

function renderWindow(target = TARGET, onClose = vi.fn()) {
  const client = newClient();
  const view = render(
    <QueryClientProvider client={client}>
      <PagePreviewWindow target={target} onClose={onClose} />
    </QueryClientProvider>,
  );
  return { ...view, onClose };
}

beforeEach(() => {
  mockGetPagePreview.mockReset();
  mockTestTaskRule.mockReset();
  window.sessionStorage.clear();
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    value: 1280,
  });
  Object.defineProperty(window, "innerHeight", {
    configurable: true,
    value: 800,
  });
  Object.defineProperty(HTMLElement.prototype, "setPointerCapture", {
    configurable: true,
    value: vi.fn(),
  });
  Object.defineProperty(HTMLElement.prototype, "releasePointerCapture", {
    configurable: true,
    value: vi.fn(),
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("PagePreviewWindow", () => {
  it("waits for the preview before deciding whether the archive is available", async () => {
    mockGetPagePreview.mockReturnValue(new Promise(() => {}));
    renderWindow();
    fireEvent.click(screen.getByRole("button", { name: "规则试跑" }));
    const report = await screen.findByRole("dialog", { name: "规则试跑" });
    expect(within(report).getByRole("status")).toHaveTextContent(
      "正在读取原页归档信息",
    );
    expect(within(report).queryByText(/当前运行没有可用的网页归档/)).toBeNull();
    expect(mockTestTaskRule).not.toHaveBeenCalled();
  });

  it("tests the current task archive, shows values on request, and restores focus", async () => {
    mockGetPagePreview.mockResolvedValue(archivedPreview());
    mockTestTaskRule.mockImplementation(async (input) => ({
      ok: true,
      rule_id: "shop",
      rule_version: "1.0.0",
      fetched_at: SAMPLE_TIME,
      validation_reasons: [],
      fields: {
        name: {
          source: "headline",
          candidates: [
            {
              extractor: "json_ld",
              source: "metadata",
              matches: 0,
              status: "no_match",
            },
            {
              extractor: "embedded_json",
              source: "next_data",
              matches: 1,
              status: "wrong_type",
            },
            {
              extractor: "css_text",
              source: "headline",
              matches: 2,
              status: "selected",
              ...(input.showValues ? { before: "Sample Pack", after: "Pack" } : {}),
            },
          ],
          ...(input.showValues ? { value: "Pack" } : {}),
        },
      },
    }));
    renderWindow();
    await screen.findByTitle("原网页源码渲染");
    const trigger = screen.getByRole("button", { name: "规则试跑" });
    expect(mockTestTaskRule).not.toHaveBeenCalled();
    fireEvent.click(trigger);
    const report = await screen.findByRole("dialog", { name: "规则试跑" });
    expect(await within(report).findByText("校验通过")).toBeInTheDocument();
    expect(mockTestTaskRule).toHaveBeenCalledWith({
      ...TARGET,
      fetchedAt: SAMPLE_TIME,
      archiveSha256: SAMPLE_HASH,
      showValues: false,
      scope: "product",
    });
    expect(within(report).getByText("未命中")).toBeInTheDocument();
    expect(within(report).getByText("字段类型不符")).toBeInTheDocument();
    expect(within(report).getByText("2")).toBeInTheDocument();
    expect(within(report).queryByText("处理前 Sample Pack")).not.toBeInTheDocument();
    fireEvent.click(within(report).getByRole("button", { name: "显示取值预览" }));
    expect(await within(report).findByText("最终值 Pack")).toBeInTheDocument();
    expect(mockTestTaskRule).toHaveBeenLastCalledWith({
      ...TARGET,
      fetchedAt: SAMPLE_TIME,
      archiveSha256: SAMPLE_HASH,
      showValues: true,
      scope: "product",
    });
    fireEvent.click(within(report).getByRole("button", { name: "关闭试跑" }));
    await waitFor(() => expect(trigger).toHaveFocus());
    expect(screen.queryByRole("dialog", { name: "规则试跑" })).not.toBeInTheDocument();
    expect(screen.getByTitle("原网页源码渲染")).toBeInTheDocument();
  });

  it("switches the rule trial to listing rows and shows row diagnostics", async () => {
    mockGetPagePreview.mockResolvedValue(archivedPreview());
    mockTestTaskRule.mockImplementation(async (input): Promise<RuleTrialResult> =>
      input.scope === "rows"
        ? {
            ok: true,
            rule_id: "shop",
            rule_version: "1.0.0",
            fetched_at: SAMPLE_TIME,
            scope: "rows",
            validation_reasons: [],
            rows: {
              matched: 2,
              shown: 2,
              truncated: false,
              candidates: 1,
              stats: { candidates: 1, duplicate_link: 1 },
              items: [
                {
                  row_index: 0,
                  status: "candidate",
                  ...(input.showValues
                    ? { id: "SKU-1", url: "https://1.1.1.1/products/a" }
                    : {}),
                  fields: {
                    name: {
                      source: "card_name",
                      candidates: [
                        {
                          extractor: "css_text",
                          source: "card_name",
                          matches: 1,
                          status: "selected",
                          ...(input.showValues
                            ? { before: "Row A", after: "Row A" }
                            : {}),
                        },
                      ],
                      ...(input.showValues ? { value: "Row A" } : {}),
                    },
                    id: {
                      source: "row_sku",
                      candidates: [
                        {
                          extractor: "css_text",
                          source: "row_sku",
                          matches: 1,
                          status: "selected",
                        },
                      ],
                    },
                  },
                },
                { row_index: 1, status: "duplicate_link", fields: {} },
              ],
            },
          }
        : {
            ok: true,
            rule_id: "shop",
            rule_version: "1.0.0",
            fetched_at: SAMPLE_TIME,
            validation_reasons: [],
            fields: {},
          },
    );
    renderWindow();
    await screen.findByTitle("原网页源码渲染");
    fireEvent.click(screen.getByRole("button", { name: "规则试跑" }));
    const report = await screen.findByRole("dialog", { name: "规则试跑" });
    expect(await within(report).findByText("校验通过")).toBeInTheDocument();
    fireEvent.click(within(report).getByRole("tab", { name: "列表行" }));
    expect(await within(report).findByText("行提取通过")).toBeInTheDocument();
    expect(mockTestTaskRule).toHaveBeenLastCalledWith({
      ...TARGET,
      fetchedAt: SAMPLE_TIME,
      archiveSha256: SAMPLE_HASH,
      showValues: false,
      scope: "rows",
    });
    expect(
      within(report).getByText(/匹配 2 行，候选 1 个；重复链接 1/),
    ).toBeInTheDocument();
    expect(within(report).getByText("重复链接")).toBeInTheDocument();
    expect(within(report).getByText("行编号")).toBeInTheDocument();
    expect(within(report).queryByText("最终值 Row A")).not.toBeInTheDocument();
    fireEvent.click(within(report).getByRole("button", { name: "显示取值预览" }));
    expect(await within(report).findByText("最终值 Row A")).toBeInTheDocument();
    expect(mockTestTaskRule).toHaveBeenLastCalledWith({
      ...TARGET,
      fetchedAt: SAMPLE_TIME,
      archiveSha256: SAMPLE_HASH,
      showValues: true,
      scope: "rows",
    });
  });

  it("explains another task's archive without issuing a trial request", async () => {
    mockGetPagePreview.mockResolvedValue(archivedPreview("another-task"));
    renderWindow();
    await screen.findByTitle("原网页源码渲染");
    fireEvent.click(screen.getByRole("button", { name: "规则试跑" }));
    const report = await screen.findByRole("dialog", { name: "规则试跑" });
    expect(within(report).getByText(/当前运行没有可用的网页归档/)).toBeInTheDocument();
    expect(mockTestTaskRule).not.toHaveBeenCalled();
  });

  it("shows an archive conflict and supports retry in the trial dialog", async () => {
    mockGetPagePreview.mockResolvedValue(archivedPreview());
    mockTestTaskRule
      .mockRejectedValueOnce(
        new ApiError("请刷新原页预览。", 409, { code: "ARCHIVE_UNAVAILABLE" }),
      )
      .mockResolvedValueOnce({
        ok: false,
        rule_id: "shop",
        rule_version: "1.0.0",
        fetched_at: SAMPLE_TIME,
        validation_reasons: ["challenge_page"],
        fields: {},
      });
    renderWindow();
    await screen.findByTitle("原网页源码渲染");
    fireEvent.click(screen.getByRole("button", { name: "规则试跑" }));
    const report = await screen.findByRole("dialog", { name: "规则试跑" });
    expect(await within(report).findByRole("alert")).toHaveTextContent(
      "请刷新原页预览。",
    );
    fireEvent.click(within(report).getByRole("button", { name: "重试" }));
    expect(await within(report).findByText("归档内容是访问验证页")).toBeInTheDocument();
  });

  it("renders the live frame when the site allows embedding", async () => {
    mockGetPagePreview.mockResolvedValue(preview());
    renderWindow();

    const frame = await screen.findByTitle("原网页内容");
    expect(frame).toHaveAttribute("src", "https://1.1.1.1/item");
    expect(frame.getAttribute("sandbox")).toContain("allow-scripts");
    expect(frame.getAttribute("sandbox")).toContain("allow-same-origin");
    expect(frame.getAttribute("sandbox")).not.toContain("allow-top-navigation");
    expect(screen.getByText("内嵌实时页面")).toBeInTheDocument();
    expect(screen.getByText(/浏览器直连/)).toBeInTheDocument();
    expect(screen.getByText("示例商品")).toBeInTheDocument();
  });

  it("falls back to a script-free source frame when embedding is blocked", async () => {
    mockGetPagePreview.mockResolvedValue(
      preview({
        strategy: "source",
        frame_allowed: false,
        frame_block_reason: "x-frame-options",
      }),
    );
    renderWindow();

    const frame = await screen.findByTitle("原网页源码渲染");
    expect(frame).toHaveAttribute("sandbox", "");
    expect(frame.getAttribute("srcdoc")).toContain("源码内容");
    expect(screen.getByRole("button", { name: "内嵌" })).toBeDisabled();
    expect(screen.getByText(/X-Frame-Options/)).toBeInTheDocument();
  });

  it("defaults to source when the probe used a proxy and allows switching", async () => {
    mockGetPagePreview.mockResolvedValue(
      preview({
        strategy: "source",
        proxy_route: "task",
        frame_allowed: true,
      }),
    );
    renderWindow();

    await screen.findByTitle("原网页源码渲染");
    expect(screen.getByText(/经出口代理抓取/)).toBeInTheDocument();
    expect(screen.getByText(/出口 任务出口/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "内嵌" }));
    expect(screen.getByTitle("原网页内容")).toHaveAttribute(
      "src",
      "https://1.1.1.1/item",
    );
    fireEvent.click(screen.getByRole("button", { name: "源码" }));
    expect(screen.getByTitle("原网页源码渲染")).toBeInTheDocument();
  });

  it("prefers the archived page and can switch back to live", async () => {
    const archived = preview({
      strategy: "source",
      origin: "archive",
      archive_available: true,
      archive: {
        fetched_at: "2026-11-27T10:32:00Z",
        status: 200,
        task_id: "task-archive",
      },
    });
    mockGetPagePreview
      .mockResolvedValueOnce(archived)
      .mockResolvedValueOnce(
        preview({ origin: "live", archive_available: true, archive: archived.archive }),
      );
    renderWindow();

    await screen.findByTitle("原网页源码渲染");
    expect(screen.getByText(/抓取时存档/)).toBeInTheDocument();
    expect(screen.getByText(/存档任务 task-archive/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "实时" }));
    await waitFor(() =>
      expect(mockGetPagePreview).toHaveBeenLastCalledWith(
        expect.objectContaining({ source: "live" }),
        expect.anything(),
      ),
    );
    await screen.findByText(/实时抓取/);
  });

  it("switches to source rendering when the frame does not load in time", async () => {
    vi.useFakeTimers();
    mockGetPagePreview.mockResolvedValue(preview());
    renderWindow();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(20);
    });
    expect(screen.getByTitle("原网页内容")).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(12000);
    });
    expect(screen.getByTitle("原网页源码渲染")).toBeInTheDocument();
    expect(screen.getByText(/12 秒未加载完成/)).toBeInTheDocument();
  });

  it("shows a retryable error", async () => {
    mockGetPagePreview
      .mockRejectedValueOnce(new ApiError("原站连接失败", 502))
      .mockResolvedValueOnce(preview({ strategy: "source" }));
    renderWindow();

    await screen.findByText("原网页没有加载出来");
    expect(screen.getByText("原站连接失败")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    await screen.findByTitle("原网页源码渲染");
  });

  it("drags the window by its header", async () => {
    mockGetPagePreview.mockResolvedValue(preview());
    renderWindow();
    await screen.findByTitle("原网页内容");

    const windowEl = screen.getByTestId("page-preview-window");
    const header = windowEl.querySelector("header");
    expect(header).not.toBeNull();
    const left = Number.parseInt(windowEl.style.left, 10);
    const top = Number.parseInt(windowEl.style.top, 10);

    fireEvent.pointerDown(header as HTMLElement, {
      button: 0,
      clientX: 100,
      clientY: 100,
      pointerId: 1,
    });
    fireEvent.pointerMove(header as HTMLElement, {
      clientX: 140,
      clientY: 130,
      pointerId: 1,
    });
    expect(Number.parseInt(windowEl.style.left, 10)).toBe(left + 40);
    expect(Number.parseInt(windowEl.style.top, 10)).toBe(top + 30);

    fireEvent.pointerUp(header as HTMLElement, {
      button: 0,
      clientX: 140,
      clientY: 130,
      pointerId: 1,
    });
  });

  it("uses the full viewport and hides the resize handle on narrow screens", async () => {
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      value: 390,
    });
    Object.defineProperty(window, "innerHeight", {
      configurable: true,
      value: 844,
    });
    mockGetPagePreview.mockResolvedValue(preview());
    renderWindow();

    const windowEl = await screen.findByTestId("page-preview-window");
    expect(windowEl.style.width).toBe("100%");
    expect(windowEl.style.top).toBe("56px");
    expect(windowEl.style.height).toBe("calc(100% - 56px)");
    expect(
      screen.queryByRole("button", { name: "调整窗口大小" }),
    ).not.toBeInTheDocument();
  });

  it("restores desktop geometry when a narrow viewport widens", async () => {
    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      value: 390,
    });
    Object.defineProperty(window, "innerHeight", {
      configurable: true,
      value: 844,
    });
    mockGetPagePreview.mockResolvedValue(preview());
    renderWindow();

    const windowEl = await screen.findByTestId("page-preview-window");
    expect(windowEl.style.width).toBe("100%");

    Object.defineProperty(window, "innerWidth", {
      configurable: true,
      value: 1280,
    });
    Object.defineProperty(window, "innerHeight", {
      configurable: true,
      value: 800,
    });
    fireEvent(window, new Event("resize"));
    await waitFor(() => expect(windowEl.style.width).toBe("665px"));
  });

  it("closes on Escape only when focus is inside the window", async () => {
    mockGetPagePreview.mockResolvedValue(preview());
    const { onClose } = renderWindow();
    await screen.findByTitle("原网页内容");

    screen.getByRole("button", { name: "关闭原网页预览" }).focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    (document.activeElement as HTMLElement | null)?.blur();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

function renderLink(mode: "window" | "tab" = "window", plain = false) {
  const client = newClient();
  return render(
    <QueryClientProvider client={client}>
      <PreviewSettingsContext.Provider
        value={{
          thumbnailsEnabled: true,
          realtimeLimit: 5,
          realtimeBatchSize: 50,
          sourceLinkMode: mode,
          ready: true,
        }}
      >
        <PagePreviewProvider>
          <PagePreviewLink href="https://1.1.1.1/item" taskId="task-1" plain={plain}>
            来源页
          </PagePreviewLink>
        </PagePreviewProvider>
      </PreviewSettingsContext.Provider>
    </QueryClientProvider>,
  );
}

describe("PagePreviewLink", () => {
  it("renders a plain new-tab link without the preview menu when requested", () => {
    renderLink("tab", true);
    const link = screen.getByRole("link", { name: "来源页" });

    expect(link).toHaveAttribute("target", "_blank");
    expect(link).not.toHaveAttribute("aria-haspopup");
    fireEvent.mouseOver(link);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("opens the floating window and leaves modified clicks native", async () => {
    mockGetPagePreview.mockResolvedValue(preview({ strategy: "source" }));
    renderLink();

    const link = screen.getByRole("link", { name: "来源页" });
    fireEvent.click(link, { ctrlKey: true });
    expect(screen.queryByTestId("page-preview-window")).not.toBeInTheDocument();

    fireEvent.click(link);
    expect(await screen.findByTestId("page-preview-window")).toBeInTheDocument();
    expect(mockGetPagePreview).toHaveBeenCalledWith(
      expect.objectContaining({
        url: "https://1.1.1.1/item",
        taskId: "task-1",
        source: "auto",
      }),
      expect.anything(),
    );
  });

  it("shows a hover menu and marks the default action", async () => {
    mockGetPagePreview.mockResolvedValue(preview({ strategy: "source" }));
    renderLink("window");
    const link = screen.getByRole("link", { name: "来源页" });

    fireEvent.mouseOver(link);
    const menu = await screen.findByRole("menu");
    const internal = within(menu).getByRole("menuitem", {
      name: /内部窗口预览/,
    });
    const external = within(menu).getByRole("menuitem", {
      name: /新标签页打开/,
    });
    expect(internal).toHaveTextContent("默认");
    expect(external).not.toHaveTextContent("默认");

    fireEvent.click(internal);
    expect(await screen.findByTestId("page-preview-window")).toBeInTheDocument();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("uses the configured tab default and still offers the window action", async () => {
    mockGetPagePreview.mockResolvedValue(preview({ strategy: "source" }));
    const openMock = vi.fn();
    vi.stubGlobal("open", openMock);
    renderLink("tab");
    const link = screen.getByRole("link", { name: "来源页" });

    fireEvent.click(link);
    expect(screen.queryByTestId("page-preview-window")).not.toBeInTheDocument();

    fireEvent.mouseOver(link);
    const menu = await screen.findByRole("menu");
    const external = within(menu).getByRole("menuitem", {
      name: /新标签页打开/,
    });
    expect(external).toHaveTextContent("默认");
    fireEvent.click(external);
    expect(openMock).toHaveBeenCalledWith(
      "https://1.1.1.1/item",
      "_blank",
      "noopener,noreferrer",
    );

    fireEvent.mouseOver(link);
    const nextMenu = await screen.findByRole("menu");
    fireEvent.click(within(nextMenu).getByRole("menuitem", { name: /内部窗口预览/ }));
    expect(await screen.findByTestId("page-preview-window")).toBeInTheDocument();
  });

  it("opens the menu with the keyboard and returns focus on Escape", async () => {
    mockGetPagePreview.mockResolvedValue(preview({ strategy: "source" }));
    renderLink();
    const link = screen.getByRole("link", { name: "来源页" });

    link.focus();
    fireEvent.keyDown(link, { key: "ArrowDown" });
    const menu = await screen.findByRole("menu");
    expect(within(menu).getByRole("menuitem", { name: /内部窗口预览/ })).toHaveFocus();

    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(link).toHaveFocus();
  });
});
