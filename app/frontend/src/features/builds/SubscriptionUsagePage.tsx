import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft,
  Download,
  LayoutGrid,
  Library,
  Link2,
  Pencil,
  Plus,
  Power,
  RefreshCw,
  Rows3,
  Trash2,
  TrendingUp,
  Unplug,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  activateSubscriptionOpenCode,
  applySubscriptionOpenCode,
  createSubscriptionAccount,
  deleteSubscriptionAccount,
  getSubscriptionHistory,
  getSubscriptionModels,
  getSubscriptionOpenCode,
  getSubscriptions,
  importSubscriptionOpenCode,
  refreshSubscriptions,
  unlinkSubscriptionOpenCode,
  updateSubscriptionAccount,
  type SubscriptionAccount,
  type SubscriptionModelCheckResponse,
  type SubscriptionModelsResponse,
  type SubscriptionOpenCodeConnection,
  type SubscriptionOpenCodeStatus,
  type SubscriptionOverview,
  type SubscriptionPlan,
  type SubscriptionProvider,
  type SubscriptionProviderID,
  type SubscriptionSnapshot,
  type SubscriptionUsageDay,
  type SubscriptionUsageModel,
  type SubscriptionUsageSummary,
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
import { InlineNotice } from "../../components/ui/InlineNotice";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Input";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";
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

const USAGE_RANGE_OPTIONS = [
  { value: "period", label: "本周期" },
  { value: "7d", label: "近 7 天" },
  { value: "30d", label: "近 30 天" },
  { value: "90d", label: "近 90 天" },
  { value: "custom", label: "自定义" },
] as const;

type UsageRangeChoice = (typeof USAGE_RANGE_OPTIONS)[number]["value"];

interface UsageDateRange {
  start: string;
  end: string;
}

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

function formatUsdLimit(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return Number.isInteger(value) ? `$${value}` : `$${value.toFixed(2)}`;
}

function formatShortDate(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日`;
}

const PAYMENT_METHOD_LABELS: Record<string, string> = {
  alipay: "支付宝",
  card: "银行卡",
  stripe: "Stripe",
  balance: "余额",
};

function paymentMethodLabel(value: string | null | undefined): string {
  if (!value) return "";
  return PAYMENT_METHOD_LABELS[value] ?? value;
}

function planDetailText(plan: SubscriptionPlan | null | undefined): string {
  if (!plan) return "";
  const parts: string[] = [];
  if (plan.renews_at) {
    parts.push(
      plan.cancel_at_period_end
        ? `${formatShortDate(plan.renews_at)}到期，不续费`
        : `${formatShortDate(plan.renews_at)}续费`,
    );
  }
  if (plan.payment_method) parts.push(paymentMethodLabel(plan.payment_method));
  if (plan.workspace) parts.push(`工作区 ${plan.workspace}`);
  return parts.join(" · ");
}

function formatDateRange(start: string, end: string): string {
  const format = (value: string) => {
    const date = new Date(`${value}T00:00:00Z`);
    if (Number.isNaN(date.getTime())) return value;
    return `${date.getUTCMonth() + 1}/${date.getUTCDate()}`;
  };
  if (start === end) return format(start);
  return `${format(start)}–${format(end)}`;
}

function shiftDay(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return day;
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

function aggregateUsageDays(
  daily: SubscriptionUsageDay[],
  range: UsageDateRange,
): SubscriptionUsageModel[] {
  const byModel = new Map<string, SubscriptionUsageModel>();
  for (const row of daily) {
    if (row.day < range.start || row.day > range.end) continue;
    const current = byModel.get(row.model_id);
    if (current) {
      current.requests += row.requests;
      current.input_tokens += row.input_tokens;
      current.output_tokens += row.output_tokens;
      current.cache_read_tokens += row.cache_read_tokens;
      current.cost_usd += row.cost_usd;
      continue;
    }
    byModel.set(row.model_id, {
      id: row.model_id,
      name: row.name,
      limit_usd: row.limit_usd,
      requests: row.requests,
      input_tokens: row.input_tokens,
      output_tokens: row.output_tokens,
      cache_read_tokens: row.cache_read_tokens,
      cost_usd: row.cost_usd,
    });
  }
  return [...byModel.values()].sort((left, right) =>
    right.cost_usd === left.cost_usd
      ? left.id.localeCompare(right.id)
      : right.cost_usd - left.cost_usd,
  );
}

function clampUsageRange(
  range: UsageDateRange,
  availableStart: string,
  availableEnd: string,
): UsageDateRange {
  const start = range.start < availableStart ? availableStart : range.start;
  const end = range.end > availableEnd ? availableEnd : range.end;
  if (start > end) return { start: availableStart, end: availableEnd };
  return { start, end };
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

type OpenCodeAction = "apply" | "apply-activate" | "activate" | "unlink";

function opencodeConnectionFor(
  account: SubscriptionAccount,
  status: SubscriptionOpenCodeStatus | undefined,
): SubscriptionOpenCodeConnection | undefined {
  if (!status?.available) return undefined;
  return (
    status.connections.find(
      (connection) => connection.linked_account_id === account.id,
    ) ??
    status.connections.find(
      (connection) => connection.credential_id === account.opencode.credential_id,
    )
  );
}

function opencodeBadge(
  account: SubscriptionAccount,
  status: SubscriptionOpenCodeStatus | undefined,
  connection: SubscriptionOpenCodeConnection | undefined,
): { tone: Tone; label: string } | null {
  if (!account.opencode.credential_id) return null;
  if (!status || !status.available) {
    return { tone: "neutral", label: "OpenCode 离线" };
  }
  if (!connection) return { tone: "warning", label: "OpenCode 链接失效" };
  if (!connection.key_matches) {
    return { tone: "warning", label: "OpenCode 待同步" };
  }
  if (connection.active) return { tone: "success", label: "OpenCode 当前" };
  return { tone: "neutral", label: "OpenCode 已关联" };
}

function OpenCodeMenu({
  account,
  connection,
  available,
  compact = false,
  disabled,
  onAction,
}: {
  account: SubscriptionAccount;
  connection: SubscriptionOpenCodeConnection | undefined;
  available: boolean;
  compact?: boolean;
  disabled: boolean;
  onAction: (account: SubscriptionAccount, action: OpenCodeAction) => void;
}) {
  const linked = Boolean(account.opencode.credential_id);
  const stale = linked && (!connection || !connection.key_matches);
  const current = Boolean(connection?.active && connection?.key_matches);
  const groups: RowActionItem[][] = [
    [
      {
        key: "apply",
        label: linked ? "重新应用到 OpenCode" : "应用到 OpenCode",
        icon: <Link2 size={14} aria-hidden="true" />,
        onSelect: () => onAction(account, "apply"),
        disabled: !available,
      },
      {
        key: "apply-activate",
        label: "应用并设为当前",
        icon: <Power size={14} aria-hidden="true" />,
        onSelect: () => onAction(account, "apply-activate"),
        disabled: !available,
      },
    ],
  ];
  if (linked) {
    groups.push([
      {
        key: "activate",
        label: "设为 OpenCode 当前",
        icon: <Power size={14} aria-hidden="true" />,
        onSelect: () => onAction(account, "activate"),
        disabled: !available || current || stale,
        hint: current ? "已是当前" : stale ? "先重新应用" : undefined,
      },
      {
        key: "unlink",
        label: "取消关联",
        icon: <Unplug size={14} aria-hidden="true" />,
        onSelect: () => onAction(account, "unlink"),
        danger: true,
      },
    ]);
  }
  const label = `OpenCode ${account.label}`;
  const trigger = compact ? (
    <button
      type="button"
      className="flex h-6 w-6 items-center justify-center rounded-control text-ink-3 transition-colors hover:bg-surface-muted hover:text-ink disabled:pointer-events-none disabled:opacity-40"
      aria-label={label}
      title="OpenCode 凭据关联"
    >
      <Link2 size={12} aria-hidden="true" />
    </button>
  ) : (
    <button
      type="button"
      className="inline-flex h-8 items-center gap-1 rounded-control px-2 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink disabled:pointer-events-none disabled:opacity-40"
      aria-label={label}
      title="OpenCode 凭据关联"
    >
      <Link2 size={13} aria-hidden="true" />
      OpenCode
    </button>
  );
  return (
    <RowActionsMenu
      label={label}
      groups={groups}
      disabled={disabled}
      trigger={trigger}
    />
  );
}

function opencodeActionText(
  action: OpenCodeAction,
  account: SubscriptionAccount,
  providerLabel: string,
): {
  title: string;
  description: string;
  consequence: string;
  confirmLabel: string;
  tone: "warning" | "danger";
} {
  const who = `${providerLabel} ${account.label}`;
  if (action === "apply") {
    return {
      title: "应用到 OpenCode？",
      description: `将把「${who}」的 key 写入 OpenCode 的凭据存储。`,
      consequence:
        "只写入凭据，不主动调用激活接口；如果 OpenCode 把新凭据设为当前，页面会显示“OpenCode 当前”。",
      confirmLabel: "写入 OpenCode",
      tone: "warning",
    };
  }
  if (action === "apply-activate") {
    return {
      title: "应用并设为 OpenCode 当前？",
      description: `将把「${who}」的 key 写入 OpenCode，并设为当前账号。`,
      consequence:
        "你自己的 OpenCode 会话和采集 agent 之后都会使用这个账号；OpenCode 当前凭据会被替换。",
      confirmLabel: "写入并设为当前",
      tone: "warning",
    };
  }
  if (action === "activate") {
    return {
      title: "设为 OpenCode 当前账号？",
      description: `将把「${who}」设为 OpenCode 当前凭据。`,
      consequence:
        "这会影响你自己的 OpenCode 会话；采集 agent 下一次构建会使用这个账号。",
      confirmLabel: "设为当前",
      tone: "warning",
    };
  }
  return {
    title: "取消 OpenCode 关联？",
    description: `面板将不再关联「${who}」与 OpenCode 凭据。`,
    consequence:
      "只移除面板关联，不删除 OpenCode 中已保存的 key；OpenCode 当前账号不会改变。",
    confirmLabel: "取消关联",
    tone: "warning",
  };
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

function WalletSummary({ snapshot }: { snapshot: SubscriptionSnapshot }) {
  const wallet = snapshot.wallet;
  if (!wallet) return null;
  const balance = wallet.available ?? wallet.balance;
  if (balance == null) return null;
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 rounded-control border border-line bg-surface-muted px-3 py-2 text-xs text-ink-2">
      <span>
        Extra usage 余额{" "}
        <span className="font-semibold text-ink">{formatUsd(balance)}</span>
      </span>
      <span className="text-ink-3">按美元计 · 达到 Go 限额后使用</span>
    </div>
  );
}

function modelUsagePercent(model: SubscriptionUsageModel): number | null {
  if (model.limit_usd == null || model.limit_usd <= 0) return null;
  return Math.round((model.cost_usd / model.limit_usd) * 100);
}

function ModelUsageSummary({ snapshot }: { snapshot: SubscriptionSnapshot }) {
  const usage = snapshot.usage;
  if (!usage) return null;
  const hasUsage = usage.models.length > 0 || (usage.daily?.length ?? 0) > 0;
  if (!hasUsage) return null;
  return <ModelUsageSummaryBody usage={usage} />;
}

function ModelUsageSummaryBody({ usage }: { usage: SubscriptionUsageSummary }) {
  const daily = usage.daily ?? [];
  const dayValues = daily.map((row) => row.day).sort();
  const availableStart = usage.available_start ?? dayValues[0] ?? usage.range_start;
  const availableEnd =
    usage.available_end ?? dayValues[dayValues.length - 1] ?? usage.range_end;
  const [rangeChoice, setRangeChoice] = useState<UsageRangeChoice>("period");
  const [customStart, setCustomStart] = useState(
    () =>
      clampUsageRange(
        { start: usage.range_start, end: usage.range_end },
        availableStart,
        availableEnd,
      ).start,
  );
  const [customEnd, setCustomEnd] = useState(
    () =>
      clampUsageRange(
        { start: usage.range_start, end: usage.range_end },
        availableStart,
        availableEnd,
      ).end,
  );
  const [appliedCustom, setAppliedCustom] = useState<UsageDateRange | null>(null);
  const [customError, setCustomError] = useState("");

  const presetRanges = useMemo(() => {
    const startOf = (daysBack: number) => {
      const candidate = shiftDay(availableEnd, -daysBack);
      return candidate < availableStart ? availableStart : candidate;
    };
    return {
      period: { start: usage.range_start, end: usage.range_end },
      "7d": { start: startOf(6), end: availableEnd },
      "30d": { start: startOf(29), end: availableEnd },
      "90d": { start: availableStart, end: availableEnd },
    };
  }, [availableEnd, availableStart, usage.range_end, usage.range_start]);

  const appliedRange =
    rangeChoice === "custom"
      ? (appliedCustom ?? presetRanges.period)
      : presetRanges[rangeChoice];
  const isPeriod =
    appliedRange.start === usage.range_start && appliedRange.end === usage.range_end;
  const models = isPeriod ? usage.models : aggregateUsageDays(daily, appliedRange);
  const totalCost = isPeriod
    ? usage.total_cost_usd
    : models.reduce((sum, model) => sum + model.cost_usd, 0);
  const totalRequests = models.reduce((sum, model) => sum + model.requests, 0);
  const visibleModels = models.slice(0, 3);
  const hidden = models.length - visibleModels.length;

  function chooseRange(next: UsageRangeChoice) {
    setRangeChoice(next);
    setCustomError("");
    if (next === "custom") {
      const seed = clampUsageRange(
        appliedCustom ?? appliedRange,
        availableStart,
        availableEnd,
      );
      setCustomStart(seed.start);
      setCustomEnd(seed.end);
    }
  }

  function applyCustom() {
    if (!customStart || !customEnd) {
      setCustomError("请选择开始和结束日期。");
      return;
    }
    if (customStart > customEnd) {
      setCustomError("开始日期不能晚于结束日期。");
      return;
    }
    const clamped = clampUsageRange(
      { start: customStart, end: customEnd },
      availableStart,
      availableEnd,
    );
    if (clamped.start !== customStart || clamped.end !== customEnd) {
      setCustomError(`可查询范围是 ${formatDateRange(availableStart, availableEnd)}。`);
      return;
    }
    setCustomError("");
    setAppliedCustom({ start: customStart, end: customEnd });
  }

  return (
    <div className="rounded-control border border-line bg-surface-muted px-3 py-2">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <p className="text-xs font-medium text-ink">模型用量（按标价）</p>
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="text-[11px] leading-4 text-ink-3"
            title="与 Console 活动页的整日范围一致；计费周期首日的部分用量无法按日拆分，不计入模型标价汇总。"
          >
            {formatDateRange(appliedRange.start, appliedRange.end)}
          </span>
          {daily.length > 0 ? (
            <Select
              aria-label="模型用量时间范围"
              className="h-7 w-24 px-2 text-[11px]"
              value={rangeChoice}
              onChange={(event) => chooseRange(event.target.value as UsageRangeChoice)}
            >
              {USAGE_RANGE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          ) : null}
        </div>
      </div>

      {rangeChoice === "custom" && daily.length > 0 ? (
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-0.5 text-[10px] leading-3 text-ink-3">
            开始日期
            <input
              type="date"
              className="h-8 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink"
              value={customStart}
              min={availableStart}
              max={customEnd || availableEnd}
              onChange={(event) => {
                setCustomStart(event.target.value);
                setCustomError("");
              }}
            />
          </label>
          <label className="flex flex-col gap-0.5 text-[10px] leading-3 text-ink-3">
            结束日期
            <input
              type="date"
              className="h-8 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink"
              value={customEnd}
              min={customStart || availableStart}
              max={availableEnd}
              onChange={(event) => {
                setCustomEnd(event.target.value);
                setCustomError("");
              }}
            />
          </label>
          <Button size="sm" variant="secondary" onClick={applyCustom}>
            应用
          </Button>
          {customError ? (
            <p className="pb-1 text-[11px] leading-4 text-danger" role="alert">
              {customError}
            </p>
          ) : null}
        </div>
      ) : null}

      <div
        className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[11px] leading-4 text-ink-3"
        aria-label="模型用量合计"
      >
        <span>
          合计 <span className="font-semibold text-ink">{formatUsd(totalCost)}</span>
        </span>
        <span>{formatNumber(totalRequests)} 次请求</span>
        {!isPeriod ? <span>月限额仅用于本周期</span> : null}
      </div>

      <ul className="mt-1 space-y-1">
        {visibleModels.map((model) => {
          const percent = modelUsagePercent(model);
          return (
            <li
              key={model.id}
              className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-xs"
            >
              <span
                className="min-w-0 truncate text-ink-2"
                title={`${model.name} · ${model.id}`}
              >
                {model.name}
              </span>
              <span className="shrink-0 text-ink-3">
                <span className="font-semibold text-ink">
                  {formatUsd(model.cost_usd)}
                </span>
                {isPeriod && model.limit_usd != null
                  ? ` / ${formatUsd(model.limit_usd)}`
                  : ""}
                {isPeriod && percent != null ? ` · ${percent}%` : ""}
                {!isPeriod ? ` · ${formatNumber(model.requests)} 次请求` : ""}
              </span>
            </li>
          );
        })}
      </ul>
      {!models.length ? (
        <p className="mt-1 text-xs text-ink-3">所选范围没有模型用量。</p>
      ) : null}
      {hidden > 0 ? (
        <p className="mt-1 text-[11px] leading-4 text-ink-3">
          另有 {hidden} 个模型，见模型目录。
        </p>
      ) : null}
      <p className="mt-1 text-[11px] leading-4 text-ink-3">
        {isPeriod
          ? "共享额度百分比以 OpenCode 官方窗口为准；模型金额按标价和整日范围汇总，首日部分用量可能不计入，二者口径不同。"
          : "所选范围按 UTC 整日汇总模型标价用量；月限额和官方百分比仍按当前 Go 周期。"}
      </p>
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
      {window.used != null && window.limit != null ? (
        <p className="mt-0.5 text-[10px] leading-3 text-ink-3">
          {window.unit === "credits"
            ? `${formatNumber(window.used)} / ${formatNumber(window.limit)} credits`
            : `${formatUsd(window.used)} / ${formatUsd(window.limit)}`}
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
  opencode,
  opencodeAvailable,
  onRefresh,
  onEdit,
  onDelete,
  onModels,
  onTrend,
  onOpenCode,
}: {
  account: SubscriptionAccount;
  providerLabel: string;
  now: number;
  refreshing: boolean;
  disabled: boolean;
  trendOpen: boolean;
  opencode: SubscriptionOpenCodeStatus | undefined;
  opencodeAvailable: boolean;
  onRefresh: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onModels: () => void;
  onTrend: () => void;
  onOpenCode: (account: SubscriptionAccount, action: OpenCodeAction) => void;
}) {
  const titleId = `subscription-account-${account.id}-title`;
  const connection = opencodeConnectionFor(account, opencode);
  const linkBadge = opencodeBadge(account, opencode, connection);
  const planDetail = planDetailText(account.snapshot?.plan);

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
            {linkBadge ? (
              <Badge tone={linkBadge.tone} dot={false}>
                {linkBadge.label}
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
          {planDetail ? (
            <p className="mt-0.5 text-[11px] leading-4 text-ink-3">{planDetail}</p>
          ) : null}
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
            <ModelUsageSummary snapshot={account.snapshot} />
            <WalletSummary snapshot={account.snapshot} />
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
          <div className="flex flex-wrap items-center gap-1">
            <Button
              size="sm"
              variant="secondary"
              aria-label={`${providerLabel} ${account.label} 模型目录`}
              disabled={disabled}
              onClick={onModels}
            >
              模型目录
            </Button>
            <OpenCodeMenu
              account={account}
              connection={connection}
              available={opencodeAvailable}
              disabled={disabled}
              onAction={onOpenCode}
            />
          </div>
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
  opencode,
  opencodeAvailable,
  onRefresh,
  onEdit,
  onDelete,
  onModels,
  onTrend,
  onOpenCode,
}: {
  accounts: SubscriptionAccount[];
  providers: SubscriptionProvider[];
  now: number;
  selection: TableSelection<SubscriptionAccount>;
  busyId: string;
  disabled: boolean;
  opencode: SubscriptionOpenCodeStatus | undefined;
  opencodeAvailable: boolean;
  onRefresh: (account: SubscriptionAccount) => void;
  onEdit: (account: SubscriptionAccount) => void;
  onDelete: (account: SubscriptionAccount) => void;
  onModels: (account: SubscriptionAccount) => void;
  onTrend: (account: SubscriptionAccount) => void;
  onOpenCode: (account: SubscriptionAccount, action: OpenCodeAction) => void;
}) {
  const columns: DataTableColumn<SubscriptionAccount>[] = [
    {
      key: "account",
      header: "账号",
      label: "账号",
      width: 200,
      minWidth: 148,
      cell: (account) => {
        const providerLabel = providerLabelFor(providers, account);
        const connection = opencodeConnectionFor(account, opencode);
        const linkBadge = opencodeBadge(account, opencode, connection);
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
            <p className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] leading-4 text-ink-3">
              <span>
                上次同步{" "}
                {account.snapshot
                  ? formatTime(account.snapshot.captured_at)
                  : "尚未同步"}
              </span>
              {linkBadge ? (
                <Badge tone={linkBadge.tone} dot={false}>
                  {linkBadge.label}
                </Badge>
              ) : null}
              <OpenCodeMenu
                account={account}
                connection={connection}
                available={opencodeAvailable}
                compact
                disabled={disabled}
                onAction={onOpenCode}
              />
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
        const wallet = account.snapshot?.wallet;
        const topUsage = account.snapshot?.usage?.models?.[0];
        const walletBalance = wallet ? (wallet.available ?? wallet.balance) : null;
        if (!credits && !topUsage && walletBalance == null) {
          return <span className="text-xs text-ink-3">—</span>;
        }
        return (
          <div className="text-xs leading-5 text-ink-2">
            {credits ? (
              <p>
                <span className="font-semibold text-ink">
                  {formatNumber(credits.monthly_remaining)}
                </span>
                {credits.monthly_granted != null
                  ? ` / ${formatNumber(credits.monthly_granted)} credits`
                  : " credits"}
              </p>
            ) : null}
            {credits?.purchased ? (
              <p className="text-ink-3">
                额外 {formatNumber(credits.purchased)} credits
              </p>
            ) : null}
            {topUsage ? (
              <p
                className="truncate text-[11px] leading-4 text-ink-3"
                title={`${topUsage.name} 本周期标价用量 ${formatUsd(topUsage.cost_usd)}${
                  topUsage.limit_usd != null
                    ? ` / ${formatUsd(topUsage.limit_usd)}`
                    : ""
                }`}
              >
                模型{" "}
                <span className="font-semibold text-ink">
                  {formatUsd(topUsage.cost_usd)}
                </span>
                {topUsage.limit_usd != null
                  ? `/${formatUsdLimit(topUsage.limit_usd)}`
                  : ""}
              </p>
            ) : null}
            {walletBalance != null ? (
              <p className={credits || topUsage ? "text-ink-3" : undefined}>
                余额{" "}
                <span className="font-semibold text-ink">
                  {formatUsd(walletBalance)}
                </span>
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
      void queryClient.invalidateQueries({ queryKey: ["subscription-opencode"] });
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
      void queryClient.invalidateQueries({ queryKey: ["subscription-opencode"] });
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
      void queryClient.invalidateQueries({ queryKey: ["subscription-opencode"] });
    },
    onError: (error) => setDeleteError(errorText(error)),
  });

  const opencodeQuery = useQuery({
    queryKey: ["subscription-opencode"],
    queryFn: ({ signal }) => getSubscriptionOpenCode(signal),
    staleTime: 10_000,
    retry: false,
  });

  const [opencodeTarget, setOpencodeTarget] = useState<{
    account: SubscriptionAccount;
    action: OpenCodeAction;
  } | null>(null);
  const [opencodeError, setOpencodeError] = useState("");
  const [importOpen, setImportOpen] = useState(false);
  const [importError, setImportError] = useState("");

  const opencodeMutation = useMutation({
    mutationFn: ({
      account,
      action,
    }: {
      account: SubscriptionAccount;
      action: OpenCodeAction;
    }) => {
      if (action === "apply") return applySubscriptionOpenCode(account.id);
      if (action === "apply-activate") {
        return applySubscriptionOpenCode(account.id, true);
      }
      if (action === "activate") {
        return activateSubscriptionOpenCode(account.id);
      }
      return unlinkSubscriptionOpenCode(account.id);
    },
    onSuccess: (data, variables) => {
      applyOverview(data);
      setOpencodeTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["subscription-opencode"] });
      const messages: Record<OpenCodeAction, string> = {
        apply: "已写入 OpenCode；需要时再设为当前账号。",
        "apply-activate": "已写入 OpenCode 并设为当前账号。",
        activate: "已设为 OpenCode 当前账号。",
        unlink: "已取消面板与 OpenCode 的关联。",
      };
      showToast("success", messages[variables.action]);
    },
    onError: (error) => setOpencodeError(errorText(error)),
  });

  const importMutation = useMutation({
    mutationFn: () => importSubscriptionOpenCode(),
    onSuccess: (data) => {
      applyOverview(data);
      setImportOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["subscription-opencode"] });
      const imported = data.imported.length;
      const linked = data.linked.length;
      if (!imported && !linked) {
        showToast("info", "OpenCode 中没有新的受支持凭据。");
        return;
      }
      showToast("success", `已导入 ${imported} 个账号，关联 ${linked} 个已有账号。`);
    },
    onError: (error) => setImportError(errorText(error)),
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
      void queryClient.invalidateQueries({ queryKey: ["subscription-opencode"] });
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

  function openOpenCode(account: SubscriptionAccount, action: OpenCodeAction) {
    setOpencodeError("");
    setOpencodeTarget({ account, action });
  }

  function openImport() {
    setImportError("");
    setImportOpen(true);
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
  const opencodeStatus = opencodeQuery.data;
  const opencodeAvailable = Boolean(opencodeStatus?.available);
  const importableConnections = (opencodeStatus?.connections ?? []).filter(
    (connection) => !connection.linked_account_id,
  );
  const opencodeCopy = opencodeTarget
    ? opencodeActionText(
        opencodeTarget.action,
        opencodeTarget.account,
        providerLabelFor(providers, opencodeTarget.account),
      )
    : null;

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
        description="每个账号显示 5 小时、每周、每月窗口和重置时间；key 由本机服务保存，页面只显示末四位。可把账号显式应用到本机 OpenCode，供你自己的会话和采集 agent 共用。"
        actions={
          <>
            <Button
              onClick={openImport}
              disabled={
                !opencodeAvailable ||
                !importableConnections.length ||
                importMutation.isPending
              }
              title={
                opencodeAvailable
                  ? importableConnections.length
                    ? "从 OpenCode 导入受支持的凭据"
                    : "OpenCode 中没有新的受支持凭据"
                  : "OpenCode 服务不可用"
              }
            >
              <Download size={14} aria-hidden="true" />从 OpenCode 导入
              {importableConnections.length ? ` (${importableConnections.length})` : ""}
            </Button>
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

      {opencodeQuery.isError || opencodeStatus?.available === false ? (
        <InlineNotice tone="warning" title="OpenCode 关联不可用">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {opencodeQuery.isError
                ? errorText(opencodeQuery.error)
                : opencodeStatus?.error || "未检测到运行中的 OpenCode 服务。"}
            </span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => void opencodeQuery.refetch()}
              disabled={opencodeQuery.isFetching}
            >
              重试
            </Button>
          </div>
        </InlineNotice>
      ) : null}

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
                  opencode={opencodeStatus}
                  opencodeAvailable={opencodeAvailable}
                  onRefresh={() => refreshMutation.mutate({ accountId: account.id })}
                  onEdit={() => openEdit(account)}
                  onDelete={() => openDelete(account)}
                  onModels={() => openModels(account)}
                  onTrend={() =>
                    setTrendId((current) =>
                      current === account.id ? null : account.id,
                    )
                  }
                  onOpenCode={openOpenCode}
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
                opencode={opencodeStatus}
                opencodeAvailable={opencodeAvailable}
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
                onOpenCode={openOpenCode}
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
            自动刷新只刷新用量，不会触发模型测试；模型测试只在模型目录里点击“测试可用性”或“重测”时发送，不会自动测试或巡检。列表视图可勾选多个账号批量刷新或删除；OpenCode
            菜单可显式导入、应用、设为当前或取消关联，写操作都要二次确认。账号与 key
            保存在本机数据目录的 subscriptions/accounts.json；接口不会把完整 key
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
          consequence={`删除后无法恢复；已保存的 API key 也会从本机服务移除。${
            deleteAccount.opencode.credential_id
              ? "OpenCode 中已应用的凭据不会被删除。"
              : ""
          }`}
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
          consequence={`删除后无法恢复；这些账号的历史快照和已保存的 API key 都会从本机服务移除。${
            bulkDeleteTargets.some((account) => account.opencode.credential_id)
              ? "OpenCode 中已应用的凭据不会被删除。"
              : ""
          }`}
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

      {importOpen ? (
        <ConfirmActionDialog
          open
          title={`从 OpenCode 导入 ${importableConnections.length} 个凭据？`}
          description={
            importableConnections.length
              ? `将导入：${importableConnections
                  .map(
                    (connection) =>
                      `${providers.find((item) => item.id === connection.provider)?.label ?? connection.provider} ${connection.label}（${connection.key_hint}）`,
                  )
                  .join("、")}。`
              : "OpenCode 中没有新的受支持凭据。"
          }
          consequence="相同 key 的账号只建立关联，不重复创建；导入后不会自动刷新用量，也不会切换 OpenCode 当前账号。"
          confirmLabel="导入"
          busy={importMutation.isPending}
          error={importError}
          onOpenChange={(open) => {
            if (!open && !importMutation.isPending) setImportOpen(false);
          }}
          onConfirm={() => importMutation.mutate()}
        />
      ) : null}

      {opencodeTarget && opencodeCopy ? (
        <ConfirmActionDialog
          open
          title={opencodeCopy.title}
          description={opencodeCopy.description}
          consequence={opencodeCopy.consequence}
          confirmLabel={opencodeCopy.confirmLabel}
          tone={opencodeCopy.tone}
          busy={opencodeMutation.isPending}
          error={opencodeError}
          onOpenChange={(open) => {
            if (!open && !opencodeMutation.isPending) {
              setOpencodeTarget(null);
            }
          }}
          onConfirm={() => opencodeMutation.mutate(opencodeTarget)}
        />
      ) : null}

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
