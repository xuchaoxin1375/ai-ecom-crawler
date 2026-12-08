import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft,
  LayoutGrid,
  Library,
  Pencil,
  Plus,
  RefreshCw,
  Rows3,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  createSubscriptionAccount,
  deleteSubscriptionAccount,
  getSubscriptionHistory,
  getSubscriptionModels,
  getSubscriptions,
  refreshSubscriptions,
  updateSubscriptionAccount,
  type SubscriptionAccount,
  type SubscriptionModelCheckResponse,
  type SubscriptionModelsResponse,
  type SubscriptionOverview,
  type SubscriptionProvider,
  type SubscriptionProviderID,
  type SubscriptionSnapshot,
  type SubscriptionWindow,
} from "../../lib/api";
import { cn } from "../../lib/cn";
import { formatNumber, formatTime, type Tone } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { BulkActionBar } from "../../components/ui/BulkActionBar";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Input";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { TableViewToggle } from "../../components/ui/TableViewToggle";
import { RowControlButton } from "../../components/ui/RowControlButton";
import { Toast, useToast } from "../../components/ui/Toast";
import { useRowSelection } from "../../components/ui/useRowSelection";
import { type TableSelection } from "../../components/ui/tableSelection";
import { SubscriptionAccountDialog } from "./SubscriptionAccountDialog";
import { SubscriptionModelsDialog } from "./SubscriptionModelsDialog";
import { SubscriptionUsageChart } from "./SubscriptionUsageChart";

const AUTO_REFRESH_KEY = "ecom.subscriptions.autoRefresh";
const VIEW_KEY = "ecom.subscriptions.view";
const AUTO_REFRESH_VALUES = ["manual", "60", "300"] as const;
type AutoRefresh = (typeof AUTO_REFRESH_VALUES)[number];
type SubscriptionView = "cards" | "list";
const VIEW_OPTIONS = [
  {
    value: "cards",
    label: "卡片",
    title: "卡片视图：所有账号按双栏并排",
    icon: <LayoutGrid size={13} aria-hidden="true" />,
  },
  {
    value: "list",
    label: "列表",
    title: "列表视图：按行展示用量并可批量操作",
    icon: <Rows3 size={13} aria-hidden="true" />,
  },
] as const;

const WINDOW_TITLES = {
  five_hour: "5 小时",
  weekly: "本周",
  monthly: "本月",
} as const;

const BAR_CLASSES: Record<Tone, string> = {
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  neutral: "bg-ink-3",
  info: "bg-info",
};

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function readAutoRefresh(): AutoRefresh {
  try {
    const stored = localStorage.getItem(AUTO_REFRESH_KEY);
    return AUTO_REFRESH_VALUES.includes(stored as AutoRefresh)
      ? (stored as AutoRefresh)
      : "manual";
  } catch {
    return "manual";
  }
}

function readView(): SubscriptionView {
  try {
    return localStorage.getItem(VIEW_KEY) === "list" ? "list" : "cards";
  } catch {
    return "cards";
  }
}

function useNow(intervalMs = 30_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs]);
  return now;
}

function formatPercent(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${Math.round(value)}%`;
}

function formatUsd(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return `$${value.toFixed(2)}`;
}

function formatCountdown(value: string | null | undefined, now: number): string {
  if (!value) return "重置时间未知";
  const target = new Date(value).getTime();
  if (Number.isNaN(target)) return value;
  const difference = target - now;
  if (difference <= 0) return "即将重置";
  const totalMinutes = Math.ceil(difference / 60_000);
  const days = Math.floor(totalMinutes / 1_440);
  const hours = Math.floor((totalMinutes % 1_440) / 60);
  const minutes = totalMinutes % 60;
  if (days > 0) return `${days} 天 ${hours} 小时后重置`;
  if (hours > 0) return `${hours} 小时 ${minutes} 分后重置`;
  return `${minutes} 分钟后重置`;
}

function windowTone(window: SubscriptionWindow): Tone {
  if (window.status === "exhausted") return "danger";
  const percent = window.used_percent;
  if (percent == null) return "neutral";
  if (percent >= 90) return "danger";
  if (percent >= 70) return "warning";
  return "success";
}

function windowStatusLabel(window: SubscriptionWindow): string {
  if (window.status === "exhausted") return "已用尽";
  const percent = window.used_percent;
  if (percent == null) return "未知";
  if (percent >= 90) return "接近上限";
  if (percent >= 70) return "偏高";
  return "正常";
}

function providerLabelFor(
  providers: SubscriptionProvider[],
  account: SubscriptionAccount,
): string {
  return (
    providers.find((item) => item.id === account.provider)?.label ?? account.provider
  );
}

function accountStatus(account: SubscriptionAccount): { tone: Tone; label: string } {
  if (account.error) return { tone: "danger", label: "刷新失败" };
  if (!account.snapshot) return { tone: "neutral", label: "未同步" };
  const windows = account.snapshot.windows;
  if (windows.some((window) => window.status === "exhausted")) {
    return { tone: "danger", label: "已用尽" };
  }
  const peak = Math.max(...windows.map((window) => window.used_percent ?? 0));
  if (peak >= 90) return { tone: "danger", label: "接近上限" };
  if (peak >= 70) return { tone: "warning", label: "偏高" };
  return { tone: "success", label: "正常" };
}

function UsageWindowCard({ window, now }: { window: SubscriptionWindow; now: number }) {
  const tone = windowTone(window);
  const percent = window.used_percent;
  const width = percent == null ? 0 : Math.max(0, Math.min(100, percent));

  return (
    <div className="rounded-control border border-line bg-surface-muted px-3 py-2">
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
        <p className="text-xs font-medium text-ink">{window.label}</p>
        <Badge tone={tone} dot={false}>
          {windowStatusLabel(window)}
        </Badge>
      </div>
      <p className="mt-1 text-[22px] leading-7 font-semibold tracking-[-0.02em] text-ink">
        {formatPercent(percent)}
      </p>
      <div
        className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-sunken"
        role="progressbar"
        aria-label={`${window.label}已用比例`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent == null ? 0 : Math.round(percent)}
        aria-valuetext={percent == null ? "未知" : formatPercent(percent)}
      >
        <div
          className={cn("h-full rounded-full transition-[width]", BAR_CLASSES[tone])}
          style={{ width: `${width}%` }}
        />
      </div>
      <p className="mt-1 text-[11px] leading-4 text-ink-3">
        {formatCountdown(window.resets_at, now)}
      </p>
      {window.unit === "credits" && window.used != null && window.limit != null ? (
        <p className="mt-0.5 text-[11px] leading-4 text-ink-3">
          {formatNumber(window.used)} / {formatNumber(window.limit)} credits
        </p>
      ) : window.limit != null ? (
        <p className="mt-0.5 text-[11px] leading-4 text-ink-3">
          {formatUsd(window.used)} / {formatUsd(window.limit)}
        </p>
      ) : null}
    </div>
  );
}

function CreditsSummary({ snapshot }: { snapshot: SubscriptionSnapshot }) {
  const credits = snapshot.credits;
  if (!credits) return null;
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 rounded-control border border-line bg-surface-muted px-3 py-2 text-xs text-ink-2">
      <span>
        剩余额度{" "}
        <span className="font-semibold text-ink">
          {formatNumber(credits.monthly_remaining)} credits
        </span>
        {credits.monthly_granted != null
          ? ` / ${formatNumber(credits.monthly_granted)} credits`
          : ""}
      </span>
      <span>
        额外 credits{" "}
        <span className="font-semibold text-ink">
          {formatNumber(credits.purchased)}
        </span>
      </span>
      {snapshot.billing_period_end ? (
        <span>周期结束 {formatTime(snapshot.billing_period_end)}</span>
      ) : null}
    </div>
  );
}

/** Compact window meter shared by the list view and the card view. */
function WindowMeter({ window, now }: { window: SubscriptionWindow; now: number }) {
  const tone = windowTone(window);
  const percent = window.used_percent;
  const width = percent == null ? 0 : Math.max(0, Math.min(100, percent));
  return (
    <div className="min-w-0">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-ink">{formatPercent(percent)}</span>
      </div>
      <div
        className="mt-1 h-1 overflow-hidden rounded-full bg-surface-sunken"
        role="progressbar"
        aria-label={`${window.label}已用比例`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent == null ? 0 : Math.round(percent)}
        aria-valuetext={percent == null ? "未知" : formatPercent(percent)}
      >
        <div
          className={cn("h-full rounded-full transition-[width]", BAR_CLASSES[tone])}
          style={{ width: `${width}%` }}
        />
      </div>
      <p className="mt-0.5 truncate text-[11px] leading-4 text-ink-3">
        {formatCountdown(window.resets_at, now)}
      </p>
      {window.unit === "credits" && window.used != null && window.limit != null ? (
        <p className="mt-0.5 text-[10px] leading-3 text-ink-3">
          {formatNumber(window.used)} / {formatNumber(window.limit)} credits
        </p>
      ) : null}
    </div>
  );
}

function AccountIconActions({
  account,
  providerLabel,
  disabled,
  busy,
  onRefresh,
  onEdit,
  onDelete,
}: {
  account: SubscriptionAccount;
  providerLabel: string;
  disabled: boolean;
  busy: boolean;
  onRefresh: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  return (
    <div className="flex shrink-0 items-center gap-1">
      <Button
        size="sm"
        variant="ghost"
        className="h-8 w-8 px-0"
        aria-label={`刷新 ${providerLabel} ${account.label}`}
        title="刷新此账号"
        disabled={disabled}
        onClick={onRefresh}
      >
        <RefreshCw
          size={14}
          aria-hidden="true"
          className={busy ? "animate-spin" : undefined}
        />
      </Button>
      <Button
        size="sm"
        variant="ghost"
        className="h-8 w-8 px-0"
        aria-label={`编辑 ${providerLabel} ${account.label}`}
        title="编辑账号"
        disabled={disabled}
        onClick={onEdit}
      >
        <Pencil size={14} aria-hidden="true" />
      </Button>
      <Button
        size="sm"
        variant="ghost"
        className="h-8 w-8 px-0"
        aria-label={`删除 ${providerLabel} ${account.label}`}
        title="删除账号"
        disabled={disabled}
        onClick={onDelete}
      >
        <Trash2 size={14} aria-hidden="true" />
      </Button>
    </div>
  );
}

function AccountCard({
  account,
  providerLabel,
  now,
  refreshing,
  disabled,
  trendOpen,
  onRefresh,
  onEdit,
  onDelete,
  onModels,
  onTrend,
}: {
  account: SubscriptionAccount;
  providerLabel: string;
  now: number;
  refreshing: boolean;
  disabled: boolean;
  trendOpen: boolean;
  onRefresh: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onModels: () => void;
  onTrend: () => void;
}) {
  const titleId = `subscription-account-${account.id}-title`;

  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col rounded-panel border border-line bg-surface"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone="info" dot={false}>
              {providerLabel}
            </Badge>
            {account.snapshot?.plan ? (
              <Badge tone="neutral" dot={false}>
                {account.snapshot.plan.label}
              </Badge>
            ) : null}
          </div>
          <h2
            id={titleId}
            className="mt-1 truncate text-[17px] leading-6 font-semibold text-ink"
            title={account.label}
          >
            {account.label}
          </h2>
          <p className="mt-0.5 text-xs leading-5 text-ink-3">
            key {account.key_hint || "已保存"} · 上次同步{" "}
            {account.snapshot ? formatTime(account.snapshot.captured_at) : "尚未同步"}
          </p>
        </div>
        <div className="ml-auto">
          <AccountIconActions
            account={account}
            providerLabel={providerLabel}
            disabled={disabled || refreshing}
            busy={refreshing}
            onRefresh={onRefresh}
            onEdit={onEdit}
            onDelete={onDelete}
          />
        </div>
      </header>

      <div className="flex flex-1 flex-col gap-3 px-4 py-3">
        {account.error ? (
          <div className="rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5">
            <p className="font-medium text-warning">最近一次刷新失败</p>
            <p className="mt-0.5 text-ink-2">
              {account.error.message}
              {account.error.retry_after != null
                ? `；约 ${Math.ceil(account.error.retry_after)} 秒后重试`
                : ""}
            </p>
          </div>
        ) : null}

        {account.snapshot ? (
          <>
            <div className="grid gap-2 sm:grid-cols-3">
              {account.snapshot.windows.map((window) => (
                <UsageWindowCard key={window.key} window={window} now={now} />
              ))}
            </div>
            <CreditsSummary snapshot={account.snapshot} />
            {account.provider === "commandcode-goat" ? (
              <p className="text-[11px] leading-4 text-ink-3">
                credits 按模型折算；例如 DeepSeek V4.1 Flash 的 70 credits 约等于 $100
                用量。
              </p>
            ) : null}
          </>
        ) : (
          <p className="rounded-control border border-dashed border-line px-3 py-4 text-xs text-ink-3">
            还没有同步数据。点右上角刷新按钮拉取一次用量。
          </p>
        )}

        <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1">
          <Button
            size="sm"
            variant="secondary"
            aria-label={`${providerLabel} ${account.label} 模型目录`}
            disabled={disabled}
            onClick={onModels}
          >
            模型目录
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={disabled}
            aria-expanded={trendOpen}
            onClick={onTrend}
          >
            <TrendingUp size={13} aria-hidden="true" />
            {trendOpen ? "收起趋势" : "24 小时趋势"}
          </Button>
        </div>
      </div>
    </section>
  );
}

function AccountList({
  accounts,
  providers,
  now,
  selection,
  busyId,
  disabled,
  onRefresh,
  onEdit,
  onDelete,
  onModels,
  onTrend,
}: {
  accounts: SubscriptionAccount[];
  providers: SubscriptionProvider[];
  now: number;
  selection: TableSelection<SubscriptionAccount>;
  busyId: string;
  disabled: boolean;
  onRefresh: (account: SubscriptionAccount) => void;
  onEdit: (account: SubscriptionAccount) => void;
  onDelete: (account: SubscriptionAccount) => void;
  onModels: (account: SubscriptionAccount) => void;
  onTrend: (account: SubscriptionAccount) => void;
}) {
  const columns: DataTableColumn<SubscriptionAccount>[] = [
    {
      key: "account",
      header: "账号",
      label: "账号",
      width: 210,
      minWidth: 160,
      cell: (account) => {
        const providerLabel = providerLabelFor(providers, account);
        return (
          <div className="min-w-0">
            <p className="truncate font-medium text-ink" title={account.label}>
              {account.label}
            </p>
            <p className="mt-0.5 flex flex-wrap items-center gap-1 text-xs text-ink-3">
              <span>{providerLabel}</span>
              <span aria-hidden="true">·</span>
              <span>{account.key_hint || "已保存"}</span>
              {account.snapshot?.plan ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>{account.snapshot.plan.label}</span>
                </>
              ) : null}
            </p>
            <p className="mt-0.5 text-[11px] leading-4 text-ink-3">
              上次同步{" "}
              {account.snapshot ? formatTime(account.snapshot.captured_at) : "尚未同步"}
            </p>
          </div>
        );
      },
    },
    {
      key: "status",
      header: "状态",
      label: "状态",
      width: 100,
      minWidth: 84,
      cell: (account) => {
        const status = accountStatus(account);
        return (
          <Badge tone={status.tone} dot={false}>
            {status.label}
          </Badge>
        );
      },
    },
    ...(["five_hour", "weekly", "monthly"] as const).map((key) => ({
      key,
      header: WINDOW_TITLES[key],
      label: WINDOW_TITLES[key],
      width: 136,
      minWidth: 112,
      cell: (account: SubscriptionAccount) => {
        const window = account.snapshot?.windows.find((item) => item.key === key);
        if (!window) return <span className="text-xs text-ink-3">—</span>;
        return <WindowMeter window={window} now={now} />;
      },
    })),
    {
      key: "credits",
      header: "额度",
      label: "额度",
      width: 168,
      minWidth: 140,
      cell: (account) => {
        const credits = account.snapshot?.credits;
        if (!credits) return <span className="text-xs text-ink-3">—</span>;
        return (
          <div className="text-xs leading-5 text-ink-2">
            <p>
              <span className="font-semibold text-ink">
                {formatNumber(credits.monthly_remaining)}
              </span>
              {credits.monthly_granted != null
                ? ` / ${formatNumber(credits.monthly_granted)} credits`
                : " credits"}
            </p>
            {credits.purchased ? (
              <p className="text-ink-3">
                额外 {formatNumber(credits.purchased)} credits
              </p>
            ) : null}
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "操作",
      label: "操作",
      width: 184,
      minWidth: 184,
      maxWidth: 184,
      resizable: false,
      sticky: "right",
      headerClassName: "px-2",
      cellClassName: "px-2",
      cell: (account) => {
        const providerLabel = providerLabelFor(providers, account);
        const busy = busyId === account.id;
        return (
          <div className="flex items-center justify-end gap-0.5">
            <RowControlButton
              label={`刷新 ${providerLabel} ${account.label}`}
              icon={<RefreshCw size={14} aria-hidden="true" />}
              busy={busy}
              disabled={disabled}
              onClick={() => onRefresh(account)}
            />
            <Button
              size="sm"
              variant="ghost"
              className="h-8 w-8 px-0"
              aria-label={`${providerLabel} ${account.label} 模型目录`}
              title="模型目录"
              disabled={disabled}
              onClick={() => onModels(account)}
            >
              <Library size={14} aria-hidden="true" />
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="h-8 w-8 px-0"
              aria-label={`查看 ${providerLabel} ${account.label} 24 小时趋势`}
              title="24 小时趋势"
              disabled={disabled}
              onClick={() => onTrend(account)}
            >
              <TrendingUp size={14} aria-hidden="true" />
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="h-8 w-8 px-0"
              aria-label={`编辑 ${providerLabel} ${account.label}`}
              title="编辑账号"
              disabled={disabled}
              onClick={() => onEdit(account)}
            >
              <Pencil size={14} aria-hidden="true" />
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="h-8 w-8 px-0"
              aria-label={`删除 ${providerLabel} ${account.label}`}
              title="删除账号"
              disabled={disabled}
              onClick={() => onDelete(account)}
            >
              <Trash2 size={14} aria-hidden="true" />
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <DataTable
      caption="订阅账号"
      columns={columns}
      rows={accounts}
      rowKey={(account) => account.id}
      selection={selection}
      resizeKey="subscriptions"
      fillWidth
      mobileCards
      cardTitleKey="account"
      rowAriaLabel={(account) =>
        `${providerLabelFor(providers, account)} ${account.label}`
      }
      onRowDoubleClick={(account) => onModels(account)}
    />
  );
}

export function SubscriptionUsagePage() {
  const queryClient = useQueryClient();
  const overviewQuery = useQuery({
    queryKey: ["subscriptions"],
    queryFn: ({ signal }) => getSubscriptions(signal),
  });
  const accounts = useMemo(
    () => overviewQuery.data?.accounts ?? [],
    [overviewQuery.data],
  );
  const providers = useMemo(
    () => overviewQuery.data?.providers ?? [],
    [overviewQuery.data],
  );
  const [autoRefresh, setAutoRefresh] = useState<AutoRefresh>(readAutoRefresh);
  const [view, setView] = useState<SubscriptionView>(readView);
  const selection = useRowSelection(accounts, (account) => account.id);
  const [trendId, setTrendId] = useState<string | null>(null);
  const { toast, showToast, dismissToast } = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [dialogMode, setDialogMode] = useState<"create" | "edit">("create");
  const [dialogProvider, setDialogProvider] =
    useState<SubscriptionProviderID>("opencode-go");
  const [dialogAccount, setDialogAccount] = useState<SubscriptionAccount | null>(null);
  const [dialogError, setDialogError] = useState("");
  const [deleteAccount, setDeleteAccount] = useState<SubscriptionAccount | null>(null);
  const [deleteError, setDeleteError] = useState("");
  const [modelsAccount, setModelsAccount] = useState<SubscriptionAccount | null>(null);
  const [modelsOpen, setModelsOpen] = useState(false);
  const now = useNow();

  useEffect(() => {
    try {
      localStorage.setItem(AUTO_REFRESH_KEY, autoRefresh);
    } catch {
      // The page still works without persistence.
    }
  }, [autoRefresh]);

  useEffect(() => {
    try {
      localStorage.setItem(VIEW_KEY, view);
    } catch {
      // The page still works without persistence.
    }
  }, [view]);

  const trendAccount = useMemo(
    () => accounts.find((account) => account.id === trendId) ?? null,
    [accounts, trendId],
  );

  const historyQuery = useQuery({
    queryKey: ["subscription-history", trendAccount?.id, 24],
    queryFn: ({ signal }) => {
      if (!trendAccount) throw new Error("没有可用的订阅账号");
      return getSubscriptionHistory(trendAccount.id, 24, signal);
    },
    enabled: Boolean(trendAccount),
  });

  const modelsQuery = useQuery({
    queryKey: ["subscription-models", modelsAccount?.id],
    queryFn: ({ signal }) => {
      if (!modelsAccount) throw new Error("没有可用的订阅账号");
      return getSubscriptionModels(modelsAccount.id, signal);
    },
    enabled: Boolean(modelsAccount && modelsOpen),
    staleTime: 5 * 60_000,
  });

  const applyModelHealth = (payload: SubscriptionModelCheckResponse) => {
    queryClient.setQueryData<SubscriptionModelsResponse>(
      ["subscription-models", modelsAccount?.id],
      (current) => {
        if (!current) return current;
        return {
          ...current,
          models: current.models.map((model) =>
            model.id === payload.model_id
              ? {
                  ...model,
                  health: {
                    ...(model.health ?? {}),
                    [payload.variant || "default"]: payload.result,
                  },
                }
              : model,
          ),
        };
      },
    );
  };

  const applyOverview = (data: SubscriptionOverview) => {
    queryClient.setQueryData(["subscriptions"], data);
  };

  const refreshMutation = useMutation({
    mutationFn: ({ accountId }: { accountId?: string; silent?: boolean }) =>
      refreshSubscriptions(accountId),
    onSuccess: (data, variables) => {
      applyOverview(data);
      void queryClient.invalidateQueries({ queryKey: ["subscription-history"] });
      if (!variables.silent) showToast("success", "用量已同步。");
    },
    onError: (error) => showToast("error", `同步失败：${errorText(error)}`),
  });

  const createMutation = useMutation({
    mutationFn: createSubscriptionAccount,
    onSuccess: (data) => {
      applyOverview(data);
      setDialogOpen(false);
      showToast("success", "账号已添加并完成首次同步。");
      void queryClient.invalidateQueries({ queryKey: ["subscription-history"] });
    },
    onError: (error) => setDialogError(errorText(error)),
  });

  const updateMutation = useMutation({
    mutationFn: ({
      accountId,
      payload,
    }: {
      accountId: string;
      payload: { label?: string; api_key?: string };
    }) => updateSubscriptionAccount(accountId, payload),
    onSuccess: (data) => {
      applyOverview(data);
      setDialogOpen(false);
      showToast("success", "账号已更新。");
      void queryClient.invalidateQueries({ queryKey: ["subscription-history"] });
      void queryClient.invalidateQueries({ queryKey: ["subscription-models"] });
    },
    onError: (error) => setDialogError(errorText(error)),
  });

  const deleteMutation = useMutation({
    mutationFn: deleteSubscriptionAccount,
    onSuccess: (data, accountId) => {
      applyOverview(data);
      setDeleteAccount(null);
      selection.remove([accountId]);
      showToast("success", "账号已删除。");
      if (modelsAccount?.id === accountId) {
        setModelsOpen(false);
        setModelsAccount(null);
      }
      if (trendId === accountId) setTrendId(null);
      void queryClient.invalidateQueries({ queryKey: ["subscription-models"] });
    },
    onError: (error) => setDeleteError(errorText(error)),
  });

  const { mutate: refreshNow } = refreshMutation;

  const [bulkBusy, setBulkBusy] = useState("");
  const [bulkDeleteOpen, setBulkDeleteOpen] = useState(false);
  const [bulkDeleteTargets, setBulkDeleteTargets] = useState<SubscriptionAccount[]>([]);
  const [bulkDeleteError, setBulkDeleteError] = useState("");

  async function refreshSelected() {
    if (!selection.selectedRows.length) return;
    setBulkBusy("refresh");
    const failures: string[] = [];
    let updated = 0;
    for (const account of selection.selectedRows) {
      try {
        const data = await refreshSubscriptions(account.id);
        applyOverview(data);
        updated += 1;
      } catch (error) {
        failures.push(
          `${providerLabelFor(providers, account)} ${account.label}：${errorText(error)}`,
        );
      }
    }
    setBulkBusy("");
    void queryClient.invalidateQueries({ queryKey: ["subscription-history"] });
    if (failures.length) {
      showToast(
        "error",
        `${updated} 个账号已刷新，${failures.length} 个失败：${failures.slice(0, 2).join("；")}`,
      );
      return;
    }
    showToast("success", `已刷新 ${updated} 个账号的用量。`);
  }

  async function deleteSelected(targets: SubscriptionAccount[]) {
    if (!targets.length) return;
    setBulkBusy("delete");
    setBulkDeleteError("");
    const failures: string[] = [];
    const removed: string[] = [];
    const failedAccounts: SubscriptionAccount[] = [];
    for (const account of targets) {
      try {
        const data = await deleteSubscriptionAccount(account.id);
        applyOverview(data);
        removed.push(account.id);
      } catch (error) {
        failures.push(
          `${providerLabelFor(providers, account)} ${account.label}：${errorText(error)}`,
        );
        failedAccounts.push(account);
      }
    }
    setBulkBusy("");
    if (removed.length) {
      selection.remove(removed);
      if (modelsAccount && removed.includes(modelsAccount.id)) {
        setModelsOpen(false);
        setModelsAccount(null);
      }
      if (trendId && removed.includes(trendId)) setTrendId(null);
      void queryClient.invalidateQueries({ queryKey: ["subscription-models"] });
    }
    if (failures.length) {
      setBulkDeleteTargets(failedAccounts);
      setBulkDeleteError(`${failures.length} 个账号删除失败：${failures.join("；")}`);
      return;
    }
    setBulkDeleteOpen(false);
    setBulkDeleteTargets([]);
    showToast("success", `已删除 ${removed.length} 个订阅账号。`);
  }

  useEffect(() => {
    if (autoRefresh === "manual" || !accounts.length) return;
    const timer = window.setInterval(
      () => {
        if (document.visibilityState !== "visible") return;
        refreshNow({ silent: true });
      },
      Number(autoRefresh) * 1000,
    );
    return () => window.clearInterval(timer);
  }, [autoRefresh, accounts.length, refreshNow]);

  function openCreate(provider?: SubscriptionProviderID) {
    setDialogMode("create");
    setDialogAccount(null);
    setDialogProvider(
      provider ??
        (accounts[0]?.provider as SubscriptionProviderID | undefined) ??
        "opencode-go",
    );
    setDialogError("");
    setDialogOpen(true);
  }

  function openEdit(account: SubscriptionAccount) {
    setDialogMode("edit");
    setDialogAccount(account);
    setDialogError("");
    setDialogOpen(true);
  }

  function openDelete(account: SubscriptionAccount) {
    setDeleteError("");
    setDeleteAccount(account);
  }

  function openModels(account: SubscriptionAccount) {
    setModelsAccount(account);
    setModelsOpen(true);
  }

  function submitAccount(payload: {
    provider: SubscriptionProviderID;
    label: string;
    api_key?: string;
  }) {
    setDialogError("");
    if (dialogMode === "create") {
      createMutation.mutate({
        provider: payload.provider,
        label: payload.label,
        api_key: payload.api_key ?? "",
      });
      return;
    }
    if (!dialogAccount) return;
    updateMutation.mutate({
      accountId: dialogAccount.id,
      payload: {
        label: payload.label,
        ...(payload.api_key ? { api_key: payload.api_key } : {}),
      },
    });
  }

  const refreshing = refreshMutation.isPending;
  const dialogBusy = createMutation.isPending || updateMutation.isPending;

  function cardRefreshing(accountId: string): boolean {
    if (!refreshMutation.isPending) return false;
    const target = refreshMutation.variables?.accountId;
    return target == null || target === accountId;
  }

  return (
    <div className="space-y-6">
      <Link
        to="/models"
        className="inline-flex items-center gap-1 text-sm text-ink-2 transition-colors hover:text-ink"
      >
        <ChevronLeft size={15} aria-hidden="true" />
        返回模型配置
      </Link>

      <PageHeader
        eyebrow="模型配置"
        title="订阅用量"
        description="支持卡片和列表两种视图：卡片按双栏摊开，列表可勾选多个账号批量刷新或删除。每个账号显示 5 小时、每周、每月窗口和重置时间；key 由本机服务保存，页面只显示末四位。"
        actions={
          <>
            <Button variant="primary" onClick={() => openCreate()}>
              <Plus size={14} aria-hidden="true" />
              添加账号
            </Button>
            <Button
              onClick={() => refreshMutation.mutate({})}
              disabled={!accounts.length || refreshing}
            >
              <RefreshCw
                size={14}
                aria-hidden="true"
                className={refreshing ? "animate-spin" : undefined}
              />
              {refreshing ? "刷新中…" : "刷新全部"}
            </Button>
          </>
        }
      />

      {overviewQuery.isPending ? (
        <p className="py-6 text-sm text-ink-2" role="status">
          正在读取订阅账号…
        </p>
      ) : overviewQuery.isError || !overviewQuery.data ? (
        <ErrorNotice
          title="读取订阅用量失败"
          message={errorText(overviewQuery.error)}
          onRetry={() => void overviewQuery.refetch()}
        />
      ) : !accounts.length ? (
        <section className="rounded-panel border border-line bg-surface">
          <EmptyState
            title="还没有订阅账号"
            description="添加 OpenCode Go 或 CommandCode GOAT 的 API key，保存时会先验证；账号和 key 只保存在本机服务。"
            action={
              <div className="flex flex-wrap gap-2">
                <Button variant="primary" onClick={() => openCreate("opencode-go")}>
                  添加 OpenCode Go
                </Button>
                <Button onClick={() => openCreate("commandcode-goat")}>
                  添加 CommandCode GOAT
                </Button>
              </div>
            }
          />
        </section>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs leading-5 text-ink-3">
              共 {accounts.length} 个订阅账号；每个账号独立保存
              key、用量和模型健康记录。
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <TableViewToggle
                label="订阅视图"
                options={VIEW_OPTIONS}
                value={view}
                onChange={(next) => {
                  setView(next);
                  selection.clear();
                }}
              />
              <div className="flex items-center gap-2 text-xs text-ink-3">
                <span>自动刷新全部</span>
                <Select
                  aria-label="自动刷新间隔"
                  className="h-8 w-32"
                  value={autoRefresh}
                  onChange={(event) =>
                    setAutoRefresh(event.target.value as AutoRefresh)
                  }
                >
                  <option value="manual">只手动刷新</option>
                  <option value="60">每分钟</option>
                  <option value="300">每 5 分钟</option>
                </Select>
              </div>
            </div>
          </div>

          {view === "cards" ? (
            <div className={cn("grid gap-4", accounts.length > 1 && "xl:grid-cols-2")}>
              {accounts.map((account) => (
                <AccountCard
                  key={account.id}
                  account={account}
                  providerLabel={providerLabelFor(providers, account)}
                  now={now}
                  refreshing={cardRefreshing(account.id)}
                  disabled={Boolean(bulkBusy)}
                  trendOpen={trendAccount?.id === account.id}
                  onRefresh={() => refreshMutation.mutate({ accountId: account.id })}
                  onEdit={() => openEdit(account)}
                  onDelete={() => openDelete(account)}
                  onModels={() => openModels(account)}
                  onTrend={() =>
                    setTrendId((current) =>
                      current === account.id ? null : account.id,
                    )
                  }
                />
              ))}
            </div>
          ) : (
            <section className="overflow-clip rounded-panel border border-line bg-surface">
              <AccountList
                accounts={accounts}
                providers={providers}
                now={now}
                busyId={
                  refreshMutation.isPending
                    ? (refreshMutation.variables?.accountId ?? "")
                    : ""
                }
                disabled={Boolean(bulkBusy)}
                selection={{
                  selection,
                  selectAllLabel: "选择全部订阅账号",
                  rowLabel: (account) =>
                    `选择 ${providerLabelFor(providers, account)} ${account.label}`,
                }}
                onRefresh={(account) =>
                  refreshMutation.mutate({ accountId: account.id })
                }
                onEdit={openEdit}
                onDelete={openDelete}
                onModels={openModels}
                onTrend={(account) =>
                  setTrendId((current) => (current === account.id ? null : account.id))
                }
              />
            </section>
          )}

          {trendAccount ? (
            <section className="rounded-panel border border-line bg-surface">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-4">
                <div className="min-w-0">
                  <h2 className="text-[17px] leading-6 font-semibold text-ink">
                    最近 24 小时 · {trendAccount.label}
                  </h2>
                  <p className="mt-1 text-sm leading-6 text-ink-2">
                    {providerLabelFor(providers, trendAccount)} · key{" "}
                    {trendAccount.key_hint || "已保存"} · 三个窗口的已用比例变化
                  </p>
                </div>
                <Button size="sm" variant="ghost" onClick={() => setTrendId(null)}>
                  收起
                </Button>
              </div>
              <div className="px-4 py-4">
                {historyQuery.isPending ? (
                  <p className="text-sm text-ink-3" role="status">
                    正在读取历史…
                  </p>
                ) : historyQuery.isError ? (
                  <p className="text-sm text-danger" role="alert">
                    读取历史失败：{errorText(historyQuery.error)}
                  </p>
                ) : (
                  <SubscriptionUsageChart samples={historyQuery.data?.samples ?? []} />
                )}
              </div>
            </section>
          ) : null}

          <p className="text-xs leading-5 text-ink-3">
            自动刷新只刷新用量，不会触发模型测试；模型测试只在模型目录里点击“测试可用性”或“重测”时发送，不会自动测试或巡检。列表视图可勾选多个账号批量刷新或删除；账号与
            key 保存在本机数据目录的 subscriptions/accounts.json；接口不会把完整 key
            返回给浏览器。服务端以明文保存，请限制本机数据目录的访问权限。
          </p>

          <BulkActionBar
            count={selection.selectedCount}
            noun="个订阅账号"
            actions={[
              {
                key: "refresh",
                label: "刷新用量",
                icon: <RefreshCw size={13} aria-hidden="true" />,
                onClick: () => void refreshSelected(),
                disabled: Boolean(bulkBusy) || refreshing,
              },
              {
                key: "delete",
                label: "删除账号",
                icon: <Trash2 size={13} aria-hidden="true" />,
                danger: true,
                onClick: () => {
                  setBulkDeleteError("");
                  setBulkDeleteTargets(selection.selectedRows);
                  setBulkDeleteOpen(true);
                },
                disabled: Boolean(bulkBusy) || refreshing,
              },
            ]}
            onClear={selection.clear}
            busy={Boolean(bulkBusy)}
            busyAction={bulkBusy || undefined}
          />
        </>
      )}

      <SubscriptionAccountDialog
        key={`${dialogMode}-${dialogAccount?.id ?? "new"}-${dialogOpen ? "open" : "closed"}`}
        open={dialogOpen}
        mode={dialogMode}
        providers={providers}
        initialProvider={dialogProvider}
        account={dialogAccount}
        busy={dialogBusy}
        error={dialogError}
        onOpenChange={setDialogOpen}
        onSubmit={submitAccount}
      />

      {deleteAccount ? (
        <ConfirmActionDialog
          open
          title="删除订阅账号"
          description={`将删除“${deleteAccount.label}”及其历史快照。`}
          consequence="删除后无法恢复；已保存的 API key 也会从本机服务移除。"
          confirmLabel="删除账号"
          tone="danger"
          busy={deleteMutation.isPending}
          error={deleteError}
          onOpenChange={(open) => {
            if (!open) setDeleteAccount(null);
          }}
          onConfirm={() => deleteMutation.mutate(deleteAccount.id)}
        />
      ) : null}

      {bulkDeleteOpen ? (
        <ConfirmActionDialog
          open
          title={`删除 ${bulkDeleteTargets.length} 个订阅账号？`}
          description={`将删除：${bulkDeleteTargets
            .map(
              (account) => `${providerLabelFor(providers, account)} ${account.label}`,
            )
            .join("、")}。`}
          consequence="删除后无法恢复；这些账号的历史快照和已保存的 API key 都会从本机服务移除。"
          confirmLabel="删除所选账号"
          tone="danger"
          busy={bulkBusy === "delete"}
          error={bulkDeleteError}
          onOpenChange={(open) => {
            if (!open && bulkBusy !== "delete") {
              setBulkDeleteOpen(false);
              setBulkDeleteTargets([]);
            }
          }}
          onConfirm={() => void deleteSelected(bulkDeleteTargets)}
        />
      ) : null}

      {modelsAccount ? (
        <SubscriptionModelsDialog
          open={modelsOpen}
          accountId={modelsAccount.id}
          providerLabel={providerLabelFor(providers, modelsAccount)}
          models={modelsQuery.data?.models ?? []}
          loading={modelsQuery.isFetching}
          error={modelsQuery.isError ? errorText(modelsQuery.error) : ""}
          onOpenChange={setModelsOpen}
          onRetry={() => void modelsQuery.refetch()}
          onHealth={applyModelHealth}
        />
      ) : null}

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
