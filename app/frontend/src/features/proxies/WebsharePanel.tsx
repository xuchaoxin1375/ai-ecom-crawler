import { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  RefreshCw,
  Save,
  ScrollText,
  ShieldCheck,
  Trash2,
  Wifi,
} from "lucide-react";

import type {
  ProxyManualInstanceInput,
  ProxySettingsView,
  ProxyWebshareGroup,
  ProxyWebshareNodeTest,
  ProxyWebshareProxy,
  ProxyWebshareSettingsUpdate,
  ProxyWebshareUsage,
  ProxyWebshareView,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import { BulkActionBar } from "../../components/ui/BulkActionBar";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InfoHint } from "../../components/ui/InfoHint";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Input, Select, Textarea } from "../../components/ui/Input";
import { ListTable } from "../../components/ui/ListTable";
import { LoadingState } from "../../components/ui/LoadingState";
import { MetricStrip, type MetricItem } from "../../components/ui/MetricStrip";
import { Switch } from "../../components/ui/Switch";
import { sortTableRows, type TableSort } from "../../components/ui/tablePreferences";
import type { TableSelection } from "../../components/ui/tableSelection";
import { useRowSelection } from "../../components/ui/useRowSelection";
import {
  countryLabel,
  formatDate,
  formatPercent,
  formatTimestamp,
  planStatusLabel,
  proxyKey,
  webshareStatusLabel,
  webshareStatusTone,
} from "./proxyFormat";

export const WEBSHARE_PAGE_SIZE_OPTIONS = [10, 20, 50, 100] as const;

const DEFAULT_PAGE_SIZE = 20;

const HEALTH_CHECK_PRESETS = [
  {
    value: "https://cp.cloudflare.com/generate_204",
    label: "Cloudflare 204",
    status: "204",
  },
  {
    value: "https://www.gstatic.com/generate_204",
    label: "Gstatic 204",
    status: "204",
  },
  {
    value: "https://www.msftconnecttest.com/connecttest.txt",
    label: "微软连通性检测 200",
    status: "200",
  },
] as const;

export function parseWebsharePageSize(value: string | null | undefined): number {
  const parsed = Number(value);
  return (WEBSHARE_PAGE_SIZE_OPTIONS as readonly number[]).includes(parsed)
    ? parsed
    : DEFAULT_PAGE_SIZE;
}

export function parseWebsharePage(value: string | null | undefined): number {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 1;
}

interface WebsharePanelProps {
  usage: ProxyWebshareUsage | undefined;
  usageLoading: boolean;
  usageError: string;
  onRetryUsage: () => void;
  view: ProxyWebshareView | undefined;
  settings: ProxySettingsView | undefined;
  settingsOpen: boolean;
  settingsLoading: boolean;
  settingsError: string;
  onSettingsOpenChange: (open: boolean) => void;
  onOpenSettings: () => void;
  onOpenActivity: () => void;
  canViewActivity: boolean;
  onCheckHealth: () => void;
  checkingHealth: boolean;
  onRetrySettings: () => void;
  selectedGroup: string;
  page: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (pageSize: number) => void;
  readOnly: boolean;
  busy: boolean;
  loading: boolean;
  updating: boolean;
  reloadingNodes: boolean;
  loadError: string;
  onRetry: () => void;
  onGroupChange: (group: string) => void;
  onRefresh: () => void;
  onSaveSettings: (payload: ProxyWebshareSettingsUpdate) => void;
  onTest: () => void;
  onUpdateManual: (instances: ProxyManualInstanceInput[]) => void;
  testingNodeId: string | null;
  nodeTests: Record<string, ProxyWebshareNodeTest>;
  onTestNode: (proxyId: string) => void;
  hasTestResults: boolean;
  onOpenTestResults: () => void;
  batchTesting: boolean;
  batchTestMode: "selected" | "page" | null;
  onTestNodes: (proxyIds: string[], mode: "selected" | "page") => void;
}

const COUNTRY_GROUPS = new Set(["US", "GB", "DE", "FR", "IT", "ES"]);

function filterProxies(
  proxies: ProxyWebshareProxy[],
  group: ProxyWebshareGroup | undefined,
): ProxyWebshareProxy[] {
  if (!group || group.key === "all") return proxies;
  if (group.key === "other") {
    return proxies.filter((proxy) => !COUNTRY_GROUPS.has(proxy.country));
  }
  const countries = new Set(group.countries);
  return proxies.filter((proxy) => countries.has(proxy.country));
}

function proxyRowKey(proxy: ProxyWebshareProxy): string {
  return proxyKey(proxy);
}

function groupChips(
  groups: ProxyWebshareGroup[],
  selected: string,
  onSelect: (group: string) => void,
) {
  return (
    <div
      className="flex gap-1.5 overflow-x-auto pb-0.5"
      role="group"
      aria-label="Webshare 国家分组"
    >
      {groups.map((group) => (
        <Button
          key={group.key}
          variant={selected === group.key ? "secondary" : "ghost"}
          size="sm"
          className="shrink-0"
          aria-pressed={selected === group.key}
          onClick={() => onSelect(group.key)}
        >
          {group.label}
          <span className="ml-1.5 text-[11px] text-ink-3">{group.total}</span>
        </Button>
      ))}
    </div>
  );
}

function proxyColumns({
  readOnly,
  hasVerification,
  testingNodeId,
  nodeTests,
  onTestNode,
  batchTesting,
}: {
  readOnly: boolean;
  hasVerification: boolean;
  testingNodeId: string | null;
  nodeTests: Record<string, ProxyWebshareNodeTest>;
  onTestNode: (proxyId: string) => void;
  batchTesting: boolean;
}): DataTableColumn<ProxyWebshareProxy>[] {
  return [
    {
      key: "address",
      header: "代理",
      width: 160,
      minWidth: 150,
      sortable: true,
      sortValue: (proxy) => proxy.address,
      cell: (proxy) => (
        <span className="font-mono text-xs text-ink">
          {proxy.address}:{proxy.port}
        </span>
      ),
    },
    {
      key: "country",
      header: "国家",
      width: 90,
      hideable: true,
      sortable: true,
      sortValue: (proxy) => proxy.country,
      cell: (proxy) => (
        <span className="text-sm text-ink-2">{countryLabel(proxy.country)}</span>
      ),
    },
    {
      key: "city",
      header: "城市",
      width: 120,
      hideable: true,
      sortable: true,
      sortValue: (proxy) => proxy.city || "",
      cell: (proxy) => (
        <span className="block truncate text-xs text-ink-2" title={proxy.city || "—"}>
          {proxy.city || "—"}
        </span>
      ),
    },
    {
      key: "asn",
      header: "ASN",
      width: 170,
      hideable: true,
      sortable: true,
      sortValue: (proxy) => proxy.asn_number ?? proxy.asn ?? "",
      cell: (proxy) => {
        const label = `${proxy.asn || "—"}${proxy.asn_number ? ` (${proxy.asn_number})` : ""}`;
        return (
          <span
            className="block max-w-[220px] truncate text-xs text-ink-2"
            title={label}
          >
            {label}
          </span>
        );
      },
    },
    {
      key: "valid",
      header: "有效性",
      width: 90,
      hideable: true,
      sortable: true,
      sortValue: (proxy) => (proxy.valid ? 1 : 0),
      cell: (proxy) => (
        <Badge
          tone={hasVerification ? (proxy.valid ? "success" : "danger") : "neutral"}
          dot
        >
          {hasVerification ? (proxy.valid ? "有效" : "失效") : "未知"}
        </Badge>
      ),
    },
    {
      key: "verified",
      header: "最后验证",
      width: 160,
      hideable: true,
      sortable: true,
      sortValue: (proxy) => proxy.last_verification,
      cell: (proxy) => (
        <span className="text-xs whitespace-nowrap text-ink-3">
          {formatTimestamp(proxy.last_verification)}
        </span>
      ),
    },
    {
      key: "node_test",
      header: "可用性",
      width: 170,
      resizable: false,
      sticky: "right",
      cell: (proxy) => {
        const test = nodeTests[proxy.id];
        const testing = testingNodeId === proxy.id;
        return (
          <div className="flex flex-wrap items-center gap-1.5">
            {test ? (
              <span title={test.error?.message || undefined}>
                <Badge tone={test.ok ? "success" : "danger"} dot>
                  {test.ok ? `${test.latency_ms} ms` : "不可用"}
                </Badge>
              </span>
            ) : null}
            <Button
              variant="ghost"
              size="sm"
              disabled={readOnly || batchTesting || Boolean(testingNodeId)}
              onClick={() => onTestNode(proxy.id)}
            >
              {testing ? "测试中…" : test ? "复测" : "测试"}
            </Button>
          </div>
        );
      },
    },
  ];
}

function SettingsForm({
  settings,
  readOnly,
  busy,
  onSaveSettings,
  onTest,
  onUpdateManual,
}: {
  settings: ProxySettingsView;
  readOnly: boolean;
  busy: boolean;
  onSaveSettings: (payload: ProxyWebshareSettingsUpdate) => void;
  onTest: () => void;
  onUpdateManual: (instances: ProxyManualInstanceInput[]) => void;
}) {
  const webshare = settings.webshare;
  const [clearOpen, setClearOpen] = useState(false);
  const [apiKey, setApiKey] = useState("");
  const [downloadUrl, setDownloadUrl] = useState("");
  const [outboundDraft, setOutboundDraft] = useState<string | null>(null);
  const [refreshDraft, setRefreshDraft] = useState<string | null>(null);
  const [healthCheckDraft, setHealthCheckDraft] = useState<string | null>(null);
  const [healthUrlDraft, setHealthUrlDraft] = useState<string | null>(null);
  const [healthStatusDraft, setHealthStatusDraft] = useState<string | null>(null);
  const [failureDraft, setFailureDraft] = useState<string | null>(null);
  const [failureTimesDraft, setFailureTimesDraft] = useState<string | null>(null);
  const [blockTrackersDraft, setBlockTrackersDraft] = useState<boolean | null>(null);
  const [enabledDraft, setEnabledDraft] = useState<boolean | null>(null);
  const [draft, setDraft] = useState<ProxyManualInstanceInput>({
    label: "",
    controller: "",
    config_path: "",
    home: "",
    binary_path: "",
    secret: "",
  });

  const refreshInterval = refreshDraft ?? String(webshare?.refresh_interval ?? 900);
  const healthCheckInterval =
    healthCheckDraft ?? String(webshare?.health_check_interval ?? 0);
  const outboundChainText =
    outboundDraft ?? (webshare?.outbound_proxies ?? []).join("\n");
  const healthUrl =
    healthUrlDraft ??
    webshare?.health_check_url ??
    "https://cp.cloudflare.com/generate_204";
  const healthStatus =
    healthStatusDraft ?? String(webshare?.health_expected_status ?? 204);
  const currentThreshold = webshare?.health_failure_threshold ?? -1;
  const failureMode =
    failureDraft ??
    (currentThreshold === -1 ? "off" : currentThreshold === 0 ? "default" : "custom");
  const failureTimes =
    failureTimesDraft ?? (currentThreshold > 0 ? String(currentThreshold) : "5");
  const healthPresetValue = HEALTH_CHECK_PRESETS.some(
    (preset) => preset.value === healthUrl,
  )
    ? healthUrl
    : "custom";
  const blockTrackers = blockTrackersDraft ?? webshare?.block_trackers ?? true;
  const enabled = enabledDraft ?? webshare?.enabled ?? true;
  const manual = settings.instances;

  function save() {
    const payload: ProxyWebshareSettingsUpdate = {
      refresh_interval: Number(refreshInterval) || 900,
      health_check_interval: Number(healthCheckInterval),
      enabled,
    };
    if (apiKey.trim()) payload.api_key = apiKey.trim();
    if (downloadUrl.trim()) payload.download_url = downloadUrl.trim();
    if (webshare) {
      payload.outbound_proxies = outboundChainText
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
      payload.health_check_url = healthUrl.trim();
      payload.health_expected_status = Number(healthStatus) || 204;
      payload.health_failure_threshold =
        failureMode === "off"
          ? -1
          : failureMode === "default"
            ? 0
            : Number(failureTimes) || 5;
      payload.block_trackers = blockTrackers;
    }
    onSaveSettings(payload);
    setApiKey("");
  }

  function addManual() {
    if (!draft.controller.trim()) return;
    const existing = manual.map((item) => ({
      label: item.label,
      controller: item.controller,
      config_path: item.config_path,
      home: item.home ?? "",
      binary_path: item.binary_path ?? "",
      secret: "",
    }));
    onUpdateManual([...existing, draft]);
    setDraft({
      label: "",
      controller: "",
      config_path: "",
      home: "",
      binary_path: "",
      secret: "",
    });
  }

  function removeManual(controller: string) {
    onUpdateManual(
      manual
        .filter((item) => item.controller !== controller)
        .map((item) => ({
          label: item.label,
          controller: item.controller,
          config_path: item.config_path,
          home: item.home ?? "",
          binary_path: item.binary_path ?? "",
          secret: "",
        })),
    );
  }

  return (
    <>
      <div className="space-y-5 border-t border-line px-4 py-5 sm:px-6">
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="space-y-1.5 text-sm" htmlFor="proxy-webshare-api-key">
            <span className="font-medium text-ink">API key</span>
            <Input
              id="proxy-webshare-api-key"
              type="password"
              autoComplete="off"
              placeholder={
                webshare?.api_key_masked
                  ? `已配置 ${webshare.api_key_masked}；输入新值覆盖`
                  : "Webshare API key"
              }
              value={apiKey}
              disabled={readOnly || busy}
              onChange={(event) => setApiKey(event.target.value)}
            />
          </label>
          <label className="space-y-1.5 text-sm" htmlFor="proxy-webshare-download-url">
            <span className="font-medium text-ink">名单下载 URL（可选）</span>
            <Input
              id="proxy-webshare-download-url"
              type="password"
              autoComplete="off"
              placeholder={
                webshare?.download_url_masked
                  ? `已配置 ${webshare.download_url_masked}；输入新值覆盖`
                  : "没有 API key 时用于降级拉取"
              }
              value={downloadUrl}
              disabled={readOnly || busy}
              onChange={(event) => setDownloadUrl(event.target.value)}
            />
          </label>
          <label
            className="space-y-1.5 text-sm sm:col-span-2"
            htmlFor="proxy-webshare-outbound-proxies"
          >
            <span className="font-medium text-ink">出站代理候选（可选，每行一个）</span>
            <Textarea
              id="proxy-webshare-outbound-proxies"
              rows={3}
              placeholder={"http://127.0.0.1:7897\nhttp://127.0.0.1:17400"}
              value={outboundChainText}
              disabled={readOnly || busy}
              onChange={(event) => setOutboundDraft(event.target.value)}
            />
            <span className="text-xs text-ink-3">
              只用于访问 proxy.webshare.io，按顺序优先；探测失败的候选会冷却退避（30–300
              秒），可用的候选优先复用。
              {webshare?.outbound_active_masked
                ? `当前生效：${webshare.outbound_active_masked}`
                : ""}
            </span>
          </label>
          <label
            className="space-y-1.5 text-sm"
            htmlFor="proxy-webshare-refresh-interval"
          >
            <span className="font-medium text-ink">刷新间隔（秒）</span>
            <Input
              id="proxy-webshare-refresh-interval"
              type="number"
              min={60}
              max={86400}
              value={refreshInterval}
              disabled={readOnly || busy}
              onChange={(event) => setRefreshDraft(event.target.value)}
            />
          </label>
          <label
            className="space-y-1.5 text-sm"
            htmlFor="proxy-webshare-health-check-interval"
          >
            <span className="font-medium text-ink">节点健康检查</span>
            <Select
              id="proxy-webshare-health-check-interval"
              value={healthCheckInterval}
              disabled={readOnly || busy}
              onChange={(event) => setHealthCheckDraft(event.target.value)}
            >
              <option value={0}>仅手动检查</option>
              <option value={21600}>每 6 小时</option>
              <option value={43200}>每 12 小时</option>
              <option value={86400}>每 24 小时</option>
            </Select>
            <span className="text-xs text-ink-3">
              保存后需在下方 mihomo 配置卡重新预览并应用；手动检查不受间隔影响。
            </span>
          </label>
          <label className="space-y-1.5 text-sm" htmlFor="proxy-webshare-health-preset">
            <span className="font-medium text-ink">健康检查测试地址预设</span>
            <Select
              id="proxy-webshare-health-preset"
              value={healthPresetValue}
              disabled={readOnly || busy}
              onChange={(event) => {
                const preset = HEALTH_CHECK_PRESETS.find(
                  (item) => item.value === event.target.value,
                );
                if (preset) {
                  setHealthUrlDraft(preset.value);
                  setHealthStatusDraft(preset.status);
                }
              }}
            >
              {HEALTH_CHECK_PRESETS.map((preset) => (
                <option key={preset.value} value={preset.value}>
                  {preset.label}
                </option>
              ))}
              <option value="custom">自定义</option>
            </Select>
            <span className="text-xs text-ink-3">
              Google 域名对本池可能不可达，节点健康以测试地址为准。
            </span>
          </label>
          <label className="space-y-1.5 text-sm" htmlFor="proxy-webshare-health-url">
            <span className="font-medium text-ink">健康检查地址（https）</span>
            <Input
              id="proxy-webshare-health-url"
              value={healthUrl}
              disabled={readOnly || busy}
              onChange={(event) => setHealthUrlDraft(event.target.value)}
            />
          </label>
          <label className="space-y-1.5 text-sm" htmlFor="proxy-webshare-health-status">
            <span className="font-medium text-ink">期望状态</span>
            <Select
              id="proxy-webshare-health-status"
              value={healthStatus}
              disabled={readOnly || busy}
              onChange={(event) => setHealthStatusDraft(event.target.value)}
            >
              <option value={204}>204</option>
              <option value={200}>200</option>
            </Select>
          </label>
          <label
            className="space-y-1.5 text-sm"
            htmlFor="proxy-webshare-failure-threshold"
          >
            <span className="font-medium text-ink">失败强制检查阈值</span>
            <Select
              id="proxy-webshare-failure-threshold"
              value={failureMode}
              disabled={readOnly || busy}
              onChange={(event) => setFailureDraft(event.target.value)}
            >
              <option value="off">关闭（仅手动模式）</option>
              <option value="default">内核默认（5 次）</option>
              <option value="custom">自定义次数</option>
            </Select>
            <span className="text-xs text-ink-3">
              仅手动模式生效；自动间隔模式保持内核默认。
            </span>
          </label>
          {failureMode === "custom" ? (
            <label
              className="space-y-1.5 text-sm"
              htmlFor="proxy-webshare-failure-times"
            >
              <span className="font-medium text-ink">连续失败次数</span>
              <Input
                id="proxy-webshare-failure-times"
                type="number"
                min={1}
                max={1000000}
                value={failureTimes}
                disabled={readOnly || busy}
                onChange={(event) => setFailureTimesDraft(event.target.value)}
              />
            </label>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <Switch
            checked={enabled}
            disabled={readOnly || busy}
            label="启用 Webshare 监控"
            onChange={setEnabledDraft}
          />
          <Switch
            checked={blockTrackers}
            disabled={readOnly || busy}
            label="拦截统计域名"
            onChange={setBlockTrackersDraft}
          />
          <span className="text-xs text-ink-3">
            统计域名在所有入口本地拒绝；保存后需重新预览并应用。
          </span>
          <span className="text-xs text-ink-3">
            来源：
            {webshare?.source === "env"
              ? "环境变量"
              : webshare?.source === "private"
                ? "私有配置"
                : "未配置"}
          </span>
          <div className="ml-auto flex flex-wrap gap-2">
            {webshare?.api_key_masked ? (
              <Button
                variant="ghost"
                disabled={readOnly || busy}
                onClick={() => setClearOpen(true)}
              >
                清除 API key
              </Button>
            ) : null}
            <Button variant="ghost" disabled={readOnly || busy} onClick={onTest}>
              <Wifi size={14} aria-hidden="true" />
              测试连接
            </Button>
            <Button variant="secondary" disabled={readOnly || busy} onClick={save}>
              <Save size={14} aria-hidden="true" />
              保存
            </Button>
          </div>
        </div>

        <div className="space-y-3 border-t border-line pt-4">
          <h4 className="text-sm font-semibold text-ink">手动补充实例</h4>
          <p className="text-xs text-ink-3">
            自动发现不到的 mihomo 实例可以在这里登记；controller 只接受回环地址，secret
            只保存在仓库外私有配置。
          </p>
          {manual.length ? (
            <ul className="space-y-2">
              {manual.map((item) => (
                <li
                  key={item.controller}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-line px-3 py-2"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm text-ink">{item.label}</p>
                    <p className="truncate font-mono text-[11px] text-ink-3">
                      {item.controller}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={item.secret_set ? "success" : "neutral"}>
                      {item.secret_set ? "有 secret" : "无 secret"}
                    </Badge>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={readOnly || busy}
                      onClick={() => removeManual(item.controller)}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                      移除
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-ink-3">还没有手动实例。</p>
          )}
          <div className="grid gap-2 sm:grid-cols-4">
            <Input
              aria-label="手动实例名称"
              placeholder="名称"
              value={draft.label}
              disabled={readOnly || busy}
              onChange={(event) => setDraft({ ...draft, label: event.target.value })}
            />
            <Input
              aria-label="手动实例 controller"
              placeholder="controller，如 127.0.0.1:9090"
              value={draft.controller}
              disabled={readOnly || busy}
              onChange={(event) =>
                setDraft({ ...draft, controller: event.target.value })
              }
            />
            <Input
              aria-label="手动实例配置路径"
              placeholder="配置路径（可选）"
              value={draft.config_path}
              disabled={readOnly || busy}
              onChange={(event) =>
                setDraft({ ...draft, config_path: event.target.value })
              }
            />
            <div className="flex gap-2">
              <Input
                aria-label="手动实例 secret"
                type="password"
                autoComplete="off"
                placeholder="secret（可选）"
                value={draft.secret}
                disabled={readOnly || busy}
                onChange={(event) => setDraft({ ...draft, secret: event.target.value })}
              />
              <Button
                variant="secondary"
                className="shrink-0"
                disabled={readOnly || busy || !draft.controller.trim()}
                onClick={addManual}
              >
                添加
              </Button>
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <Input
              aria-label="手动实例工作目录"
              placeholder="工作目录（可选，默认配置所在目录）"
              value={draft.home ?? ""}
              disabled={readOnly || busy}
              onChange={(event) => setDraft({ ...draft, home: event.target.value })}
            />
            <Input
              aria-label="手动实例 mihomo 路径"
              placeholder="mihomo 可执行文件（可选）"
              value={draft.binary_path ?? ""}
              disabled={readOnly || busy}
              onChange={(event) =>
                setDraft({ ...draft, binary_path: event.target.value })
              }
            />
          </div>
        </div>
      </div>
      <ConfirmActionDialog
        open={clearOpen}
        title="清除 Webshare API key？"
        description="只会清除已保存的 API key，其他 Webshare 设置保留。"
        consequence="账号统计和按国家分组的池将不可用，直到输入新 key；代理池节点本身不会受影响。"
        confirmLabel="清除"
        tone="danger"
        busy={busy}
        onOpenChange={setClearOpen}
        onConfirm={() => {
          onSaveSettings({ api_key: "" });
          setClearOpen(false);
        }}
      />
    </>
  );
}

function bytesOrDash(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : formatBytes(value);
}

export function WebsharePanel({
  usage,
  usageLoading,
  usageError,
  onRetryUsage,
  view,
  settings,
  settingsOpen,
  settingsLoading,
  settingsError,
  onSettingsOpenChange,
  onOpenSettings,
  onOpenActivity,
  canViewActivity,
  onCheckHealth,
  checkingHealth,
  onRetrySettings,
  selectedGroup,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange,
  readOnly,
  busy,
  loading,
  updating,
  reloadingNodes,
  loadError,
  onRetry,
  onGroupChange,
  onRefresh,
  onSaveSettings,
  onTest,
  onUpdateManual,
  testingNodeId,
  nodeTests,
  onTestNode,
  hasTestResults,
  onOpenTestResults,
  batchTesting,
  batchTestMode,
  onTestNodes,
}: WebsharePanelProps) {
  const pool = view?.pool;
  const hasVerification = pool?.source === "api";
  const groups = pool?.groups ?? [];
  const selected = groups.find((group) => group.key === selectedGroup) ?? groups[0];
  const proxies = useMemo(
    () => filterProxies(pool?.proxies ?? [], selected),
    [pool?.proxies, selected],
  );
  const selection = useRowSelection(proxies, proxyRowKey, selected?.key ?? "all");
  const canTestNodes = !readOnly && view?.can_test_nodes !== false;
  const tableSelection: TableSelection<ProxyWebshareProxy> = {
    selection,
    selectAllLabel: "选择当前页全部节点",
    rowLabel: (proxy) => `选择节点 ${proxy.address}:${proxy.port}`,
  };
  const [sort, setSort] = useState<TableSort>(null);
  const [healthConfirmOpen, setHealthConfirmOpen] = useState(false);
  const columns = proxyColumns({
    readOnly: readOnly || view?.can_test_nodes === false,
    hasVerification,
    testingNodeId,
    nodeTests,
    onTestNode,
    batchTesting,
  });
  const sorted = sortTableRows(proxies, columns, sort);
  const size = parseWebsharePageSize(String(pageSize));
  const pageCount = Math.max(1, Math.ceil(sorted.length / size));
  const currentPage = Math.min(Math.max(1, page), pageCount);
  const start = (currentPage - 1) * size;
  const visibleProxies = sorted.slice(start, start + size);
  const visibleSelectedCount = visibleProxies.filter(selection.isSelected).length;
  const countryCount = pool
    ? new Set(pool.proxies.map((proxy) => proxy.country).filter(Boolean)).size
    : 0;
  const cityCount = pool
    ? new Set(pool.proxies.map((proxy) => proxy.city).filter(Boolean)).size
    : 0;
  const asnCount = pool
    ? new Set(
        pool.proxies
          .map((proxy) => proxy.asn_number ?? proxy.asn)
          .filter((value) => value !== null && value !== undefined && value !== ""),
      ).size
    : 0;
  const bandwidth = usage?.bandwidth;
  const usedRatio =
    bandwidth?.used_bytes !== null &&
    bandwidth?.used_bytes !== undefined &&
    bandwidth.limit_bytes !== null &&
    bandwidth.limit_bytes !== undefined &&
    bandwidth.limit_bytes > 0
      ? bandwidth.used_bytes / bandwidth.limit_bytes
      : null;
  const remainingRatio = usedRatio === null ? null : 1 - usedRatio;
  const remainingTone =
    remainingRatio === null
      ? undefined
      : remainingRatio <= 0.03
        ? ("danger" as const)
        : remainingRatio <= 0.1
          ? ("warning" as const)
          : undefined;
  const missingApi =
    !usageError && (usage?.mode === "download" || usage?.mode === "none");
  const planStatus = pool?.plan.status ? planStatusLabel(pool.plan.status) : "";
  const subscription = usage?.subscription ?? pool?.subscription;
  const termLabel =
    subscription?.term === "yearly"
      ? "按年计费"
      : subscription?.term === "monthly"
        ? "按月计费"
        : "";
  const subscriptionText =
    subscription?.start_date && subscription.end_date
      ? `本计费周期 ${formatDate(subscription.start_date)} → ${formatDate(
          subscription.end_date,
        )}${termLabel ? ` · ${termLabel}` : ""}${
          subscription.will_renew ? " · 自动续费" : " · 不自动续费"
        }`
      : "";
  const requests = usage?.requests
    ? {
        total: usage.requests.total,
        successful: usage.requests.successful,
        failed: usage.requests.failed,
        last: usage.requests.last_request_sent_at,
      }
    : pool?.stats
      ? {
          total: pool.stats.requests_total,
          successful: pool.stats.requests_successful,
          failed: pool.stats.requests_failed,
          last: pool.stats.last_request_sent_at,
        }
      : null;
  const requestRate =
    requests && requests.total > 0 ? requests.successful / requests.total : null;
  const lastRequestText = requests?.last
    ? `最近请求 ${formatTimestamp(requests.last)}`
    : "";
  const metrics: MetricItem[] = [
    {
      label: "剩余流量",
      value: bytesOrDash(bandwidth?.remaining_bytes),
      hint:
        bandwidth?.limit_bytes !== null && bandwidth?.limit_bytes !== undefined
          ? `套餐 ${formatBytes(bandwidth.limit_bytes)}`
          : missingApi
            ? "需要 API key"
            : usageLoading
              ? "正在读取账号流量"
              : "暂无流量数据",
      progress: remainingRatio,
      progressLabel: "剩余流量比例",
      tone: remainingTone,
      progressTone: remainingTone ? remainingTone : "success",
    },
    {
      label: "已用流量",
      value: bytesOrDash(bandwidth?.used_bytes),
      hint: usedRatio !== null ? `占套餐 ${formatPercent(usedRatio)}` : "账号级统计",
    },
    {
      label: "套餐限额",
      value: bytesOrDash(bandwidth?.limit_bytes),
      hint: planStatus || "账号级配额",
    },
    {
      label: "请求",
      value: requests ? formatNumber(requests.total) : "—",
      hint: requests
        ? requests.total > 0
          ? `成功率 ${formatPercent(requestRate)} · 失败 ${formatNumber(
              requests.failed,
            )}`
          : "当前计费周期暂无请求"
        : missingApi
          ? "需要 API key"
          : usageLoading
            ? "正在读取请求统计"
            : "账号级统计",
    },
    {
      label: "有效节点",
      value: pool ? `${pool.valid} / ${pool.total}` : "—",
      hint: pool
        ? `${countryCount} 个国家/地区 · ${cityCount} 城市`
        : loading
          ? "正在读取节点名单"
          : view?.configured === false
            ? "尚未配置 Webshare"
            : "等待节点名单",
      progress: pool && pool.total > 0 ? pool.valid / pool.total : null,
      progressLabel: "有效节点比例",
      progressTone: pool && pool.valid === pool.total ? "success" : "warning",
    },
  ];

  function handleSortChange(next: TableSort) {
    setSort(next);
    onPageChange(1);
  }

  return (
    <section
      className={cn("space-y-4", selection.selectedCount > 0 && "pb-28 lg:pb-24")}
      aria-label="Webshare 账号与节点池"
    >
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold text-ink">Webshare 账号与池</h2>
            {pool?.status ? (
              <Badge tone={webshareStatusTone(pool.status)}>
                {webshareStatusLabel(pool.status)}
              </Badge>
            ) : null}
          </div>
          {subscriptionText ? (
            <p className="mt-0.5 text-xs leading-5 text-ink-3">{subscriptionText}</p>
          ) : null}
          {lastRequestText ? (
            <p className="mt-0.5 text-xs leading-5 text-ink-3">{lastRequestText}</p>
          ) : null}
        </div>
        <div className="flex w-full flex-wrap items-center justify-end gap-2 sm:w-auto">
          <p className="hidden text-xs text-ink-3 sm:block">
            {usage?.fetched_at
              ? `流量更新于 ${formatTimestamp(usage.fetched_at)}${
                  usageLoading ? " · 更新中…" : ""
                }`
              : usageLoading
                ? "正在读取流量"
                : "流量未读取"}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1">
              <Button
                variant="secondary"
                size="sm"
                disabled={readOnly || busy || checkingHealth}
                onClick={() => setHealthConfirmOpen(true)}
              >
                <ShieldCheck
                  size={14}
                  className={checkingHealth ? "animate-pulse" : undefined}
                  aria-hidden="true"
                />
                {checkingHealth ? "检查中…" : "检查节点"}
              </Button>
              <InfoHint
                label="检查节点说明"
                className="h-11 w-11 md:h-4 md:w-4"
                content={`检查节点会对当前池的 ${
                  pool?.total ?? "全部"
                } 个节点各发起一次健康检查，约 ${
                  pool?.total ?? 100
                } 次请求、约 5 秒；只更新可用/延迟状态，不改变节点名单，执行前会再次确认。`}
              />
            </div>
            {hasTestResults ? (
              <Button variant="secondary" size="sm" onClick={onOpenTestResults}>
                <ClipboardList size={14} aria-hidden="true" />
                测试结果
              </Button>
            ) : null}
            {canViewActivity ? (
              <Button variant="secondary" size="sm" onClick={onOpenActivity}>
                <ScrollText size={14} aria-hidden="true" />
                最近请求
              </Button>
            ) : null}
          </div>
        </div>
      </header>

      <p className="text-xs leading-5 text-ink-3">
        检查节点 = 全部节点健康检查（约 {pool?.total ?? 100} 次请求，约 5
        秒，需确认）；测试选中/当前页 = 逐节点测出口
        IP（首次测试会先读取节点凭据），结果在弹窗中查看。
      </p>

      <MetricStrip label="Webshare 关键指标" items={metrics} />

      {usageError ? (
        <ErrorNotice
          compact
          title="无法读取 Webshare 流量"
          message={usageError}
          onRetry={onRetryUsage}
        />
      ) : usage?.error ? (
        <ErrorNotice
          compact
          title="无法读取 Webshare 流量"
          message={usage.error.message}
          onRetry={onRetryUsage}
        />
      ) : missingApi ? (
        <InlineNotice tone="info" title="剩余流量需要 Webshare API key">
          <div className="flex flex-wrap items-center gap-2">
            <span>当前只能读取节点名单；填写 API key 后可查看账号级流量。</span>
            {!readOnly ? (
              <Button variant="ghost" size="sm" onClick={onOpenSettings}>
                配置 API key
              </Button>
            ) : null}
          </div>
        </InlineNotice>
      ) : null}

      <section className="overflow-hidden rounded-panel border border-line bg-surface">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3 sm:px-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-ink">节点名单</h3>
              {pool ? (
                <Badge
                  tone={pool.source === "provider" ? "info" : "neutral"}
                  dot={false}
                >
                  {pool.source === "provider" ? "已部署到实例" : "本地缓存"}
                </Badge>
              ) : null}
              {updating ? <span className="text-xs text-ink-3">更新中…</span> : null}
            </div>
            <p className="mt-0.5 text-xs leading-5 text-ink-3">
              {pool ? (
                <>
                  {pool.total} 个节点 · {pool.valid} 有效 · {countryCount} 个国家/地区
                  <span className="mx-1.5" aria-hidden="true">
                    ·
                  </span>
                  {cityCount} 城市 · {asnCount} ASN
                  <span className="mx-1.5" aria-hidden="true">
                    ·
                  </span>
                  名单 {formatTimestamp(pool.fetched_at)} · 地址已掩码
                </>
              ) : loading ? (
                "正在读取节点缓存"
              ) : (
                "等待节点数据"
              )}
            </p>
          </div>
          {view?.configured && !readOnly ? (
            <Button
              variant="secondary"
              size="sm"
              disabled={busy || updating || reloadingNodes}
              onClick={onRefresh}
            >
              <RefreshCw size={14} aria-hidden="true" />
              重新拉取节点
            </Button>
          ) : null}
        </header>

        {groups.length ? (
          <div className="border-b border-line px-4 py-2.5 sm:px-5">
            {groupChips(groups, selected?.key ?? "all", onGroupChange)}
          </div>
        ) : null}

        {reloadingNodes ? (
          <div className="border-b border-line px-4 py-3 sm:px-5">
            <LoadingState
              label="正在重新拉取 Webshare 节点"
              className="border-0 bg-transparent px-0 py-0"
            />
          </div>
        ) : null}

        {loading && !pool ? (
          <div className="px-4 py-5 sm:px-5">
            <LoadingState
              label="正在读取 Webshare 节点缓存"
              className="border-0 bg-transparent px-0 py-0"
            />
          </div>
        ) : null}

        {loadError || view?.error ? (
          <div className="border-b border-line px-4 py-3 sm:px-5">
            <ErrorNotice
              compact
              title="Webshare 请求失败"
              message={loadError || view?.error?.message || ""}
              onRetry={onRetry}
            />
          </div>
        ) : null}

        {!loading && view && !view.configured ? (
          <EmptyState
            title="尚未配置 Webshare"
            description="展开下方「账号与实例设置」，填写 Webshare API key 或名单下载 URL。"
          />
        ) : null}

        {!loading && view?.configured && !pool && !loadError && !view.error ? (
          <EmptyState
            title="暂无本地节点缓存"
            description="使用「重新拉取节点」保存首份名单。"
          />
        ) : null}

        {pool ? (
          <ListTable
            key={`${selected?.key ?? "all"}:${currentPage}:${size}`}
            tableKey="proxy-webshare"
            caption="Webshare 代理列表"
            rows={visibleProxies}
            rowKey={proxyRowKey}
            columns={columns}
            selection={canTestNodes ? tableSelection : undefined}
            manualSorting
            sort={sort}
            onSortChange={handleSortChange}
            status={
              sorted.length
                ? `${selected?.label ?? "全部"} · 第 ${start + 1}–${
                    start + visibleProxies.length
                  } / ${sorted.length} 个`
                : `${selected?.label ?? "全部"} · 0 个节点`
            }
            toolbarEnd={
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={
                      !canTestNodes ||
                      batchTesting ||
                      Boolean(testingNodeId) ||
                      visibleProxies.length === 0
                    }
                    onClick={() => onTestNodes(visibleProxies.map(proxyRowKey), "page")}
                  >
                    <Wifi
                      size={14}
                      className={
                        batchTesting && batchTestMode === "page"
                          ? "animate-pulse"
                          : undefined
                      }
                      aria-hidden="true"
                    />
                    {batchTesting && batchTestMode === "page"
                      ? "测试中…"
                      : `测试当前页（${visibleProxies.length}）`}
                  </Button>
                  <InfoHint
                    label="测试当前页说明"
                    className="h-11 w-11 md:h-4 md:w-4"
                    content="对当前页每个节点请求 api.ipify.org 测出口 IP，每个节点 1 次请求；首次测试会先从 Webshare 读取节点凭据。结果显示在弹窗中。"
                  />
                </div>
                <label className="flex items-center gap-1.5 text-xs text-ink-3">
                  每页
                  <Select
                    aria-label="每页节点数"
                    className="h-10 w-20 lg:h-8"
                    value={size}
                    onChange={(event) => onPageSizeChange(Number(event.target.value))}
                  >
                    {WEBSHARE_PAGE_SIZE_OPTIONS.map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                  </Select>
                  个
                </label>
                <span className="text-xs whitespace-nowrap text-ink-3">
                  第 {currentPage} / {pageCount} 页
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  aria-label="上一页"
                  disabled={currentPage <= 1}
                  onClick={() => onPageChange(currentPage - 1)}
                >
                  <ChevronLeft size={14} aria-hidden="true" />
                  <span className="hidden sm:inline">上一页</span>
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  aria-label="下一页"
                  disabled={currentPage >= pageCount}
                  onClick={() => onPageChange(currentPage + 1)}
                >
                  <span className="hidden sm:inline">下一页</span>
                  <ChevronRight size={14} aria-hidden="true" />
                </Button>
              </div>
            }
            empty="当前分组没有代理"
            mobileCards
            cardTitleKey="address"
            headerTopClassName="top-0"
            scrollerClassName="list-scroll max-h-[clamp(320px,60dvh,560px)] overflow-y-auto lg:max-h-[clamp(320px,calc(100dvh-32rem),560px)]"
          />
        ) : null}
      </section>

      <BulkActionBar
        count={selection.selectedCount}
        noun="个节点"
        hiddenCount={selection.selectedCount - visibleSelectedCount}
        hiddenLabel="个不在当前页"
        busy={batchTesting || Boolean(testingNodeId)}
        busyAction={batchTestMode === "selected" ? "test-selected" : undefined}
        actions={[
          {
            key: "test-selected",
            label:
              batchTesting && batchTestMode === "selected"
                ? "测试中…"
                : `测试选中（${selection.selectedCount}）`,
            icon: <Wifi size={14} aria-hidden="true" />,
            disabled: selection.selectedCount === 0,
            onClick: () =>
              onTestNodes(selection.selectedRows.map(proxyRowKey), "selected"),
          },
        ]}
        onClear={selection.clear}
      />

      <details
        id="webshare-settings"
        className="group/settings rounded-panel border border-line bg-surface"
        open={settingsOpen}
        onToggle={(event) => {
          if (event.target === event.currentTarget)
            onSettingsOpenChange(event.currentTarget.open);
        }}
      >
        <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-semibold text-ink sm:px-6">
          <ChevronDown
            size={16}
            className="shrink-0 -rotate-90 group-open/settings:rotate-0"
            aria-hidden="true"
          />
          账号与实例设置
        </summary>
        {settingsLoading || settingsError ? (
          <div className="px-4 pb-3 sm:px-6">
            {settingsLoading ? (
              <LoadingState
                label="正在读取 Webshare 设置"
                className="border-0 bg-transparent px-0 py-0"
              />
            ) : (
              <ErrorNotice
                compact
                title="无法读取 Webshare 设置"
                message={settingsError}
                onRetry={onRetrySettings}
              />
            )}
          </div>
        ) : null}
        {settings ? (
          <SettingsForm
            settings={settings}
            readOnly={readOnly}
            busy={busy || settingsLoading}
            onSaveSettings={onSaveSettings}
            onTest={onTest}
            onUpdateManual={onUpdateManual}
          />
        ) : null}
      </details>

      <ConfirmActionDialog
        open={healthConfirmOpen}
        title="检查全部 Webshare 节点？"
        description={`将对当前池的 ${pool?.total ?? "全部"} 个节点发起一次健康检查。`}
        consequence={`会按组内节点数产生约 ${
          pool?.total ?? 100
        } 次健康检查请求，通常约 5 秒；只更新可用/延迟状态，不测试出口 IP，也不改变节点名单。`}
        confirmLabel="开始检查"
        busy={checkingHealth}
        onOpenChange={setHealthConfirmOpen}
        onConfirm={() => {
          onCheckHealth();
          setHealthConfirmOpen(false);
        }}
      />
    </section>
  );
}
