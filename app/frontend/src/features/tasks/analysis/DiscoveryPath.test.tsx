import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TaskDiscovery } from "../../../lib/api";
import { DiscoveryPath } from "./DiscoveryPath";

function discoveryFixture(overrides: Partial<TaskDiscovery> = {}): TaskDiscovery {
  return {
    task_id: "web-1",
    task_type: "product",
    available: true,
    declared: {
      entry_url: "https://fixture.test/",
      rule_id: "fixture-rule",
      rule_version: "1",
      sources: [
        {
          type: "listing",
          url: "https://fixture.test/c/1",
          advance: { type: "page_param", param: "page" },
        },
      ],
      notes: "分类页按页码翻页。",
    },
    observed: {
      sources: [
        {
          source: "listing",
          navigation_items: 31,
          product_urls: 308,
          states: { DONE: 308 },
          variants: { page_param: 31 },
          pages: 31,
          links: 350,
          added: 308,
        },
        {
          source: "sitemap",
          navigation_items: 2,
          product_urls: 30,
          states: { DONE: 30 },
          variants: { urlset: 2 },
        },
      ],
      totals: {
        navigation_items: 33,
        product_urls: 338,
        processed: 338,
        valid: 338,
        excluded: 0,
        failed: 0,
        pending: 0,
      },
      sitemaps: [
        {
          url: "https://fixture.test/sitemap.xml.gz",
          state: "DONE",
          type: "index",
          compressed: true,
          compression: "gzip",
          origin: "robots",
          content_encoding: "gzip",
          locations: 2,
          children: 2,
          matched: 2,
          product_candidates: null,
          added: 2,
          excluded: null,
          skipped: 0,
        },
      ],
      samples: [
        {
          url: "https://fixture.test/p/1",
          source: "listing",
          parent_url: "https://fixture.test/c/1",
          item_type: "product",
          state: "DONE",
        },
      ],
    },
    evidence: {
      items_file: true,
      requests_file: true,
      missing: [],
    },
    ...overrides,
  };
}

function renderWithQuery(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

afterEach(() => vi.unstubAllGlobals());

describe("DiscoveryPath", () => {
  it("shows declared sources, observed contributions and sitemap evidence", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json(discoveryFixture())),
    );

    renderWithQuery(
      <DiscoveryPath taskId="web-1" taskActive={false} taskType="product" />,
    );

    expect(
      await screen.findByText(/声明来源：分类\/列表翻页 · 页码参数/),
    ).toBeVisible();
    expect(screen.getAllByText("页码参数 × 31").length).toBeGreaterThan(0);
    expect(screen.getByText("GZip 压缩的 XML")).toBeVisible();
    expect(screen.getByText("来源：robots.txt")).toBeVisible();
    expect(screen.getByText("规则说明（构建 Agent 撰写）：")).toBeVisible();
    expect(screen.getByText("分类页按页码翻页。")).toBeVisible();
    expect(screen.getByText("https://fixture.test/p/1")).toBeVisible();
    expect(screen.getByText("父页面：https://fixture.test/c/1")).toBeVisible();
  });

  it("does not fabricate a path when the run data was cleaned", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json(
          discoveryFixture({
            available: false,
            observed: null,
            evidence: {
              items_file: false,
              requests_file: false,
              missing: [],
              reason: "details_cleared",
              message: "工作项数据已清理，无法还原采集路径",
            },
          }),
        ),
      ),
    );

    renderWithQuery(
      <DiscoveryPath taskId="web-1" taskActive={false} taskType="product" />,
    );

    expect(await screen.findByText("工作项数据已清理")).toBeVisible();
    expect(screen.getByText("工作项数据已清理，无法还原采集路径")).toBeVisible();
    expect(screen.queryByText("来源贡献")).not.toBeInTheDocument();
  });
});
