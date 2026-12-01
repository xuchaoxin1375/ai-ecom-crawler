import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { TaskItem } from "../../lib/api";
import { PreviewSettingsContext } from "../../lib/previewSettings";
import { ProductPreviewDialog } from "./ProductPreviewDialog";

function product(
  itemId: string,
  name: string,
  image: string,
  description = "",
  attributes = "",
): TaskItem {
  return {
    item_id: itemId,
    item_type: "product",
    url: `https://example.test/${itemId}`,
    state: "DONE",
    occurred_at: "2026-11-27T10:00:00Z",
    attempts: 1,
    failure_class: null,
    result: {
      product_preview: {
        name,
        primary_image_url: image,
        price_amount: 12.5,
        price_currency: "EUR",
        description_text: description,
        description_status: description ? "complete" : "missing",
        attributes,
      },
    },
  };
}

describe("ProductPreviewDialog", () => {
  it("shows a thumbnail rail and switches products with buttons", () => {
    const first = product("p-1", "第一件商品", "https://example.test/1.jpg");
    const second = product("p-2", "第二件商品", "https://example.test/2.jpg");
    const onOpenChange = vi.fn();

    render(
      <ProductPreviewDialog
        open
        item={first}
        items={[first, second]}
        onOpenChange={onOpenChange}
      />,
    );

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("第一件商品")).toBeInTheDocument();
    expect(screen.getByText("1 / 2")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /查看第 \d 个商品/ })).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "下一张商品" }));
    expect(screen.getByText("第二件商品")).toBeInTheDocument();
    expect(screen.getByText("2 / 2")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: /查看第 1 个商品：第一件商品/ }),
    );
    expect(screen.getByText("第一件商品")).toBeInTheDocument();
  });

  it("supports keyboard product navigation", () => {
    const first = product("p-1", "第一件商品", "https://example.test/1.jpg");
    const second = product("p-2", "第二件商品", "https://example.test/2.jpg");

    render(
      <ProductPreviewDialog
        open
        item={first}
        items={[first, second]}
        onOpenChange={() => undefined}
      />,
    );

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "ArrowRight" });
    expect(screen.getByText("第二件商品")).toBeInTheDocument();
  });

  it("falls back to the description or empty state when an image is missing", () => {
    const noImage = product("p-3", "只有描述的商品", "", "这是完整描述内容。");

    render(
      <ProductPreviewDialog
        open
        item={noImage}
        items={[noImage]}
        onOpenChange={() => undefined}
      />,
    );

    expect(screen.getByText("这是完整描述内容。")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "下一张商品" })).toBeNull();
  });

  it("switches the description between rendered text and source", async () => {
    const item = product(
      "p-html",
      "HTML 商品",
      "https://example.test/html.jpg",
      "这是纯文本",
    );
    const preview = item.result.product_preview as Record<string, unknown>;
    preview.description_html = "<p>HTML <strong>源码</strong></p>";

    render(
      <ProductPreviewDialog
        open
        item={item}
        items={[item]}
        onOpenChange={() => undefined}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "完整描述" }));
    fireEvent.click(screen.getByRole("button", { name: "源码" }));
    const source = screen.getByRole("region", { name: "商品描述源码" });
    expect(source).toHaveTextContent("<p>HTML <strong>源码</strong></p>");
    await waitFor(() => {
      expect(source.querySelector(".cm-editor")).toBeInTheDocument();
    });
    expect(source.querySelectorAll(".cm-content span[class]").length).toBeGreaterThan(
      0,
    );

    fireEvent.click(screen.getByRole("button", { name: "阅读" }));
    expect(screen.getByText("这是纯文本")).toBeInTheDocument();
  });

  it("shows attributes as a structured tab with the JSON viewer", () => {
    const item = product(
      "p-4",
      "有属性的商品",
      "https://example.test/4.jpg",
      "",
      "Taille#S|M~Couleur#Rouge",
    );

    render(
      <ProductPreviewDialog
        open
        item={item}
        items={[item]}
        onOpenChange={() => undefined}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "属性" }));
    expect(screen.getByText("Taille")).toBeInTheDocument();
    expect(screen.getByText("Rouge")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "属性 JSON 代码" })).toHaveTextContent(
      '"name": "Taille"',
    );
  });

  it("hides the thumbnail rail when list thumbnails are disabled", () => {
    const first = product("p-1", "第一件商品", "https://example.test/1.jpg");
    const second = product("p-2", "第二件商品", "https://example.test/2.jpg");

    render(
      <PreviewSettingsContext.Provider
        value={{
          thumbnailsEnabled: false,
          realtimeLimit: 50,
          realtimeBatchSize: 50,
          sourceLinkMode: "window",
          ready: true,
        }}
      >
        <ProductPreviewDialog
          open
          item={first}
          items={[first, second]}
          onOpenChange={() => undefined}
        />
      </PreviewSettingsContext.Provider>,
    );

    expect(screen.queryByRole("group", { name: "商品缩略图" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "下一张商品" })).toBeInTheDocument();
  });
});
