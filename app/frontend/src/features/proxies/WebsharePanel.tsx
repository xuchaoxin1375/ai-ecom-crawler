import { useMemo, useState } from "react";
import { RefreshCw, Save, Trash2, Wifi } from "lucide-react";

import type {
  ProxyManualInstanceInput,
  ProxySettingsView,
  ProxyWebshareGroup,
  ProxyWebshareNodeTest,
  ProxyWebshareProxy,
  ProxyWebshareSettingsUpdate,
  ProxyWebshareView,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/EmptyState";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Input } from "../../components/ui/Input";
import { ListTable } from "../../components/ui/ListTable";
import { LoadingState } from "../../components/ui/LoadingState";
import { MetricStrip } from "../../components/ui/MetricStrip";
import { Switch } from "../../components/ui/Switch";
import {
  countryLabel,
  formatPercent,
  formatTimestamp,
  planStatusLabel,
  webshareStatusLabel,
  webshareStatusTone,
} from "./proxyFormat";

interface WebsharePanelProps {
  view: ProxyWebshareView | undefined;
  settings: ProxySettingsView | undefined;
  selectedGroup: string;
  readOnly: boolean;
  busy: boolean;
  loading: boolean;
  onGroupChange: (group: string) => void;
  onRefresh: () => void;
  onSaveSettings: (payload: ProxyWebshareSettingsUpdate) => void;
  onTest: () => void;
  onUpdateManual: (instances: ProxyManualInstanceInput[]) => void;
  testingNodeId: string | null;
  nodeTests: Record<string, ProxyWebshareNodeTest>;
  onTestNode: (proxyId: string) => void;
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

function groupChips(
  groups: ProxyWebshareGroup[],
  selected: string,
  onSelect: (group: string) => void,
) {
  return (
    <div
      className="flex gap-1.5 overflow-x-auto pb-1"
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
  testingNodeId,
  nodeTests,
  onTestNode,
}: {
  readOnly: boolean;
  testingNodeId: string | null;
  nodeTests: Record<string, ProxyWebshareNodeTest>;
  onTestNode: (proxyId: string) => void;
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
      cell: (proxy) => <span className="text-xs text-ink-2">{proxy.city || "—"}</span>,
    },
    {
      key: "asn",
      header: "ASN",
      width: 150,
      hideable: true,
      sortable: true,
      sortValue: (proxy) => proxy.asn || "",
      cell: (proxy) => (
        <span className="text-xs text-ink-2">
          {proxy.asn || "—"}
          {proxy.asn_number ? ` (${proxy.asn_number})` : ""}
        </span>
      ),
    },
    {
      key: "valid",
      header: "有效性",
      width: 90,
      hideable: true,
      sortable: true,
      sortValue: (proxy) => (proxy.valid ? 1 : 0),
      cell: (proxy) => (
        <Badge tone={proxy.valid ? "success" : "danger"} dot>
          {proxy.valid ? "有效" : "失效"}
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
        <span className="text-xs text-ink-3">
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
              <Badge tone={test.ok ? "success" : "danger"} dot>
                {test.ok ? `${test.latency_ms} ms` : "不可用"}
              </Badge>
            ) : null}
            <Button
              variant="ghost"
              size="sm"
              disabled={readOnly || testing}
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
  settings: ProxySettingsView | undefined;
  readOnly: boolean;
  busy: boolean;
  onSaveSettings: (payload: ProxyWebshareSettingsUpdate) => void;
  onTest: () => void;
  onUpdateManual: (instances: ProxyManualInstanceInput[]) => void;
}) {
  const webshare = settings?.webshare;
  const [open, setOpen] = useState(!webshare?.configured);
  const [clearOpen, setClearOpen] = useState(false);
  const [apiKey, setApiKey] = useState("");
  const [downloadUrl, setDownloadUrl] = useState("");
  const [outboundProxy, setOutboundProxy] = useState("");
  const [refreshDraft, setRefreshDraft] = useState<string | null>(null);
  const [enabledDraft, setEnabledDraft] = useState<boolean | null>(null);
  const [draft, setDraft] = useState<ProxyManualInstanceInput>({
    label: "",
    controller: "",
    config_path: "",
    secret: "",
  });

  const refreshInterval = refreshDraft ?? String(webshare?.refresh_interval ?? 900);
  const enabled = enabledDraft ?? webshare?.enabled ?? true;
  const manual = settings?.instances ?? [];

  function save() {
    const payload: ProxyWebshareSettingsUpdate = {
      refresh_interval: Number(refreshInterval) || 900,
      enabled,
    };
    if (apiKey.trim()) payload.api_key = apiKey.trim();
    if (downloadUrl.trim()) payload.download_url = downloadUrl.trim();
    if (outboundProxy.trim()) payload.outbound_proxy = outboundProxy.trim();
    onSaveSettings(payload);
    setApiKey("");
  }

  function addManual() {
    if (!draft.controller.trim()) return;
    const existing = manual.map((item) => ({
      label: item.label,
      controller: item.controller,
      config_path: item.config_path,
      secret: "",
    }));
    onUpdateManual([...existing, draft]);
    setDraft({ label: "", controller: "", config_path: "", secret: "" });
  }

  function removeManual(controller: string) {
    onUpdateManual(
      manual
        .filter((item) => item.controller !== controller)
        .map((item) => ({
          label: item.label,
          controller: item.controller,
          config_path: item.config_path,
          secret: "",
        })),
    );
  }

  return (
    <details
      className="rounded-panel border border-line bg-surface"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer list-none px-4 py-3 text-sm font-semibold text-ink sm:px-6">
        Webshare 与手动实例配置
      </summary>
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
            className="space-y-1.5 text-sm"
            htmlFor="proxy-webshare-outbound-proxy"
          >
            <span className="font-medium text-ink">出站代理（可选）</span>
            <Input
              id="proxy-webshare-outbound-proxy"
              placeholder={
                webshare?.outbound_proxy_masked
                  ? `已配置 ${webshare.outbound_proxy_masked}`
                  : "http://127.0.0.1:7897"
              }
              value={outboundProxy}
              disabled={readOnly || busy}
              onChange={(event) => setOutboundProxy(event.target.value)}
            />
            <span className="text-xs text-ink-3">只用于访问 proxy.webshare.io</span>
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
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <Switch
            checked={enabled}
            disabled={readOnly || busy}
            label="启用 Webshare 监控"
            onChange={setEnabledDraft}
          />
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
    </details>
  );
}

export function WebsharePanel({
  view,
  settings,
  selectedGroup,
  readOnly,
  busy,
  loading,
  onGroupChange,
  onRefresh,
  onSaveSettings,
  onTest,
  onUpdateManual,
  testingNodeId,
  nodeTests,
  onTestNode,
}: WebsharePanelProps) {
  const pool = view?.pool;
  const groups = pool?.groups ?? [];
  const selected = groups.find((group) => group.key === selectedGroup) ?? groups[0];
  const proxies = useMemo(
    () => filterProxies(pool?.proxies ?? [], selected),
    [pool?.proxies, selected],
  );
  const groupKey = selected?.key ?? "all";
  const [page, setPage] = useState({ key: groupKey, count: 20 });
  const visibleCount = page.key === groupKey ? page.count : 20;
  const visibleProxies = proxies.slice(0, visibleCount);
  const stats = pool?.stats;
  const plan = pool?.plan;

  return (
    <section className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-ink">Webshare 账号与池</h2>
          <p className="mt-1 text-sm text-ink-2">
            节点列表默认复用缓存，套餐和流量按刷新间隔更新；需要新节点时手动“重新拉取节点”。
            API key 只保存在服务端私有配置或环境变量。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {pool ? (
            <Badge tone={webshareStatusTone(pool.status)} dot>
              {webshareStatusLabel(pool.status)}
            </Badge>
          ) : null}
          {view?.error ? <Badge tone="danger">{view.error.code}</Badge> : null}
          <Button
            variant="secondary"
            size="sm"
            disabled={readOnly || busy || !view?.configured}
            onClick={onRefresh}
          >
            <RefreshCw size={14} aria-hidden="true" />
            重新拉取节点
          </Button>
        </div>
      </header>

      {readOnly ? (
        <InlineNotice tone="info" title="只读预览">
          Webshare 设置、刷新和手动实例编辑已隐藏。
        </InlineNotice>
      ) : null}

      {view?.error ? (
        <InlineNotice tone="danger" title="Webshare 请求失败">
          {view.error.message}
        </InlineNotice>
      ) : null}

      {settings ? (
        <SettingsForm
          settings={settings}
          readOnly={readOnly}
          busy={busy}
          onSaveSettings={onSaveSettings}
          onTest={onTest}
          onUpdateManual={onUpdateManual}
        />
      ) : null}

      {loading ? (
        <div className="space-y-3">
          <LoadingState
            label="正在加载 Webshare 池"
            description="读取账号套餐、带宽、国家分组和代理成员"
          />
          <div className="h-40 animate-pulse rounded-panel border border-line bg-surface-muted" />
        </div>
      ) : !view ? (
        <InlineNotice tone="warning" title="Webshare 状态不可用">
          暂时无法读取 Webshare 状态，请稍后刷新或检查服务日志。
        </InlineNotice>
      ) : !view.configured ? (
        <EmptyState
          title="尚未配置 Webshare"
          description="填入 Webshare API key 后，可以查看套餐、带宽、请求统计和按国家分组的代理池。也支持只填名单下载 URL 的降级模式。"
        />
      ) : null}

      {pool ? (
        <>
          <MetricStrip
            label="Webshare 概览"
            items={[
              {
                label: "代理",
                value: `${formatNumber(pool.valid)} / ${formatNumber(pool.total)}`,
                hint: `有效 / 总数 · ${pool.source === "download" ? "名单模式" : "API 模式"}`,
              },
              {
                label: "套餐",
                value: planStatusLabel(plan?.status),
                hint: plan?.bandwidth_limit_gb
                  ? `${formatNumber(plan.bandwidth_limit_gb)} GB · ${plan.proxy_type ?? "—"}`
                  : "未读取到套餐",
              },
              {
                label: "已用带宽",
                value: formatBytes(stats?.bandwidth_total),
                hint: stats?.bandwidth_limit_bytes
                  ? `限额 ${formatBytes(stats.bandwidth_limit_bytes)} · ${formatPercent(stats.used_ratio)}`
                  : "账号级汇总",
              },
              {
                label: "请求",
                value: stats ? formatNumber(stats.requests_total) : "—",
                hint: stats
                  ? `失败 ${formatNumber(stats.requests_failed)}`
                  : "账号级汇总",
              },
            ]}
          />
          {stats?.bandwidth_warning ? (
            <InlineNotice tone="warning" title="带宽接近上限">
              账号已使用 {formatPercent(stats.used_ratio)} 的套餐带宽。达到上限时
              Webshare 可能返回 402。
            </InlineNotice>
          ) : null}
          <div className="space-y-3 rounded-panel border border-line bg-surface p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-ink">国家/地区分组</h3>
              <span className="text-xs text-ink-3">
                拉取 {formatTimestamp(pool.fetched_at)} ·{" "}
                {pool.list_status.is_proxy_used ? "账号已有使用记录" : "账号未使用"}
              </span>
            </div>
            {groupChips(groups, selected?.key ?? "all", onGroupChange)}
            {selected ? (
              <div className="grid gap-3 text-sm sm:grid-cols-3">
                <div>
                  <p className="text-xs text-ink-3">分组</p>
                  <p className="mt-0.5 text-ink">
                    {selected.label} · {selected.valid} / {selected.total} 有效
                  </p>
                </div>
                <div>
                  <p className="text-xs text-ink-3">最后验证</p>
                  <p className="mt-0.5 text-ink">
                    {formatTimestamp(selected.last_verification)}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-ink-3">城市 / ASN</p>
                  <p className="mt-0.5 text-ink">
                    {Object.keys(selected.cities).length} 城市 · {selected.asn_count}{" "}
                    ASN
                  </p>
                </div>
              </div>
            ) : null}
            <ListTable
              tableKey="proxy-webshare"
              caption="Webshare 代理列表"
              rows={visibleProxies}
              rowKey={(proxy) => proxy.id || `${proxy.address}:${proxy.port}`}
              columns={proxyColumns({
                readOnly,
                testingNodeId,
                nodeTests,
                onTestNode,
              })}
              status={`显示 ${Math.min(visibleCount, proxies.length)} / ${proxies.length}`}
              toolbarEnd={
                visibleCount < proxies.length ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setPage({ key: groupKey, count: visibleCount + 20 })}
                  >
                    显示更多
                  </Button>
                ) : null
              }
              empty="当前分组没有代理"
              mobileCards
              cardTitleKey="address"
            />
          </div>
          <p className="text-xs text-ink-3">
            账号统计来自 Webshare
            账号级汇总，不按单个套餐区分；代理地址已掩码，账号口令不会返回前端。
          </p>
        </>
      ) : null}
    </section>
  );
}
