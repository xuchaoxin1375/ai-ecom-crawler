import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BuildAttributeAudit as AttributeAudit } from "../../lib/api";
import { BuildAttributeAudit } from "./BuildAttributeAudit";

const audit: AttributeAudit = {
  available: true,
  status: "partial",
  category_profile: {
    key: "sports",
    expected: ["size", "color", "certification"],
  },
  groups: [
    {
      label: "Talla",
      kind: "option",
      selector: ".pi_size_selector [role=radio]",
      values: ["XS-S", "S-M", "L-XL"],
      extracted_values: ["XS-S", "S-M", "L-XL"],
      status: "complete",
      note: "radio group in the buy box",
    },
    {
      label: "Color",
      kind: "option",
      values: ["Negro", "Blanco"],
      extracted_values: [],
      status: "missing",
      note: "not declared in the rule",
    },
    {
      label: "Modelo",
      kind: "variant_spec",
      values: ["XS-S", "S-M"],
      extracted_values: ["XS-S", "S-M"],
      status: "partial",
      note: "css_text flattened the table",
    },
  ],
};

describe("BuildAttributeAudit", () => {
  it("shows groups, values and the category checklist", () => {
    render(<BuildAttributeAudit audit={audit} />);

    expect(screen.getByText("属性审阅")).toBeInTheDocument();
    expect(screen.getByText("Talla")).toBeInTheDocument();
    expect(screen.getAllByText("可购买选项")).toHaveLength(2);
    expect(
      screen.getByText(/XS-S \/ S-M \/ L-XL → XS-S \/ S-M \/ L-XL/),
    ).toBeInTheDocument();
    expect(screen.getByText("Color")).toBeInTheDocument();
    expect(screen.getByText(/Negro \/ Blanco → 未采集/)).toBeInTheDocument();
    expect(screen.getByText("变体规格")).toBeInTheDocument();
    expect(
      screen.getByText(/品类检查项：size \/ color \/ certification/),
    ).toBeInTheDocument();
  });

  it("shows a warning when the audit has no groups", () => {
    render(
      <BuildAttributeAudit
        audit={{ available: true, status: "missing", groups: [] }}
      />,
    );
    expect(screen.getByText(/还没有属性审阅证据/)).toBeInTheDocument();
  });
});
