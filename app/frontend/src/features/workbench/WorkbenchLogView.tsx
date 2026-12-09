import * as Dialog from "@radix-ui/react-dialog";
import { useVirtualizer } from "@tanstack/react-virtual";
import {
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  CircleAlert,
  Copy,
  ExternalLink,
  Info,
  TriangleAlert,
  X,
} from "lucide-react";
import {
  useDeferredValue,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import type { TaskEventItem } from "../../lib/api";
import { cn } from "../../lib/cn";
import { Button } from "../../components/ui/Button";
import { CodeViewer } from "../../components/ui/CodeViewer";
import { ColumnResizeHandle } from "../../components/ui/ColumnResizeHandle";
import {
  useColumnWidths,
  type ColumnWidthSpec,
} from "../../components/ui/columnResize";
import { PagePreviewLink } from "../preview/PagePreviewProvider";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { SearchInput } from "../../components/ui/SearchInput";
import { Switch } from "../../components/ui/Switch";
import type { ToastTone } from "../../components/ui/Toast";
import { useTaskEventLog } from "./useTaskEventLog";
import {
  TASK_LOG_LEVEL_CLASSES,
  TASK_LOG_LEVEL_LABELS,
  eventLevel,
  eventLevelMatches,
  eventMatchesQuery,
  eventProxyLabel,
  eventProxyTitle,
  eventRequestStatusLabel,
  eventRequestStatusTone,
  eventRequestStatusTitle,
  eventResult,
  eventTarget,
  eventTime,
  eventTitle,
  eventType,
  eventTypeOptions,
  eventUrl,
  rawEventJson,
  type TaskLogLevelFilter,
} from "./taskLog";

const DATE_KEY = "ecom.workbench.log-show-date.v1";
const WRAP_KEY = "ecom.workbench.log-wrap.v1";
const ORDER_KEY = "ecom.workbench.log-order.v1";
const COLUMN_STORAGE_KEY = "ecom.table.workbench-log.columns.v1";
const ROW_HEIGHT = 24;
const AT_LATEST_THRESHOLD = 24;

type LogOrder = "newest" | "oldest";

interface LogColumnSpec extends ColumnWidthSpec {
  label: string;
  header: string;
  align?: "right";
}

const LOG_COLUMNS: LogColumnSpec[] = [
  {
    key: "seq",
    label: "#",
    header: "#",
    defaultWidth: 48,
    minWidth: 40,
    maxWidth: 80,
    resizable: false,
  },
  {
    key: "time",
    label: "时间",
    header: "时间",
    defaultWidth: 76,
    minWidth: 76,
    maxWidth: 200,
    resizable: true,
  },
  {
    key: "level",
    label: "级别",
    header: "级别",
    defaultWidth: 56,
    minWidth: 48,
    maxWidth: 90,
    resizable: true,
  },
  {
    key: "event",
    label: "事件",
    header: "事件",
    defaultWidth: 118,
    minWidth: 80,
    maxWidth: 240,
    resizable: true,
  },
  {
    key: "target",
    label: "对象／URL",
    header: "对象／URL",
    defaultWidth: 190,
    minWidth: 120,
    maxWidth: 720,
    resizable: true,
  },
  {
    key: "status",
    label: "状态",
    header: "状态",
    defaultWidth: 64,
    minWidth: 48,
    maxWidth: 120,
    resizable: true,
  },
  {
    key: "proxy",
    label: "代理出口",
    header: "代理出口",
    defaultWidth: 168,
    minWidth: 96,
    maxWidth: 340,
    resizable: true,
  },
  {
    key: "result",
    label: "结果",
    header: "结果",
    defaultWidth: 170,
    minWidth: 120,
    maxWidth: 400,
    resizable: true,
  },
];

const STATUS_TONE_CLASSES = {
  ok: "bg-success-soft text-success",
  warn: "bg-warning-soft text-warning",
  error: "bg-danger-soft text-danger",
  neutral: "bg-surface-muted text-ink-3",
} as const;

function readStoredOrder(): LogOrder {
  try {
    return window.localStorage.getItem(ORDER_KEY) === "oldest" ? "oldest" : "newest";
  } catch {
    return "newest";
  }
}

function writeStoredOrder(value: LogOrder) {
  try {
    window.localStorage.setItem(ORDER_KEY, value);
  } catch {
    // Ignore storage quota/private browsing failures; the selection still works.
  }
}

function isAtLatestPosition(element: HTMLDivElement, order: LogOrder): boolean {
  if (element.scrollHeight <= element.clientHeight + AT_LATEST_THRESHOLD) {
    return true;
  }
  if (order === "newest") {
    return element.scrollTop <= AT_LATEST_THRESHOLD;
  }
  return (
    element.scrollHeight - element.scrollTop - element.clientHeight <=
    AT_LATEST_THRESHOLD
  );
}

function useMediaFlag(query: string): boolean {
  const [matches, setMatches] = useState(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return window.matchMedia(query).matches;
  });
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const media = window.matchMedia(query);
    const update = () => setMatches(media.matches);
    update();
    media.addEventListener?.("change", update);
    return () => media.removeEventListener?.("change", update);
  }, [query]);
  return matches;
}

function readStoredFlag(key: string): boolean {
  try {
    return window.localStorage.getItem(key) === "1";
  } catch {
    return false;
  }
}

function writeStoredFlag(key: string, value: boolean) {
  try {
    window.localStorage.setItem(key, value ? "1" : "0");
  } catch {
    // Ignore storage quota/private browsing failures; the toggle still works.
  }
}

function LevelIcon({ level }: { level: ReturnType<typeof eventLevel> }) {
  if (level === "error") return <CircleAlert size={12} aria-hidden="true" />;
  if (level === "warn") return <TriangleAlert size={12} aria-hidden="true" />;
  if (level === "ok") return <CheckCircle2 size={12} aria-hidden="true" />;
  return <Info size={12} aria-hidden="true" />;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function Highlight({ text, query }: { text: string; query: string }) {
  const needle = query.trim();
  if (!needle) return <>{text}</>;
  const parts = text.split(new RegExp(`(${escapeRegExp(needle)})`, "ig"));
  return (
    <>
      {parts.map((part, index) =>
        part.toLowerCase() === needle.toLowerCase() ? (
          <mark
            key={`${part}-${index}`}
            className="rounded-[2px] bg-warning-soft px-0.5 text-inherit"
          >
            {part}
          </mark>
        ) : (
          <span key={`${part}-${index}`}>{part}</span>
        ),
      )}
    </>
  );
}

interface WorkbenchLogViewProps {
  taskId: string | null;
  active: boolean;
  showToast: (tone: ToastTone, text: string) => void;
}

export function WorkbenchLogView({ taskId, active, showToast }: WorkbenchLogViewProps) {
  const log = useTaskEventLog(taskId, active);
  const scrollRef = useRef<HTMLDivElement>(null);
  const headerViewportRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const pendingAnchor = useRef<number | null>(null);
  const columnWidths = useColumnWidths(COLUMN_STORAGE_KEY, LOG_COLUMNS);
  const [showDate, setShowDate] = useState(() => readStoredFlag(DATE_KEY));
  const [wrap, setWrap] = useState(() => readStoredFlag(WRAP_KEY));
  const [order, setOrder] = useState<LogOrder>(readStoredOrder);
  const [follow, setFollow] = useState(active);
  const [atLatest, setAtLatest] = useState(true);
  const [unseenAfter, setUnseenAfter] = useState(-1);
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query);
  const [levelFilter, setLevelFilter] = useState<TaskLogLevelFilter>("all");
  const [eventFilter, setEventFilter] = useState("");
  const [detail, setDetail] = useState<TaskEventItem | null>(null);
  const compact = useMediaFlag("(max-width: 1023px)");
  const narrow = useMediaFlag("(max-width: 639px)");
  const newestSeq = log.items.at(-1)?.seq ?? 0;

  const visibleColumns = useMemo(
    () =>
      LOG_COLUMNS.filter((column) => {
        if (narrow) return ["time", "level", "target"].includes(column.key);
        if (compact) {
          return ["time", "level", "target", "status", "result"].includes(column.key);
        }
        return true;
      }),
    [compact, narrow],
  );

  function effectiveColumnWidth(column: LogColumnSpec): number {
    const stored = columnWidths.widths[column.key] ?? column.defaultWidth;
    if (column.key === "time" && stored === column.defaultWidth && showDate) {
      return 138;
    }
    return stored;
  }

  const tableMinWidth = visibleColumns.reduce((sum, column) => {
    if (narrow && column.key === "target") return sum;
    return sum + effectiveColumnWidth(column);
  }, 0);

  const gridTemplateColumns = `${visibleColumns
    .map((column) =>
      narrow && column.key === "target"
        ? "minmax(0,1fr)"
        : `var(--log-col-${column.key})`,
    )
    .join(" ")}${narrow ? "" : " minmax(0,1fr)"}`;

  const columnIndex = Object.fromEntries(
    visibleColumns.map((column, index) => [column.key, index + 1]),
  ) as Record<string, number>;

  const columnVars = {
    ...Object.fromEntries(
      LOG_COLUMNS.map((column) => [
        `--log-col-${column.key}`,
        `${effectiveColumnWidth(column)}px`,
      ]),
    ),
    "--log-table-min-width": `${tableMinWidth}px`,
  } as CSSProperties;

  const typeOptions = useMemo(() => eventTypeOptions(log.items), [log.items]);
  const filtered = useMemo(
    () =>
      log.items.filter((event) => {
        if (!eventLevelMatches(eventLevel(event), levelFilter)) return false;
        if (eventFilter && eventType(event) !== eventFilter) return false;
        return eventMatchesQuery(event, deferredQuery);
      }),
    [deferredQuery, eventFilter, levelFilter, log.items],
  );
  const ordered = useMemo(
    () => (order === "newest" ? [...filtered].reverse() : filtered),
    [filtered, order],
  );
  const newCount =
    follow || !active || unseenAfter < 0
      ? 0
      : log.items.filter((event) => event.seq > unseenAfter).length;
  const virtualized = ordered.length > 100;

  // TanStack Virtual exposes imperative methods that React Compiler cannot memoize.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: ordered.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => (wrap ? 40 : ROW_HEIGHT),
    overscan: 20,
    measureElement: wrap
      ? (element) => element.getBoundingClientRect().height
      : undefined,
  });

  useLayoutEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    if (follow) {
      element.scrollTop = order === "newest" ? 0 : element.scrollHeight;
      setAtLatest(true);
      return;
    }
    setAtLatest(isAtLatestPosition(element, order));
  }, [deferredQuery, eventFilter, follow, levelFilter, order, ordered.length]);

  useLayoutEffect(() => {
    const anchor = pendingAnchor.current;
    if (anchor == null || !scrollRef.current) return;
    scrollRef.current.scrollTop = scrollRef.current.scrollHeight - anchor;
    pendingAnchor.current = null;
  }, [log.items.length]);

  function handleScroll() {
    const element = scrollRef.current;
    if (!element) return;
    const header = headerViewportRef.current;
    if (header) header.scrollLeft = element.scrollLeft;
    const atLatestNow = isAtLatestPosition(element, order);
    setAtLatest(atLatestNow);
    if (atLatestNow) return;
    if (follow) {
      setFollow(false);
      setUnseenAfter(newestSeq);
    }
  }

  function scrollToLatest() {
    const element = scrollRef.current;
    if (!element) return;
    element.scrollTop = order === "newest" ? 0 : element.scrollHeight;
    setAtLatest(true);
  }

  function jumpToLatest() {
    setFollow(true);
    setUnseenAfter(newestSeq);
    scrollToLatest();
  }

  function changeFollow(next: boolean) {
    setFollow(next);
    setUnseenAfter(newestSeq);
    if (next) scrollToLatest();
  }

  function changeOrder(next: LogOrder) {
    setOrder(next);
    writeStoredOrder(next);
    setUnseenAfter(newestSeq);
    const element = scrollRef.current;
    if (!element) return;
    element.scrollTop = next === "newest" ? 0 : element.scrollHeight;
    setAtLatest(true);
  }

  function previewColumn(key: string, width: number) {
    const root = panelRef.current;
    if (!root) return;
    const total = visibleColumns.reduce((sum, column) => {
      if (narrow && column.key === "target") return sum;
      return sum + (column.key === key ? width : effectiveColumnWidth(column));
    }, 0);
    root.style.setProperty(`--log-col-${key}`, `${width}px`);
    root.style.setProperty("--log-table-min-width", `${total}px`);
  }

  function resetColumn(key: string) {
    const column = LOG_COLUMNS.find((item) => item.key === key);
    if (!column) return;
    columnWidths.commit(
      key,
      column.key === "time" && showDate ? 138 : column.defaultWidth,
    );
  }

  async function loadOlder() {
    if (follow) {
      setFollow(false);
      setUnseenAfter(newestSeq);
    }
    const element = scrollRef.current;
    if (element && order === "oldest") {
      pendingAnchor.current = element.scrollHeight - element.scrollTop;
    } else {
      pendingAnchor.current = null;
    }
    await log.loadOlder();
  }

  function toggleDate(next: boolean) {
    setShowDate(next);
    writeStoredFlag(DATE_KEY, next);
  }

  function toggleWrap(next: boolean) {
    setWrap(next);
    writeStoredFlag(WRAP_KEY, next);
  }

  async function copy(value: string, label: string) {
    if (!value) return;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(value);
      } else {
        const textarea = document.createElement("textarea");
        textarea.value = value;
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        const copied = document.execCommand("copy");
        textarea.remove();
        if (!copied) throw new Error("浏览器拒绝复制");
      }
      showToast("success", `${label}已复制。`);
    } catch {
      showToast("error", "复制失败；请检查浏览器剪贴板权限。");
    }
  }

  function copyVisible() {
    void copy(
      ordered.map(rawEventJson).join("\n"),
      `已加载的 ${ordered.length} 行日志`,
    );
  }

  function renderRow(event: TaskEventItem, index: number, top: number | null) {
    const level = eventLevel(event);
    const target = eventTarget(event);
    const result = eventResult(event);
    const url = eventUrl(event);
    const isRequest = event.event === "item_finished";
    const status = eventRequestStatusLabel(event);
    const statusTone = eventRequestStatusTone(event);
    return (
      <div
        key={event.seq}
        role="row"
        aria-rowindex={index + 2}
        data-index={index}
        ref={top == null ? undefined : virtualizer.measureElement}
        tabIndex={0}
        onClick={() => setDetail(event)}
        onKeyDown={(keyboardEvent: ReactKeyboardEvent<HTMLDivElement>) => {
          if (keyboardEvent.target !== keyboardEvent.currentTarget) return;
          if (keyboardEvent.key !== "Enter" && keyboardEvent.key !== " ") return;
          keyboardEvent.preventDefault();
          setDetail(event);
        }}
        className={cn(
          "grid w-full cursor-pointer items-center gap-2 border-b border-line/50 px-2.5 text-left font-mono text-[11px] leading-5 text-ink-2 hover:bg-surface-muted focus-visible:bg-accent-soft focus-visible:ring-2 focus-visible:ring-accent/40 focus-visible:outline-none",
          top != null && "absolute left-0 top-0",
          wrap && "whitespace-pre-wrap break-all",
        )}
        style={{
          gridTemplateColumns,
          minWidth: "var(--log-table-min-width)",
          transform: top == null ? undefined : `translateY(${top}px)`,
          minHeight: wrap ? undefined : ROW_HEIGHT,
        }}
      >
        {!compact ? (
          <div
            role="cell"
            aria-colindex={columnIndex.seq}
            className={cn(
              "text-[10px] tabular text-ink-3",
              wrap ? "break-all" : "truncate",
            )}
          >
            {event.seq}
          </div>
        ) : null}
        <div
          role="cell"
          aria-colindex={columnIndex.time}
          className="truncate tabular text-ink-3"
          title={eventTitle(event)}
        >
          {eventTime(event, showDate)}
        </div>
        <div
          role="cell"
          aria-colindex={columnIndex.level}
          className={cn(
            "inline-flex items-center gap-1 font-semibold",
            TASK_LOG_LEVEL_CLASSES[level],
          )}
        >
          <LevelIcon level={level} />
          {TASK_LOG_LEVEL_LABELS[level]}
        </div>
        {!compact ? (
          <div
            role="cell"
            aria-colindex={columnIndex.event}
            className={cn(wrap ? "break-all" : "truncate")}
            title={eventType(event)}
          >
            {eventType(event)}
          </div>
        ) : null}
        <div
          role="cell"
          aria-colindex={columnIndex.target}
          className={cn(
            "flex min-w-0 items-center gap-1",
            wrap ? "whitespace-pre-wrap break-all" : "truncate",
          )}
          title={url || target}
        >
          {narrow && isRequest ? (
            <span
              className={cn(
                "shrink-0 rounded px-1 text-[10px] font-semibold",
                STATUS_TONE_CLASSES[statusTone],
              )}
              title={eventRequestStatusTitle(event)}
            >
              {status}
            </span>
          ) : null}
          <span
            className={cn(
              "min-w-0",
              wrap ? "whitespace-pre-wrap break-all" : "truncate",
            )}
          >
            <Highlight text={target} query={deferredQuery} />
          </span>
        </div>
        {!narrow ? (
          <div
            role="cell"
            aria-colindex={columnIndex.status}
            className="min-w-0"
            title={eventRequestStatusTitle(event)}
          >
            {isRequest ? (
              <span
                className={cn(
                  "inline-flex rounded px-1 text-[10px] font-semibold",
                  STATUS_TONE_CLASSES[statusTone],
                )}
              >
                {status}
              </span>
            ) : (
              <span className="text-ink-3">—</span>
            )}
          </div>
        ) : null}
        {!compact ? (
          <div
            role="cell"
            aria-colindex={columnIndex.proxy}
            className={cn(
              "min-w-0",
              wrap ? "whitespace-pre-wrap break-all" : "truncate",
            )}
            title={eventProxyTitle(event)}
          >
            <Highlight text={eventProxyLabel(event)} query={deferredQuery} />
          </div>
        ) : null}
        {!narrow ? (
          <div
            role="cell"
            aria-colindex={columnIndex.result}
            className={cn(
              "min-w-0",
              wrap ? "whitespace-pre-wrap break-all" : "truncate",
            )}
            title={result}
          >
            <Highlight text={result} query={deferredQuery} />
          </div>
        ) : null}
      </div>
    );
  }

  if (!taskId) {
    return (
      <p className="px-2.5 py-4 text-xs text-ink-3">
        从左侧或最近运行选择一条运行，查看运行日志。
      </p>
    );
  }

  return (
    <div
      ref={panelRef}
      className="flex min-h-0 flex-1 flex-col"
      role="tabpanel"
      aria-label="运行日志"
      style={columnVars}
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-line px-2.5 py-1.5 text-[11px] text-ink-3">
        <span className="inline-flex items-center gap-1.5">
          <Switch checked={follow} label="自动跟随" onChange={changeFollow} />
          <span className="text-ink-2">自动跟随</span>
          <span
            className={cn(
              "inline-flex items-center gap-1",
              follow ? "text-success" : "text-warning",
            )}
            role="status"
          >
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                follow ? "bg-success" : "bg-warning",
              )}
              aria-hidden="true"
            />
            {follow ? "正在跟随" : "已暂停"}
          </span>
        </span>
        <label className="inline-flex items-center gap-1">
          <span>排序</span>
          <select
            aria-label="日志排序"
            className="h-6 rounded-control border border-line bg-surface px-1 text-[11px] text-ink-2"
            value={order}
            onChange={(event) => changeOrder(event.target.value as LogOrder)}
          >
            <option value="newest">最新在上</option>
            <option value="oldest">最旧在上</option>
          </select>
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1 select-none">
          <input
            type="checkbox"
            className="h-3 w-3 accent-accent"
            checked={showDate}
            onChange={(event) => toggleDate(event.target.checked)}
          />
          显示日期
        </label>
        <label className="inline-flex cursor-pointer items-center gap-1 select-none">
          <input
            type="checkbox"
            className="h-3 w-3 accent-accent"
            checked={wrap}
            onChange={(event) => toggleWrap(event.target.checked)}
          />
          换行
        </label>
        <select
          aria-label="日志级别筛选"
          className="h-6 rounded-control border border-line bg-surface px-1 text-[11px] text-ink-2"
          value={levelFilter}
          onChange={(event) => setLevelFilter(event.target.value as TaskLogLevelFilter)}
        >
          <option value="all">全部级别</option>
          <option value="problem">仅问题</option>
          <option value="error">ERR</option>
          <option value="warn">WARN</option>
          <option value="ok">OK</option>
          <option value="info">INFO</option>
        </select>
        <select
          aria-label="日志事件筛选"
          className="h-6 max-w-40 rounded-control border border-line bg-surface px-1 text-[11px] text-ink-2"
          value={eventFilter}
          onChange={(event) => setEventFilter(event.target.value)}
        >
          <option value="">全部事件</option>
          {typeOptions.map((type) => (
            <option key={type} value={type}>
              {type}
            </option>
          ))}
        </select>
        <SearchInput
          className="min-w-40 flex-1"
          density="sm"
          inputClassName="h-6 text-[11px]"
          value={query}
          placeholder="搜索 URL、状态码或错误"
          aria-label="搜索运行日志"
          onChange={(event) => setQuery(event.target.value)}
          onClear={() => setQuery("")}
          clearLabel="清除运行日志搜索"
        />
        <Button
          size="sm"
          variant="secondary"
          className="h-6 px-2 text-[11px]"
          onClick={copyVisible}
          disabled={ordered.length === 0}
        >
          <Copy size={12} aria-hidden="true" />
          复制
        </Button>
      </div>

      <div
        role="table"
        aria-label="运行日志"
        aria-rowcount={ordered.length + 1}
        aria-colcount={visibleColumns.length}
        className="flex min-h-0 flex-1 flex-col"
      >
        <div
          ref={headerViewportRef}
          role="rowgroup"
          className="shrink-0 overflow-hidden border-b border-line bg-surface"
        >
          <div
            role="row"
            aria-rowindex={1}
            className="grid h-9 items-center gap-2 px-2.5 text-[10.5px] font-medium text-ink-3"
            style={{
              gridTemplateColumns,
              minWidth: "var(--log-table-min-width)",
            }}
          >
            {visibleColumns.map((column, index) => (
              <div
                key={column.key}
                role="columnheader"
                aria-colindex={index + 1}
                className={cn(
                  "relative flex h-full min-w-0 items-center",
                  column.align === "right" && "justify-end",
                )}
                title={
                  column.key === "status"
                    ? "请求状态码"
                    : column.key === "proxy"
                      ? "最终尝试的代理入口（脱敏）；不区分同一入口后的上游节点"
                      : column.key === "result"
                        ? "状态、引擎与耗时"
                        : column.label
                }
              >
                <span className="truncate">{column.header}</span>
                {!narrow && column.resizable ? (
                  <ColumnResizeHandle
                    label={column.label}
                    width={effectiveColumnWidth(column)}
                    minWidth={column.minWidth}
                    maxWidth={column.maxWidth}
                    showLine={index < visibleColumns.length - 1}
                    onPreview={(width) => previewColumn(column.key, width)}
                    onCommit={(width) => columnWidths.commit(column.key, width)}
                    onReset={() => resetColumn(column.key)}
                  />
                ) : null}
              </div>
            ))}
            {!narrow ? <div aria-hidden="true" /> : null}
          </div>
        </div>

        <div className="relative min-h-0 flex-1" role="presentation">
          <div
            ref={scrollRef}
            role="rowgroup"
            aria-label="运行日志行"
            className="h-full overflow-auto overscroll-contain"
            onScroll={handleScroll}
          >
            {log.loading ? (
              <p className="px-2.5 py-4 text-xs text-ink-3" role="status">
                正在读取运行日志…
              </p>
            ) : log.error && !log.items.length ? (
              <div className="p-2">
                <ErrorNotice
                  title="读取运行日志失败"
                  message={log.error}
                  onRetry={log.retry}
                  compact
                />
              </div>
            ) : !log.items.length ? (
              <p className="px-2.5 py-4 text-xs text-ink-3">
                这次运行还没有事件；运行开始后会自动刷新。
              </p>
            ) : !filtered.length ? (
              <p className="px-2.5 py-4 text-xs text-ink-3">
                没有匹配的日志；清空搜索或调整筛选后再看。
              </p>
            ) : (
              <div
                className={cn(
                  virtualized ? "relative w-full" : "w-full",
                  !virtualized && !atLatest && "pb-12",
                )}
                style={
                  virtualized
                    ? { height: virtualizer.getTotalSize() + (atLatest ? 0 : 48) }
                    : undefined
                }
              >
                {virtualized
                  ? virtualizer.getVirtualItems().map((virtualRow) => {
                      const event = ordered[virtualRow.index];
                      return event
                        ? renderRow(event, virtualRow.index, virtualRow.start)
                        : null;
                    })
                  : ordered.map((event, index) => renderRow(event, index, null))}
              </div>
            )}
          </div>
          {!atLatest ? (
            <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex justify-end p-2.5">
              <Button
                size="sm"
                variant="secondary"
                className="pointer-events-auto h-8 gap-1.5 shadow-overlay"
                onClick={jumpToLatest}
              >
                {order === "newest" ? (
                  <ArrowUp size={13} aria-hidden="true" />
                ) : (
                  <ArrowDown size={13} aria-hidden="true" />
                )}
                {newCount > 0 ? `${newCount} 条新事件 · 跳到最新` : "跳到最新"}
              </Button>
            </div>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line bg-surface-muted px-2.5 py-1 text-[10.5px] text-ink-3">
        <span>
          已加载 <b className="text-ink-2 tabular">{log.items.length}</b> / 共{" "}
          <b className="text-ink-2 tabular">{log.total}</b>
        </span>
        {filtered.length !== log.items.length ? (
          <span>
            筛选 <b className="text-ink-2 tabular">{filtered.length}</b>
          </span>
        ) : null}
        <span>
          {log.stream === "live"
            ? "实时"
            : log.stream === "polling"
              ? "轮询回退"
              : log.stream === "ended"
                ? "已结束"
                : log.stream === "error"
                  ? "读取失败"
                  : "连接中"}
        </span>
        {log.hasMore ? (
          <Button
            size="sm"
            variant="secondary"
            className="h-6 px-2 text-[10.5px]"
            onClick={() => void loadOlder()}
            disabled={log.loadingOlder || log.windowFull}
            title={log.windowFull ? "已到窗口上限" : "加载更早的 500 条"}
          >
            {log.loadingOlder ? "加载中…" : log.windowFull ? "窗口已满" : "加载更早"}
          </Button>
        ) : null}
        <span className="ml-auto inline-flex items-center gap-1">
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              follow ? "bg-success" : "bg-warning",
            )}
            aria-hidden="true"
          />
          {follow ? "正在跟随" : "已暂停跟随"}
        </span>
      </div>

      <Dialog.Root
        open={Boolean(detail)}
        onOpenChange={(open) => {
          if (!open) setDetail(null);
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/55" />
          <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex max-h-[92vh] w-[min(760px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay">
            <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
              <div>
                <Dialog.Title className="text-sm font-semibold text-ink">
                  事件详情
                </Dialog.Title>
                <Dialog.Description className="mt-0.5 text-[11px] text-ink-3">
                  {detail
                    ? `#${detail.seq} · ${eventTitle(detail)} · ${eventTarget(detail)}`
                    : ""}
                </Dialog.Description>
              </div>
              <Dialog.Close asChild>
                <button
                  type="button"
                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                  aria-label="关闭事件详情"
                >
                  <X size={15} aria-hidden="true" />
                </button>
              </Dialog.Close>
            </div>
            <div className="min-h-0 flex-1 overflow-auto bg-surface-muted/50 p-3">
              <CodeViewer
                code={detail ? rawEventJson(detail) : ""}
                language="json"
                fileName="event.json"
                meta={detail ? `#${detail.seq}` : undefined}
                ariaLabel="事件原始 JSON"
                maxHeight="60vh"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-2.5">
              <Button
                size="sm"
                onClick={() => detail && void copy(rawEventJson(detail), "原始事件")}
              >
                <Copy size={13} aria-hidden="true" />
                复制原始行
              </Button>
              {detail && eventUrl(detail) ? (
                <>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void copy(eventUrl(detail), "事件 URL")}
                  >
                    复制 URL
                  </Button>
                  <PagePreviewLink
                    className="inline-flex h-8 items-center gap-1 text-xs text-accent hover:underline"
                    href={eventUrl(detail)}
                    taskId={taskId}
                    onBeforeOpen={() => setDetail(null)}
                  >
                    <ExternalLink size={13} aria-hidden="true" />
                    打开来源页
                  </PagePreviewLink>
                </>
              ) : null}
              <span className="ml-auto text-[11px] text-ink-3">
                {log.stream === "live" ? "实时日志" : "已加载日志"}
              </span>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
