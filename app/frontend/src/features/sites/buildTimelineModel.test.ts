import { describe, expect, it } from "vitest";
import type { BuildTimelineItem } from "../../lib/api";
import {
  displayPath,
  formatElapsedSeconds,
  formatTimelineDuration,
  groupBuildTimeline,
  isEditDiffTool,
  isFileEditTool,
  isSmallChange,
  isWriteTool,
  shellCommandSummary,
  toolAction,
  toolDisplaySubject,
  toolGroupSummary,
  toolSubject,
  toolVerb,
} from "./buildTimelineModel";

function tool(overrides: Partial<BuildTimelineItem> = {}): BuildTimelineItem {
  return {
    kind: "tool",
    created_at: "2026-11-23T10:00:01Z",
    name: "shell",
    input: { command: "ls -la" },
    ...overrides,
  };
}

function text(textValue: string): BuildTimelineItem {
  return {
    kind: "text",
    created_at: "2026-11-23T10:00:02Z",
    text: textValue,
  };
}

describe("groupBuildTimeline", () => {
  it("merges consecutive tools and splits at text", () => {
    const entries = groupBuildTimeline([
      text("开始"),
      tool({ name: "webfetch", input: { url: "https://site.fr/" } }),
      tool(),
      text("结束"),
    ]);

    expect(entries.map((entry) => entry.kind)).toEqual(["text", "activity", "text"]);
    expect(entries[1]?.kind === "activity" && entries[1].items).toHaveLength(2);
  });

  it("keeps separated tools in separate groups", () => {
    const entries = groupBuildTimeline([
      tool(),
      text("中间说明"),
      tool({ name: "read", input: { path: "rules/site.yml" } }),
    ]);

    expect(entries.map((entry) => entry.kind)).toEqual([
      "activity",
      "text",
      "activity",
    ]);
  });

  it("pulls file edits out of grouped tool activity", () => {
    const entries = groupBuildTimeline([
      tool({ name: "read", input: { path: "brief.md" } }),
      tool({ name: "edit", input: { path: "out/plan/rule.yaml" } }),
      tool({ name: "write", input: { path: "out/plan/rule.yaml" } }),
      tool({ name: "shell" }),
    ]);

    expect(entries.map((entry) => entry.kind)).toEqual([
      "activity",
      "activity",
      "activity",
      "activity",
    ]);
    expect(
      entries.map((entry) => (entry.kind === "activity" ? entry.items.length : 0)),
    ).toEqual([1, 1, 1, 1]);
    expect(entries[1]?.kind === "activity" && entries[1].items[0]?.name).toBe("edit");
  });
});

describe("toolSubject", () => {
  it("uses command, url and path when present", () => {
    expect(toolSubject(tool())).toBe("ls -la");
    expect(
      toolSubject(tool({ name: "webfetch", input: { url: "https://site.fr/" } })),
    ).toBe("https://site.fr/");
    expect(toolSubject(tool({ name: "read", input: { path: "rules/site.yml" } }))).toBe(
      "rules/site.yml",
    );
  });

  it("falls back to the tool name and hides call ids", () => {
    expect(toolSubject(tool({ name: "fetch_page", input: null }))).toBe("fetch_page");
    expect(toolSubject(tool({ name: "call_123", input: null }))).toBe("工具调用");
    expect(toolSubject(tool({ name: "execute", input: { code: "return 1" } }))).toBe(
      "Code Mode",
    );
  });

  it("prefers the change path for edit rows", () => {
    expect(
      toolSubject(
        tool({
          name: "edit",
          input: null,
          change: {
            path: "out/plan/rule.yaml",
            additions: 1,
            deletions: 1,
            hunks: [],
            truncated: false,
          },
        }),
      ),
    ).toBe("out/plan/rule.yaml");
  });
});

describe("tool display summaries", () => {
  it("shortens shell commands and absolute paths", () => {
    expect(
      shellCommandSummary(
        "& 'C:\\Python\\python.exe' 'C:\\repos\\site\\work\\check_rule.py'",
      ),
    ).toBe("python work/check_rule.py");
    expect(shellCommandSummary("& 'C:\\Python\\python.exe' -c \"print(1)\"")).toBe(
      "python -c",
    );
    expect(shellCommandSummary("python - <<'PY'\nprint(1)\nPY")).toBe(
      "python 内联脚本",
    );
    expect(
      shellCommandSummary("Get-ChildItem -Force | Select-Object Name,Length"),
    ).toBe("Get-ChildItem -Force | Select-Object Name,Length");
    expect(shellCommandSummary("x".repeat(100))).toHaveLength(73);
    expect(displayPath("C:\\repos\\evidence\\work\\AGENTS.md")).toBe("work/AGENTS.md");
  });

  it("uses readable actions and targets for skill, read and shell calls", () => {
    const skill = tool({ name: "skill", input: { id: "product-crawl-workflow" } });
    expect(toolSubject(skill)).toBe("product-crawl-workflow");
    expect(toolAction(skill)).toBe("加载技能");
    expect(toolDisplaySubject(skill)).toBe("product-crawl-workflow");

    const read = tool({
      name: "read",
      input: { path: "C:\\repos\\evidence\\work\\AGENTS.md" },
    });
    expect(toolAction(read)).toBe("读取");
    expect(toolDisplaySubject(read)).toBe("work/AGENTS.md");

    const shell = tool({
      name: "shell",
      input: { command: "& 'C:\\Python\\python.exe' check_rule.py" },
    });
    expect(toolAction(shell)).toBe("运行");
    expect(toolDisplaySubject(shell)).toBe("python check_rule.py");

    const search = tool({
      name: "grep",
      input: { path: "app/src", pattern: "compose|parts:" },
    });
    expect(toolAction(search)).toBe("搜索");
    expect(toolDisplaySubject(search)).toBe("compose|parts:");
  });

  it("summarizes a tool group by category", () => {
    expect(
      toolGroupSummary([
        tool({ name: "read", input: { path: "a.md" } }),
        tool({ name: "shell", input: { command: "python check.py" } }),
        tool({ name: "skill", input: { id: "crawler" } }),
      ]),
    ).toBe("运行 1 · 读取 1 · 技能 1");
  });
});

describe("tool labels and durations", () => {
  it("maps common tool names to short verbs", () => {
    expect(toolVerb("shell")).toBe("命令");
    expect(toolVerb("execute")).toBe("执行");
    expect(toolVerb("webfetch")).toBe("抓取");
    expect(toolVerb("read")).toBe("读取");
    expect(toolVerb("write")).toBe("写入");
    expect(isWriteTool("write")).toBe(true);
    expect(isWriteTool("edit")).toBe(false);
    expect(isWriteTool("read")).toBe(false);
    expect(toolVerb("edit")).toBe("编辑");
    expect(toolVerb("patch")).toBe("编辑");
    expect(toolVerb("grep")).toBe("搜索");
  });

  it("separates file edit tools and identifies small diffs", () => {
    expect(isFileEditTool("edit")).toBe(true);
    expect(isFileEditTool("patch")).toBe(true);
    expect(isFileEditTool("write")).toBe(true);
    expect(isFileEditTool("read")).toBe(false);
    expect(isEditDiffTool("edit")).toBe(true);
    expect(isEditDiffTool("write")).toBe(false);
    const change = {
      path: "out/plan/rule.yaml",
      additions: 2,
      deletions: 1,
      hunks: [],
      truncated: false,
    };
    expect(isSmallChange(change)).toBe(true);
    expect(isSmallChange({ ...change, additions: 21 })).toBe(false);
    expect(isSmallChange(undefined)).toBe(false);
  });

  it("formats short and long durations", () => {
    expect(formatTimelineDuration(240)).toBe("240 ms");
    expect(formatTimelineDuration(1400)).toBe("1.4 s");
    expect(formatTimelineDuration(null)).toBe("");
    expect(formatElapsedSeconds(36)).toBe("36 秒");
    expect(formatElapsedSeconds(95)).toBe("1 分 35 秒");
  });
});
