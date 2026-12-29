import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type {
  CollectionPolicy,
  SystemAccess,
  SystemInfo,
  SystemMetrics,
  SystemTokenResponse,
} from "../lib/api";
import { AccessSettingsPage } from "../features/settings/AccessSettingsPage";
import { CollectionSettingsPage } from "../features/settings/CollectionSettingsPage";
import { DataSettingsPage } from "../features/settings/DataSettingsPage";
import { DisplaySettingsPage } from "../features/settings/DisplaySettingsPage";
import { RuntimeSettingsPage } from "../features/settings/RuntimeSettingsPage";
import { SettingsLayout } from "../features/settings/SettingsLayout";
import { SettingsOverviewPage } from "../features/settings/SettingsOverviewPage";

export function systemInfo(
  overrides: Partial<SystemInfo> = {},
  access: Partial<SystemAccess> = {},
): SystemInfo {
  return {
    status: "ok",
    version: "0.1.0",
    started_at: "2026-11-25T00:00:00Z",
    uptime_seconds: 3720,
    server: {
      host: "0.0.0.0",
      port: 8765,
      lan_capable: true,
      lan_enabled: true,
      auth_required: true,
      token_configured: true,
      token_updated_at: "2026-11-25T00:00:00Z",
      dev_no_auth_setting: false,
      dev_no_auth_active: false,
      dev_no_auth_forced: false,
      session_ttl_seconds: 30 * 24 * 60 * 60,
      allowed_hosts: ["192.168.1.20"],
      urls: ["http://192.168.1.20:8765/"],
      ...access,
    },
    runtime: {
      worker: "managed",
      max_tasks: 1,
      max_browser_tasks: 1,
      per_domain_rps: 1,
      collection_slots: { next_start: 1, source: "default" },
      max_builds: null,
      build_slots: null,
      read_only: false,
      builds_available: true,
      builds_disabled: false,
      rules_configured: true,
      python: "3.13.5",
      platform: "Windows-11-10.0.26100-SP0",
      threads: 12,
    },
    work: {
      tasks_total: 10,
      tasks_active: 2,
      tasks_queued: 1,
      tasks_paused: 0,
      tasks_by_state: { FINISHED: 7, RUNNING: 2, QUEUED: 1 },
      builds_active: 1,
      builds_queued: 0,
    },
    resources: {
      available: true,
      cpu_percent: 18.4,
      cpu_count: 8,
      cpu_window_ms: 15_000,
      memory_used_bytes: 8 * 1024 * 1024 * 1024,
      memory_total_bytes: 16 * 1024 * 1024 * 1024,
      memory_percent: 50,
      process_rss_bytes: 256 * 1024 * 1024,
      sampled_at: "2026-11-25T00:01:00Z",
    },
    storage: {
      db_bytes: 12 * 1024 * 1024,
      disk_total_bytes: 500 * 1024 * 1024 * 1024,
      disk_used_bytes: 200 * 1024 * 1024 * 1024,
      disk_free_bytes: 300 * 1024 * 1024 * 1024,
      disk_path: "C:\\",
    },
    paths: {
      db: "~/data/tasks.db",
      out_root: "~/data/out",
      rules_dir: "~/data/rules",
      log_dir: "~/data/logs",
    },
    logs: {
      dir: "~/data/logs",
      app: "~/data/logs/app.log",
      access: "~/data/logs/access.log",
      startup: "~/data/logs/startup.ndjson",
      file_logging: true,
    },
    ...overrides,
  };
}

export function systemMetrics(info: SystemInfo): SystemMetrics {
  return {
    status: "ok",
    started_at: info.started_at,
    uptime_seconds: info.uptime_seconds,
    resources: info.resources,
    storage: info.storage,
    history: {
      window_seconds: 300,
      sample_interval_seconds: 5,
      disk_sample_interval_seconds: 30,
      points: [
        {
          sampled_at: "2026-11-25T00:59:55Z",
          cpu_percent: 12.5,
          memory_percent: 48.2,
          disk_percent: 40,
        },
        {
          sampled_at: "2026-11-25T01:01:00Z",
          cpu_percent: 18.4,
          memory_percent: 50,
          disk_percent: 40,
        },
      ],
    },
  };
}

export function stubFetch(
  initial: SystemInfo,
  handlers: {
    onAccess?: (body: { lan_enabled: boolean }) => SystemAccess;
    onDevNoAuth?: (body: { enabled: boolean }) => SystemAccess;
    onToken?: (body: { token?: string } | undefined) => SystemTokenResponse;
  } = {},
) {
  let current = initial;
  let previewThumbnailsEnabled = true;
  let previewRealtimeLimit = 5;
  let previewRealtimeBatchSize = 50;
  let previewSourceLinkMode: "window" | "tab" = "tab";
  let buildTraceReasoningLimit = 12000;
  let buildTraceReasoningTotal = 100000;
  let manualCollectorEnabled = false;
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/system/diagnostics") {
      // Use a string body: Node 22's undici rejects jsdom's Blob as a Response
      // body ("object.stream is not a function"), while Node 24 accepts it.
      return new Response("zip", {
        status: 200,
        headers: {
          "Content-Type": "application/zip",
          "Content-Disposition":
            'attachment; filename="ai-ecom-crawler-diagnostics-test.zip"',
        },
      });
    }
    if (path === "/api/system" && (!init?.method || init.method === "GET")) {
      return Response.json(current);
    }
    if (path === "/api/system/metrics" && (!init?.method || init.method === "GET")) {
      return Response.json(systemMetrics(current));
    }
    if (path === "/api/system/preview-settings") {
      if (init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as {
          thumbnails_enabled: boolean;
          realtime_limit: number;
          realtime_batch_size: number;
          source_link_mode: "window" | "tab";
        };
        previewThumbnailsEnabled = body.thumbnails_enabled;
        previewRealtimeLimit = body.realtime_limit;
        previewRealtimeBatchSize = body.realtime_batch_size;
        previewSourceLinkMode = body.source_link_mode ?? "tab";
      }
      return Response.json({
        thumbnails_enabled: previewThumbnailsEnabled,
        realtime_limit: previewRealtimeLimit,
        realtime_batch_size: previewRealtimeBatchSize,
        source_link_mode: previewSourceLinkMode,
      });
    }
    if (path === "/api/system/build-trace-settings") {
      if (init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as {
          reasoning_limit: number;
          reasoning_total_limit: number;
        };
        buildTraceReasoningLimit = body.reasoning_limit;
        buildTraceReasoningTotal = body.reasoning_total_limit;
      }
      return Response.json({
        reasoning_limit: buildTraceReasoningLimit,
        reasoning_total_limit: buildTraceReasoningTotal,
      });
    }
    if (path === "/api/system/collection-slots" && init?.method === "PUT") {
      const { max_tasks } = JSON.parse(String(init.body)) as {
        max_tasks: number | null;
      };
      const collection_slots = {
        next_start: max_tasks ?? 1,
        source: max_tasks === null ? ("default" as const) : ("settings" as const),
      };
      current = { ...current, runtime: { ...current.runtime, collection_slots } };
      return Response.json(collection_slots);
    }
    if (path === "/api/system/build-slots" && init?.method === "PUT") {
      const { max_tasks } = JSON.parse(String(init.body)) as { max_tasks: number };
      const build_slots = { next_start: max_tasks, source: "settings" as const };
      current = { ...current, runtime: { ...current.runtime, build_slots } };
      return Response.json(build_slots);
    }
    if (path === "/api/system/access" && init?.method === "PUT") {
      const body = JSON.parse(String(init.body)) as { lan_enabled: boolean };
      const access = handlers.onAccess
        ? handlers.onAccess(body)
        : { ...current.server, lan_enabled: body.lan_enabled };
      current = { ...current, server: access };
      return Response.json({ access });
    }
    if (path === "/api/system/access/dev-no-auth" && init?.method === "PUT") {
      const body = JSON.parse(String(init.body)) as { enabled: boolean };
      const access = handlers.onDevNoAuth
        ? handlers.onDevNoAuth(body)
        : {
            ...current.server,
            dev_no_auth_setting: body.enabled,
            dev_no_auth_active: body.enabled,
          };
      current = { ...current, server: access };
      return Response.json({ access });
    }
    if (path === "/api/system/access/token" && init?.method === "POST") {
      const body = init.body
        ? (JSON.parse(String(init.body)) as { token?: string })
        : undefined;
      const defaultAccess = {
        ...current.server,
        token_configured: true,
        auth_required: true,
        token_updated_at: "2026-11-25T01:00:00Z",
      };
      const result = handlers.onToken
        ? handlers.onToken(body)
        : body?.token
          ? {
              token: null,
              generated: false,
              access: defaultAccess,
            }
          : {
              token: "new-token-0123456789",
              generated: true,
              access: defaultAccess,
            };
      current = { ...current, server: result.access };
      return Response.json(result);
    }
    if (path === "/api/system/image-proxy") {
      if (init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as {
          mode: "auto" | "specified" | "direct";
          proxy: string | null;
        };
        return Response.json({
          ...body,
          proxy: body.mode === "direct" ? null : body.proxy,
          service_proxy_configured: false,
        });
      }
      return Response.json({
        mode: "auto",
        proxy: null,
        service_proxy_configured: false,
      });
    }
    if (path === "/api/system/manual-settings") {
      if (init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as {
          manual_collector_enabled: boolean;
        };
        manualCollectorEnabled = Boolean(body.manual_collector_enabled);
      }
      return Response.json({ enabled: manualCollectorEnabled });
    }
    if (path === "/api/system/collection-policy" && init?.method === "PUT") {
      const body = JSON.parse(String(init.body)) as CollectionPolicy;
      const policy = {
        formal_unlimited: body.formal_unlimited,
        formal_max_products: body.formal_max_products,
        formal_max_seconds: body.formal_max_seconds,
        default_per_domain_rps: body.default_per_domain_rps,
        default_concurrency: body.default_concurrency,
      };
      return Response.json({
        policy,
        formal_limits: {
          max_urls: null,
          max_products: policy.formal_unlimited ? null : policy.formal_max_products,
          max_seconds: policy.formal_unlimited ? null : policy.formal_max_seconds,
        },
        default_rate: {
          ...(policy.default_per_domain_rps === null
            ? {}
            : { per_domain_rps: policy.default_per_domain_rps }),
          ...(policy.default_concurrency === null
            ? {}
            : { concurrency: policy.default_concurrency }),
        },
        site_policies: [],
      });
    }
    if (
      path === "/api/system/collection-policy" &&
      (!init?.method || init.method === "GET")
    ) {
      return Response.json({
        policy: {
          formal_unlimited: true,
          formal_max_products: 10000,
          formal_max_seconds: 3600,
          default_per_domain_rps: null,
          default_concurrency: null,
        },
        formal_limits: {
          max_urls: null,
          max_products: null,
          max_seconds: null,
        },
        default_rate: {},
        site_policies: [],
      });
    }
    if (path === "/api/trash/summary" && (!init?.method || init.method === "GET")) {
      return Response.json({
        items: 2,
        bytes: 1024 * 1024,
        failed_items: 0,
        failed_bytes: 0,
        next_expires_at: null,
        settings: { retention_days: 7, quota_bytes: 10 * 1024 * 1024 * 1024 },
        quota_exceeded: false,
      });
    }
    if (path === "/api/auth/logout" && init?.method === "POST") {
      return Response.json({ ok: true });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function renderSettings(initialEntry: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path="/settings" element={<SettingsLayout />}>
            <Route index element={<SettingsOverviewPage />} />
            <Route path="access" element={<AccessSettingsPage />} />
            <Route path="runtime" element={<RuntimeSettingsPage />} />
            <Route path="collection" element={<CollectionSettingsPage />} />
            <Route path="display" element={<DisplaySettingsPage />} />
            <Route path="data" element={<DataSettingsPage />} />
          </Route>
          <Route path="/settings/trash" element={<p>回收站页面</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
