import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CollectionPolicy } from "../../lib/api";
import { renderSettings, stubFetch, systemInfo } from "../../test/settingsTestUtils";

afterEach(() => vi.unstubAllGlobals());

describe("settings layout and overview", () => {
  it("shows the settings workspaces and overview summaries", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings");

    expect(await screen.findByRole("heading", { name: "设置总览" })).toBeVisible();
    expect(screen.getByText("局域网开放")).toBeVisible();
    expect(screen.getByText("登录页已启用")).toBeVisible();
    expect(screen.getByText("数据库 12.0 MB · 磁盘剩余 300 GB")).toBeVisible();
    const entries = screen.getByRole("region", { name: "设置工作区入口" });
    expect(within(entries).getByRole("link", { name: /访问与认证/ })).toBeVisible();
    expect(within(entries).getByRole("link", { name: /资源与运行/ })).toBeVisible();
    expect(within(entries).getByRole("link", { name: /采集计划/ })).toBeVisible();
    expect(within(entries).getByRole("link", { name: /图片与预览/ })).toBeVisible();
    expect(within(entries).getByRole("link", { name: /数据与环境/ })).toBeVisible();
    expect(within(entries).getByRole("link", { name: /^回收站/ })).toBeVisible();
    const workspaces = screen.getByRole("navigation", { name: "设置工作区" });
    expect(within(workspaces).getByRole("link", { name: "设置总览" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("redirects the old resources deep link to the runtime workspace", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings?focus=resources");

    expect(await screen.findByRole("heading", { name: "资源与运行" })).toBeVisible();
    expect(
      await screen.findByRole("progressbar", { name: "CPU 使用率" }),
    ).toHaveAttribute("aria-valuenow", "18");
  });

  it("has no axe violations on the access workspace", async () => {
    stubFetch(systemInfo());
    const { container } = renderSettings("/settings/access");
    await screen.findByRole("heading", { name: "访问与认证" });

    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations).toEqual([]);
  });
});

describe("access settings", () => {
  it("renders access, addresses and the LAN switch", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings/access");

    expect(await screen.findByRole("heading", { name: "访问与认证" })).toBeVisible();
    expect(screen.getAllByText("局域网开放").length).toBeGreaterThan(0);
    expect(screen.getByText("登录页认证")).toBeVisible();
    expect(screen.getByRole("switch", { name: "允许局域网访问" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
  });

  it("groups access addresses and allowed hosts with the LAN switch", async () => {
    const address = "http://192.168.1.20:8765/";
    const copy = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: copy } });
    stubFetch(systemInfo());
    renderSettings("/settings/access");

    const group = await screen.findByRole("group", { name: "局域网访问" });
    expect(within(group).getByRole("switch", { name: "允许局域网访问" })).toBeVisible();
    expect(within(group).getByRole("heading", { name: "访问地址" })).toBeVisible();
    expect(within(group).getByText(address)).toBeVisible();
    expect(
      within(group).getByText("在可信局域网内的其他设备上打开地址，再输入访问密钥。"),
    ).toBeVisible();
    fireEvent.click(within(group).getByRole("button", { name: "复制访问地址" }));
    await waitFor(() => expect(copy).toHaveBeenCalledWith(address));

    const hosts = within(group).getByText("允许的 Host（1）");
    fireEvent.click(hosts);
    expect(within(group).getByText("192.168.1.20")).toBeVisible();
    expect(screen.getAllByRole("heading", { name: "访问地址" })).toHaveLength(1);
  });

  it("disables LAN access after confirmation", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/access");

    const toggle = await screen.findByRole("switch", {
      name: "允许局域网访问",
    });
    fireEvent.click(toggle);
    const dialog = await screen.findByRole("dialog", {
      name: "关闭局域网访问？",
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "关闭局域网" }));

    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    const put = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/system/access" && init?.method === "PUT",
    );
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ lan_enabled: false });
    expect(await screen.findByText("局域网访问已关闭。")).toBeVisible();
    expect(
      screen.getByText("局域网访问已关闭，开启后其他设备才能使用地址访问。"),
    ).toBeVisible();
  });

  it("rotates the token and shows it once", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings/access");

    fireEvent.click(await screen.findByRole("button", { name: "生成随机密钥" }));
    const confirm = await screen.findByRole("dialog", {
      name: "生成随机访问密钥？",
    });
    fireEvent.click(within(confirm).getByRole("button", { name: "生成新密钥" }));
    const tokenDialog = await screen.findByRole("dialog", {
      name: "新的访问密钥",
    });
    expect(within(tokenDialog).getByText("new-token-0123456789")).toBeVisible();
    fireEvent.click(within(tokenDialog).getByRole("button", { name: "稍后重新加载" }));
    expect(await screen.findByText("访问密钥已更换")).toBeVisible();
  });

  it("saves a custom access key and logs out", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/access");

    fireEvent.change(await screen.findByLabelText("自定义访问密钥"), {
      target: { value: "1234" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存密钥" }));
    const confirm = await screen.findByRole("dialog", {
      name: "保存自定义访问密钥？",
    });
    fireEvent.click(within(confirm).getByRole("button", { name: "保存新密钥" }));
    expect(await screen.findByText("访问密钥已更新")).toBeVisible();
    expect(screen.getByText("请重新加载页面，并在登录页输入新密钥。")).toBeVisible();
    const post = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/system/access/token" && init?.method === "POST",
    );
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ token: "1234" });

    // vmThreads 池下 location/assign 不可重定义：不打桩导航（同 AppShell 测试口径）。
    fireEvent.click(screen.getByRole("button", { name: "退出登录" }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/auth/logout",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    // 登出请求已发出即证明退出流程走通；跳转由 window.location.assign 字面量保证。
  });

  it("explains how to enable LAN from a loopback-only service", async () => {
    stubFetch(
      systemInfo(
        {},
        {
          lan_capable: false,
          lan_enabled: false,
          auth_required: false,
          token_configured: false,
          token_updated_at: null,
          allowed_hosts: [],
          urls: ["http://127.0.0.1:8765/"],
        },
      ),
    );
    renderSettings("/settings/access");

    expect(await screen.findByText("当前仅监听回环地址")).toBeVisible();
    expect(screen.getByText("--host 0.0.0.0 --port 8765")).toBeVisible();
    const group = screen.getByRole("group", { name: "局域网访问" });
    expect(within(group).getByText("http://127.0.0.1:8765/")).toBeVisible();
    expect(
      within(group).getByText("当前仅监听回环地址；需重启后才能供其他设备访问。"),
    ).toBeVisible();
    expect(within(group).getByText("允许的 Host（0）")).toBeVisible();
    expect(screen.getByRole("switch", { name: "允许局域网访问" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "生成密钥" })).toBeEnabled();
  });

  it("disables access mutations in read-only mode", async () => {
    stubFetch(
      systemInfo({
        runtime: {
          ...systemInfo().runtime,
          read_only: true,
          builds_available: false,
        },
      }),
    );
    renderSettings("/settings/access");

    expect(
      await screen.findByRole("switch", { name: "允许局域网访问" }),
    ).toBeDisabled();
    expect(screen.getByRole("switch", { name: "本机开发免登录" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "生成随机密钥" })).toBeDisabled();
    expect(screen.getAllByText("只读预览").length).toBeGreaterThan(0);
  });

  it("enables local developer login without changing LAN auth", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/access");

    const toggle = await screen.findByRole("switch", { name: "本机开发免登录" });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);

    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "true"));
    expect(
      await screen.findByText("本机开发免登录已开启；局域网设备仍需访问密钥。"),
    ).toBeVisible();
    expect(screen.getAllByText("开发免登录").length).toBeGreaterThan(0);
    expect(screen.getByRole("switch", { name: "允许局域网访问" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    const put = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === "/api/system/access/dev-no-auth" && init?.method === "PUT",
    );
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ enabled: true });
  });

  it("shows a startup-forced developer login switch as read-only", async () => {
    const fetchMock = stubFetch(
      systemInfo(
        {},
        {
          dev_no_auth_setting: false,
          dev_no_auth_active: true,
          dev_no_auth_forced: true,
        },
      ),
    );
    renderSettings("/settings/access");

    const toggle = await screen.findByRole("switch", { name: "本机开发免登录" });
    expect(toggle).toBeChecked();
    expect(toggle).toBeDisabled();
    expect(screen.getByText(/启动参数 --dev-no-auth 强制开启/)).toBeVisible();
    fireEvent.click(toggle);
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/dev-no-auth"))).toBe(
      false,
    );
  });

  it("disables logout while local developer login is active", async () => {
    stubFetch(systemInfo({}, { dev_no_auth_setting: true, dev_no_auth_active: true }));
    renderSettings("/settings/access");

    expect(await screen.findByRole("button", { name: "退出登录" })).toBeDisabled();
    expect(screen.getByText(/本机退出登录不会生效/)).toBeVisible();
  });
});

describe("data settings", () => {
  it("offers portable configuration transfer", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings/data");

    expect(await screen.findByRole("heading", { name: "配置迁移" })).toBeVisible();
    expect(screen.getByRole("button", { name: /导出配置/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /导入配置/ })).toBeVisible();
  });
});

describe("runtime settings", () => {
  it("renders resources and queue statistics", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings/runtime");

    expect(await screen.findByRole("heading", { name: "资源与运行" })).toBeVisible();
    expect(screen.getByText("12.0 MB")).toBeVisible();
    expect(screen.getByText("300 GB")).toBeVisible();
    expect(screen.getByText("实时资源")).toBeVisible();
    expect(
      await screen.findByRole("progressbar", { name: "CPU 使用率" }),
    ).toHaveAttribute("aria-valuenow", "18");
    expect(screen.getByRole("progressbar", { name: "内存使用率" })).toHaveAttribute(
      "aria-valuenow",
      "50",
    );
    expect(screen.getByRole("progressbar", { name: "磁盘占用" })).toHaveAttribute(
      "aria-valuenow",
      "40",
    );
    expect(
      await screen.findByRole("heading", { name: "最近 5 分钟负载" }),
    ).toBeVisible();
    expect(screen.getByRole("img", { name: /资源负载/ })).toBeVisible();
  });

  it("auto-saves next-start collection slots and asks for a restart", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/runtime");
    const slots = await screen.findByRole("textbox", { name: "同时采集任务数" });
    expect(slots).toHaveValue("1");
    for (const value of ["", "0", "1.5", "1e2", "9007199254740992"]) {
      fireEvent.change(slots, { target: { value } });
      expect(slots).toHaveAttribute("aria-invalid", "true");
    }
    expect(
      fetchMock.mock.calls.filter(([url]) => url.endsWith("/collection-slots")),
    ).toHaveLength(0);
    fireEvent.change(slots, { target: { value: "3" } });
    fireEvent.blur(slots);
    expect(
      await screen.findByText(/已自动保存下次启动值 3 个；重启服务后生效/),
    ).toBeVisible();
    expect(
      await screen.findByRole("dialog", { name: "并发设置已保存，需要重启服务" }),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "知道了" }));
    fireEvent.click(screen.getByRole("button", { name: "恢复默认" }));
    await waitFor(() => expect(slots).toHaveValue("1"));
    expect(
      screen.queryByRole("dialog", { name: "并发设置已保存，需要重启服务" }),
    ).toBeNull();
  });

  it("auto-saves after the input settles without a manual save button", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/runtime");
    const slots = await screen.findByRole("textbox", { name: "同时采集任务数" });
    expect(screen.queryByRole("button", { name: /^保存$/ })).toBeNull();
    fireEvent.change(slots, { target: { value: "4" } });
    expect(
      await screen.findByText(/已自动保存下次启动值 4 个；重启服务后生效/, undefined, {
        timeout: 2500,
      }),
    ).toBeVisible();
    expect(
      fetchMock.mock.calls.filter(([url]) => url.endsWith("/collection-slots")),
    ).toHaveLength(1);
  });

  it("shows the CLI source and does not render an editor for it", async () => {
    const config = systemInfo();
    config.runtime.collection_slots = { next_start: 1, source: "cli" };
    stubFetch(config);
    renderSettings("/settings/runtime");
    expect(await screen.findByText("--max-tasks 1")).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "同时采集任务数" })).toBeNull();
  });

  it("auto-saves analysis slots without changing the collection setting", async () => {
    const config = systemInfo();
    config.runtime.max_builds = 1;
    config.runtime.build_slots = { next_start: 1, source: "default" };
    const fetchMock = stubFetch(config);
    renderSettings("/settings/runtime");
    const build = await screen.findByRole("textbox", { name: "同时分析规则的任务数" });
    fireEvent.change(build, { target: { value: "2" } });
    fireEvent.blur(build);
    expect(
      await screen.findByText(/已自动保存下次启动值 2 个；重启服务后生效/),
    ).toBeVisible();
    expect(
      await screen.findByRole("dialog", { name: "并发设置已保存，需要重启服务" }),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "知道了" }));
    expect(screen.getByRole("textbox", { name: "同时采集任务数" })).toHaveValue("1");
    expect(
      fetchMock.mock.calls.filter(([url]) => url.endsWith("/build-slots")),
    ).toHaveLength(1);
  });
});

describe("collection settings", () => {
  it("saves the formal collection policy without a restart", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/collection");
    const unlimited = await screen.findByRole("checkbox", {
      name: /正式采集默认不设商品数或时长上限/,
    });
    expect(unlimited).toBeChecked();
    expect(screen.getByRole("textbox", { name: "商品上限" })).toBeDisabled();
    fireEvent.click(unlimited);
    expect(screen.getByRole("textbox", { name: "商品上限" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "保存采集计划" }));
    expect(await screen.findByText(/已保存；对之后创建的任务生效/)).toBeVisible();
    const put = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === "/api/system/collection-policy" && init?.method === "PUT",
    );
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      formal_unlimited: false,
      formal_max_products: 10000,
      formal_max_seconds: 3600,
      default_per_domain_rps: null,
      default_concurrency: null,
    } satisfies CollectionPolicy);
  });

  it("toggles the manual collector switch without a restart", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/collection");
    const toggle = await screen.findByRole("switch", {
      name: "启用通用人工采集",
    });
    await waitFor(() => expect(toggle).toBeEnabled());
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);
    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "true"));
    const put = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/system/manual-settings" && init?.method === "PUT",
    );
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      manual_collector_enabled: true,
    });
    expect(
      await screen.findByText(/通用人工采集已开启：任务详情「规则」页签显示入口/),
    ).toBeVisible();
  });
});

describe("display settings", () => {
  it("saves the list thumbnail display preference", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/display");

    const toggle = await screen.findByRole("switch", {
      name: "在列表中加载商品缩略图",
    });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    fireEvent.click(toggle);

    await waitFor(() => expect(toggle).toHaveAttribute("aria-checked", "false"));
    expect(await screen.findByText(/已关闭列表缩略图；列表改为占位块/)).toBeVisible();
    const put = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/system/preview-settings" && init?.method === "PUT",
    );
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      thumbnails_enabled: false,
      realtime_limit: 5,
      realtime_batch_size: 50,
      source_link_mode: "tab",
    });
  });

  it("saves the default source link behaviour", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/display");

    const select = await screen.findByLabelText("商品页链接与图片默认行为");
    expect(select).toHaveValue("tab");
    fireEvent.change(select, { target: { value: "window" } });

    await waitFor(() =>
      expect(screen.getByText(/已设置为普通点击打开应用内预览/)).toBeVisible(),
    );
    const put = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/system/preview-settings" && init?.method === "PUT",
    );
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      thumbnails_enabled: true,
      realtime_limit: 5,
      realtime_batch_size: 50,
      source_link_mode: "window",
    });
    expect(select).toHaveValue("window");
  });

  it("saves preset preview limits and custom values", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings/display");

    const limit = await screen.findByLabelText("初始预览条数");
    expect(limit).toHaveValue("5");
    fireEvent.change(limit, { target: { value: "10" } });
    await waitFor(() => expect(screen.getByText(/已设置初始预览 10 条/)).toBeVisible());

    const batch = screen.getByLabelText("滚动加载批量");
    expect(batch).toHaveValue("50");
    fireEvent.change(batch, { target: { value: "custom" } });
    const input = screen.getByLabelText("自定义滚动加载批量");
    fireEvent.change(input, { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "应用滚动加载批量" }));
    await waitFor(() =>
      expect(screen.getByText(/已设置滚动加载批量 80 条/)).toBeVisible(),
    );
    expect(await screen.findByText(/已设置滚动加载批量 80 条/)).toBeVisible();
  });

  it("rejects an out-of-range custom initial preview limit", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/display");

    const select = await screen.findByLabelText("初始预览条数");
    fireEvent.change(select, { target: { value: "custom" } });
    const input = screen.getByLabelText("自定义初始预览条数");
    fireEvent.change(input, { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "应用初始预览条数" }));

    expect(await screen.findByText("请输入 5–200 之间的整数。")).toBeVisible();
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          url === "/api/system/preview-settings" && init?.method === "PUT",
      ),
    ).toBe(false);
  });

  it("disables the thumbnail preference in read-only mode", async () => {
    const info = systemInfo();
    info.runtime.read_only = true;
    stubFetch(info);
    renderSettings("/settings/display");

    const toggle = await screen.findByRole("switch", {
      name: "在列表中加载商品缩略图",
    });
    expect(toggle).toBeDisabled();
    expect(screen.getByText("只读预览不能修改列表与预览设置。")).toBeVisible();
  });
});

describe("data settings", () => {
  it("renders paths, environment and the trash shortcut", async () => {
    stubFetch(systemInfo());
    renderSettings("/settings/data");

    expect(await screen.findByRole("heading", { name: "数据与环境" })).toBeVisible();
    expect(screen.getByText("~/data/tasks.db")).toBeVisible();
    expect(screen.getByText("~/data/out")).toBeVisible();
    expect(screen.getByText("~/data/rules")).toBeVisible();
    expect(screen.getByText("Windows-11-10.0.26100-SP0")).toBeVisible();
    expect(screen.getByRole("link", { name: "打开回收站" })).toHaveAttribute(
      "href",
      "/settings/trash",
    );
    expect(await screen.findByText(/2 项/)).toBeVisible();
    expect(screen.getByText("~/data/logs")).toBeVisible();
  });

  it("saves build trace limits and validates the total", async () => {
    const fetchMock = stubFetch(systemInfo());
    renderSettings("/settings/data");

    const reasoning = await screen.findByLabelText("单段思考上限（字符）");
    expect(reasoning).toHaveValue("12000");
    fireEvent.change(reasoning, { target: { value: "20000" } });
    fireEvent.change(screen.getByLabelText("思考总量上限（字符）"), {
      target: { value: "200000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存限制" }));

    expect(await screen.findByText(/已保存；之后写入/)).toBeVisible();
    const put = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === "/api/system/build-trace-settings" && init?.method === "PUT",
    );
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      reasoning_limit: 20000,
      reasoning_total_limit: 200000,
    });

    fireEvent.change(screen.getByLabelText("思考总量上限（字符）"), {
      target: { value: "15000" },
    });
    expect(screen.getByText("思考总量上限不能小于单段思考上限。")).toBeVisible();
    expect(screen.getByRole("button", { name: "保存限制" })).toBeDisabled();
  });

  it("downloads a diagnostics bundle", async () => {
    const createObjectURL = vi.fn(() => "blob:diagnostics");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: createObjectURL,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: revokeObjectURL,
    });
    stubFetch(systemInfo());
    renderSettings("/settings/data");

    fireEvent.click(await screen.findByRole("button", { name: "下载诊断包" }));
    expect(
      await screen.findByText(/已下载 ai-ecom-crawler-diagnostics-test\.zip/),
    ).toBeVisible();
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:diagnostics");
  });
});
