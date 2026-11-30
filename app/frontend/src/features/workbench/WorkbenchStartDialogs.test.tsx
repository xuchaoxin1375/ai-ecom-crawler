import { fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { WorkbenchStartPreview, WorkbenchStartResponse } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchStartDialog } from "./WorkbenchStartDialogs";

const preview: WorkbenchStartPreview = {
  node_id: "n-1",
  name: "fixture.example",
  kind: "production",
  definition: {
    input_url: "https://fixture.example/",
    domain: "fixture.example",
    site_key: "fixture.example",
    batch_id: null,
    country: "GB",
    language: "en-GB",
    market: "GB",
    category: null,
    task_type: "product",
    collection_mode: "formal",
    rule_id: "fixture-local",
    rule_version: "2026.11.21-1",
    limits: { max_products: null, max_seconds: null },
    proxy: null,
    note: null,
  },
  rule: {
    task_version: "2026.11.21-1",
    active_version: "2026.11.22-2",
    needs_update: true,
    task_status: "superseded",
  },
  market: "GB",
  language: "en-GB",
  task_type: "product",
  collection_mode: "formal",
  limits: {
    max_urls: null,
    max_products: null,
    max_seconds: null,
    max_attempts: 2,
  },
  limits_source: {
    max_urls: "task",
    max_products: "task",
    max_seconds: "task",
  },
  scope: {
    entry_url: "https://fixture.example/",
    target_entry: "https://fixture.example/",
    max_urls: null,
    max_products: null,
    max_seconds: null,
  },
  warnings: [
    {
      code: "STALE_RULE",
      message: "任务绑定旧规则，站点已有新版本。",
      requires_ack: true,
    },
    {
      code: "FORMAL_UNLIMITED",
      message: "正式采集未设置上限。",
      requires_ack: true,
    },
  ],
  blockers: [],
  can_start: true,
  requires_confirmation: true,
  acknowledge: { stale_rule: true, unlimited_limits: true },
  onboarding: null,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function Harness({
  onStarted,
}: {
  onStarted: (value: WorkbenchStartResponse) => void;
}) {
  const [open, setOpen] = useState(true);
  return (
    <WorkbenchStartDialog
      open={open}
      nodeId="n-1"
      onOpenChange={setOpen}
      onStarted={onStarted}
    />
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("requires acknowledgements before starting a stale, unlimited run", async () => {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/start-preview")) return json(preview);
    if (url.includes("/start") && init?.method === "POST") {
      return json({ created: true, node_id: "n-1", task: { task_id: "web-new" } });
    }
    throw new Error(`unexpected fetch: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  const onStarted = vi.fn();
  renderPage("/", "/", <Harness onStarted={onStarted} />);

  const confirm = await screen.findByRole("button", { name: "开始采集" });
  await waitFor(() => expect(confirm).toBeDisabled());
  expect(screen.getByText(/任务绑定旧规则，站点已有新版本/)).toBeVisible();
  expect(screen.getByText(/正式采集未设置上限/)).toBeVisible();

  fireEvent.click(
    screen.getByRole("checkbox", {
      name: /我确认使用任务绑定的旧规则启动/,
    }),
  );
  fireEvent.click(
    screen.getByRole("checkbox", {
      name: /我确认在正式模式下使用未设置的上限启动/,
    }),
  );
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);

  await waitFor(() => expect(onStarted).toHaveBeenCalledTimes(1));
  const startCall = fetchMock.mock.calls.find(
    ([url, init]) => String(url).includes("/start") && init?.method === "POST",
  );
  expect(startCall).toBeTruthy();
  expect(JSON.parse(String(startCall?.[1]?.body))).toMatchObject({
    acknowledge_stale: true,
    acknowledge_unlimited: true,
  });
});
