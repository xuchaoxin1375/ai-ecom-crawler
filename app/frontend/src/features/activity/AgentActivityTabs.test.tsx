import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import type {
  BuildAttributeAudit as AttributeAudit,
  BuildVisualEvidence as VisualEvidence,
} from "../../lib/api";
import { AgentActivityTabs } from "./AgentActivityTabs";

const audit: AttributeAudit = {
  available: true,
  status: "partial",
  groups: [
    {
      label: "Talla",
      kind: "option",
      values: ["S", "M"],
      extracted_values: ["S", "M"],
      status: "complete",
    },
  ],
};

const visual: VisualEvidence = {
  available: true,
  status: "complete",
  items: [
    {
      kind: "screenshot",
      name: "product-viewport.png",
      url: "/api/builds/build-1/visual/product-viewport.png",
      bytes: 1200,
      content_type: "image/png",
    },
  ],
};

function renderTabs({
  attributeAudit,
  visualEvidence,
}: {
  attributeAudit?: AttributeAudit | null;
  visualEvidence?: VisualEvidence | null;
} = {}) {
  return render(
    <AgentActivityTabs
      timeline={<p>时间线内容</p>}
      attributeAudit={attributeAudit}
      visualEvidence={visualEvidence}
    />,
  );
}

describe("AgentActivityTabs", () => {
  it("shows only the timeline when there is no review evidence", () => {
    renderTabs();

    expect(screen.getByText("时间线内容")).toBeVisible();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  });

  it("switches between timeline, attribute audit and visual evidence", () => {
    renderTabs({ attributeAudit: audit, visualEvidence: visual });

    expect(screen.getByRole("tab", { name: "时间线" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByText("时间线内容")).toBeVisible();

    fireEvent.click(screen.getByRole("tab", { name: "属性审阅" }));
    const attributes = screen.getByRole("tabpanel", { name: "属性审阅" });
    expect(attributes).toBeVisible();
    expect(within(attributes).getByText("Talla")).toBeVisible();
    expect(screen.getByText("时间线内容")).not.toBeVisible();

    fireEvent.click(screen.getByRole("tab", { name: "视觉证据" }));
    const visualPanel = screen.getByRole("tabpanel", { name: "视觉证据" });
    expect(visualPanel).toBeVisible();
    expect(
      within(visualPanel).getByRole("button", {
        name: "查看商品页截图：product-viewport.png",
      }),
    ).toBeVisible();
  });

  it("only exposes tabs whose evidence exists", () => {
    renderTabs({ visualEvidence: visual });

    expect(screen.getByRole("tab", { name: "时间线" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "视觉证据" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "属性审阅" })).not.toBeInTheDocument();
  });

  it("moves tab focus with arrow keys", () => {
    renderTabs({ attributeAudit: audit, visualEvidence: visual });

    const timelineTab = screen.getByRole("tab", { name: "时间线" });
    timelineTab.focus();
    fireEvent.keyDown(timelineTab, { key: "ArrowRight" });

    const attributesTab = screen.getByRole("tab", { name: "属性审阅" });
    expect(attributesTab).toHaveAttribute("aria-selected", "true");
    expect(attributesTab).toHaveFocus();
  });

  it("has no axe violations", async () => {
    const { container } = renderTabs({
      attributeAudit: audit,
      visualEvidence: visual,
    });
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations).toEqual([]);
  });
});
