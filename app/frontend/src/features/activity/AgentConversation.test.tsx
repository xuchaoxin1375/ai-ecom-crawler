import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import type { BuildMessages, BuildStatus } from "../../lib/api";
import { AgentConversation } from "./AgentConversation";

function build(overrides: Partial<BuildStatus> = {}): BuildStatus {
  return {
    build_id: "build-1",
    site_key: "site.fr",
    state: "FINISHED",
    outcome: "succeeded",
    mode: "build",
    workspace: "C:/tmp/build-1",
    session_id: "ses-1",
    model: null,
    proxy: null,
    proxy_configured: false,
    error: null,
    rule: null,
    created_at: "2026-12-02T10:00:00Z",
    updated_at: "2026-12-02T10:01:00Z",
    started_at: "2026-12-02T10:00:00Z",
    finished_at: "2026-12-02T10:01:00Z",
    elapsed_seconds: 60,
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

function messages(): BuildMessages {
  return {
    build_id: "build-1",
    state: "FINISHED",
    live: false,
    messages: [],
    reasoning: [],
    reasoning_retained: true,
    timeline: [
      {
        kind: "text",
        created_at: "2026-12-02T10:00:00Z",
        role: "user",
        prompt_kind: "build",
        label: "构建指令",
        text: "Read the build brief.",
      },
      {
        kind: "text",
        created_at: "2026-12-02T10:00:01Z",
        role: "assistant",
        text: "第一轮结论。",
      },
      {
        kind: "text",
        created_at: "2026-12-02T10:02:00Z",
        role: "user",
        prompt_kind: "continue",
        label: "补充指令",
        text: "补充内容。",
      },
      {
        kind: "text",
        created_at: "2026-12-02T10:02:00Z",
        role: "user",
        prompt_kind: "repair",
        label: "自动修复指令 · 第 1 轮",
        text: "自动修复内容。",
      },
      {
        kind: "text",
        created_at: "2026-12-02T10:02:01Z",
        role: "assistant",
        text: "第二轮结论。",
      },
    ],
    timeline_truncated: false,
    truncated: false,
  };
}

function LocationStateProbe() {
  const location = useLocation();
  return <output data-testid="location-state">{JSON.stringify(location.state)}</output>;
}

function renderConversation(
  initialEntry:
    | string
    | {
        pathname: string;
        search?: string;
        state?: unknown;
      } = "/builds/build-1?view=logs",
) {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <AgentConversation
        build={build()}
        messages={messages()}
        live={false}
        autoFollow={false}
      />
      <LocationStateProbe />
    </MemoryRouter>,
  );
}

describe("AgentConversation version switch", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("defaults to the new version and switches to classic", () => {
    renderConversation();

    expect(screen.getByRole("heading", { name: "Agent 对话" })).toBeInTheDocument();
    expect(screen.queryByText("新版预览")).not.toBeInTheDocument();
    expect(screen.getByRole("log", { name: "Agent 对话" })).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "第 1 轮 · 构建指令" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "第 2 轮 · 补充指令" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /第 3 轮/ })).not.toBeInTheDocument();
    expect(screen.getByText("自动修复指令 · 第 1 轮")).toBeInTheDocument();
    expect(window.localStorage.getItem("ecom.agentTimeline.version")).toBe("next");

    fireEvent.click(screen.getByRole("button", { name: "返回经典版 Agent 对话" }));

    expect(screen.getByRole("log", { name: "Agent 活动时间线" })).toBeInTheDocument();
    expect(window.localStorage.getItem("ecom.agentTimeline.version")).toBe("classic");

    fireEvent.click(screen.getByRole("button", { name: "返回新版 Agent 对话" }));

    expect(screen.getByRole("log", { name: "Agent 对话" })).toBeInTheDocument();
    expect(window.localStorage.getItem("ecom.agentTimeline.version")).toBe("next");
  });

  it("keeps an explicit classic choice", () => {
    window.localStorage.setItem("ecom.agentTimeline.version", "classic");
    renderConversation();
    expect(screen.getByRole("log", { name: "Agent 活动时间线" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "返回新版 Agent 对话" }),
    ).toBeInTheDocument();
    expect(window.localStorage.getItem("ecom.agentTimeline.version")).toBe("classic");
  });

  it("uses the new default for an invalid stored value", () => {
    window.localStorage.setItem("ecom.agentTimeline.version", "unknown");
    renderConversation();
    expect(screen.getByRole("log", { name: "Agent 对话" })).toBeInTheDocument();
    expect(window.localStorage.getItem("ecom.agentTimeline.version")).toBe("next");
  });
});

describe("AgentConversation focus mode", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("enters from the timeline and exits with Escape", () => {
    renderConversation();
    const section = screen
      .getByRole("heading", { name: "Agent 对话" })
      .closest("section");
    expect(section).not.toBeNull();
    expect(section).not.toHaveClass("h-[calc(100dvh-3.5rem)]");

    fireEvent.click(screen.getByRole("button", { name: "进入专注模式" }));

    expect(screen.getByRole("button", { name: "退出专注模式" })).toBeInTheDocument();
    expect(screen.getByText(/专注模式：时间线按视口高度展开/)).toBeInTheDocument();
    expect(section).toHaveClass("h-[calc(100dvh-3.5rem)]");

    fireEvent.keyDown(window, { key: "Escape" });

    expect(screen.getByRole("button", { name: "进入专注模式" })).toBeInTheDocument();
    expect(section).not.toHaveClass("h-[calc(100dvh-3.5rem)]");
  });

  it("keeps route state while toggling focus", () => {
    renderConversation({
      pathname: "/builds/build-1",
      search: "?view=logs",
      state: { listReturn: { href: "/builds?q=site", label: "构建记录" } },
    });

    fireEvent.click(screen.getByRole("button", { name: "进入专注模式" }));

    expect(screen.getByTestId("location-state")).toHaveTextContent("/builds?q=site");
  });

  it("leaves Escape to an open dialog", () => {
    renderConversation();
    fireEvent.click(screen.getByRole("button", { name: "进入专注模式" }));

    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("data-state", "open");
    document.body.appendChild(dialog);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(screen.getByRole("button", { name: "退出专注模式" })).toBeInTheDocument();
    dialog.remove();
  });
});
