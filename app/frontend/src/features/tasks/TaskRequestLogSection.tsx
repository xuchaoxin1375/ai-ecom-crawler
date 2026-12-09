import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDown, ChevronLeft, ChevronRight, Plus, RefreshCw, X } from "lucide-react";
import {
  getTaskRequests,
  type TaskRequestFilter,
  type TaskRequestFilterField,
  type TaskRequestFilterOperator,
  type TaskRequestRecord,
} from "../../lib/api";
import { formatBytes, formatNumber, formatTime, type Tone } from "../../lib/format";
import { cn } from "../../lib/cn";
import { useDelayedFlag, useManualRefresh } from "../../lib/liveRefresh";
import { Badge } from "../../components/ui/Badge";
import { PagePreviewLink } from "../preview/PagePreviewProvider";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Input, Select } from "../../components/ui/Input";
import { SearchInput } from "../../components/ui/SearchInput";

const PAGE_SIZE = 50;
const REFRESH_OPTIONS = [0, 5, 10, 30, 60] as const;
const REFRESH_STORAGE_KEY = "ecom.task-requests.refresh-seconds.v1";
const ORDER_STORAGE_KEY = "ecom.task.requests.order.v1";
type RefreshSeconds = (typeof REFRESH_OPTIONS)[number];
type RequestOrder = "desc" | "asc";

function readRefreshSeconds(): RefreshSeconds {
  try {
    const raw = localStorage.getItem(REFRESH_STORAGE_KEY);
    if (!raw) return 5;
    const value = Number(raw);
    return REFRESH_OPTIONS.includes(value as RefreshSeconds)
      ? (value as RefreshSeconds)
      : 5;
  } catch {
    return 5;
  }
}

function readRequestOrder(): RequestOrder {
  try {
    return localStorage.getItem(ORDER_STORAGE_KEY) === "asc" ? "asc" : "desc";
  } catch {
    return "desc";
  }
}

interface FieldConfig {
  label: string;
  kind: "text" | "number" | "enum";
  operators: TaskRequestFilterOperator[];
  options?: { value: string; label: string }[];
  placeholder?: string;
}

const FIELD_CONFIG: Record<TaskRequestFilterField, FieldConfig> = {
  status: {
    label: "状态",
    kind: "number",
    operators: ["eq", "neq", "gt", "gte", "lt", "lte", "is_error"],
    placeholder: "例如 429",
  },
  url: {
    label: "URL",
    kind: "text",
    operators: ["contains", "not_contains", "eq", "neq", "starts_with", "ends_with"],
    placeholder: "例如 /produit",
  },
  proxy: {
    label: "代理出口",
    kind: "text",
    operators: [
      "eq",
      "neq",
      "contains",
      "not_contains",
      "starts_with",
      "ends_with",
      "exists",
      "not_exists",
    ],
    placeholder: "例如 17404 或 direct",
  },
  engine: {
    label: "引擎",
    kind: "enum",
    operators: ["eq", "neq"],
    options: [
      { value: "static", label: "static" },
      { value: "browser", label: "browser" },
      { value: "stealth", label: "stealth" },
    ],
  },
  item_type: {
    label: "类型",
    kind: "enum",
    operators: ["eq", "neq"],
    options: [
      { value: "product", label: "商品" },
      { value: "navigation", label: "导航" },
    ],
  },
  attempt: {
    label: "尝试次数",
    kind: "number",
    operators: ["eq", "neq", "gt", "gte", "lt", "lte"],
    placeholder: "例如 2",
  },
  duration_ms: {
    label: "耗时",
    kind: "number",
    operators: ["gt", "gte", "lt", "lte", "eq", "neq"],
    placeholder: "毫秒，例如 1000",
  },
  bytes: {
    label: "大小",
    kind: "number",
    operators: ["gt", "gte", "lt", "lte", "eq", "neq"],
    placeholder: "字节，例如 1024",
  },
  error: {
    label: "错误摘要",
    kind: "text",
    operators: ["contains", "not_contains", "eq", "neq", "exists", "not_exists"],
    placeholder: "例如 timeout",
  },
};

const OPERATOR_LABELS: Record<TaskRequestFilterOperator, string> = {
  eq: "等于",
  neq: "不等于",
  contains: "包含",
  not_contains: "不包含",
  starts_with: "开头是",
  ends_with: "结尾是",
  gt: "大于",
  gte: "大于等于",
  lt: "小于",
  lte: "小于等于",
  exists: "有值",
  not_exists: "无值",
  is_error: "是错误",
};

const NO_VALUE_OPERATORS = new Set<TaskRequestFilterOperator>([
  "exists",
  "not_exists",
  "is_error",
]);

const QUICK_FILTERS: {
  key: string;
  label: string;
  countKey: "errors" | "retry" | "rate_limited";
  filter: TaskRequestFilter;
}[] = [
  {
    key: "errors",
    label: "错误",
    countKey: "errors",
    filter: { field: "status", operator: "is_error" },
  },
  {
    key: "retry",
    label: "重试",
    countKey: "retry",
    filter: { field: "attempt", operator: "gt", value: 1 },
  },
  {
    key: "429",
    label: "429",
    countKey: "rate_limited",
    filter: { field: "status", operator: "eq", value: 429 },
  },
];

interface ActiveFilter extends TaskRequestFilter {
  id: string;
}

interface TaskRequestLogSectionProps {
  taskId: string;
  taskState: string;
}

function filterSignature(filter: TaskRequestFilter): string {
  return JSON.stringify([filter.field, filter.operator, filter.value ?? null]);
}

function filterLabel(filter: TaskRequestFilter): string {
  const field = FIELD_CONFIG[filter.field]?.label ?? filter.field;
  const operator = OPERATOR_LABELS[filter.operator] ?? filter.operator;
  if (NO_VALUE_OPERATORS.has(filter.operator)) return `${field} ${operator}`;
  if (filter.field === "duration_ms") {
    return `${field} ${operator} ${formatNumber(Number(filter.value))} ms`;
  }
  if (filter.field === "bytes") {
    return `${field} ${operator} ${formatBytes(Number(filter.value))}`;
  }
  return `${field} ${operator} ${String(filter.value ?? "")}`;
}

function statusTone(status: number): Tone {
  if (status === 0 || status >= 500) return "danger";
  if (status >= 400) return "warning";
  if (status >= 300) return "info";
  return "success";
}

function statusLabel(status: number): string {
  return status === 0 ? "失败" : String(status);
}

function proxyText(item: TaskRequestRecord): {
  text: string;
  title: string;
  muted?: boolean;
  invalid?: boolean;
} {
  if (item.proxy == null || item.proxy === "") {
    return { text: "未知", title: "旧记录缺少代理出口", muted: true };
  }
  if (item.proxy === "direct") {
    return { text: "直连", title: "直连（未使用代理）" };
  }
  if (item.proxy === "invalid") {
    return { text: "无效代理", title: "代理配置无效", invalid: true };
  }
  return { text: item.proxy, title: item.proxy };
}

function errorText(item: TaskRequestRecord): string {
  const parts: string[] = [];
  if (item.error) parts.push(item.error);
  if (item.retry_after != null) parts.push(`Retry-After ${item.retry_after}s`);
  return parts.join(" · ");
}

function requestUrl(item: TaskRequestRecord, taskId: string | null) {
  if (!/^https?:\/\//i.test(item.url)) {
    return (
      <code className="block truncate font-mono text-[11px] text-ink-2">
        {item.url}
      </code>
    );
  }
  return (
    <PagePreviewLink
      className="block truncate font-mono text-[11px] text-accent hover:underline"
      href={item.url}
      taskId={taskId}
      title={item.url}
    >
      {item.url}
    </PagePreviewLink>
  );
}

export function TaskRequestLogSection({
  taskId,
  taskState,
}: TaskRequestLogSectionProps) {
  const [filters, setFilters] = useState<ActiveFilter[]>([]);
  const [match, setMatch] = useState<"all" | "any">("all");
  const [searchDraft, setSearchDraft] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [order, setOrder] = useState<RequestOrder>(readRequestOrder);
  const sectionRef = useRef<HTMLElement>(null);
  const [sectionVisible, setSectionVisible] = useState(false);
  const [refreshSeconds, setRefreshSeconds] =
    useState<RefreshSeconds>(readRefreshSeconds);
  const [builderOpen, setBuilderOpen] = useState(false);
  const [draftField, setDraftField] = useState<TaskRequestFilterField>("status");
  const [draftOperator, setDraftOperator] = useState<TaskRequestFilterOperator>("eq");
  const [draftValue, setDraftValue] = useState("");
  const [draftError, setDraftError] = useState("");
  const filterId = useRef(0);

  useEffect(() => {
    const element = sectionRef.current;
    if (!element || typeof IntersectionObserver === "undefined") {
      setSectionVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => setSectionVisible(Boolean(entries[0]?.isIntersecting)),
      { rootMargin: "0px 0px -80px 0px" },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const polling = ["RUNNING", "PAUSING", "CANCELLING"].includes(taskState);
  const filterPayload: TaskRequestFilter[] = filters.map(
    ({ field, operator, value }) => ({
      field,
      operator,
      ...(value === undefined ? {} : { value }),
    }),
  );
  const filterKey = JSON.stringify(filterPayload);
  const requestsQuery = useQuery({
    queryKey: [
      "task-requests",
      taskId,
      filterKey,
      match,
      query,
      page,
      order,
      polling ? "live" : "final",
    ],
    queryFn: ({ signal }) =>
      getTaskRequests(
        taskId,
        {
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
          filters: filterPayload,
          match,
          q: query || undefined,
          order,
        },
        signal,
      ),
    enabled: Boolean(taskId),
    placeholderData: keepPreviousData,
    refetchInterval: polling && refreshSeconds > 0 ? refreshSeconds * 1_000 : false,
    refetchIntervalInBackground: false,
    staleTime: 0,
  });

  const data = requestsQuery.data;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const { refreshing, runRefresh } = useManualRefresh();
  const showUpdating = useDelayedFlag(requestsQuery.isFetching);
  const currentPage = Math.min(page, pageCount - 1);
  const latestPage = order === "desc" ? 0 : Math.max(0, pageCount - 1);
  const showJumpToLatest =
    Boolean(data?.available) && currentPage !== latestPage && sectionVisible;
  const hasFilters = filters.length > 0;
  const hasQuery = Boolean(query);
  const draftConfig = FIELD_CONFIG[draftField];
  const draftNeedsValue = !NO_VALUE_OPERATORS.has(draftOperator);

  function nextFilterId(): string {
    filterId.current += 1;
    return `request-filter-${filterId.current}`;
  }

  function changeFilters(update: (current: ActiveFilter[]) => ActiveFilter[]) {
    setFilters(update);
    setPage(0);
  }

  function changeOrder(next: RequestOrder) {
    setOrder(next);
    try {
      localStorage.setItem(ORDER_STORAGE_KEY, next);
    } catch {
      // The session state still changes when storage is unavailable.
    }
    setPage(0);
  }

  function jumpToLatestPage() {
    setPage(latestPage);
    const element = sectionRef.current;
    if (!element) return;
    const reduceMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (typeof element.scrollIntoView === "function") {
      element.scrollIntoView({
        behavior: reduceMotion ? "auto" : "smooth",
        block: "start",
      });
    }
  }

  function applySearch() {
    setQuery(searchDraft.trim());
    setPage(0);
  }

  function clearSearch() {
    setSearchDraft("");
    setQuery("");
    setPage(0);
  }

  function resetAll() {
    setFilters([]);
    setMatch("all");
    setSearchDraft("");
    setQuery("");
    setPage(0);
    setBuilderOpen(false);
    setDraftError("");
  }

  function toggleQuick(filter: TaskRequestFilter) {
    const signature = filterSignature(filter);
    const active = filters.some((item) => filterSignature(item) === signature);
    changeFilters((current) =>
      active
        ? current.filter((item) => filterSignature(item) !== signature)
        : [...current, { ...filter, id: nextFilterId() }],
    );
  }

  function removeFilter(id: string) {
    changeFilters((current) => current.filter((item) => item.id !== id));
  }

  function openBuilder() {
    setBuilderOpen(true);
    setDraftError("");
    setDraftValue("");
  }

  function changeField(next: TaskRequestFilterField) {
    setDraftField(next);
    setDraftOperator(FIELD_CONFIG[next].operators[0]);
    setDraftValue("");
    setDraftError("");
  }

  function changeOperator(next: TaskRequestFilterOperator) {
    setDraftOperator(next);
    if (NO_VALUE_OPERATORS.has(next)) setDraftValue("");
    setDraftError("");
  }

  function addDraftFilter() {
    let value: string | number | undefined;
    if (draftNeedsValue) {
      if (draftConfig.kind === "number") {
        const number = Number(draftValue);
        if (draftValue.trim() === "" || !Number.isFinite(number)) {
          setDraftError("请输入有效数字。");
          return;
        }
        value = number;
      } else {
        const text = draftValue.trim();
        if (!text) {
          setDraftError("请输入筛选值。");
          return;
        }
        value = text;
      }
    }
    const next: TaskRequestFilter = {
      field: draftField,
      operator: draftOperator,
      ...(value === undefined ? {} : { value }),
    };
    if (filters.some((item) => filterSignature(item) === filterSignature(next))) {
      setDraftError("该筛选条件已存在。");
      return;
    }
    changeFilters((current) => [...current, { ...next, id: nextFilterId() }]);
    setBuilderOpen(false);
    setDraftError("");
  }

  const columns: DataTableColumn<TaskRequestRecord>[] = [
    {
      key: "ts",
      header: "时间",
      width: 150,
      cell: (item) => (
        <span className="tabular text-xs text-ink-2" title={item.ts}>
          {formatTime(item.ts, true)}
        </span>
      ),
    },
    {
      key: "status",
      header: "状态",
      width: 84,
      cell: (item) => (
        <Badge tone={statusTone(item.status)} dot={false}>
          {statusLabel(item.status)}
        </Badge>
      ),
    },
    {
      key: "engine",
      header: "引擎",
      width: 84,
      cell: (item) => (
        <code className="font-mono text-[11px] text-ink-2">{item.engine}</code>
      ),
    },
    {
      key: "proxy",
      header: "代理出口",
      width: 190,
      cell: (item) => {
        const proxy = proxyText(item);
        return (
          <span
            className={cn(
              "block truncate font-mono text-[11px]",
              proxy.invalid
                ? "text-warning"
                : proxy.muted
                  ? "text-ink-3"
                  : "text-ink-2",
            )}
            title={proxy.title}
          >
            {proxy.text}
          </span>
        );
      },
    },
    {
      key: "url",
      header: "URL",
      width: 360,
      cell: (item) => requestUrl(item, taskId),
    },
    {
      key: "attempt",
      header: "尝试",
      width: 68,
      align: "right",
      cell: (item) => <span className="text-xs tabular">{item.attempt}</span>,
    },
    {
      key: "duration",
      header: "耗时",
      width: 88,
      align: "right",
      cell: (item) => (
        <span className="text-xs tabular text-ink-2">
          {formatNumber(Math.round(item.duration_ms))} ms
        </span>
      ),
    },
    {
      key: "bytes",
      header: "大小",
      width: 88,
      align: "right",
      cell: (item) => (
        <span className="text-xs tabular text-ink-2">{formatBytes(item.bytes)}</span>
      ),
    },
    {
      key: "error",
      header: "错误",
      width: 240,
      cell: (item) => {
        const text = errorText(item);
        return (
          <span
            className={cn(
              "block truncate text-xs",
              item.error ? "text-danger" : "text-ink-3",
            )}
            title={text || undefined}
          >
            {text || "—"}
          </span>
        );
      },
    },
  ];

  const unavailable = data && !data.available;
  const filteredEmpty = Boolean(data?.available && data.total === 0);
  const filterSummary = hasFilters ? ` · ${filters.length} 个条件` : "";
  const refreshSummary = polling
    ? refreshSeconds > 0
      ? `，运行中每 ${refreshSeconds} 秒刷新`
      : "，自动刷新已关闭"
    : "";
  const summary = data
    ? data.available
      ? `${hasFilters || hasQuery ? "匹配" : "共"} ${formatNumber(total)} 条${filterSummary}${refreshSummary}${
          showUpdating ? " · 更新中…" : ""
        }`
      : data.reason === "not_started"
        ? "运行尚未开始"
        : "无请求记录"
    : "正在读取请求日志…";

  return (
    <section ref={sectionRef} className="rounded-panel border border-line bg-surface">
      <div className="flex flex-col gap-3 border-b border-line px-4 py-4 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">请求日志</h2>
            <p className="mt-0.5 text-xs leading-5 text-ink-3" role="status">
              {summary}
            </p>
          </div>
          <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
            <span className="flex items-center gap-1 text-[11px] text-ink-3">
              <span className="hidden sm:inline">排序</span>
              <Select
                className="h-8 w-[104px] px-2 text-[11px]"
                value={order}
                onChange={(event) => changeOrder(event.target.value as RequestOrder)}
                aria-label="请求日志排序"
              >
                <option value="desc">最新在上</option>
                <option value="asc">最旧在上</option>
              </Select>
            </span>
            <label className="flex items-center gap-1 text-[11px] text-ink-3">
              <span className="hidden sm:inline">自动刷新</span>
              <Select
                className="h-8 w-[88px] px-2 text-[11px]"
                value={String(refreshSeconds)}
                onChange={(event) => {
                  const next = Number(event.target.value) as RefreshSeconds;
                  setRefreshSeconds(next);
                  try {
                    localStorage.setItem(REFRESH_STORAGE_KEY, String(next));
                  } catch {
                    // The session state still changes when storage is unavailable.
                  }
                }}
                disabled={!polling}
                aria-label="自动刷新频率"
                title={polling ? "运行中自动刷新频率" : "运行已结束，停止自动刷新"}
              >
                {REFRESH_OPTIONS.map((seconds) => (
                  <option key={seconds} value={seconds}>
                    {seconds === 0 ? "关闭" : `${seconds} 秒`}
                  </option>
                ))}
              </Select>
            </label>
            <Button
              size="sm"
              onClick={() => void runRefresh(() => requestsQuery.refetch())}
              disabled={refreshing}
            >
              <RefreshCw
                className={refreshing ? "animate-spin" : undefined}
                size={13}
                aria-hidden="true"
              />
              刷新
            </Button>
          </div>
        </div>

        {!unavailable ? (
          <>
            <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
              <SearchInput
                className="w-full lg:w-72"
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                onClear={clearSearch}
                onBlur={applySearch}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    applySearch();
                  }
                }}
                placeholder="搜索 URL、代理出口或错误摘要"
                aria-label="搜索请求日志"
                clearLabel="清空请求搜索"
              />
              <div className="flex flex-wrap items-center gap-2">
                <Button size="sm" onClick={openBuilder}>
                  <Plus size={13} aria-hidden="true" />
                  添加筛选
                </Button>
                {hasFilters || hasQuery || searchDraft ? (
                  <Button size="sm" variant="ghost" onClick={resetAll}>
                    清除全部
                  </Button>
                ) : null}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-medium text-ink-3">常用</span>
              {QUICK_FILTERS.map((item) => {
                const active = filters.some(
                  (filter) => filterSignature(filter) === filterSignature(item.filter),
                );
                const count = data?.quick_counts?.[item.countKey];
                const label =
                  count == null ? item.label : `${item.label}(${formatNumber(count)})`;
                return (
                  <button
                    key={item.key}
                    type="button"
                    aria-pressed={active}
                    title={
                      count == null
                        ? item.label
                        : `本次运行共 ${formatNumber(count)} 条${item.label}`
                    }
                    className={cn(
                      "inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-[11px] font-medium",
                      active
                        ? "border-accent/30 bg-accent-soft text-accent"
                        : "border-line bg-surface text-ink-2 hover:bg-surface-muted",
                    )}
                    onClick={() => toggleQuick(item.filter)}
                  >
                    {active ? null : <Plus size={11} aria-hidden="true" />}
                    {label}
                  </button>
                );
              })}
              {filters.length >= 2 ? (
                <div
                  className="ml-1 flex items-center gap-1"
                  role="group"
                  aria-label="条件组合方式"
                >
                  <span className="text-[11px] text-ink-3">满足</span>
                  {(["all", "any"] as const).map((value) => (
                    <button
                      key={value}
                      type="button"
                      aria-pressed={match === value}
                      title={value === "all" ? "满足全部条件" : "满足任一条件"}
                      className={cn(
                        "inline-flex h-7 min-w-8 items-center justify-center rounded-full border px-2 text-[11px] font-medium",
                        match === value
                          ? "border-accent/30 bg-accent-soft text-accent"
                          : "border-line bg-surface text-ink-2 hover:bg-surface-muted",
                      )}
                      onClick={() => {
                        setMatch(value);
                        setPage(0);
                      }}
                    >
                      {value === "all" ? "且" : "或"}
                    </button>
                  ))}
                </div>
              ) : null}
            </div>

            {hasFilters ? (
              <ul className="flex flex-wrap gap-1.5" aria-label="已启用的筛选条件">
                {filters.map((filter) => {
                  const label = filterLabel(filter);
                  return (
                    <li
                      key={filter.id}
                      className="inline-flex max-w-full items-center gap-1 rounded-full border border-line bg-surface-muted px-2.5 py-1 text-[11px] text-ink-2"
                    >
                      <span className="min-w-0 truncate" title={label}>
                        {label}
                      </span>
                      <button
                        type="button"
                        className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-ink-3 hover:bg-surface hover:text-ink"
                        aria-label={`移除筛选：${label}`}
                        onClick={() => removeFilter(filter.id)}
                      >
                        <X size={11} aria-hidden="true" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="text-[11px] leading-5 text-ink-3">
                尚未添加筛选条件；可按状态、引擎、代理出口、URL、耗时等组合筛选。
              </p>
            )}

            {builderOpen ? (
              <div className="rounded-panel border border-line bg-surface-muted px-3 py-3">
                <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.2fr)_auto] sm:items-end">
                  <label className="flex min-w-0 flex-col gap-1 text-[11px] font-medium text-ink-3">
                    字段
                    <Select
                      value={draftField}
                      onChange={(event) =>
                        changeField(event.target.value as TaskRequestFilterField)
                      }
                      aria-label="筛选字段"
                    >
                      {(Object.keys(FIELD_CONFIG) as TaskRequestFilterField[]).map(
                        (field) => (
                          <option key={field} value={field}>
                            {FIELD_CONFIG[field].label}
                          </option>
                        ),
                      )}
                    </Select>
                  </label>
                  <label className="flex min-w-0 flex-col gap-1 text-[11px] font-medium text-ink-3">
                    操作符
                    <Select
                      value={draftOperator}
                      onChange={(event) =>
                        changeOperator(event.target.value as TaskRequestFilterOperator)
                      }
                      aria-label="筛选操作符"
                    >
                      {draftConfig.operators.map((operator) => (
                        <option key={operator} value={operator}>
                          {OPERATOR_LABELS[operator]}
                        </option>
                      ))}
                    </Select>
                  </label>
                  {draftNeedsValue ? (
                    <label className="flex min-w-0 flex-col gap-1 text-[11px] font-medium text-ink-3">
                      值
                      {draftConfig.kind === "enum" ? (
                        <Select
                          value={draftValue}
                          onChange={(event) => setDraftValue(event.target.value)}
                          aria-label="筛选值"
                        >
                          <option value="">选择值</option>
                          {draftConfig.options?.map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.label}
                            </option>
                          ))}
                        </Select>
                      ) : (
                        <Input
                          type={draftConfig.kind === "number" ? "number" : "text"}
                          inputMode={
                            draftConfig.kind === "number" ? "numeric" : undefined
                          }
                          min={draftConfig.kind === "number" ? 0 : undefined}
                          step={
                            draftConfig.kind === "number"
                              ? draftField === "duration_ms"
                                ? "any"
                                : "1"
                              : undefined
                          }
                          value={draftValue}
                          onChange={(event) => setDraftValue(event.target.value)}
                          placeholder={draftConfig.placeholder}
                          aria-label="筛选值"
                        />
                      )}
                    </label>
                  ) : (
                    <div className="hidden sm:block" aria-hidden="true" />
                  )}
                  <div className="flex flex-wrap items-center gap-2">
                    <Button size="sm" onClick={addDraftFilter}>
                      添加条件
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        setBuilderOpen(false);
                        setDraftError("");
                      }}
                    >
                      取消
                    </Button>
                  </div>
                </div>
                {draftError ? (
                  <p className="mt-2 text-xs text-danger" role="alert">
                    {draftError}
                  </p>
                ) : null}
              </div>
            ) : null}
          </>
        ) : null}
      </div>

      {data?.truncated ? (
        <div
          className="mx-4 mt-4 rounded-panel border border-warning/25 bg-warning-soft px-4 py-3 text-sm leading-6 text-warning sm:mx-5"
          role="status"
        >
          请求日志达到容量上限，只显示已记录的部分
          {data.truncated_reason === "records" ? "（行数上限）" : ""}
          {data.truncated_reason === "bytes" ? "（字节上限）" : ""}。
        </div>
      ) : null}

      {data && data.skipped_lines > 0 ? (
        <div
          className="mx-4 mt-4 rounded-panel border border-line bg-surface-muted px-4 py-3 text-sm leading-6 text-ink-2 sm:mx-5"
          role="status"
        >
          有 {formatNumber(data.skipped_lines)}{" "}
          行记录无法解析，已跳过；表格只展示可解析记录。
        </div>
      ) : null}

      {requestsQuery.isError ? (
        <div className="px-4 pt-4 sm:px-5">
          <ErrorNotice
            title="读取请求日志失败"
            message={
              requestsQuery.error instanceof Error
                ? requestsQuery.error.message
                : "暂时无法读取请求日志。"
            }
            compact
            onRetry={() => void requestsQuery.refetch()}
          />
        </div>
      ) : null}

      {unavailable && data ? (
        <EmptyState
          title={
            data.reason === "not_started"
              ? "运行尚未开始"
              : data.reason === "legacy"
                ? "该运行来自旧版本"
                : "本次运行还没有记录到请求"
          }
          description={
            data.reason === "not_started"
              ? "运行开始后，每次抓取尝试会出现在这里。"
              : data.reason === "legacy"
                ? "旧运行没有请求记录；请求数、重试和 429 只对新运行可用。"
                : polling
                  ? "运行中每 5 秒刷新；已发出的抓取尝试会出现在这里。"
                  : "本次运行没有请求记录。"
          }
        />
      ) : filteredEmpty ? (
        <EmptyState
          title="当前筛选没有匹配的请求"
          description="换一个筛选条件或清空搜索，查看本次运行的全部请求。"
          action={
            <Button size="sm" onClick={resetAll}>
              清除全部条件
            </Button>
          }
        />
      ) : (
        <>
          <DataTable
            caption="请求日志"
            columns={columns}
            rows={items}
            rowKey={(item) => String(item.seq)}
            density="compact"
            resizeKey="task-requests"
            mobileCards={false}
            loading={requestsQuery.isPending}
            empty={
              <EmptyState
                title="这一页没有记录"
                description="结果可能已经更新；回到第一页继续查看。"
                action={
                  total > 0 ? (
                    <Button size="sm" onClick={() => setPage(0)}>
                      回到第一页
                    </Button>
                  ) : undefined
                }
              />
            }
          />

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 sm:px-5">
            <p className="text-xs text-ink-3">
              {total ? `第 ${currentPage + 1} / ${pageCount} 页` : "没有可翻页的数据"}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                disabled={currentPage === 0}
                onClick={() => setPage(Math.max(0, currentPage - 1))}
              >
                <ChevronLeft size={13} aria-hidden="true" />
                上一页
              </Button>
              <Button
                size="sm"
                disabled={currentPage + 1 >= pageCount}
                onClick={() => setPage(Math.min(pageCount - 1, currentPage + 1))}
              >
                下一页
                <ChevronRight size={13} aria-hidden="true" />
              </Button>
            </div>
          </div>
        </>
      )}
      {showJumpToLatest ? (
        <div className="pointer-events-none fixed inset-x-0 bottom-5 z-40 flex justify-end px-4">
          <Button
            size="sm"
            variant="secondary"
            className="pointer-events-auto h-9 gap-1.5 shadow-overlay"
            onClick={jumpToLatestPage}
          >
            <ArrowDown size={13} aria-hidden="true" />
            跳到最新
          </Button>
        </div>
      ) : null}
    </section>
  );
}
