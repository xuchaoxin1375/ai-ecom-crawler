import { describe, expect, it, vi } from "vitest";
import { createAppCommands, filterCommands } from "./commands";

function buildCommands(
  overrides: Partial<Parameters<typeof createAppCommands>[0]> = {},
) {
  const navigate = vi.fn();
  const commands = createAppCommands({
    navigate,
    onCopyLink: vi.fn(),
    onReload: vi.fn(),
    onRequestLogout: vi.fn(),
    readOnly: false,
    canLogout: true,
    ...overrides,
  });
  return { commands, navigate };
}

describe("createAppCommands", () => {
  it("lists fifteen pages and six actions in stable groups", () => {
    const { commands } = buildCommands();
    expect(commands.filter((command) => command.group === "页面")).toHaveLength(15);
    expect(commands.filter((command) => command.group === "操作")).toHaveLength(6);
    expect(commands).toHaveLength(21);
    expect(commands[commands.length - 1].id).toBe("action-logout");
    expect(commands[commands.length - 1].tone).toBe("danger");
  });

  it("navigates every page command to its path", () => {
    const { commands, navigate } = buildCommands();
    const pages = commands.filter((command) => command.group === "页面");
    for (const command of pages) command.run();

    expect(pages.map((command) => command.label)).toEqual([
      "任务工作台",
      "Agent 运行记录",
      "构建记录",
      "模型配置",
      "订阅用量",
      "代理监控",
      "编解码工作台",
      "监视",
      "设置总览",
      "访问与认证",
      "资源与运行",
      "采集计划",
      "图片与预览",
      "数据与环境",
      "回收站",
    ]);
    expect(navigate.mock.calls.map(([path]) => path)).toEqual([
      "/workbench",
      "/tasks",
      "/builds",
      "/models",
      "/models/subscriptions",
      "/proxies",
      "/tools/codec",
      "/monitor",
      "/settings",
      "/settings/access",
      "/settings/runtime",
      "/settings/collection",
      "/settings/display",
      "/settings/data",
      "/settings/trash",
    ]);
  });

  it("routes create commands through the workbench prompt parameters", () => {
    const { commands, navigate } = buildCommands();
    for (const id of ["action-new-task", "action-new-group", "action-bulk-create"]) {
      commands.find((command) => command.id === id)?.run();
    }
    expect(navigate.mock.calls.map(([path]) => path)).toEqual([
      "/workbench?new=task",
      "/workbench?new=group",
      "/workbench?new=bulk",
    ]);
  });

  it("hides create and logout commands when unavailable", () => {
    const { commands } = buildCommands({ readOnly: true, canLogout: false });
    expect(commands).toHaveLength(17);
    for (const id of ["action-new-task", "action-new-group", "action-bulk-create"]) {
      expect(commands.some((command) => command.id === id)).toBe(false);
    }
    expect(commands.some((command) => command.id === "action-logout")).toBe(false);
  });

  it("filters by all query tokens across labels and keywords", () => {
    const { commands } = buildCommands();
    expect(filterCommands(commands, "构建").map((command) => command.label)).toEqual([
      "构建记录",
    ]);
    expect(
      filterCommands(commands, "任务 task").map((command) => command.label),
    ).toEqual(["任务工作台", "新建任务", "批量创建任务"]);
    expect(filterCommands(commands, "workbench")).toHaveLength(1);
    expect(filterCommands(commands, "quota").map((command) => command.label)).toEqual([
      "订阅用量",
    ]);
    expect(filterCommands(commands, "  ")).toHaveLength(commands.length);
  });
});
