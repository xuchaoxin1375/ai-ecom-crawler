import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BuildStatus } from "../../lib/api";
import { AgentSessionMeta } from "./AgentSessionMeta";

function build(overrides: Partial<BuildStatus> = {}): BuildStatus {
  return {
    build_id: "build-1",
    site_key: "site.fr",
    state: "FINISHED",
    outcome: "succeeded",
    mode: "repair",
    workspace: null,
    session_id: "ses_fixture",
    model: {
      id: "deepseek/deepseek-v4.1-flash",
      providerID: "commandcode",
      variant: "high",
    },
    proxy: null,
    proxy_configured: false,
    context_mode: "replay",
    context_source_build_id: "build-source",
    context_source_session_id: "ses_source",
    token_usage: { input: 106296, output: 16774, reasoning: 9010 },
    error: null,
    rule: null,
    created_at: "2026-12-05T10:00:00Z",
    updated_at: "2026-12-05T10:01:05Z",
    started_at: "2026-12-05T10:00:00Z",
    finished_at: "2026-12-05T10:01:05Z",
    elapsed_seconds: 65,
    events: [],
    pending_permissions: [],
    pending_dependencies: [],
    trace_available: true,
    reasoning_capture_enabled: true,
    reasoning_live: true,
    reasoning_retained: true,
    repair_limit: 1,
    repair_round: 0,
    repairs: [],
    continuations: [],
    archive: null,
    archive_stats: null,
    catalog: null,
    ...overrides,
  };
}

describe("AgentSessionMeta", () => {
  it("shows model, session, context and token usage", () => {
    render(<AgentSessionMeta build={build()} />);

    expect(
      screen.getByText("commandcode/deepseek/deepseek-v4.1-flash (variant high)"),
    ).toBeInTheDocument();
    expect(screen.getByText("ses_fixture")).toBeInTheDocument();
    expect(screen.getByText("回放上下文")).toBeInTheDocument();
    expect(screen.getByTitle(/源构建 build-source/)).toBeInTheDocument();
    expect(screen.getByText(/输入 106,296/)).toBeInTheDocument();
    expect(screen.getByText(/输出 25,784/)).toBeInTheDocument();
  });

  it("uses a short context label for a new session", () => {
    render(
      <AgentSessionMeta
        build={build({
          context_mode: "none",
          context_source_build_id: null,
          context_source_session_id: null,
          token_usage: null,
        })}
      />,
    );

    expect(screen.getByText("独立会话")).toBeInTheDocument();
    expect(screen.queryByText(/tokens/)).not.toBeInTheDocument();
  });

  it("renders nothing when no session facts exist", () => {
    const { container } = render(
      <AgentSessionMeta
        build={build({
          session_id: null,
          model: null,
          context_mode: null,
          token_usage: null,
        })}
      />,
    );

    expect(container).toBeEmptyDOMElement();
  });
});
