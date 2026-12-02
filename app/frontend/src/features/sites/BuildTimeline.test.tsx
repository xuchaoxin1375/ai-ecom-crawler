import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BuildMessages, BuildStatus } from "../../lib/api";
import { BuildTimeline } from "./BuildTimeline";

function build(overrides: Partial<BuildStatus> = {}): BuildStatus {
  return {
    build_id: "build-1",
    batch_id: "b-1",
    site_key: "site.fr",
    state: "RUNNING",
    outcome: null,
    mode: "build",
    workspace: null,
    session_id: null,
    model: null,
    proxy: null,
    proxy_configured: false,
    error: null,
    rule: null,
    created_at: "2026-11-23T10:00:00Z",
    updated_at: "2026-11-23T10:00:10Z",
    started_at: "2026-11-23T10:00:00Z",
    finished_at: null,
    elapsed_seconds: 10,
    events: [],
    pending_permissions: [],
    pending_dependencies: [],
    trace_available: false,
    reasoning_capture_enabled: true,
    reasoning_live: true,
    reasoning_retained: false,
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
    state: "RUNNING",
    live: true,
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
        name: "fetch_page",
        status: "running",
        input: { url: "https://site.fr/" },
      },
      {
        kind: "text",
        created_at: "2026-11-23T10:00:03Z",
        text: "正在生成候选规则。",
      },
    ],
    timeline_truncated: false,
    truncated: false,
    ...overrides,
  };
}

describe("BuildTimeline", () => {
  it("renders reasoning, tool and text entries in one live timeline", () => {
    render(
      <BuildTimeline
        build={build()}
        messages={messages()}
        live
        connected
        streamError=""
        ended={false}
      />,
    );

    expect(screen.getByText("Agent 对话")).toBeInTheDocument();
    expect(screen.getByText("先检查站点结构和分页。")).toBeInTheDocument();
    expect(screen.getByText(/^抓取 /)).toBeInTheDocument();
    expect(screen.getAllByText(/https:\/\/site\.fr\//).length).toBeGreaterThan(0);
    expect(screen.getByText("正在生成候选规则。")).toBeInTheDocument();
    expect(screen.getByText("实时")).toBeInTheDocument();
    expect(screen.getByText("思考仅实时展示，不写入 trace。")).toBeInTheDocument();
  });

  it("groups consecutive tools and shows tool details by default", () => {
    render(
      <BuildTimeline
        build={build()}
        messages={messages({
          live: false,
          timeline: [
            {
              kind: "tool",
              created_at: "2026-11-23T10:00:02Z",
              name: "webfetch",
              status: "success",
              input: { url: "https://site.fr/" },
              output: "HTTP 200",
              duration_ms: 1400,
            },
            {
              kind: "tool",
              created_at: "2026-11-23T10:00:03Z",
              name: "read",
              status: "success",
              input: { path: "rules/site.yml" },
              output: "ok",
              duration_ms: 200,
            },
          ],
        })}
        live={false}
        connected={false}
        streamError=""
        ended
      />,
    );

    expect(screen.getByText("工具活动")).toBeInTheDocument();
    expect(screen.getByText(/2 次/)).toBeInTheDocument();
    expect(screen.getAllByText("入参").length).toBeGreaterThan(0);
    expect(screen.getByText("HTTP 200")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "收起全部活动" }));
    expect(screen.getByRole("button", { name: "展开全部活动" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "展开全部活动" }));
    expect(screen.getByRole("button", { name: "收起全部活动" })).toBeInTheDocument();
  });

  it("renders markdown text and fenced code blocks", () => {
    render(
      <BuildTimeline
        build={build({ state: "FINISHED" })}
        messages={messages({
          live: false,
          timeline: [
            {
              kind: "text",
              created_at: "2026-11-23T10:00:03Z",
              text: "## 检查结果\n\n- 第一项\n- **重点**\n\n| 字段 | 值 |\n| --- | --- |\n| Alpha | 100 |\n\n`code`\n\n```yaml\nstatus: ok\n```",
            },
          ],
        })}
        live={false}
        connected={false}
        streamError=""
        ended
      />,
    );

    expect(screen.getByRole("heading", { name: "检查结果" })).toBeInTheDocument();
    expect(screen.getByText("第一项")).toBeInTheDocument();
    expect(screen.getByText("重点")).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Alpha")).toBeInTheDocument();
    expect(screen.getByText("100")).toBeInTheDocument();
    expect(screen.getByText("status: ok")).toBeInTheDocument();
  });

  it("explains when the server has not enabled live reasoning", () => {
    render(
      <BuildTimeline
        build={build({ reasoning_capture_enabled: false, reasoning_live: false })}
        messages={messages({ timeline: [] })}
        live
        connected={false}
        streamError=""
        ended={false}
      />,
    );

    expect(screen.getByText(/服务端未开启实时思考/)).toBeInTheDocument();
    expect(screen.getByText("等待模型输出…")).toBeInTheDocument();
  });

  it("falls back to the polling label when the stream is not connected", () => {
    render(
      <BuildTimeline
        build={build()}
        messages={messages()}
        live
        connected={false}
        streamError="构建流连接中断，已回退轮询"
        ended={false}
      />,
    );

    expect(screen.getByText("轮询回退")).toBeInTheDocument();
    expect(screen.getByText("构建流连接中断，已回退轮询")).toBeInTheDocument();
  });
});
