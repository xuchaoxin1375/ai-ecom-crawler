import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  TaskRequestFilter,
  TaskRequestPage,
  TaskRequestRecord,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { TaskRequestLogSection } from "./TaskRequestLogSection";

function record(
  seq: number,
  overrides: Partial<TaskRequestRecord> = {},
): TaskRequestRecord {
  return {
    seq,
    ts: `2026-11-29T08:00:${String(seq % 60).padStart(2, "0")}.123Z`,
    attempt: 1,
    engine: "static",
    proxy: "http://127.0.0.1:17404",
    item_type: "product",
    url: `https://shop.test/item/${seq}`,
    status: 200,
    duration_ms: 123.4,
    bytes: 1024,
    error: null,
    retry_after: null,
    ...overrides,
  };
}

function page(overrides: Partial<TaskRequestPage> = {}): TaskRequestPage {
  return {
    task_id: "web-1",
    state: "FINISHED",
    live: false,
    available: true,
    reason: null,
    truncated: false,
    truncated_reason: null,
    skipped_lines: 0,
    quick_counts: { errors: 3, retry: 1, rate_limited: 1 },
    total: 120,
    offset: 0,
    limit: 50,
    items: [
      record(119, {
        status: 429,
        attempt: 2,
        error: "rate limited",
        retry_after: 3,
        proxy: "direct",
      }),
      record(118),
    ],
    ...overrides,
  };
}

function stubFetch(handler: (url: string) => Response | Promise<Response>) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      return handler(url);
    }),
  );
  return calls;
}

function lastParams(calls: string[]): URLSearchParams {
  return new URL(calls.at(-1) ?? "", "http://localhost").searchParams;
}

function lastFilters(calls: string[]): TaskRequestFilter[] {
  const raw = lastParams(calls).get("filter");
  return raw ? (JSON.parse(raw) as TaskRequestFilter[]) : [];
}

beforeEach(() => {
  localStorage.removeItem("ecom.task-requests.refresh-seconds.v1");
  localStorage.removeItem("ecom.task.requests.order.v1");
});

afterEach(() => {
  localStorage.removeItem("ecom.task-requests.refresh-seconds.v1");
  localStorage.removeItem("ecom.task.requests.order.v1");
  vi.unstubAllGlobals();
});

describe("TaskRequestLogSection", () => {
  it("renders newest-first requests and pages through results", async () => {
    const calls = stubFetch((url) => {
      const offset = new URL(url, "http://localhost").searchParams.get("offset");
      return Response.json(
        offset === "50" ? page({ offset: 50, items: [record(69)] }) : page(),
      );
    });

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);

    const table = await screen.findByRole("table", { name: "请求日志" });
    expect(await screen.findByRole("button", { name: "错误(3)" })).toBeVisible();
    expect(
      within(table).getByRole("link", { name: "https://shop.test/item/119" }),
    ).toHaveAttribute("href", "https://shop.test/item/119");
    expect(within(table).getByText("429")).toBeVisible();
    expect(within(table).getByRole("columnheader", { name: /代理出口/ })).toBeVisible();
    expect(within(table).getByText("直连")).toBeVisible();
    expect(within(table).getByText("http://127.0.0.1:17404")).toBeVisible();
    expect(within(table).getByText("rate limited · Retry-After 3s")).toBeVisible();
    expect(screen.getByText("第 1 / 3 页")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: /下一页/ }));

    expect(await screen.findByText("第 2 / 3 页")).toBeVisible();
    expect(calls.some((url) => url.includes("offset=50"))).toBe(true);
  });

  it("switches order and jumps back to the latest page", async () => {
    const calls = stubFetch((url) => {
      const params = new URL(url, "http://localhost").searchParams;
      return Response.json(
        page({
          offset: Number(params.get("offset") ?? 0),
          order: params.get("order") === "asc" ? "asc" : "desc",
        }),
      );
    });

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);
    await screen.findByRole("table", { name: "请求日志" });
    await screen.findByRole("button", { name: "错误(3)" });
    expect(screen.getByText("第 1 / 3 页")).toBeVisible();
    expect(screen.queryByRole("button", { name: "跳到最新" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /下一页/ }));
    await screen.findByText("第 2 / 3 页");
    fireEvent.click(screen.getByRole("button", { name: "跳到最新" }));
    await screen.findByText("第 1 / 3 页");

    const order = screen.getByLabelText("请求日志排序");
    expect(order).toHaveValue("desc");
    fireEvent.change(order, { target: { value: "asc" } });

    await waitFor(() => expect(lastParams(calls).get("order")).toBe("asc"));
    expect(localStorage.getItem("ecom.task.requests.order.v1")).toBe("asc");
    await screen.findByText("第 1 / 3 页");
    expect(screen.getByRole("button", { name: "跳到最新" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "跳到最新" }));
    await screen.findByText("第 3 / 3 页");
    expect(screen.queryByRole("button", { name: "跳到最新" })).not.toBeInTheDocument();
  });

  it("adds quick conditions as chips and keeps keyword search", async () => {
    const calls = stubFetch(() =>
      Response.json(page({ total: 2, items: [record(1)] })),
    );

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);
    await screen.findByRole("table", { name: "请求日志" });
    expect(await screen.findByRole("button", { name: "错误(3)" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "错误(3)" }));
    await waitFor(() =>
      expect(lastFilters(calls)).toContainEqual({
        field: "status",
        operator: "is_error",
      }),
    );
    expect(screen.getByRole("button", { name: "错误(3)" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "移除筛选：状态 是错误" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "429(1)" }));
    await waitFor(() => expect(lastFilters(calls)).toHaveLength(2));
    expect(lastParams(calls).get("match")).toBe("all");
    expect(
      screen.getByRole("button", { name: "移除筛选：状态 等于 429" }),
    ).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "移除筛选：状态 是错误" }));
    await waitFor(() => expect(lastFilters(calls)).toHaveLength(1));
    expect(lastFilters(calls)[0]).toEqual({
      field: "status",
      operator: "eq",
      value: 429,
    });

    fireEvent.change(screen.getByRole("searchbox", { name: "搜索请求日志" }), {
      target: { value: "timeout" },
    });
    fireEvent.keyDown(screen.getByRole("searchbox", { name: "搜索请求日志" }), {
      key: "Enter",
    });

    await waitFor(() =>
      expect(calls.some((url) => url.includes("q=timeout"))).toBe(true),
    );
    expect(lastParams(calls).get("offset")).toBe("0");
  });

  it("builds conditions and switches between all and any", async () => {
    const calls = stubFetch(() =>
      Response.json(page({ total: 2, items: [record(1)] })),
    );

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);
    await screen.findByRole("table", { name: "请求日志" });
    expect(await screen.findByRole("button", { name: "错误(3)" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "添加筛选" }));
    fireEvent.change(screen.getByLabelText("筛选操作符"), {
      target: { value: "gte" },
    });
    fireEvent.change(screen.getByLabelText("筛选值"), {
      target: { value: "400" },
    });
    fireEvent.click(screen.getByRole("button", { name: "添加条件" }));

    expect(await screen.findByText("状态 大于等于 400")).toBeVisible();
    await waitFor(() =>
      expect(lastFilters(calls)).toContainEqual({
        field: "status",
        operator: "gte",
        value: 400,
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "重试(1)" }));
    await waitFor(() => expect(lastFilters(calls)).toHaveLength(2));

    fireEvent.click(screen.getByRole("button", { name: "或" }));
    await waitFor(() => expect(lastParams(calls).get("match")).toBe("any"));

    fireEvent.click(
      screen.getByRole("button", { name: "移除筛选：状态 大于等于 400" }),
    );
    await waitFor(() => expect(lastFilters(calls)).toHaveLength(1));
  });

  it("adjusts the automatic refresh rate while the run is active", async () => {
    stubFetch(() => Response.json(page()));

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="RUNNING" />);
    await screen.findByRole("table", { name: "请求日志" });
    expect(await screen.findByRole("button", { name: "错误(3)" })).toBeVisible();

    const select = screen.getByLabelText("自动刷新频率");
    expect(select).toHaveValue("5");
    fireEvent.change(select, { target: { value: "10" } });
    expect(select).toHaveValue("10");
    expect(localStorage.getItem("ecom.task-requests.refresh-seconds.v1")).toBe("10");
    expect(screen.getByText(/运行中每 10 秒刷新/)).toBeVisible();

    fireEvent.change(select, { target: { value: "0" } });
    expect(select).toHaveValue("0");
    expect(screen.getByText(/自动刷新已关闭/)).toBeVisible();
  });

  it("explains a legacy run without request records", async () => {
    stubFetch(() =>
      Response.json(
        page({
          available: false,
          reason: "legacy",
          total: 0,
          items: [],
        }),
      ),
    );

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);

    expect(await screen.findByText("该运行来自旧版本")).toBeVisible();
    expect(
      screen.getByText("旧运行没有请求记录；请求数、重试和 429 只对新运行可用。"),
    ).toBeVisible();
    expect(
      screen.queryByRole("searchbox", { name: "搜索请求日志" }),
    ).not.toBeInTheDocument();
  });

  it("shows truncation and skipped-line notices", async () => {
    stubFetch(() =>
      Response.json(
        page({
          truncated: true,
          truncated_reason: "records",
          skipped_lines: 2,
        }),
      ),
    );

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);

    expect(await screen.findByText(/请求日志达到容量上限/)).toBeVisible();
    expect(screen.getByText(/有 2 行记录无法解析/)).toBeVisible();
  });

  it("clears conditions from an empty filtered result", async () => {
    const calls = stubFetch((url) => {
      const hasFilter = new URL(url, "http://localhost").searchParams.has("filter");
      return Response.json(hasFilter ? page({ total: 0, items: [] }) : page());
    });

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);
    await screen.findByRole("table", { name: "请求日志" });
    expect(await screen.findByRole("button", { name: "错误(3)" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "错误(3)" }));
    expect(await screen.findByText("当前筛选没有匹配的请求")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "清除全部条件" }));

    await waitFor(() => {
      expect(lastParams(calls).get("filter")).toBeNull();
      expect(lastParams(calls).get("match")).toBeNull();
    });
  });

  it("shows a block-level error when the log cannot be read", async () => {
    stubFetch(() =>
      Response.json({ error: { message: "日志读取失败" } }, { status: 500 }),
    );

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);

    expect(await screen.findByText("读取请求日志失败")).toBeVisible();
    expect(screen.getByText("日志读取失败")).toBeVisible();
  });
});
