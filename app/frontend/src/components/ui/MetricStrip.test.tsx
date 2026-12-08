import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MetricStrip } from "./MetricStrip";

describe("MetricStrip", () => {
  it("fills the strip for three items instead of leaving an empty cell", () => {
    render(
      <MetricStrip
        label="测试概览"
        items={[
          { label: "一", value: "1" },
          { label: "二", value: "2" },
          { label: "三", value: "3" },
        ]}
      />,
    );
    const cells = screen.getAllByText(/^[一二三]$/).map((node) => node.parentElement);
    expect(cells.at(-1)?.className).toContain("col-span-2");
    expect(cells.at(-1)?.className).toContain("lg:col-span-1");
  });

  it("keeps four items in an even grid and renders progress values", () => {
    render(
      <MetricStrip
        label="测试概览"
        items={[
          { label: "一", value: "1" },
          { label: "二", value: "2" },
          { label: "三", value: "3" },
          {
            label: "剩余",
            value: "4",
            progress: 0.62,
            progressLabel: "剩余流量比例",
            tone: "warning",
          },
        ]}
      />,
    );
    const last = screen.getByText("剩余").parentElement;
    expect(last?.className).not.toContain("col-span-2");
    const progress = screen.getByRole("progressbar", { name: "剩余流量比例" });
    expect(progress).toHaveAttribute("aria-valuenow", "62");
    expect(progress.firstElementChild).toHaveClass("bg-warning");
  });

  it("clamps out-of-range progress and ignores missing values", () => {
    render(
      <MetricStrip
        label="测试概览"
        items={[
          { label: "一", value: "1", progress: 2 },
          { label: "二", value: "2", progress: null },
        ]}
      />,
    );
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
  });
});
