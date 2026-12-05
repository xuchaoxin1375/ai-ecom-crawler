import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import type { BuildMessages, BuildStatus } from "../../lib/api";
import { AgentActivityTimeline } from "./AgentActivityTimeline";

function build(overrides: Partial<BuildStatus> = {}): BuildStatus {
  return {
    build_id: "build-1",
    site_key: "site.fr",
    state: "FINISHED",
    outcome: "succeeded",
    mode: "build",
    workspace: null,
    session_id: null,
    model: null,
    proxy: null,
    proxy_configured: false,
    error: null,
    rule: null,
    created_at: "2026-11-23T10:00:00Z",
    updated_at: "2026-11-23T10:01:05Z",
    started_at: "2026-11-23T10:00:00Z",
    finished_at: "2026-11-23T10:01:05Z",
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
        kind: "reasoning",
        created_at: "2026-11-23T10:00:01Z",
        text: "先检查站点结构和分页。",
      },
      {
        kind: "tool",
        created_at: "2026-11-23T10:00:02Z",
        name: "webfetch",
        status: "completed",
        input: { url: "https://site.fr/" },
        output: "HTTP 200",
        duration_ms: 1400,
      },
      {
        kind: "tool",
        created_at: "2026-11-23T10:00:03Z",
        name: "read",
        status: "completed",
        input: { path: "rules/site.yml" },
        output: "rule body",
        duration_ms: 200,
      },
      {
        kind: "text",
        created_at: "2026-11-23T10:00:04Z",
        role: "assistant",
        text: "正在生成候选规则。",
      },
      {
        kind: "tool",
        created_at: "2026-11-23T10:00:05Z",
        name: "write",
        status: "failed",
        input: { path: "out/rule.yaml" },
        output: "permission denied",
        duration_ms: 80,
      },
    ],
    timeline_truncated: false,
    truncated: false,
    ...overrides,
  };
}

function renderTimeline(overrides: Partial<BuildStatus> = {}) {
  return render(
    <AgentActivityTimeline
      build={build(overrides)}
      messages={messages()}
      live={false}
      autoFollow={false}
    />,
  );
}

describe("AgentActivityTimeline", () => {
  it("renders reasoning, grouped tools, text and the final status", () => {
    renderTimeline();

    expect(screen.getByText("Agent 对话")).toBeInTheDocument();
    expect(screen.getByText("思考")).toBeInTheDocument();
    expect(screen.getByText("工具活动")).toBeInTheDocument();
    expect(screen.getByText("正在生成候选规则。")).toBeInTheDocument();
    expect(screen.getByText("已完成，用时 1 分 5 秒")).toBeInTheDocument();
    expect(screen.getByText("累计 1 分 5 秒")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "跳到时间线底部" })).toBeInTheDocument();
  });

  it("shows model and session context in the header", () => {
    renderTimeline({
      model: {
        id: "deepseek/deepseek-v4.1-flash",
        providerID: "commandcode",
        variant: "high",
      },
      session_id: "ses_fixture",
      context_mode: "fork",
      context_source_build_id: "build-source",
    });

    expect(screen.getByRole("group", { name: "模型与会话信息" })).toBeInTheDocument();
    expect(
      screen.getByText("commandcode/deepseek/deepseek-v4.1-flash (variant high)"),
    ).toBeInTheDocument();
    expect(screen.getByText("ses_fixture")).toBeInTheDocument();
    expect(screen.getByText("沿用旧会话")).toBeInTheDocument();
  });

  it("shows an image read inline at the tool action", () => {
    render(
      <AgentActivityTimeline
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "tool",
              created_at: "2026-11-23T10:00:02Z",
              name: "read",
              status: "completed",
              input: { path: "out/evidence/visual/product-viewport.png" },
              output: "",
              duration_ms: 12,
              images: [
                {
                  kind: "image",
                  name: "out/evidence/visual/product-viewport.png",
                  url: "/api/builds/build-1/file?path=out/evidence/visual/product-viewport.png",
                  bytes: 105538,
                  content_type: "image/png",
                },
              ],
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByText("读取")).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "查看图片：out/evidence/visual/product-viewport.png",
      }),
    ).toBeInTheDocument();
  });

  it("keeps build visual evidence out of the timeline card", () => {
    render(
      <AgentActivityTimeline
        build={build()}
        messages={messages({
          visual_evidence: {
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
          },
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.queryByText("视觉证据")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: "查看商品页截图：product-viewport.png",
      }),
    ).not.toBeInTheDocument();
  });

  it("expands reasoning and tool details by default", () => {
    renderTimeline();

    expect(screen.getByText("先检查站点结构和分页。")).toBeInTheDocument();
    expect(screen.getAllByText("入参").length).toBeGreaterThan(0);
    expect(screen.getByText("HTTP 200")).toBeInTheDocument();
  });

  it("opens tool input in the shared source viewer", async () => {
    renderTimeline();

    fireEvent.click(screen.getByRole("button", { name: "查看 webfetch 入参源码" }));

    const dialog = await screen.findByRole("dialog", { name: "工具源码" });
    expect(within(dialog).getByRole("region", { name: "工具源码" })).toHaveTextContent(
      '"url": "https://site.fr/"',
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "关闭工具源码" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "工具源码" }),
      ).not.toBeInTheDocument(),
    );
  });

  it("shows a failed tool with an error affordance", () => {
    renderTimeline();

    expect(screen.getByRole("button", { name: /写入/ })).toBeInTheDocument();
    expect(screen.getByText("permission denied")).toBeInTheDocument();
  });

  it("shows a historical edit without fabricating a diff", () => {
    render(
      <AgentActivityTimeline
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "tool",
              created_at: "2026-11-23T10:00:02Z",
              name: "edit",
              status: "completed",
              input: {
                path: "out/plan/rule.yaml",
                oldString_chars: 21,
                newString_chars: 21,
              },
              output: "Edited out/plan/rule.yaml",
              duration_ms: 15,
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByRole("button", { name: /编辑/ })).toBeInTheDocument();
    expect(screen.getByText("未记录")).toBeInTheDocument();
    expect(
      screen.getByText("历史构建未记录编辑内容，仅保留字符数和工具输出。"),
    ).toBeInTheDocument();
  });

  it("collapses the input prompt and brief by default", () => {
    render(
      <AgentActivityTimeline
        build={build()}
        messages={messages({
          timeline: [
            {
              kind: "text",
              created_at: "2026-11-23T10:00:00Z",
              role: "user",
              prompt_kind: "build",
              label: "构建指令",
              text: "Read AGENTS.md and ../input/build-brief.md.",
              detail: "# Build brief\n\n- Site: site.fr",
              detail_label: "build-brief.md",
            },
            {
              kind: "text",
              created_at: "2026-11-23T10:00:01Z",
              role: "assistant",
              text: "先检查站点结构。",
            },
          ],
        })}
        live={false}
        autoFollow={false}
      />,
    );

    expect(screen.getByText("构建指令")).toBeInTheDocument();
    expect(
      screen.queryByText("Read AGENTS.md and ../input/build-brief.md."),
    ).not.toBeInTheDocument();
    const promptToggle = screen.getByRole("button", { name: /构建指令/ });
    expect(promptToggle).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(promptToggle);

    expect(
      screen.getByText("Read AGENTS.md and ../input/build-brief.md."),
    ).toBeInTheDocument();
    expect(screen.getByText("build-brief.md")).toBeInTheDocument();
    expect(screen.queryByText(/Site: site\.fr/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /build-brief\.md/ }));

    expect(screen.getByText(/Site: site\.fr/)).toBeInTheDocument();
  });

  it("toggles all expandable rows from the header", () => {
    renderTimeline();

    expect(screen.getByRole("button", { name: "收起全部活动" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "收起全部活动" }));
    expect(screen.getByRole("button", { name: "展开全部活动" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "展开全部活动" }));
    expect(screen.getByRole("button", { name: "收起全部活动" })).toBeInTheDocument();
  });

  it("expands the timeline to the viewport in focus mode", () => {
    render(
      <AgentActivityTimeline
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
    const section = screen.getByText("Agent 对话").closest("section");
    expect(section).toHaveClass("h-[calc(100dvh-3.5rem)]");
  });

  it("has no axe violations", async () => {
    const { container } = renderTimeline();
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations).toEqual([]);
  });
});
