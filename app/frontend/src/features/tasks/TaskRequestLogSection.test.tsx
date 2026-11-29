import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TaskRequestPage, TaskRequestRecord } from "../../lib/api";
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
    total: 120,
    offset: 0,
    limit: 50,
    items: [
      record(119, { status: 429, attempt: 2, error: "rate limited", retry_after: 3 }),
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

afterEach(() => vi.unstubAllGlobals());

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
    expect(await screen.findByText("共 120 条")).toBeVisible();
    expect(
      within(table).getByRole("link", { name: "https://shop.test/item/119" }),
    ).toHaveAttribute("href", "https://shop.test/item/119");
    expect(within(table).getByText("429")).toBeVisible();
    expect(within(table).getByText("rate limited · Retry-After 3s")).toBeVisible();
    expect(screen.getByText("第 1 / 3 页")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: /下一页/ }));

    expect(await screen.findByText("第 2 / 3 页")).toBeVisible();
    expect(calls.some((url) => url.includes("offset=50"))).toBe(true);
  });

  it("applies level filters and keyword search", async () => {
    const calls = stubFetch(() =>
      Response.json(page({ total: 2, items: [record(1)] })),
    );

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);
    await screen.findByRole("table", { name: "请求日志" });

    fireEvent.click(screen.getByRole("button", { name: "错误" }));
    await waitFor(() =>
      expect(calls.some((url) => url.includes("level=errors"))).toBe(true),
    );

    fireEvent.click(screen.getByRole("button", { name: "429" }));
    await waitFor(() =>
      expect(calls.some((url) => url.includes("level=429"))).toBe(true),
    );

    fireEvent.change(screen.getByRole("searchbox", { name: "搜索请求日志" }), {
      target: { value: "timeout" },
    });
    fireEvent.keyDown(screen.getByRole("searchbox", { name: "搜索请求日志" }), {
      key: "Enter",
    });

    await waitFor(() =>
      expect(calls.some((url) => url.includes("q=timeout"))).toBe(true),
    );
    expect(calls.at(-1)).toContain("offset=0");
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

  it("clears filters from an empty filtered result", async () => {
    const calls = stubFetch(() => Response.json(page({ total: 0, items: [] })));

    renderPage("*", "/", <TaskRequestLogSection taskId="web-1" taskState="FINISHED" />);
    expect(await screen.findByText("当前筛选没有匹配的请求")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));

    await waitFor(() => {
      const last = calls.at(-1) ?? "";
      expect(last).not.toContain("level=errors");
      expect(last).not.toContain("q=");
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
