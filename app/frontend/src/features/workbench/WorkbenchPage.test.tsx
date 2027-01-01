import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { renderPage } from "../../test/renderPage";
import { PreviewSettingsContext } from "../../lib/previewSettings";
import { WorkbenchPage } from "./WorkbenchPage";
import {
  setupWorkbenchPage,
  date,
  definition,
  nodes,
  tree,
  recent,
  productItem,
  stubFetch,
} from "./workbenchPageFixtures";

setupWorkbenchPage();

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
  const panel = await screen.findByRole("complementary", { name: "任务目录" });
  expect(await within(panel).findByText("完成")).toBeVisible();
  await waitFor(() => expect(treeReads).toBe(2));
  expect(within(panel).getByText("完成")).toBeVisible();
});

it("requests selected and visible progress in non-overlapping tiers", async () => {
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
  vi.useFakeTimers();
  try {
    renderPage("/workbench", "/workbench", <WorkbenchPage />);
    const advance = async (ms: number) => {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(ms);
      });
    };
    await advance(5);
    await advance(5);
    const panel = screen.getByRole("complementary", { name: "任务目录" });
    expect(requests.some((ids) => ids.join(",") === "web-1")).toBe(true);
    expect(requests.some((ids) => ids.join(",") === "web-2")).toBe(true);
    expect(requests.every((ids) => ids.length === 1)).toBe(true);
    expect(within(panel).getAllByText("4 / 10").length).toBeGreaterThan(0);
    fireEvent.click(within(panel).getByRole("button", { name: "收起目录" }));
    expect(within(panel).getByTitle("1 个任务运行中")).toBeVisible();

    fireEvent.change(within(panel).getByRole("searchbox", { name: "搜索任务树" }), {
      target: { value: "fixture" },
    });
    const beforeSearchSettled = requests.length;
    await advance(3000);
    const afterSearch = requests.slice(beforeSearchSettled);
    expect(afterSearch.length).toBeGreaterThanOrEqual(2);
    expect(afterSearch.every((ids) => ids.join(",") === "web-1")).toBe(true);
    expect(within(panel).getByText("fixture.example")).toBeVisible();
  } finally {
    vi.useRealTimers();
  }
});

it("renders the task tree, recent run and structured events", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByRole("complementary", { name: "任务目录" });
  expect(await within(treePanel).findByText("fixture.example")).toBeInTheDocument();
  const recentSection = screen.getByLabelText("最近运行");
  fireEvent.click(within(recentSection).getByText(/web-1/));
  expect((await screen.findAllByText("task_started")).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "暂停 web-1" })).not.toBeInTheDocument();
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

  const treePanel = await screen.findByRole("complementary", { name: "任务目录" });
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
