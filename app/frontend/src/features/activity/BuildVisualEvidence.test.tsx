import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BuildVisualEvidence as VisualEvidence } from "../../lib/api";
import { BuildVisualEvidence } from "./BuildVisualEvidence";

const evidence: VisualEvidence = {
  available: true,
  status: "complete",
  items: [
    {
      kind: "screenshot",
      name: "product-viewport.png",
      url: "/api/builds/build-1/visual/product-viewport.png",
      bytes: 105538,
      content_type: "image/png",
    },
    {
      kind: "product_image",
      name: "product-image.jpg",
      url: "/api/builds/build-1/visual/product-image.jpg",
      bytes: 43465,
      content_type: "image/jpeg",
    },
  ],
  baseline: {
    product_url: "https://example.fr/p/1",
    expected: {
      name: "Example Product",
      price_amount: 12.5,
      price_currency: "EUR",
    },
  },
};

describe("BuildVisualEvidence", () => {
  it("shows thumbnails and opens the full image", async () => {
    render(<BuildVisualEvidence evidence={evidence} />);

    expect(screen.getByText("视觉证据")).toBeInTheDocument();
    expect(screen.getByText("商品页截图")).toBeInTheDocument();
    expect(screen.getByText("商品图")).toBeInTheDocument();
    expect(screen.getByText(/Example Product · 12.5 EUR/)).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "查看商品页截图：product-viewport.png" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByRole("img", { name: /商品页截图 product-viewport\.png/ }),
    ).toHaveAttribute("src", evidence.items[0]!.url);

    fireEvent.click(within(dialog).getByRole("button", { name: "关闭视觉证据" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("shows a blocker without images", () => {
    render(
      <BuildVisualEvidence
        evidence={{
          available: true,
          status: "blocked",
          items: [],
          blocker: "product page returned 403",
        }}
      />,
    );
    expect(screen.getByText(/视觉证据阻断/)).toHaveTextContent("403");
  });

  it("shows partial evidence when images exist but the manifest is incomplete", () => {
    render(
      <BuildVisualEvidence
        evidence={{
          ...evidence,
          status: "missing",
          missing: ["baseline.json", "compare.md"],
        }}
      />,
    );

    expect(screen.getByText("部分")).toBeVisible();
    expect(screen.getByText(/已捕获图片/)).toHaveTextContent("baseline.json");
    expect(
      screen.getByRole("button", { name: "查看商品页截图：product-viewport.png" }),
    ).toBeVisible();
  });

  it("renders nothing when the build has no visual evidence", () => {
    const { container } = render(
      <BuildVisualEvidence
        evidence={{ available: true, status: "missing", items: [] }}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
