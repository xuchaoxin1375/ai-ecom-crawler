import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BuildEfficiency } from "../../lib/api";
import { BuildEfficiencyCard } from "./BuildEfficiencyCard";

function reportFixture(overrides: Partial<BuildEfficiency> = {}): BuildEfficiency {
  return {
    schema_version: 1,
    build_id: "build-1",
    available: true,
    generated_at: "2026-12-03T10:00:00Z",
    generated_by: "host",
    llm_calls: 0,
    engine_capabilities: {
      version: "2026.12.03-1",
      sha256: "a".repeat(64),
      injected: true,
    },
    skills: { recorded: true, scrapling_official_available: true, count: 5 },
    tools: {
      total: 10,
      failed: 3,
      failure_rate: 0.3,
      by_tool: { shell: 6, read: 4 },
      slowest: [{ tool: "shell", duration_ms: 12000, trace_index: 2 }],
    },
    messages: 4,
    phases: 2,
    timing: { time_to_rule_ms: 91000, duration_ms: 110000 },
    repairs: { rounds: 1, limit: 1 },
    validation: { status: "FAILED", reasons: ["selector_not_found"] },
    budget: {
      max_seconds: 120,
      used_seconds: 110,
      used_ratio: 0.9167,
      exhausted: false,
    },
    tokens: { input: 100, output: 20 },
    cost: 0.01,
    signals: [
      {
        code: "failed_tools",
        severity: "high",
        summary: "3 次工具失败，共 10 次工具调用",
        evidence: { trace_indexes: [1, 3, 5] },
      },
    ],
    limitations: ["reasoning not retained"],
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

describe("BuildEfficiencyCard", () => {
  it("shows review signals without claiming they are verified defects", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json(reportFixture())),
    );

    renderWithQuery(<BuildEfficiencyCard buildId="build-1" traceAvailable />);

    expect(await screen.findByText("效率观察")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "展开" }));

    expect(screen.getByText("待复核信号")).toBeVisible();
    expect(screen.getByText("failed_tools")).toBeVisible();
    expect(screen.getByText("3 次工具失败，共 10 次工具调用")).toBeVisible();
    expect(screen.getByText("2026.12.03-1")).toBeVisible();
    expect(screen.getByText(/不会自动改\s*brief、skill、规则或代码/)).toBeVisible();
  });

  it("explains that a missing trace cannot produce a report", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({
          schema_version: 1,
          build_id: "build-1",
          available: false,
          reason: "trace_missing",
        }),
      ),
    );

    renderWithQuery(<BuildEfficiencyCard buildId="build-1" traceAvailable />);

    expect(
      await screen.findByText("本次构建没有可用的 trace，无法生成效率观察。"),
    ).toBeVisible();
  });

  it("does not query when the build has no trace", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    renderWithQuery(<BuildEfficiencyCard buildId="build-1" traceAvailable={false} />);

    expect(fetchMock).not.toHaveBeenCalled();
  });
});
