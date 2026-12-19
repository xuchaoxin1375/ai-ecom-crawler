import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useNavigate } from "react-router-dom";
import { expect, it } from "vitest";
import type { WorkbenchTreePayload } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchPage } from "./WorkbenchPage";
import {
  setupWorkbenchPage,
  date,
  task,
  definition,
  nodes,
  tree,
  recent,
  productItem,
  stubFetch,
} from "./workbenchPageFixtures";

setupWorkbenchPage();

it("promotes selected tasks to formal collection without starting a run", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "选择任务" }));
  fireEvent.click(
    await screen.findByRole("checkbox", { name: "选择任务 fixture.example" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "转为正式采集" }));

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks/n-1") && init?.method === "PATCH",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      collection_mode: "formal",
      limits: {
        max_urls: null,
        max_products: null,
        max_seconds: null,
      },
    });
  });
  expect(
    fetchMock.mock.calls.some(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks/n-1/start") &&
        init?.method === "POST",
    ),
  ).toBe(false);
});

it("warns that an active trial run keeps its mode when promoting to formal", async () => {
  const treeWithTrial: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        definition: { ...definition, collection_mode: "sample" },
        run_count: 1,
        running_count: 1,
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: task.counts,
          started_at: date,
          updated_at: date,
          collection_mode: "sample",
          can_continue: false,
        },
      },
    ],
  };
  stubFetch(false, recent, treeWithTrial);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "选择任务" }));
  fireEvent.click(
    await screen.findByRole("checkbox", { name: "选择任务 fixture.example" }),
  );

  expect(await screen.findByText(/当前运行仍按试采完成/)).toBeVisible();
});

it("warns in the task editor when switching an active trial run to formal", async () => {
  const treeWithTrial: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        definition: { ...definition, collection_mode: "sample" },
        run_count: 1,
        running_count: 1,
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: task.counts,
          started_at: date,
          updated_at: date,
          collection_mode: "sample",
          can_continue: false,
        },
      },
    ],
  };
  stubFetch(false, recent, treeWithTrial);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  fireEvent.change(await screen.findByLabelText("采集模式"), {
    target: { value: "formal" },
  });

  expect(await screen.findByText(/当前试采运行仍按试采完成/)).toBeVisible();
});

it("requires bulk confirmation before starting an unlimited formal task", async () => {
  const fetchMock = stubFetch(false, recent, tree, [productItem], {
    warnings: [
      {
        code: "FORMAL_UNLIMITED",
        message: "正式采集未设置上限。",
        requires_ack: true,
      },
    ],
    requires_confirmation: true,
    acknowledge: { stale_rule: false, unlimited_limits: true },
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const start = await screen.findByRole("button", { name: "开始采集可采任务" });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);

  const dialog = await screen.findByRole("dialog", { name: "批量启动前确认" });
  const confirm = within(dialog).getByRole("button", {
    name: "启动 1 个任务",
  });
  expect(confirm).toBeDisabled();
  fireEvent.click(
    within(dialog).getByRole("checkbox", {
      name: /正式模式下使用未设置的上限/,
    }),
  );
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
      acknowledge_unlimited: true,
    });
  });
});

it("bulk imports tasks into a new directory without creating a batch", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  expect(
    screen.queryByRole("menuitem", { name: "添加已有分组" }),
  ).not.toBeInTheDocument();
  expect(screen.queryByRole("menuitem", { name: "新建分组" })).not.toBeInTheDocument();
  fireEvent.click(await screen.findByRole("menuitem", { name: "批量创建" }));

  const dialog = await screen.findByRole("dialog", { name: "批量创建同类任务" });
  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "202612 法国纺织" },
  });
  fireEvent.change(within(dialog).getByLabelText(/采集模式/), {
    target: { value: "formal" },
  });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: {
      value: "https://one.example/\ntwo.example\nnot a url\none.example",
    },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录并创建任务" }));

  await waitFor(() => {
    const groupCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/groups") && init?.method === "POST",
    );
    expect(groupCall).toBeTruthy();
    expect(JSON.parse(String(groupCall?.[1]?.body))).toEqual({
      name: "202612 法国纺织",
      parent_id: null,
    });
  });

  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks") && init?.method === "POST",
    );
    expect(taskCalls).toHaveLength(2);
    expect(taskCalls.map(([, init]) => JSON.parse(String(init?.body)))).toEqual([
      expect.objectContaining({
        input_url: "https://one.example/",
        parent_id: "g-created-1",
        collection_mode: "formal",
        country: "FR",
        language: "fr",
        market: "FR",
        category: "纺织",
        limits: {
          max_urls: null,
          max_products: null,
          max_seconds: null,
        },
      }),
      expect.objectContaining({
        input_url: "https://two.example/",
        parent_id: "g-created-1",
      }),
    ]);
  });

  expect(
    fetchMock.mock.calls.some(([url]) => String(url).includes("/api/batches")),
  ).toBe(false);
  expect(
    fetchMock.mock.calls.some(([url]) =>
      String(url).includes("/api/workbench/import-batch"),
    ),
  ).toBe(false);

  const result = await screen.findByRole("dialog", { name: "批量创建结果" });
  expect(within(result).getByText(/成功创建 2 个任务/)).toBeInTheDocument();
  expect(within(result).getByText(/目录「202612 法国纺织」已创建/)).toBeInTheDocument();
});

it("uses trial limits when bulk importing in sample mode", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "批量创建" }));
  const dialog = await screen.findByRole("dialog", { name: "批量创建同类任务" });
  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "试采目录" },
  });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "sample.example" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录并创建任务" }));

  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/api/workbench/tasks") && init?.method === "POST",
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
      input_url: "https://sample.example/",
      collection_mode: "sample",
      limits: {
        max_urls: 100,
        max_products: 20,
        max_seconds: 180,
      },
    });
  });
});

it("defaults new tasks to the Default directory when available", async () => {
  const defaultTree: WorkbenchTreePayload = {
    nodes: [
      ...nodes,
      {
        node_id: "g-default",
        node_type: "group",
        parent_id: null,
        name: "Default",
        sort_order: 1,
        created_at: date,
        updated_at: date,
      },
    ],
  };
  stubFetch(false, recent, defaultTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  await within(treePanel).findByText("Default");
  fireEvent.click(screen.getByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  expect(within(dialog).getByLabelText("目标目录")).toHaveValue("g-default");
});

it("starts a task definition and opens the create dialogs", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const start = await screen.findByRole("button", {
    name: "启动 fixture.example",
  });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);
  const startDialog = await screen.findByRole("dialog");
  const confirm = within(startDialog).getByRole("button", {
    name: "开始采集",
  });
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);
  await waitFor(() => {
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/tasks/n-1/start"),
      ),
    ).toBe(true);
  });

  fireEvent.click(screen.getByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建目录" }));
  expect(await screen.findByRole("dialog", { name: "新建目录" })).toBeInTheDocument();
});

it("creates nested groups from a slash-separated name", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建目录" }));
  const dialog = await screen.findByRole("dialog", { name: "新建目录" });
  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "法国 / 纺织 / 2026-11" },
  });
  expect(
    within(dialog).getByText(/将创建：法国 \/ 纺织 \/ 2026-11/),
  ).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录" }));
  await waitFor(() => {
    const groupCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/groups",
    );
    expect(groupCalls).toHaveLength(3);
  });
  const bodies = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/groups")
    .map(([, init]) => JSON.parse(String(init?.body)));
  expect(bodies).toEqual([
    { name: "法国", parent_id: null },
    { name: "纺织", parent_id: "g-created-1" },
    { name: "2026-11", parent_id: "g-created-2" },
  ]);
});

it("creates intermediate groups for a nested task name", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://fixture.example/" },
  });
  fireEvent.change(within(dialog).getByLabelText("显示名称"), {
    target: { value: "法国/纺织/fixture.example" },
  });
  expect(
    within(dialog).getByText(/将创建：法国 \/ 纺织 \/ fixture\.example/),
  ).toBeInTheDocument();

  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));
  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/tasks",
    );
    expect(taskCalls).toHaveLength(1);
  });
  const bodies = fetchMock.mock.calls
    .filter(
      ([url]) =>
        String(url) === "/api/workbench/groups" ||
        String(url) === "/api/workbench/tasks",
    )
    .map(([, init]) => JSON.parse(String(init?.body)));
  expect(bodies[0]).toEqual({ name: "法国", parent_id: null });
  expect(bodies[1]).toEqual({ name: "纺织", parent_id: "g-created-1" });
  expect(bodies[2]).toEqual(
    expect.objectContaining({
      name: "fixture.example",
      parent_id: "g-created-2",
    }),
  );
  expect(bodies[2]).not.toHaveProperty("rule_id");
});

it("creates a pending task without a rule or group", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://unknown.example/" },
  });

  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));
  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/tasks",
    );
    expect(taskCalls).toHaveLength(1);
  });
  const body = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/tasks")
    .map(([, init]) => JSON.parse(String(init?.body)))[0];
  expect(body).toEqual(
    expect.objectContaining({
      input_url: "https://unknown.example/",
      parent_id: null,
      collection_mode: "sample",
    }),
  );
  expect(body).not.toHaveProperty("rule_id");
  expect(body).not.toHaveProperty("rule_version");
});

it("submits the headful browser permission when creating a task", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://assist.example/" },
  });
  fireEvent.click(within(dialog).getByRole("checkbox", { name: /允许有头浏览器/ }));
  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));

  await waitFor(() => {
    expect(
      fetchMock.mock.calls.some(([url]) => String(url) === "/api/workbench/tasks"),
    ).toBe(true);
  });
  const body = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/tasks")
    .map(([, init]) => JSON.parse(String(init?.body)))[0];
  expect(body).toEqual(
    expect.objectContaining({
      input_url: "https://assist.example/",
      browser_assist: true,
    }),
  );
});

it("creates a formal task with unlimited defaults", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "新建" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "新建单个任务" }));
  const dialog = await screen.findByRole("dialog", { name: "新建单个任务" });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "https://production.example/" },
  });
  fireEvent.change(within(dialog).getByLabelText("采集模式"), {
    target: { value: "formal" },
  });
  expect(within(dialog).getByLabelText("最大商品")).toHaveValue(null);
  expect(within(dialog).getByLabelText("最大秒数")).toHaveValue(null);
  expect(within(dialog).getByLabelText("最大 URL")).toHaveValue(null);

  fireEvent.click(within(dialog).getByRole("button", { name: "创建任务" }));
  await waitFor(() => {
    const taskCalls = fetchMock.mock.calls.filter(
      ([url]) => String(url) === "/api/workbench/tasks",
    );
    expect(taskCalls).toHaveLength(1);
  });
  const body = fetchMock.mock.calls
    .filter(([url]) => String(url) === "/api/workbench/tasks")
    .map(([, init]) => JSON.parse(String(init?.body)))[0];
  expect(body.collection_mode).toBe("formal");
  expect(body.limits).toEqual(
    expect.objectContaining({
      max_products: null,
      max_seconds: null,
      max_urls: null,
    }),
  );
});

it("opens create dialogs from new query parameters", async () => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench", search: "?new=task" },
    <WorkbenchPage />,
  );
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
});

it.each([
  ["group", "新建目录"],
  ["bulk", "批量创建同类任务"],
])("opens the %s dialog from its new query parameter", async (mode, title) => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench", search: `?new=${mode}` },
    <WorkbenchPage />,
  );
  expect(await screen.findByRole("dialog", { name: title })).toBeInTheDocument();
});

it("reopens a create dialog after the new parameter is cleared", async () => {
  function NewTaskTrigger() {
    const navigate = useNavigate();
    return (
      <button type="button" onClick={() => navigate("/workbench?new=task")}>
        再次新建
      </button>
    );
  }

  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <>
      <WorkbenchPage />
      <NewTaskTrigger />
    </>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "再次新建" }));
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "关闭新建任务" }));
  await waitFor(() =>
    expect(
      screen.queryByRole("dialog", { name: "新建单个任务" }),
    ).not.toBeInTheDocument(),
  );

  fireEvent.click(screen.getByRole("button", { name: "再次新建" }));
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
});

it("does not open create dialogs on a read-only instance", async () => {
  stubFetch(true);
  renderPage(
    "/workbench",
    { pathname: "/workbench", search: "?new=task" },
    <WorkbenchPage />,
  );

  expect(
    await screen.findByText("当前为只读实例，不能新建任务、目录或批量创建。"),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("dialog", { name: "新建单个任务" }),
  ).not.toBeInTheDocument();
});
