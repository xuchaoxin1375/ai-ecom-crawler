import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AttributePreviewDialog } from "./AttributePreviewDialog";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AttributePreviewDialog", () => {
  it("shows structured groups and the JSON representation together", () => {
    render(
      <AttributePreviewDialog
        open
        attributes="Taille#S|M~Couleur#Rouge|Bleu"
        productName="Robe en lin"
        sourceUrl="https://example.test/robe"
        onOpenChange={() => undefined}
      />,
    );

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("属性详情")).toBeInTheDocument();
    expect(within(dialog).getByText("Robe en lin")).toBeInTheDocument();
    expect(within(dialog).getByText("Taille")).toBeInTheDocument();
    expect(within(dialog).getByText("Couleur")).toBeInTheDocument();
    expect(within(dialog).getByText("S")).toBeInTheDocument();
    expect(within(dialog).getByText("Rouge")).toBeInTheDocument();
    expect(within(dialog).getByText("2 组 · 4 个值")).toBeInTheDocument();
    expect(within(dialog).getByText(/4 个值 · \d+ 行/)).toBeInTheDocument();

    const code = within(dialog).getByRole("region", { name: "属性 JSON 代码" });
    expect(code).toHaveTextContent('"name": "Taille"');
    expect(code).toHaveTextContent('"values": [');
    expect(within(dialog).getByText("JSON · 只读 · 美化视图")).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: /打开来源页/ })).toHaveAttribute(
      "href",
      "https://example.test/robe",
    );
  });

  it("copies only the JSON source and keeps line numbers out of the copy", async () => {
    const writeText = vi.fn(async (text: string) => {
      void text;
    });
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });

    render(
      <AttributePreviewDialog
        open
        attributes="Taille#S|M"
        onOpenChange={() => undefined}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "复制" }));
    expect(await screen.findByText("已复制")).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledTimes(1);
    const copied = String(writeText.mock.calls[0][0]);
    expect(JSON.parse(copied)).toEqual([{ name: "Taille", values: ["S", "M"] }]);
    expect(copied.startsWith("[")).toBe(true);
  });

  it("explains an empty attribute value without hiding the JSON shape", () => {
    render(
      <AttributePreviewDialog open attributes="" onOpenChange={() => undefined} />,
    );

    expect(screen.getByText("这个商品没有属性值。")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "属性 JSON 代码" })).toHaveTextContent(
      "[]",
    );
  });

  it("keeps an unparseable raw value visible", () => {
    render(
      <AttributePreviewDialog
        open
        attributes="not-a-group"
        onOpenChange={() => undefined}
      />,
    );

    expect(screen.getByText(/无法解析为分组/)).toBeInTheDocument();
    expect(screen.getByText("not-a-group")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "属性 JSON 代码" })).toHaveTextContent(
      "[]",
    );
  });
});
