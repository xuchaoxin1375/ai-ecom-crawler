import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  SubscriptionAccount,
  SubscriptionOpenCodeConnection,
  SubscriptionOpenCodeStatus,
  SubscriptionOverview,
  SubscriptionProvider,
  SubscriptionSnapshot,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { SubscriptionUsagePage } from "./SubscriptionUsagePage";

const providers: SubscriptionProvider[] = [
  {
    id: "opencode-go",
    label: "OpenCode Go",
    description: "5 小时、每周、每月三个滚动窗口。",
    docs_url: "https://opencode.ai/docs/go",
    windows: [
      { key: "five_hour", label: "5 小时" },
      { key: "weekly", label: "本周" },
      { key: "monthly", label: "本月" },
    ],
  },
  {
    id: "commandcode-goat",
    label: "CommandCode GOAT",
    description: "5 小时、每周滚动窗口和每月 credits。",
    docs_url: "https://commandcode.ai/docs/plans/goat",
    windows: [
      { key: "five_hour", label: "5 小时" },
      { key: "weekly", label: "本周" },
      { key: "monthly", label: "本月" },
    ],
  },
];

function snapshot(): SubscriptionSnapshot {
  return {
    captured_at: "2026-12-08T15:00:00Z",
    provider: "opencode-go",
    windows: [
      {
        key: "five_hour",
        label: "5 小时",
        used_percent: 32,
        resets_at: "2026-12-08T18:00:00Z",
        status: "ok",
      },
      {
        key: "weekly",
        label: "本周",
        used_percent: 41,
        resets_at: "2026-12-12T00:00:00Z",
        status: "ok",
      },
      {
        key: "monthly",
        label: "本月",
        used_percent: 12,
        resets_at: "2027-01-01T00:00:00Z",
        status: "ok",
      },
    ],
    credits: null,
    plan: null,
    billing_period_end: null,
  };
}

function enrichedSnapshot(): SubscriptionSnapshot {
  const base = snapshot();
  return {
    ...base,
    plan: {
      id: "go",
      label: "Go",
      status: "active",
      monthly_grant: null,
      renews_at: "2026-12-15T12:00:00Z",
      payment_method: "alipay",
      workspace: "Default",
      cancel_at_period_end: false,
    },
    wallet: { balance: 1.4, available: 1.4, currency: "USD" },
    billing_period_end: "2026-12-15T12:00:00Z",
    usage: {
      plan_id: "go",
      period_start: "2026-11-15T09:19:27Z",
      period_end: "2026-12-15T09:19:27Z",
      range_start: "2026-11-16",
      range_end: "2026-12-09",
      total_cost_usd: 90.16,
      models: [
        {
          id: "deepseek-v4.1-flash",
          name: "DeepSeek V4.1 Flash 1017",
          limit_usd: 100,
          requests: 39509,
          input_tokens: 100100000,
          output_tokens: 27200000,
          cache_read_tokens: 11808000000,
          cost_usd: 90.16,
        },
        {
          id: "gpt-6-luna",
          name: "GPT-6 Luna",
          limit_usd: null,
          requests: 9,
          input_tokens: 4517,
          output_tokens: 102,
          cache_read_tokens: 0,
          cost_usd: 0,
        },
      ],
    },
  };
}

function rangeSnapshot(): SubscriptionSnapshot {
  const base = enrichedSnapshot();
  return {
    ...base,
    usage: {
      ...base.usage!,
      range_start: "2026-11-16",
      range_end: "2026-12-09",
      available_start: "2026-11-16",
      available_end: "2026-12-09",
      total_cost_usd: 15,
      models: [
        {
          id: "deepseek-v4.1-flash",
          name: "DeepSeek V4.1 Flash",
          limit_usd: 100,
          requests: 150,
          input_tokens: 0,
          output_tokens: 0,
          cache_read_tokens: 0,
          cost_usd: 15,
        },
      ],
      daily: [
        {
          day: "2026-11-16",
          model_id: "deepseek-v4.1-flash",
          name: "DeepSeek V4.1 Flash",
          limit_usd: 100,
          requests: 80,
          input_tokens: 0,
          output_tokens: 0,
          cache_read_tokens: 0,
          cost_usd: 8,
        },
        {
          day: "2026-12-03",
          model_id: "deepseek-v4.1-flash",
          name: "DeepSeek V4.1 Flash",
          limit_usd: 100,
          requests: 10,
          input_tokens: 0,
          output_tokens: 0,
          cache_read_tokens: 0,
          cost_usd: 1,
        },
        {
          day: "2026-12-08",
          model_id: "deepseek-v4.1-flash",
          name: "DeepSeek V4.1 Flash",
          limit_usd: 100,
          requests: 20,
          input_tokens: 0,
          output_tokens: 0,
          cache_read_tokens: 0,
          cost_usd: 2,
        },
        {
          day: "2026-12-09",
          model_id: "deepseek-v4.1-flash",
          name: "DeepSeek V4.1 Flash",
          limit_usd: 100,
          requests: 40,
          input_tokens: 0,
          output_tokens: 0,
          cache_read_tokens: 0,
          cost_usd: 4,
        },
      ],
    },
  };
}

function commandcodeSnapshot(): SubscriptionSnapshot {
  return {
    captured_at: "2026-12-08T15:00:00Z",
    provider: "commandcode-goat",
    windows: [
      {
        key: "five_hour",
        label: "5 小时",
        used_percent: 0,
        resets_at: "2026-12-08T18:00:00Z",
        status: "ok",
        used: 0,
        limit: 14,
        unit: "credits",
      },
      {
        key: "weekly",
        label: "本周",
        used_percent: 0,
        resets_at: "2026-12-12T00:00:00Z",
        status: "ok",
        used: 0,
        limit: 35,
        unit: "credits",
      },
      {
        key: "monthly",
        label: "本月",
        used_percent: 0,
        resets_at: "2027-01-01T00:00:00Z",
        status: "ok",
        used: 0,
        limit: 70,
        unit: "credits",
      },
    ],
    credits: {
      monthly_remaining: 70,
      monthly_granted: 70,
      purchased: 0,
      premium: 0,
      opensource: 0,
      unit: "credits",
    },
    plan: {
      id: "individual-goat",
      label: "GOAT",
      status: "active",
      monthly_grant: 70,
    },
    billing_period_end: "2027-01-08T03:15:30Z",
  };
}

function account(overrides: Partial<SubscriptionAccount> = {}): SubscriptionAccount {
  return {
    id: "acc-1",
    provider: "opencode-go",
    label: "主账号",
    key_hint: "••••1234",
    key_set: true,
    created_at: "2026-12-08T15:00:00Z",
    updated_at: "2026-12-08T15:00:00Z",
    snapshot: snapshot(),
    error: null,
    opencode: {
      credential_id: null,
      integration: null,
      synced_at: null,
      origin: null,
    },
    ...overrides,
  };
}

function overview(accounts: SubscriptionAccount[]): SubscriptionOverview {
  return {
    providers,
    accounts,
    updated_at: "2026-12-08T15:00:00Z",
  };
}

function opencodeStatus(
  connections: SubscriptionOpenCodeConnection[] = [],
): SubscriptionOpenCodeStatus {
  return {
    available: true,
    error: null,
    connections,
    checked_at: "2026-12-08T15:00:00Z",
  };
}

function jsonBody(init?: RequestInit): Record<string, unknown> {
  return JSON.parse(String(init?.body)) as Record<string, unknown>;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("subscription usage page", () => {
  it("shows the empty state and both provider entry points", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") return Response.json(overview([]));
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByText("还没有订阅账号")).toBeVisible();
    expect(screen.getByRole("link", { name: "返回模型配置" })).toHaveAttribute(
      "href",
      "/models",
    );
    expect(screen.getByRole("button", { name: "添加 OpenCode Go" })).toBeVisible();
    expect(screen.getByRole("button", { name: "添加 CommandCode GOAT" })).toBeVisible();
  });

  it("renders windows, masked key and the current account", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account()]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByText("主账号")).toBeVisible();
    expect(screen.getByText(/key ••••1234/)).toBeVisible();
    expect(screen.getAllByText("32%").length).toBeGreaterThan(0);
    expect(screen.getAllByText("5 小时").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/后重置/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/正在读取历史/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "24 小时趋势" }));
    expect(
      await screen.findByText("还没有历史数据，刷新两次后会显示趋势。"),
    ).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "添加账号" }));
    expect(await screen.findByLabelText("账号名称")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
  });

  it("shows plan, extra usage and model quota usage for OpenCode", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account({ snapshot: enrichedSnapshot() })]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByText("主账号")).toBeVisible();
    expect(screen.getByText(/12 月 15 日续费 · 支付宝 · 工作区 Default/)).toBeVisible();
    expect(screen.getByText("模型用量（按标价）")).toBeVisible();
    expect(screen.getByText("11/16–12/9")).toBeVisible();
    expect(screen.getByText("DeepSeek V4.1 Flash 1017")).toBeVisible();
    expect(screen.getAllByText(/\$90\.16/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\/ \$100\.00/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Extra usage 余额/)).toBeVisible();
    expect(screen.getAllByText("$1.40").length).toBeGreaterThan(0);
    expect(screen.queryByText("$56.62 / $60.00")).toBeNull();
    expect(screen.queryByText("$2.23 / $30.00")).toBeNull();
  });

  it("aggregates model usage for the selected date range", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account({ snapshot: rangeSnapshot() })]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByText("模型用量（按标价）")).toBeVisible();
    const range = screen.getByLabelText("模型用量时间范围");
    fireEvent.change(range, { target: { value: "7d" } });

    expect(screen.getByText("12/3–12/9")).toBeVisible();
    const weeklyTotal = screen.getByLabelText("模型用量合计");
    expect(weeklyTotal).toHaveTextContent("$7.00");
    expect(weeklyTotal).toHaveTextContent("70 次请求");

    fireEvent.change(range, { target: { value: "custom" } });
    fireEvent.change(screen.getByLabelText("开始日期"), {
      target: { value: "2026-11-16" },
    });
    fireEvent.change(screen.getByLabelText("结束日期"), {
      target: { value: "2026-11-16" },
    });
    fireEvent.click(screen.getByRole("button", { name: "应用" }));

    expect(screen.getByText("11/16")).toBeVisible();
    const customTotal = screen.getByLabelText("模型用量合计");
    expect(customTotal).toHaveTextContent("$8.00");
    expect(customTotal).toHaveTextContent("80 次请求");
    expect(screen.queryByText(/\/ \$100\.00/)).toBeNull();

    fireEvent.change(screen.getByLabelText("开始日期"), {
      target: { value: "2026-12-08" },
    });
    fireEvent.change(screen.getByLabelText("结束日期"), {
      target: { value: "2026-11-16" },
    });
    fireEvent.click(screen.getByRole("button", { name: "应用" }));
    expect(screen.getByRole("alert")).toHaveTextContent("开始日期不能晚于结束日期。");
  });

  it("renders several accounts as a two-column spread", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(
          overview([
            account(),
            account({
              id: "acc-2",
              label: "备用账号",
              provider: "commandcode-goat",
              key_hint: "••••5678",
              snapshot: commandcodeSnapshot(),
            }),
          ]),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByText("主账号")).toBeVisible();
    expect(screen.getByText("备用账号")).toBeVisible();
    expect(screen.getByText(/共 2 个订阅账号/)).toBeVisible();
    const grid = screen.getByText("主账号").closest("section")?.parentElement;
    expect(grid).toHaveClass("xl:grid-cols-2");
    expect(
      screen.getByRole("button", { name: "OpenCode Go 主账号 模型目录" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "CommandCode GOAT 备用账号 模型目录" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "刷新 OpenCode Go 主账号" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "刷新 CommandCode GOAT 备用账号" }),
    ).toBeVisible();
  });

  it("switches to the list view and remembers it", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(
          overview([
            account(),
            account({
              id: "acc-2",
              label: "备用账号",
              provider: "commandcode-goat",
              key_hint: "••••5678",
              snapshot: commandcodeSnapshot(),
            }),
          ]),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "列表" }));
    expect(await screen.findByRole("table", { name: "订阅账号" })).toBeVisible();
    expect(localStorage.getItem("ecom.subscriptions.view")).toBe("list");
    expect(screen.getByRole("checkbox", { name: "选择全部订阅账号" })).toBeVisible();
  });

  it("loads the remembered list view", async () => {
    localStorage.setItem("ecom.subscriptions.view", "list");
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account()]));
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByRole("table", { name: "订阅账号" })).toBeVisible();
  });

  it("batch refreshes selected accounts", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions" && !init?.method) {
        return Response.json(
          overview([
            account(),
            account({
              id: "acc-2",
              label: "备用账号",
              provider: "commandcode-goat",
              key_hint: "••••5678",
              snapshot: commandcodeSnapshot(),
            }),
          ]),
        );
      }
      if (url === "/api/subscriptions/refresh" && init?.method === "POST") {
        return Response.json(
          overview([
            account(),
            account({
              id: "acc-2",
              label: "备用账号",
              provider: "commandcode-goat",
              key_hint: "••••5678",
              snapshot: commandcodeSnapshot(),
            }),
          ]),
        );
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "列表" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "选择全部订阅账号" }));
    expect(await screen.findByRole("region", { name: "批量操作" })).toHaveTextContent(
      "已选 2 个订阅账号",
    );
    fireEvent.click(screen.getByRole("button", { name: "刷新用量" }));

    await waitFor(() =>
      expect(
        fetchMock.mock.calls.filter(
          ([url, init]) =>
            url === "/api/subscriptions/refresh" && init?.method === "POST",
        ),
      ).toHaveLength(2),
    );
    expect(await screen.findByText("已刷新 2 个账号的用量。")).toBeVisible();
  });

  it("batch deletes selected accounts after confirmation", async () => {
    let current = overview([
      account(),
      account({
        id: "acc-2",
        label: "备用账号",
        provider: "commandcode-goat",
        key_hint: "••••5678",
        snapshot: commandcodeSnapshot(),
      }),
    ]);
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions" && !init?.method) {
        return Response.json(current);
      }
      if (url.startsWith("/api/subscriptions/accounts/") && init?.method === "DELETE") {
        const id = url.split("/").pop();
        current = overview(current.accounts.filter((item) => item.id !== id));
        return Response.json(current);
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "列表" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: "选择全部订阅账号" }));
    fireEvent.click(screen.getByRole("button", { name: "删除账号" }));
    expect(
      await screen.findByRole("dialog", { name: /删除 2 个订阅账号/ }),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "删除所选账号" }));

    await waitFor(() => expect(screen.getByText("还没有订阅账号")).toBeVisible());
    expect(screen.getByText("已删除 2 个订阅账号。")).toBeVisible();
  });

  it("renders CommandCode credits without treating them as dollars", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(
          overview([
            account({
              provider: "commandcode-goat",
              snapshot: commandcodeSnapshot(),
            }),
          ]),
        );
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByText(/剩余额度/)).toBeVisible();
    expect(screen.getByText("0 / 14 credits")).toBeVisible();
    expect(screen.getByText("0 / 35 credits")).toBeVisible();
    expect(screen.getByText("0 / 70 credits")).toBeVisible();
    expect(screen.getAllByText("70 credits").length).toBeGreaterThan(0);
    expect(screen.queryByText(/\$30/)).toBeNull();
    expect(
      screen.getByText(/DeepSeek V4\.1 Flash 的 70 credits 约等于 \$100 用量/),
    ).toBeVisible();
  });

  it("opens the provider model catalog and filters it", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account()]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      if (url === "/api/subscriptions/accounts/acc-1/models") {
        return Response.json({
          account_id: "acc-1",
          provider: "opencode-go",
          fetched_at: "2026-12-08T15:00:00Z",
          models: [
            {
              id: "deepseek-v4.1-flash",
              name: "DeepSeek V4.1 Flash",
              context: 1_000_000,
              output: 384_000,
              variants: ["low", "high", "max"],
              description: "Coding model",
              monthly_usage: { go: 100 },
              supported_endpoints: ["chat-completions"],
              kind: "chat",
              testable: true,
              test_protocol: "chat-completions",
              test_reason: null,
              health: {},
            },
            {
              id: "claude-sonnet-5-5",
              name: "Claude Sonnet 5.5",
              context: 200_000,
              output: null,
              variants: [],
              description: "",
              monthly_usage: {},
              supported_endpoints: ["/messages"],
              kind: "chat",
              testable: true,
              test_protocol: "messages",
              test_reason: null,
              health: {},
            },
          ],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "OpenCode Go 主账号 模型目录" }),
    );
    expect(await screen.findByText("DeepSeek V4.1 Flash")).toBeVisible();
    expect(screen.getByText("上下文 1,000,000")).toBeVisible();
    expect(screen.getByText("思考档位：low / high / max")).toBeVisible();

    fireEvent.change(screen.getByRole("searchbox", { name: "搜索模型" }), {
      target: { value: "claude" },
    });
    expect(screen.getByText("Claude Sonnet 5.5")).toBeVisible();
    expect(screen.queryByText("DeepSeek V4.1 Flash")).toBeNull();

    fireEvent.change(screen.getByRole("searchbox", { name: "搜索模型" }), {
      target: { value: "missing" },
    });
    expect(screen.getByText("没有匹配的模型")).toBeVisible();
  });

  it("hides disabled subscription models and disables their tests", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account()]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      if (url === "/api/subscriptions/accounts/acc-1/models") {
        return Response.json({
          account_id: "acc-1",
          provider: "opencode-go",
          fetched_at: "2026-12-08T15:00:00Z",
          models: [
            {
              id: "enabled-model",
              name: "Enabled Model",
              context: 100_000,
              output: 8_000,
              variants: [],
              description: "Enabled",
              monthly_usage: { go: 100 },
              supported_endpoints: ["chat-completions"],
              kind: "chat",
              testable: true,
              test_protocol: "chat-completions",
              test_reason: null,
              subscription_enabled: true,
              health: {},
            },
            {
              id: "disabled-model",
              name: "Disabled Model",
              context: 100_000,
              output: 8_000,
              variants: [],
              description: "Disabled",
              monthly_usage: { go: 15 },
              supported_endpoints: ["chat-completions"],
              kind: "chat",
              testable: true,
              test_protocol: "chat-completions",
              test_reason: null,
              subscription_enabled: false,
              health: {},
            },
          ],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "OpenCode Go 主账号 模型目录" }),
    );
    expect(await screen.findByText("Enabled Model")).toBeVisible();
    expect(screen.queryByText("Disabled Model")).toBeNull();
    expect(screen.getByText(/已启用 1/)).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "显示未启用 (1)" }));
    expect(await screen.findByText("Disabled Model")).toBeVisible();
    expect(screen.getByText("订阅未启用")).toBeVisible();
    const disabledRow = screen.getByText("Disabled Model").closest("li");
    expect(disabledRow).not.toBeNull();
    expect(
      within(disabledRow as HTMLElement).queryByRole("button", {
        name: "测试可用性",
      }),
    ).toBeNull();
  });

  it("does not test a model just by opening the catalog", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account()]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      if (url === "/api/subscriptions/accounts/acc-1/models") {
        return Response.json({
          account_id: "acc-1",
          provider: "opencode-go",
          fetched_at: "2026-12-08T15:00:00Z",
          models: [
            {
              id: "deepseek-v4.1-flash",
              name: "DeepSeek V4.1 Flash",
              context: 1_000_000,
              output: 384_000,
              variants: ["low", "high", "max"],
              description: "Coding model",
              monthly_usage: {},
              supported_endpoints: ["chat-completions"],
              kind: "chat",
              testable: true,
              test_protocol: "chat-completions",
              test_reason: null,
              health: {},
            },
          ],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "OpenCode Go 主账号 模型目录" }),
    );
    expect(await screen.findByText("DeepSeek V4.1 Flash")).toBeVisible();
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).endsWith("/models/check")),
    ).toBe(false);
  });

  it("tests a model and exposes the health details", async () => {
    const checkPayload = {
      account_id: "acc-1",
      provider: "opencode-go",
      model_id: "deepseek-v4.1-flash",
      variant: "high",
      result: {
        status: "ok",
        code: null,
        checked_at: "2026-12-08T15:02:00Z",
        latency_ms: 1234,
        protocol: "chat-completions",
        http_status: 200,
        request_id: "req-1",
        provider_error: null,
        attempts: [
          {
            protocol: "chat-completions",
            max_tokens_field: "max_tokens",
            variant: "high",
            status: "ok",
            code: null,
            http_status: 200,
            latency_ms: 1200,
          },
        ],
        usage: {
          input_tokens: 10,
          output_tokens: 2,
          reasoning_tokens: 0,
        },
        output_text: "OK",
        finish_reason: "stop",
        variant: "high",
        variant_applied: true,
        variant_note: null,
        catalog_ms: 3100,
      },
    };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account()]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      if (url === "/api/subscriptions/accounts/acc-1/models") {
        return Response.json({
          account_id: "acc-1",
          provider: "opencode-go",
          fetched_at: "2026-12-08T15:00:00Z",
          models: [
            {
              id: "deepseek-v4.1-flash",
              name: "DeepSeek V4.1 Flash",
              context: 1_000_000,
              output: 384_000,
              variants: ["low", "high", "max"],
              description: "Coding model",
              monthly_usage: {},
              supported_endpoints: ["chat-completions"],
              kind: "chat",
              testable: true,
              test_protocol: "chat-completions",
              test_reason: null,
              health: {},
            },
          ],
        });
      }
      if (
        url === "/api/subscriptions/accounts/acc-1/models/check" &&
        init?.method === "POST"
      ) {
        return Response.json(checkPayload);
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "OpenCode Go 主账号 模型目录" }),
    );
    let row = (await screen.findByText("DeepSeek V4.1 Flash")).closest("li");
    if (!row) throw new Error("model row missing");
    fireEvent.change(
      within(row).getByRole("combobox", {
        name: "DeepSeek V4.1 Flash 测试档位",
      }),
      { target: { value: "high" } },
    );
    fireEvent.click(within(row).getByRole("button", { name: "测试可用性" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            url === "/api/subscriptions/accounts/acc-1/models/check" &&
            init?.method === "POST",
        ),
      ).toBe(true);
    });
    const checkCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === "/api/subscriptions/accounts/acc-1/models/check" &&
        init?.method === "POST",
    );
    expect(jsonBody(checkCall?.[1])).toMatchObject({
      model_id: "deepseek-v4.1-flash",
      variant: "high",
    });

    row = (await screen.findByText("DeepSeek V4.1 Flash")).closest("li");
    if (!row) throw new Error("updated model row missing");
    expect(await within(row).findByText("可用")).toBeVisible();
    expect(within(row).getByText("1,234 ms")).toBeVisible();

    fireEvent.click(within(row).getByRole("button", { name: "详情" }));
    expect(within(row).getByText("OpenAI Chat Completions")).toBeVisible();
    expect(within(row).getByText("req-1")).toBeVisible();
    expect(within(row).getByText("OK")).toBeVisible();
    expect(within(row).getByText("10")).toBeVisible();
    expect(within(row).getByText(/第 1 次/)).toBeVisible();
  });

  it("marks unsupported catalog models as not testable", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url === "/api/subscriptions") {
        return Response.json(overview([account()]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      if (url === "/api/subscriptions/accounts/acc-1/models") {
        return Response.json({
          account_id: "acc-1",
          provider: "opencode-go",
          fetched_at: "2026-12-08T15:00:00Z",
          models: [
            {
              id: "embedding-model",
              name: "Embedding Model",
              context: null,
              output: null,
              variants: [],
              description: "",
              monthly_usage: {},
              supported_endpoints: ["embeddings"],
              kind: "embedding",
              testable: false,
              test_protocol: null,
              test_reason: "非聊天模型（embedding），暂不发送测试请求",
              health: {},
            },
          ],
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "OpenCode Go 主账号 模型目录" }),
    );
    const row = (await screen.findByText("Embedding Model")).closest("li");
    if (!row) throw new Error("model row missing");
    expect(within(row).getByText("不可测试")).toBeVisible();
    expect(within(row).getByText(/非聊天模型/)).toBeVisible();
    expect(within(row).queryByRole("button", { name: "测试可用性" })).toBeNull();
  });

  it("adds an account through the dialog", async () => {
    let current = overview([]);
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions" && !init?.method) {
        return Response.json(current);
      }
      if (url === "/api/subscriptions/accounts" && init?.method === "POST") {
        const body = jsonBody(init);
        const created = account({
          id: "acc-new",
          label: String(body.label),
        });
        current = overview([created]);
        return Response.json({ ...current, account: created });
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-new/history")) {
        return Response.json({
          account_id: "acc-new",
          hours: 24,
          samples: [],
        });
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "添加 OpenCode Go" }));
    fireEvent.change(screen.getByLabelText("账号名称"), {
      target: { value: "新账号" },
    });
    fireEvent.change(screen.getByPlaceholderText("粘贴订阅 key"), {
      target: { value: "oc_sk_test_1234" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存并验证" }));

    expect(await screen.findByText("账号已添加并完成首次同步。")).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
    const post = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/subscriptions/accounts" && init?.method === "POST",
    );
    expect(jsonBody(post?.[1])).toMatchObject({
      provider: "opencode-go",
      label: "新账号",
      api_key: "oc_sk_test_1234",
    });
  });

  it("applies an account to OpenCode after confirmation", async () => {
    const linked = account({
      opencode: {
        credential_id: "cred_1",
        integration: "opencode-go",
        synced_at: "2026-12-08T15:05:00Z",
        origin: "panel",
      },
    });
    let current = overview([account()]);
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions" && !init?.method) {
        return Response.json(current);
      }
      if (url.startsWith("/api/subscriptions/opencode") && !init?.method) {
        return Response.json(opencodeStatus([]));
      }
      if (
        url === "/api/subscriptions/accounts/acc-1/opencode/apply" &&
        init?.method === "POST"
      ) {
        current = overview([linked]);
        return Response.json({
          ...current,
          account: linked,
          opencode: opencodeStatus([
            {
              provider: "opencode-go",
              integration_id: "opencode-go",
              credential_id: "cred_1",
              label: "主账号",
              active: true,
              key_hint: "••••1234",
              linked_account_id: "acc-1",
              matching_account_id: "acc-1",
              key_matches: true,
            },
          ]),
        });
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    const trigger = await screen.findByRole("button", { name: "OpenCode 主账号" });
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    const menu = await screen.findByRole("menu");
    fireEvent.click(within(menu).getByRole("menuitem", { name: "应用到 OpenCode" }));
    expect(await screen.findByText("应用到 OpenCode？")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "写入 OpenCode" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            url === "/api/subscriptions/accounts/acc-1/opencode/apply" &&
            init?.method === "POST",
        ),
      ).toBe(true);
    });
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === "/api/subscriptions/accounts/acc-1/opencode/apply" &&
        init?.method === "POST",
    );
    expect(jsonBody(call?.[1])).toEqual({ activate: false });
    expect(
      await screen.findByText("已写入 OpenCode；需要时再设为当前账号。"),
    ).toBeVisible();
  });

  it("activates a linked account in OpenCode", async () => {
    const linked = account({
      opencode: {
        credential_id: "cred_1",
        integration: "opencode-go",
        synced_at: "2026-12-08T15:05:00Z",
        origin: "panel",
      },
    });
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions" && !init?.method) {
        return Response.json(overview([linked]));
      }
      if (url.startsWith("/api/subscriptions/opencode") && !init?.method) {
        return Response.json(
          opencodeStatus([
            {
              provider: "opencode-go",
              integration_id: "opencode-go",
              credential_id: "cred_1",
              label: "主账号",
              active: false,
              key_hint: "••••1234",
              linked_account_id: "acc-1",
              matching_account_id: "acc-1",
              key_matches: true,
            },
          ]),
        );
      }
      if (
        url === "/api/subscriptions/accounts/acc-1/opencode/activate" &&
        init?.method === "POST"
      ) {
        return Response.json({ ...overview([linked]), account: linked });
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    expect(await screen.findByText("OpenCode 已关联")).toBeVisible();
    const trigger = screen.getByRole("button", { name: "OpenCode 主账号" });
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    const menu = await screen.findByRole("menu");
    fireEvent.click(within(menu).getByRole("menuitem", { name: "设为 OpenCode 当前" }));
    expect(await screen.findByText("设为 OpenCode 当前账号？")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "设为当前" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            url === "/api/subscriptions/accounts/acc-1/opencode/activate" &&
            init?.method === "POST",
        ),
      ).toBe(true);
    });
    expect(await screen.findByText("已设为 OpenCode 当前账号。")).toBeVisible();
  });

  it("imports supported credentials from OpenCode", async () => {
    const imported = account({
      id: "acc-imported",
      label: "OpenCode Go",
      opencode: {
        credential_id: "cred_9",
        integration: "opencode-go",
        synced_at: "2026-12-08T15:05:00Z",
        origin: "opencode",
      },
    });
    const connection: SubscriptionOpenCodeConnection = {
      provider: "opencode-go",
      integration_id: "opencode-go",
      credential_id: "cred_9",
      label: "OpenCode Go",
      active: true,
      key_hint: "••••J6Zy",
      linked_account_id: null,
      matching_account_id: null,
      key_matches: false,
    };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions" && !init?.method) {
        return Response.json(overview([]));
      }
      if (url.startsWith("/api/subscriptions/opencode") && !init?.method) {
        return Response.json(opencodeStatus([connection]));
      }
      if (url === "/api/subscriptions/opencode/import" && init?.method === "POST") {
        return Response.json({
          ...overview([imported]),
          imported: [imported],
          linked: [],
          skipped: [],
          opencode: opencodeStatus([
            { ...connection, linked_account_id: "acc-imported", key_matches: true },
          ]),
        });
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    const button = await screen.findByRole("button", {
      name: "从 OpenCode 导入 (1)",
    });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(await screen.findByText("从 OpenCode 导入 1 个凭据？")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "导入" }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) =>
            url === "/api/subscriptions/opencode/import" && init?.method === "POST",
        ),
      ).toBe(true);
    });
    expect(
      await screen.findByText("已导入 1 个账号，关联 0 个已有账号。"),
    ).toBeVisible();
  });

  it("deletes the current account after confirmation", async () => {
    let current = overview([account()]);
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/subscriptions" && !init?.method) {
        return Response.json(current);
      }
      if (url.startsWith("/api/subscriptions/opencode") && !init?.method) {
        return Response.json(opencodeStatus([]));
      }
      if (url.startsWith("/api/subscriptions/accounts/acc-1/history")) {
        return Response.json({ account_id: "acc-1", hours: 24, samples: [] });
      }
      if (url === "/api/subscriptions/accounts/acc-1" && init?.method === "DELETE") {
        current = overview([]);
        return Response.json(current);
      }
      throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/models/subscriptions",
      "/models/subscriptions",
      <SubscriptionUsagePage />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "删除 OpenCode Go 主账号" }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "删除账号" }));

    await waitFor(() => expect(screen.getByText("还没有订阅账号")).toBeVisible());
    expect(screen.getByText("账号已删除。")).toBeVisible();
  });
});
