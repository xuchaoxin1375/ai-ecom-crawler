import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BuildMessages, BuildStatus, ToolChange } from "../../lib/api";
import { AgentConversationNext } from "./AgentConversationNext";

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

function change(
  path: string,
  additions: number,
  text: string,
  overrides: Partial<ToolChange> = {},
): ToolChange {
  return {
    path,
    additions,
    deletions: 0,
    hunks: [
      {
        header: `@@ -0,0 +1,${additions} @@`,
        lines: [
          {
            type: "add",
            old_line: null,
            new_line: 1,
            text,
          },
        ],
      },
    ],
    truncated: false,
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
        detail: "brief body",
        detail_label: "build-brief.md",
      },
      {
        kind: "reasoning",
        created_at: "2026-12-02T10:00:01Z",
        text: "旧思考正文",
      },
      {
        kind: "tool",
        created_at: "2026-12-02T10:00:02Z",
        name: "read",
        status: "completed",
        input: { path: "brief.md" },
        output: "brief",
        duration_ms: 12,
      },
      {
        kind: "tool",
        created_at: "2026-12-02T10:00:03Z",
        name: "edit",
        status: "completed",
        input: { path: "out/small.yaml", oldString_chars: 1, newString_chars: 1 },
        change: change("out/small.yaml", 1, "small added"),
        duration_ms: 20,
      },
      {
        kind: "tool",
        created_at: "2026-12-02T10:00:04Z",
        name: "edit",
        status: "completed",
        input: { path: "out/large.yaml", oldString_chars: 1, newString_chars: 1 },
        change: change("out/large.yaml", 30, "large added", { truncated: true }),
        duration_ms: 30,
      },
      {
        kind: "text",
        created_at: "2026-12-02T10:00:05Z",
        role: "assistant",
        text: "完成。",
      },
      {
        kind: "reasoning",
        created_at: "2026-12-02T10:00:06Z",
        text: "最新思考正文",
      },
    ],
    timeline_truncated: false,
    truncated: false,
  };
}

function renderNext() {
  return render(
    <AgentConversationNext
      build={build()}
      messages={messages()}
      live={false}
      autoFollow={false}
    />,
  );
}

describe("AgentConversationNext smart expansion", () => {
  it("opens the latest thinking, small diffs and prompts; hides old and large detail", () => {
    renderNext();

    expect(screen.getByText("最新思考正文")).toBeInTheDocument();
    expect(screen.queryByText("旧思考正文")).not.toBeInTheDocument();
    expect(screen.getByText(/small added/)).toBeInTheDocument();
    expect(screen.queryByText(/large added/)).not.toBeInTheDocument();
    expect(screen.queryByText("Read the build brief.")).not.toBeInTheDocument();
    expect(screen.queryByText("brief body")).not.toBeInTheDocument();
    expect(screen.getByText("累计 1 分 0 秒")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "跳到时间线底部" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "展开全部活动" }));

    expect(screen.getByText("旧思考正文")).toBeInTheDocument();
    expect(screen.getByText(/large added/)).toBeInTheDocument();
    expect(screen.getByText("Read the build brief.")).toBeInTheDocument();
    expect(screen.getByText("brief body")).toBeInTheDocument();
  });

  it("opens a failed edit even when its diff is large", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={{
          ...messages(),
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:00:00Z",
              name: "edit",
              status: "failed",
              input: { path: "out/failed.yaml" },
              change: change("out/failed.yaml", 30, "failed added", {
                truncated: true,
              }),
            },
          ],
        }}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByText(/failed added/)).toBeInTheDocument();
  });

  it("renders edit line numbers and a truncation note", () => {
    renderNext();

    const smallRow = screen.getByText("small added").closest("div.grid");
    expect(smallRow).not.toBeNull();
    expect(within(smallRow as HTMLElement).getByText("1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "展开全部活动" }));
    expect(screen.getAllByText(/diff 已截断，仅显示前/).length).toBeGreaterThan(0);
  });

  it("only marks the latest thinking as live", () => {
    render(
      <AgentConversationNext
        build={build({ state: "RUNNING" })}
        messages={messages()}
        live
        autoFollow={false}
      />,
    );

    expect(screen.getAllByText("正在思考")).toHaveLength(1);
    expect(screen.getByText("思考")).toBeInTheDocument();
  });

  it("renders a bounded code view for write actions", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={{
          ...messages(),
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:00:00Z",
              name: "write",
              status: "success",
              duration_ms: 12,
              input: { path: "work/fetch.py", content_chars: 29 },
              write: {
                path: "work/fetch.py",
                content: "import requests\nprint('ok')\n",
                line_count: 2,
                truncated: false,
              },
            },
          ],
        }}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByText("写入")).toBeInTheDocument();
    expect(screen.getAllByText("fetch.py").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2 行").length).toBeGreaterThan(0);
    expect(screen.getByText("import requests")).toBeInTheDocument();
    expect(screen.getByText("print('ok')")).toBeInTheDocument();
  });

  it("explains a write without a recorded preview", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={{
          ...messages(),
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:00:00Z",
              name: "write",
              status: "success",
              input: { path: "work/fetch.py", content_chars: 29 },
            },
          ],
        }}
        live={false}
        autoFollow={false}
      />,
    );

    fireEvent.click(screen.getByText("写入"));
    expect(screen.getByText(/写入内容未记录/)).toBeInTheDocument();
    expect(screen.queryByText(/历史构建未记录编辑内容/)).not.toBeInTheDocument();
  });

  it("renders thinking as Markdown inside a height-limited scroller", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={{
          ...messages(),
          timeline: [
            {
              kind: "reasoning",
              created_at: "2026-12-02T10:00:00Z",
              text: "行内 `code` 和 **重点**",
            },
          ],
        }}
        live={false}
        autoFollow={false}
      />,
    );

    const strong = screen.getByText("重点");
    expect(strong).toHaveAttribute("data-streamdown", "strong");
    expect(strong).toHaveClass("font-semibold");
    expect(screen.getByText("code")).toHaveAttribute("data-streamdown", "inline-code");
    const scroller = strong.closest(".agent-markdown")?.parentElement;
    expect(scroller).not.toBeNull();
    expect(scroller?.className).toContain("max-h-[360px]");
    expect(scroller?.className).toContain("overflow-auto");
  });

  it("expands the panel to the viewport in focus mode", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={messages()}
        live={false}
        autoFollow={false}
        focus
        onToggleFocus={() => undefined}
      />,
    );

    expect(screen.getByRole("button", { name: "退出专注模式" })).toBeInTheDocument();
    expect(screen.getByText(/专注模式：时间线按视口高度展开/)).toBeInTheDocument();
    const section = screen
      .getByRole("heading", { name: "Agent 对话" })
      .closest("section");
    expect(section).toHaveClass("h-[calc(100dvh-3.5rem)]");
  });
});
