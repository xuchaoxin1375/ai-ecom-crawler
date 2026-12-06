import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { TaskAnalysis } from "../../../lib/api";
import { TaskRuntimeFacts } from "./TaskRuntimeFacts";

const analysis = {
  task_id: "web-1",
  generated_at: "2026-12-05T03:00:00Z",
  observed_at: "2026-12-05T03:00:00Z",
  runtime: {
    proxy: "http://127.0.0.1:17397",
    proxy_configured: true,
    rate: {
      per_domain_rps: 1,
      concurrency: 1,
      delay_ms: 1200,
      max_attempts: 2,
    },
  },
  scope: {
    task_type: "product",
    state: "RUNNING",
    started_at: "2026-12-05T02:00:00Z",
    finished_at: null,
    run_seconds: 600,
    window_seconds: null,
    bucket_seconds: 60,
    first_bucket_at: null,
    last_bucket_at: null,
    truncated: false,
  },
  summary: {
    processed: 60,
    valid: 50,
    excluded: 8,
    failed: 2,
    yield_rate: 0.83,
    failure_rate: 0.03,
    average_throughput_per_minute: 6,
    recent_throughput_per_minute: 7,
    discovered_urls: 78,
    product_candidates: 78,
    pending_products: 18,
    coverage: { status: "PARTIAL", label: "部分" },
  },
  series: { bucket_seconds: 60, points: [] },
  requests: {
    available: true,
    reason: null,
    truncated: false,
    total: 120,
    retries: 3,
    errors: 1,
    rate_limited: 2,
    average_per_minute: 12,
    recent_per_minute: 18,
    recent_window_seconds: 60,
    last_request_at: "2026-12-05T02:59:30Z",
  },
  active_intervals: [],
  failures: { total: 2, by_class: {}, by_reason: [], peaks: [] },
  budget: {
    max_products: 78,
    max_seconds: 1170,
    max_urls: 78,
    max_requests: null,
    used_products: 60,
    used_seconds: 600,
    used_urls: 78,
    used_requests: 120,
  },
  data_quality: { level: "full", skipped_lines: 0, legacy_reasons: false },
  diagnostics: [],
} satisfies TaskAnalysis;

describe("TaskRuntimeFacts", () => {
  it("shows egress, rate and request speed", () => {
    render(<TaskRuntimeFacts analysis={analysis} />);

    expect(screen.getByText("请求与出口")).toBeInTheDocument();
    expect(screen.getByText("http://127.0.0.1:17397")).toBeInTheDocument();
    expect(screen.getByText("1 rps")).toBeInTheDocument();
    expect(screen.getByText("0.30 请求/秒")).toBeInTheDocument();
    expect(screen.getByText(/18 请求\/分钟/)).toBeInTheDocument();
    expect(screen.getByText(/最近 60 秒/)).toBeInTheDocument();
    expect(screen.getByText(/最后请求/)).toBeInTheDocument();
    expect(screen.getByText(/2 次 429/)).toBeInTheDocument();
  });

  it("uses the cumulative average when the run has finished", () => {
    render(
      <TaskRuntimeFacts
        analysis={{
          ...analysis,
          scope: { ...analysis.scope, state: "FINISHED" },
        }}
      />,
    );

    expect(screen.getByText("0.20 请求/秒")).toBeInTheDocument();
    expect(screen.getByText(/全程平均/)).toBeInTheDocument();
  });

  it("falls back to the configured proxy before request data exists", () => {
    render(<TaskRuntimeFacts fallbackProxy="http://127.0.0.1:17210" />);

    expect(screen.getByText("http://127.0.0.1:17210")).toBeInTheDocument();
    expect(screen.getByText("等待数据")).toBeInTheDocument();
  });
});
