import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RunAnalysisSkeleton } from "./RunAnalysisSkeleton";

describe("RunAnalysisSkeleton", () => {
  it("shows a visible loading label, not only screen-reader text", () => {
    render(<RunAnalysisSkeleton />);

    expect(screen.getByText("正在读取运行分析…")).toBeVisible();
  });
});
