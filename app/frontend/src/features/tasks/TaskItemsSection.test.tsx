import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TaskItem, TaskItemPage } from "../../lib/api";
import { TaskItemsSection } from "./TaskItemsSection";

function item(overrides: Partial<TaskItem> = {}): TaskItem {
  return {
    item_id: "p-1",
    item_type: "product",
    url: "https://fixture.test/p/1",
    state: "DONE",
    occurred_at: "2026-12-03T10:00:00Z",
    attempts: 1,
    failure_class: null,
    discovered_from: "listing",
    parent_url: "https://fixture.test/c/1",
    result: {},
    ...overrides,
  };
}

function page(items: TaskItem[]): TaskItemPage {
  return {
    total: items.length,
    sources: [
      { source: "listing", count: 1 },
      { source: "sitemap", count: 1 },
    ],
    items,
  };
}

function renderWithQuery(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("TaskItemsSection discovery columns", () => {
  it("shows source and parent URL and filters by source", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        calls.push(url);
        return Response.json(
          page([
            item(
              url.includes("source=sitemap")
                ? {
                    item_id: "p-2",
                    url: "https://fixture.test/p/2",
                    discovered_from: "sitemap",
                    parent_url: "https://fixture.test/sitemap.xml",
                  }
                : {},
            ),
          ]),
        );
      }),
    );

    renderWithQuery(<TaskItemsSection taskId="web-1" taskActive={false} />);

    expect(await screen.findByText("分类/列表翻页")).toBeVisible();
    expect(screen.getByText("https://fixture.test/c/1")).toBeVisible();
    expect(screen.getByText("第 1–1 条，共 1 条 · 第 1/1 页")).toBeVisible();
    expect(screen.getByRole("tab", { name: "商品" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    fireEvent.change(screen.getByLabelText("按来源筛选"), {
      target: { value: "sitemap" },
    });

    await waitFor(() => {
      expect(calls.at(-1)).toContain("source=sitemap");
    });
    expect(await screen.findByText("https://fixture.test/sitemap.xml")).toBeVisible();
    expect(screen.getByText("站点地图")).toBeVisible();

    fireEvent.click(screen.getByRole("tab", { name: "网址" }));
    await waitFor(() => {
      expect(calls.at(-1)).toContain("kind=url");
    });
    expect(screen.getByRole("tab", { name: "网址" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });
});
