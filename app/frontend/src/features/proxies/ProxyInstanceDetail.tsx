import { useMemo, useState } from "react";
import { Copy, RefreshCw, Timer } from "lucide-react";

import type {
  ProxyActionRequest,
  ProxyConnection,
  ProxyGroup,
  ProxyListener,
  ProxyProvider,
  ProxySnapshot,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { ListTable } from "../../components/ui/ListTable";
import { MetricStrip } from "../../components/ui/MetricStrip";
import { Select } from "../../components/ui/Input";
import { Tabs } from "../../components/ui/Tabs";
import {
  countryLabel,
  formatCount,
  formatRate,
  formatSubscriptionExpire,
  formatTimestamp,
  groupTypeLabel,
  instanceStatusLabel,
  instanceStatusTone,
  listenerMappingLabel,
  modeLabel,
  providerFreshnessLabel,
  providerFreshnessTone,
} from "./proxyFormat";
import { ProxyRequestLogs } from "./ProxyRequestLogs";
import { ProxyTrafficChart } from "./ProxyTrafficChart";

const VIEWS = [
  { key: "overview", label: "概览" },
  { key: "groups", label: "分组" },
  { key: "listeners", label: "监听" },
  { key: "connections", label: "连接" },
  { key: "logs", label: "请求日志" },
  { key: "providers", label: "订阅" },
  { key: "panel", label: "面板" },
] as const;

type ViewKey = (typeof VIEWS)[number]["key"];

interface ProxyInstanceDetailProps {
  snapshot: ProxySnapshot;
  view: string;
  readOnly: boolean;
  busy: boolean;
  onViewChange: (view: string) => void;
  onAction: (payload: ProxyActionRequest) => void;
  onCopy: (text: string, label: string) => void;
  onSetMode: (mode: "rule" | "global" | "direct") => void;
  onCloseAll: () => void;
  onRefreshProvider: (provider: ProxyProvider) => void;
}

function viewKey(value: string): ViewKey {
  return (VIEWS.find((item) => item.key === value)?.key ?? "overview") as ViewKey;
}

function GroupSelectCell({
  group,
  disabled,
  onSelect,
}: {
  group: ProxyGroup;
  disabled: boolean;
  onSelect: (node: string) => void;
}) {
  const members = group.members;
  if (group.type !== "Selector" || members.length === 0) {
    return <span className="text-sm text-ink-2">{group.now || "自动"}</span>;
  }
  return (
    <Select
      aria-label={`切换 ${group.name} 节点`}
      className="h-8 min-w-[180px] max-w-[260px] text-xs"
      value={group.now ?? ""}
      disabled={disabled}
      onChange={(event) => {
        if (event.target.value && event.target.value !== group.now) {
          onSelect(event.target.value);
        }
      }}
    >
      {group.now ? null : <option value="">选择节点</option>}
      {members.map((member) => (
        <option key={member.name} value={member.name}>
          {member.name}
          {member.delay ? ` · ${member.delay} ms` : ""}
        </option>
      ))}
    </Select>
  );
}

function GroupHealth({ group }: { group: ProxyGroup }) {
  const failed = group.failed_count;
  const untested = group.untested_count;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <Badge tone={failed ? "warning" : "success"} dot>
        {group.alive_count} 可用
      </Badge>
      {untested ? <Badge tone="neutral">{untested} 未测速</Badge> : null}
      {failed ? <Badge tone="danger">{failed} 失败</Badge> : null}
    </div>
  );
}

function groupColumns(
  readOnly: boolean,
  busy: boolean,
  onSelect: (group: ProxyGroup, node: string) => void,
  onDelay: (group: ProxyGroup) => void,
): DataTableColumn<ProxyGroup>[] {
  return [
    {
      key: "name",
      header: "分组",
      width: 170,
      minWidth: 150,
      sortable: true,
      sortValue: (group) => group.name,
      cell: (group) => (
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-ink">{group.name}</p>
          <p className="mt-0.5 text-[11px] text-ink-3">
            {groupTypeLabel(group.type)}
            {group.strategy ? ` · ${group.strategy}` : ""}
          </p>
        </div>
      ),
    },
    {
      key: "now",
      header: "当前节点",
      width: 230,
      minWidth: 190,
      cell: (group) => (
        <GroupSelectCell
          group={group}
          disabled={readOnly || busy}
          onSelect={(node) => onSelect(group, node)}
        />
      ),
    },
    {
      key: "health",
      header: "节点健康",
      width: 210,
      minWidth: 180,
      hideable: true,
      sortable: true,
      sortValue: (group) => group.alive_count,
      cell: (group) => <GroupHealth group={group} />,
    },
    {
      key: "action",
      header: "操作",
      width: 90,
      resizable: false,
      sticky: "right",
      align: "right",
      cell: (group) => (
        <Button
          variant="ghost"
          size="sm"
          disabled={readOnly || busy}
          onClick={() => onDelay(group)}
        >
          <Timer size={14} aria-hidden="true" />
          测速
        </Button>
      ),
    },
  ];
}

const listenerColumns = (
  onCopy: (text: string, label: string) => void,
): DataTableColumn<ProxyListener>[] => [
  {
    key: "name",
    header: "入口",
    width: 150,
    minWidth: 140,
    sortable: true,
    sortValue: (listener) => listener.name,
    cell: (listener) => (
      <div>
        <p className="font-mono text-xs text-ink">{listener.name}</p>
        <p className="mt-0.5 text-[11px] text-ink-3">{listener.protocol}</p>
      </div>
    ),
  },
  {
    key: "port",
    header: "端口",
    width: 90,
    align: "right",
    sortable: true,
    sortValue: (listener) => listener.port,
    cell: (listener) => <span className="tabular text-sm">{listener.port}</span>,
  },
  {
    key: "country",
    header: "地区",
    width: 90,
    hideable: true,
    sortable: true,
    sortValue: (listener) => listener.country ?? "",
    cell: (listener) => (
      <span className="text-sm text-ink-2">
        {listener.country ? countryLabel(listener.country) : "—"}
      </span>
    ),
  },
  {
    key: "group",
    header: "绑定",
    width: 160,
    minWidth: 150,
    hideable: true,
    sortable: true,
    sortValue: (listener) => listener.bound_group ?? "",
    cell: (listener) => (
      <div>
        <p className="text-sm text-ink-2">{listener.bound_group ?? "—"}</p>
        <p className="mt-0.5 text-[11px] text-ink-3">
          {listenerMappingLabel(listener.mapping)}
        </p>
      </div>
    ),
  },
  {
    key: "active",
    header: "活动连接",
    width: 100,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (listener) => listener.active_connections,
    cell: (listener) => (
      <span className="tabular text-sm">{listener.active_connections}</span>
    ),
  },
  {
    key: "copy",
    header: "代理地址",
    width: 110,
    resizable: false,
    sticky: "right",
    align: "right",
    cell: (listener) => (
      <Button
        variant="ghost"
        size="sm"
        onClick={() =>
          onCopy(`http://127.0.0.1:${listener.port}`, `入口 ${listener.name}`)
        }
      >
        <Copy size={14} aria-hidden="true" />
        复制
      </Button>
    ),
  },
];

function connectionColumns(
  readOnly: boolean,
  busy: boolean,
  onClose: (connection: ProxyConnection) => void,
): DataTableColumn<ProxyConnection>[] {
  return [
    {
      key: "host",
      header: "目标",
      width: 220,
      minWidth: 180,
      sortable: true,
      sortValue: (connection) => connection.host ?? "",
      cell: (connection) => (
        <div className="min-w-0">
          <p className="truncate font-mono text-xs text-ink">
            {connection.host || "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-ink-3">
            {connection.network || "—"} · {connection.rule || "—"}
          </p>
        </div>
      ),
    },
    {
      key: "chains",
      header: "链路",
      width: 200,
      minWidth: 160,
      hideable: true,
      sortable: true,
      sortValue: (connection) => connection.chains.join(" → "),
      cell: (connection) => (
        <span className="text-xs text-ink-2">
          {connection.chains.length ? connection.chains.join(" → ") : "—"}
        </span>
      ),
    },
    {
      key: "traffic",
      header: "下行 / 上行",
      width: 150,
      align: "right",
      hideable: true,
      sortable: true,
      sortValue: (connection) => connection.download,
      cell: (connection) => (
        <span className="tabular text-xs text-ink-2">
          {formatBytes(connection.download)} / {formatBytes(connection.upload)}
        </span>
      ),
    },
    {
      key: "start",
      header: "开始",
      width: 160,
      hideable: true,
      sortable: true,
      sortValue: (connection) => connection.start,
      cell: (connection) => (
        <span className="text-xs text-ink-3">{formatTimestamp(connection.start)}</span>
      ),
    },
    {
      key: "action",
      header: "操作",
      width: 90,
      resizable: false,
      sticky: "right",
      align: "right",
      cell: (connection) => (
        <Button
          variant="ghost"
          size="sm"
          disabled={readOnly || busy}
          onClick={() => onClose(connection)}
        >
          关闭
        </Button>
      ),
    },
  ];
}

function providerColumns(
  readOnly: boolean,
  busy: boolean,
  onRefresh: (provider: ProxyProvider) => void,
): DataTableColumn<ProxyProvider>[] {
  return [
    {
      key: "name",
      header: "订阅",
      width: 180,
      minWidth: 160,
      sortable: true,
      sortValue: (provider) => provider.name,
      cell: (provider) => (
        <div>
          <p className="font-mono text-xs text-ink">{provider.name}</p>
          <p className="mt-0.5 text-[11px] text-ink-3">
            {provider.vehicle_type || provider.type || "—"}
          </p>
        </div>
      ),
    },
    {
      key: "nodes",
      header: "节点",
      width: 80,
      align: "right",
      hideable: true,
      sortable: true,
      sortValue: (provider) => provider.node_count,
      cell: (provider) => (
        <span className="tabular text-sm">{formatNumber(provider.node_count)}</span>
      ),
    },
    {
      key: "freshness",
      header: "状态",
      width: 110,
      hideable: true,
      sortable: true,
      sortValue: (provider) => provider.freshness,
      cell: (provider) => (
        <Badge tone={providerFreshnessTone(provider.freshness)}>
          {providerFreshnessLabel(provider.freshness)}
        </Badge>
      ),
    },
    {
      key: "usage",
      header: "用量",
      width: 190,
      minWidth: 170,
      hideable: true,
      sortable: true,
      sortValue: (provider) =>
        provider.subscription
          ? (provider.subscription.download ?? 0) + (provider.subscription.upload ?? 0)
          : 0,
      cell: (provider) => {
        const subscription = provider.subscription;
        if (!subscription) return <span className="text-sm text-ink-3">—</span>;
        const used = (subscription.download ?? 0) + (subscription.upload ?? 0);
        return (
          <div className="text-xs text-ink-2">
            <p className="tabular">
              {formatBytes(used)} / {formatBytes(subscription.total)}
            </p>
            <p className="mt-0.5 text-[11px] text-ink-3">
              到期 {formatSubscriptionExpire(subscription.expire)}
            </p>
          </div>
        );
      },
    },
    {
      key: "updated",
      header: "更新时间",
      width: 160,
      hideable: true,
      sortable: true,
      sortValue: (provider) => provider.updated_at,
      cell: (provider) => (
        <span className="text-xs text-ink-3">
          {formatTimestamp(provider.updated_at)}
        </span>
      ),
    },
    {
      key: "action",
      header: "操作",
      width: 100,
      resizable: false,
      sticky: "right",
      align: "right",
      cell: (provider) => (
        <Button
          variant="ghost"
          size="sm"
          disabled={readOnly || busy}
          onClick={() => onRefresh(provider)}
        >
          <RefreshCw size={14} aria-hidden="true" />
          刷新
        </Button>
      ),
    },
  ];
}

export function ProxyInstanceDetail({
  snapshot,
  view,
  readOnly,
  busy,
  onViewChange,
  onAction,
  onCopy,
  onSetMode,
  onCloseAll,
  onRefreshProvider,
}: ProxyInstanceDetailProps) {
  const [modeConfirm, setModeConfirm] = useState<"global" | "direct" | null>(null);
  const currentView = viewKey(view);
  // The panel is a workspace dialog in ProxiesPage; keep the detail surface on
  // its previous readable view so closing the dialog lands on overview.
  const bodyView = currentView === "panel" ? "overview" : currentView;
  const errors = Object.values(snapshot.errors ?? {});
  const counts = useMemo(
    () => ({
      groups: snapshot.groups.length,
      listeners: snapshot.listeners.length,
      connections: snapshot.connections.length,
      providers: snapshot.providers.length,
    }),
    [snapshot],
  );

  return (
    <section className="min-w-0 space-y-4 rounded-panel border border-line bg-surface">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-4 sm:px-6 xl:px-4 2xl:px-6">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="truncate text-lg font-semibold text-ink">
              {snapshot.instance.label}
            </h2>
            <Badge tone={instanceStatusTone(snapshot.instance.status)} dot>
              {instanceStatusLabel(snapshot.instance.status)}
            </Badge>
            <span className="font-mono text-xs text-ink-3">
              {snapshot.instance.version || "—"}
            </span>
          </div>
          <p className="mt-1 break-all font-mono text-[11px] text-ink-3">
            {snapshot.instance.controller} · mixed {snapshot.instance.mixed_port ?? "—"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select
            aria-label="切换 mihomo 模式"
            className="h-8 w-[120px] text-xs"
            value={snapshot.config.mode || "rule"}
            disabled={readOnly || busy}
            onChange={(event) => {
              const mode = event.target.value;
              if (mode === "global" || mode === "direct") {
                setModeConfirm(mode);
                return;
              }
              onSetMode("rule");
            }}
          >
            <option value="rule">规则模式</option>
            <option value="global">全局模式</option>
            <option value="direct">直连模式</option>
          </Select>
          <Button
            variant="secondary"
            size="sm"
            disabled={readOnly || busy || snapshot.connections.length === 0}
            onClick={onCloseAll}
          >
            关闭全部连接
          </Button>
        </div>
      </header>

      <div className="space-y-4 px-4 sm:px-6 xl:px-4 2xl:px-6">
        <Tabs
          items={VIEWS}
          value={currentView}
          onChange={onViewChange}
          counts={counts}
          ariaLabel="代理实例视图"
        />
        {errors.length ? (
          <InlineNotice tone="warning" title="部分数据读取失败">
            {errors.join("；")}
          </InlineNotice>
        ) : null}

        {bodyView === "overview" ? (
          <div className="space-y-4 pb-5" role="tabpanel" aria-label="概览">
            <MetricStrip
              label="实例概览"
              items={[
                {
                  label: "活动连接",
                  value: formatCount(snapshot.traffic.active_connections ?? 0),
                  hint: "当前 controller 统计",
                },
                {
                  label: "下载",
                  value: formatRate(snapshot.traffic.download_rate),
                  hint: `累计 ${formatBytes(snapshot.traffic.download_total)}`,
                },
                {
                  label: "上传",
                  value: formatRate(snapshot.traffic.upload_rate),
                  hint: `累计 ${formatBytes(snapshot.traffic.upload_total)}`,
                },
                {
                  label: "监听入口",
                  value: formatCount(snapshot.listeners.length),
                  hint: snapshot.config.allow_lan ? "允许局域网" : "仅本机",
                },
              ]}
            />
            <section className="rounded-panel border border-line bg-surface p-4 sm:p-5">
              <div className="mb-3 flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-ink">流量曲线</h3>
                <span className="text-xs text-ink-3">
                  {snapshot.traffic.sampled_at
                    ? `采样 ${formatTimestamp(snapshot.traffic.sampled_at)}`
                    : "等待采样"}
                </span>
              </div>
              <ProxyTrafficChart history={snapshot.traffic_history} />
            </section>
            <section className="rounded-panel border border-line bg-surface p-4 sm:p-5">
              <h3 className="text-sm font-semibold text-ink">运行配置</h3>
              <dl className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                <div>
                  <dt className="text-xs text-ink-3">模式</dt>
                  <dd className="mt-0.5 text-ink">{modeLabel(snapshot.config.mode)}</dd>
                </div>
                <div>
                  <dt className="text-xs text-ink-3">TUN</dt>
                  <dd className="mt-0.5 text-ink">
                    {snapshot.config.tun_enabled ? "已启用" : "关闭"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-ink-3">局域网</dt>
                  <dd className="mt-0.5 text-ink">
                    {snapshot.config.allow_lan ? "允许" : "仅本机"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-ink-3">采集时间</dt>
                  <dd className="mt-0.5 text-ink">
                    {formatTimestamp(snapshot.collected_at)}
                  </dd>
                </div>
              </dl>
            </section>
          </div>
        ) : null}

        {bodyView === "groups" ? (
          <div className="pb-5" role="tabpanel" aria-label="分组">
            <ListTable
              tableKey="proxy-groups"
              caption="代理分组"
              rows={snapshot.groups}
              rowKey={(group) => group.name}
              columns={groupColumns(
                readOnly,
                busy,
                (group, node) =>
                  onAction({ action: "select", group: group.name, target: node }),
                (group) => onAction({ action: "delay", target: group.name }),
              )}
              status={`${snapshot.groups.length} 个分组`}
              empty="当前实例没有代理分组"
              mobileCards
              cardTitleKey="name"
            />
          </div>
        ) : null}

        {bodyView === "listeners" ? (
          <div className="pb-5" role="tabpanel" aria-label="监听">
            <ListTable
              tableKey="proxy-listeners"
              caption="代理监听入口"
              rows={snapshot.listeners}
              rowKey={(listener) => listener.name}
              columns={listenerColumns(onCopy)}
              status={`${snapshot.listeners.length} 个入口`}
              empty="当前实例没有 listeners；请使用 mixed 端口"
              mobileCards
              cardTitleKey="name"
            />
          </div>
        ) : null}

        {bodyView === "connections" ? (
          <div className="space-y-3 pb-5" role="tabpanel" aria-label="连接">
            <ListTable
              tableKey="proxy-connections"
              caption="活动连接"
              rows={snapshot.connections}
              rowKey={(connection) => connection.id}
              columns={connectionColumns(readOnly, busy, (connection) =>
                onAction({ action: "close_connection", connection_id: connection.id }),
              )}
              status={`${snapshot.connections.length} 条活动连接 · 默认按下载量排序`}
              empty="当前没有活动连接"
              mobileCards
              cardTitleKey="host"
            />
          </div>
        ) : null}

        {bodyView === "logs" ? (
          <ProxyRequestLogs
            key={snapshot.instance.id}
            instanceId={snapshot.instance.id}
          />
        ) : null}

        {bodyView === "providers" ? (
          <div className="pb-5" role="tabpanel" aria-label="订阅">
            <ListTable
              tableKey="proxy-providers"
              caption="代理订阅"
              rows={snapshot.providers}
              rowKey={(provider) => provider.name}
              columns={providerColumns(readOnly, busy, onRefreshProvider)}
              status={`${snapshot.providers.length} 个订阅`}
              empty="当前实例没有订阅 provider"
              mobileCards
              cardTitleKey="name"
            />
          </div>
        ) : null}
      </div>

      <ConfirmActionDialog
        open={modeConfirm !== null}
        title={`切换到${modeConfirm ? modeLabel(modeConfirm) : ""}模式？`}
        description="全局或直连模式会影响所有使用该实例的请求和正在运行的任务。"
        consequence="确认后立即生效；需要恢复时请切回规则模式。"
        confirmLabel="确认切换"
        tone="danger"
        busy={busy}
        onOpenChange={(open) => {
          if (!open) setModeConfirm(null);
        }}
        onConfirm={() => {
          if (modeConfirm) onSetMode(modeConfirm);
          setModeConfirm(null);
        }}
      />
    </section>
  );
}

export { VIEWS as PROXY_VIEWS };
export type { ViewKey as ProxyViewKey };
