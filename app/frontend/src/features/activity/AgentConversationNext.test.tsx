import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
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

function messages(overrides: Partial<BuildMessages> = {}): BuildMessages {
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
    ...overrides,
  };
}

function multiTurnMessages(): BuildMessages {
  return messages({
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
        text: "第一轮回复",
      },
      {
        kind: "text",
        created_at: "2026-12-02T10:01:00Z",
        role: "user",
        prompt_kind: "continue",
        label: "补充指令",
        text: "再来一轮",
      },
      {
        kind: "text",
        created_at: "2026-12-02T10:01:01Z",
        role: "assistant",
        text: "第二轮回复",
      },
    ],
  });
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
    expect(screen.getByText("旧思考正文").closest(".agent-markdown")).toBeNull();
    expect(screen.getByText(/small added/)).toBeInTheDocument();
    expect(screen.queryByText(/large added/)).not.toBeInTheDocument();
    expect(screen.queryByText("Read the build brief.")).not.toBeInTheDocument();
    expect(screen.queryByText("brief body")).not.toBeInTheDocument();
    expect(screen.getByText("累计 1 分 0 秒")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "跳到时间线底部" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "详细" }));

    expect(screen.getByText("旧思考正文").closest(".agent-markdown")).not.toBeNull();
    expect(screen.getByText(/large added/)).toBeInTheDocument();
    expect(screen.getByText("Read the build brief.")).toBeInTheDocument();
    expect(screen.getByText("brief body")).toBeInTheDocument();
  });

  it("navigates between prompt turns from the right rail", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={multiTurnMessages()}
        live={false}
        autoFollow={false}
      />,
    );

    const nav = screen.getByRole("navigation", { name: "轮次导航" });
    const first = within(nav).getByRole("button", {
      name: /第 1 轮：构建指令/,
    });
    const second = within(nav).getByRole("button", {
      name: /第 2 轮：补充指令/,
    });
    expect(first).toHaveAttribute("aria-current", "location");
    expect(screen.getByRole("button", { name: "打开轮次导航" })).toBeInTheDocument();

    fireEvent.click(second);

    expect(first).not.toHaveAttribute("aria-current");
    expect(second).toHaveAttribute("aria-current", "location");
    expect(screen.getByLabelText("第 2 轮 · 补充指令")).toHaveFocus();
  });

  it("collapses and expands one turn without hiding the others", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={multiTurnMessages()}
        live={false}
        autoFollow={false}
      />,
    );

    const collapse = screen.getAllByRole("button", { name: "收起本轮回复" })[0]!;
    fireEvent.click(collapse);

    expect(collapse).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("第一轮回复")).not.toBeVisible();
    expect(screen.getByText("第二轮回复")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "展开本轮回复" }));
    expect(screen.getByText("第一轮回复")).toBeVisible();
  });

  it("expands a collapsed turn when its rail item is selected", async () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={multiTurnMessages()}
        live={false}
        autoFollow={false}
      />,
    );

    fireEvent.click(screen.getAllByRole("button", { name: "收起本轮回复" })[0]!);
    expect(screen.getByText("第一轮回复")).not.toBeVisible();

    const nav = screen.getByRole("navigation", { name: "轮次导航" });
    fireEvent.click(within(nav).getByRole("button", { name: /第 1 轮：构建指令/ }));

    await waitFor(() => expect(screen.getByText("第一轮回复")).toBeVisible());
    expect(screen.getAllByRole("button", { name: "收起本轮回复" })[0]).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("offers the same turn navigation from the narrow-screen menu", async () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={multiTurnMessages()}
        live={false}
        autoFollow={false}
      />,
    );

    fireEvent.pointerDown(screen.getByRole("button", { name: "打开轮次导航" }), {
      button: 0,
    });
    fireEvent.click(await screen.findByRole("menuitem", { name: /#2 补充指令/ }));

    expect(screen.getByLabelText("第 2 轮 · 补充指令")).toHaveFocus();
  });

  it("does not show turn navigation for a single prompt", () => {
    renderNext();
    expect(
      screen.queryByRole("navigation", { name: "轮次导航" }),
    ).not.toBeInTheDocument();
  });

  it("switches between compact, standard and detailed timeline levels", async () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:00:00Z",
              name: "read",
              status: "completed",
              input: { path: "work/AGENTS.md" },
              output: "AGENTS",
              duration_ms: 12,
            },
            {
              kind: "tool",
              created_at: "2026-12-02T10:00:01Z",
              name: "shell",
              status: "completed",
              input: { command: "python check_rule.py" },
              output: "ok",
              duration_ms: 80,
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByRole("button", { name: "标准" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByText("工具活动")).toBeInTheDocument();
    expect(screen.getByText("运行 1 · 读取 1")).toBeInTheDocument();
    expect(screen.queryByText("读取")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "精简" }));
    expect(screen.getByText("工具活动")).toBeInTheDocument();
    const compactGroup = screen.getByRole("button", { name: /工具活动/ });
    expect(compactGroup).toBeInTheDocument();
    expect(screen.queryByText("读取")).not.toBeInTheDocument();
    const compactRoot = compactGroup.closest('[data-slot="trace-collapsible"]');
    fireEvent.mouseEnter(compactRoot as HTMLElement);
    await waitFor(() => expect(screen.getByText("读取")).toBeInTheDocument());
    fireEvent.mouseLeave(compactRoot as HTMLElement);
    expect(screen.queryByText("读取")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "详细" }));
    expect(screen.getByRole("button", { name: "详细" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByText("读取")).toBeInTheDocument();
    expect(screen.getByText("运行")).toBeInTheDocument();
    expect(screen.getByText("AGENTS")).toBeInTheDocument();
    expect(screen.getByText("ok")).toBeInTheDocument();
  });

  it("labels skill loads and shortens shell commands", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:00:00Z",
              name: "skill",
              status: "completed",
              input: { id: "product-crawl-workflow" },
              duration_ms: 2,
            },
            {
              kind: "text",
              created_at: "2026-12-02T10:00:01Z",
              role: "assistant",
              text: "继续。",
            },
            {
              kind: "tool",
              created_at: "2026-12-02T10:00:02Z",
              name: "shell",
              status: "completed",
              input: {
                command:
                  "& 'C:\\Python\\python.exe' 'C:\\repos\\site\\work\\check_rule.py'",
              },
              output: "ok",
              duration_ms: 80,
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByText("加载技能")).toBeInTheDocument();
    expect(screen.getByText("product-crawl-workflow")).toBeInTheDocument();
    expect(screen.getByText("运行")).toBeInTheDocument();
    expect(screen.getByText("python work/check_rule.py")).toBeInTheDocument();
    expect(
      screen.getByTitle(
        "& 'C:\\Python\\python.exe' 'C:\\repos\\site\\work\\check_rule.py'",
      ),
    ).toBeInTheDocument();
  });

  it("limits long tool groups and reveals the rest on demand", () => {
    const timeline = Array.from({ length: 10 }, (_, index) => ({
      kind: "tool" as const,
      created_at: `2026-12-02T10:00:${String(index).padStart(2, "0")}Z`,
      name: "shell",
      status: "completed",
      input: { command: `python step${index}.py` },
      output: "ok",
      duration_ms: 10,
    }));
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({ timeline })}
        live={false}
        autoFollow={false}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /工具活动/ }));

    expect(screen.getAllByText("运行")).toHaveLength(8);
    fireEvent.click(screen.getByRole("button", { name: "显示其余 2 次调用" }));
    expect(screen.getAllByText("运行")).toHaveLength(10);
  });

  it("keeps a failed tool beyond the group row limit", () => {
    const timeline = Array.from({ length: 10 }, (_, index) => ({
      kind: "tool" as const,
      created_at: `2026-12-02T10:01:${String(index).padStart(2, "0")}Z`,
      name: "shell",
      status: index === 9 ? "failed" : "completed",
      input: { command: `python step${index}.py` },
      output: index === 9 ? "boom" : "ok",
      duration_ms: 10,
    }));
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({ timeline })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByText("boom")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "显示其余 1 次调用" }),
    ).toBeInTheDocument();
  });

  it("previews a collapsed tool group on hover and pins it on click", async () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:02:00Z",
              name: "read",
              status: "completed",
              input: { path: "work/AGENTS.md" },
              output: "AGENTS",
              duration_ms: 12,
            },
            {
              kind: "tool",
              created_at: "2026-12-02T10:02:01Z",
              name: "shell",
              status: "completed",
              input: { command: "python check_rule.py" },
              output: "ok",
              duration_ms: 80,
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    const groupButton = screen.getByRole("button", { name: /工具活动/ });
    const groupRoot = groupButton.closest('[data-slot="trace-collapsible"]');
    expect(groupRoot).not.toBeNull();
    expect(screen.queryByText("读取")).not.toBeInTheDocument();

    fireEvent.mouseEnter(groupRoot as HTMLElement);
    expect(screen.queryByText("读取")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("读取")).toBeInTheDocument());

    fireEvent.mouseLeave(groupRoot as HTMLElement);
    expect(screen.queryByText("读取")).not.toBeInTheDocument();

    fireEvent.mouseEnter(groupRoot as HTMLElement);
    await waitFor(() => expect(screen.getByText("读取")).toBeInTheDocument());
    fireEvent.click(groupButton);
    fireEvent.mouseLeave(groupRoot as HTMLElement);
    expect(screen.getByText("读取")).toBeInTheDocument();

    fireEvent.click(groupButton);
    expect(screen.queryByText("读取")).not.toBeInTheDocument();
  });

  it("previews a single tool detail on hover", async () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:03:00Z",
              name: "shell",
              status: "completed",
              input: { command: "python check_rule.py" },
              output: "ok",
              duration_ms: 80,
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.queryByText("ok")).not.toBeInTheDocument();
    const rowButton = screen.getByRole("button", { name: /运行/ });
    const rowRoot = rowButton.closest('[data-slot="trace-collapsible"]');
    expect(rowRoot).not.toBeNull();

    fireEvent.mouseEnter(rowRoot as HTMLElement);
    expect(screen.queryByText("ok")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("ok")).toBeInTheDocument());
    const commandBlock = screen.getByRole("group", { name: /命令，共 1 行/ });
    expect(commandBlock).toHaveTextContent("python check_rule.py");
    expect(commandBlock).not.toHaveTextContent('"command"');
    fireEvent.mouseLeave(rowRoot as HTMLElement);
    expect(screen.queryByText("ok")).not.toBeInTheDocument();
  });

  it("renders a Python shell heredoc as a highlighted script block", () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "tool",
              created_at: "2026-12-02T10:05:00Z",
              name: "shell",
              status: "completed",
              input: { command: "python - <<'PY'\nprint('ok')\nPY" },
              output: "ok",
              duration_ms: 80,
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /运行/ }));
    const block = screen.getByRole("group", { name: "python 脚本，共 3 行" });
    expect(block).toHaveTextContent("python - <<'PY'");
    expect(block).toHaveTextContent("print('ok')");
    expect(block).not.toHaveTextContent('"command"');
  });

  it("previews a collapsed thinking block on hover", async () => {
    render(
      <AgentConversationNext
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "reasoning",
              created_at: "2026-12-02T10:04:00Z",
              text: "旧思考正文",
            },
            {
              kind: "text",
              created_at: "2026-12-02T10:04:01Z",
              role: "assistant",
              text: "继续。",
            },
            {
              kind: "reasoning",
              created_at: "2026-12-02T10:04:02Z",
              text: "最新思考正文",
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByText("旧思考正文").closest(".agent-markdown")).toBeNull();
    const oldThinking = screen.getByRole("button", { name: /旧思考正文/ });
    const oldRoot = oldThinking.closest('[data-slot="trace-collapsible"]');
    expect(oldRoot).not.toBeNull();

    fireEvent.mouseEnter(oldRoot as HTMLElement);
    await waitFor(() =>
      expect(screen.getByText("旧思考正文").closest(".agent-markdown")).not.toBeNull(),
    );
    fireEvent.mouseLeave(oldRoot as HTMLElement);
    expect(screen.getByText("旧思考正文").closest(".agent-markdown")).toBeNull();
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

    fireEvent.click(screen.getByRole("button", { name: "详细" }));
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
    const block = screen.getByRole("group", {
      name: "fetch.py 写入代码，共 2 行",
    });
    expect(block).toHaveTextContent("import requests");
    expect(block).toHaveTextContent("print('ok')");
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

  it("shows validating after the agent finished and keeps the turn closed", () => {
    render(
      <AgentConversationNext
        build={build({ state: "VALIDATING", finished_at: null })}
        messages={messages({ state: "VALIDATING" })}
        live
        connected
        autoFollow={false}
      />,
    );

    expect(screen.getByText("验证中")).toBeInTheDocument();
    expect(screen.queryByText("实时")).not.toBeInTheDocument();
  });

  it("keeps the realtime badge while the agent is still running", () => {
    render(
      <AgentConversationNext
        build={build({ state: "RUNNING", finished_at: null })}
        messages={messages({ state: "RUNNING", live: true })}
        live
        connected
        autoFollow={false}
      />,
    );

    expect(screen.getByText("实时")).toBeInTheDocument();
    expect(screen.queryByText("验证中")).not.toBeInTheDocument();
  });

  it("has no axe violations with turn navigation", async () => {
    const { container } = render(
      <AgentConversationNext
        build={build()}
        messages={multiTurnMessages()}
        live={false}
        autoFollow={false}
      />,
    );
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations).toEqual([]);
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
