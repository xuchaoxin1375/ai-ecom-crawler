import { describe, expect, it } from "vitest";
import { resolvePageTitle } from "./pageTitle";

describe("resolvePageTitle", () => {
  it("resolves detail and list routes", () => {
    expect(resolvePageTitle("/tasks/web-1")).toBe("运行详情");
    expect(resolvePageTitle("/tasks")).toBe("Agent 运行记录");
    expect(resolvePageTitle("/workbench/tasks/n-1")).toBe("任务详情");
    expect(resolvePageTitle("/workbench")).toBe("任务工作台");
    expect(resolvePageTitle("/builds/build-1")).toBe("构建详情");
    expect(resolvePageTitle("/builds")).toBe("构建记录");
  });

  it("resolves monitor, model, proxy and settings routes", () => {
    expect(resolvePageTitle("/monitor")).toBe("监视");
    expect(resolvePageTitle("/models/subscriptions")).toBe("订阅用量");
    expect(resolvePageTitle("/models")).toBe("模型配置");
    expect(resolvePageTitle("/proxies")).toBe("代理监控");
    expect(resolvePageTitle("/settings/trash")).toBe("回收站");
    expect(resolvePageTitle("/settings/runtime")).toBe("资源与运行");
    expect(resolvePageTitle("/settings/unknown")).toBe("系统设置");
  });
});
