import { useEffect, useRef, useState } from "react";
import { ArrowDown, Pause, Play, SlidersHorizontal, Trash2 } from "lucide-react";

import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { RowActionsMenu } from "../../components/ui/DropdownMenu";
import { EmptyState } from "../../components/ui/EmptyState";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { ListTable } from "../../components/ui/ListTable";
import { Select } from "../../components/ui/Input";
import { SearchInput } from "../../components/ui/SearchInput";
import { Switch } from "../../components/ui/Switch";
import { cn } from "../../lib/cn";
import { formatClock } from "../../lib/format";
import {
  PROXY_LOG_LIMIT,
  levelLabel,
  levelRank,
  parseProxyLog,
  type ProxyLogEntry,
  type ProxyLogLevel,
} from "./proxyLogs";

type StreamStatus = "connecting" | "live" | "closed" | "error";

const LEVEL_OPTIONS = [
  { value: "debug", label: "调试及以上" },
  { value: "info", label: "信息及以上" },
  { value: "warning", label: "警告及以上" },
  { value: "error", label: "仅错误" },
] as const;

function streamUrl(instanceId: string, level: ProxyLogLevel): string {
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/api/proxies/instances/${instanceId}/controller/logs?level=${level}`;
}

function statusBadge(status: StreamStatus) {
  if (status === "live") {
    return (
      <Badge tone="success" dot>
        实时
      </Badge>
    );
  }
  if (status === "connecting") {
    return (
      <Badge tone="info" dot>
        连接中
      </Badge>
    );
  }
  if (status === "error") {
    return (
      <Badge tone="danger" dot>
        连接失败
      </Badge>
    );
  }
  return <Badge tone="neutral">已断开</Badge>;
}

function logColumns(): DataTableColumn<ProxyLogEntry>[] {
  return [
    {
      key: "time",
      header: "时间",
      width: 92,
      resizable: false,
      cell: (entry) => (
        <span className="font-mono text-[11px] whitespace-nowrap text-ink-3 tabular">
          {formatClock(entry.at, true)}
        </span>
      ),
    },
    {
      key: "level",
      header: "级别",
      width: 76,
      resizable: false,
      cell: (entry) => (
        <Badge
          tone={
            entry.level === "error"
              ? "danger"
              : entry.level === "warning"
                ? "warning"
                : entry.level === "debug"
                  ? "neutral"
                  : "info"
          }
          dot={false}
        >
          {levelLabel(entry.level)}
        </Badge>
      ),
    },
    {
      key: "source",
      header: "来源",
      width: 168,
      minWidth: 120,
      cell: (entry) => (
        <div className="min-w-0">
          <span className="block truncate font-mono text-[11px] text-ink-3">
            {entry.source || entry.kind || "—"}
          </span>
          {entry.kind && entry.source ? (
            <span className="block text-[10px] text-ink-3">{entry.kind}</span>
          ) : null}
        </div>
      ),
    },
    {
      key: "target",
      header: "目标",
      width: 220,
      minWidth: 150,
      cell: (entry) => (
        <span
          className="block truncate font-mono text-xs text-ink"
          title={entry.message}
        >
          {entry.target || entry.message || "—"}
        </span>
      ),
    },
    {
      key: "rule",
      header: "规则",
      width: 190,
      minWidth: 140,
      cell: (entry) => (
        <span className="block truncate text-xs text-ink-2" title={entry.rule}>
          {entry.rule || "—"}
        </span>
      ),
    },
    {
      key: "outbound",
      header: "出口",
      width: 200,
      minWidth: 150,
      cell: (entry) => (
        <span className="block truncate text-xs text-ink-2" title={entry.outbound}>
          {entry.outbound || "—"}
        </span>
      ),
    },
  ];
}

interface StreamViewProps {
  instanceId: string;
  level: ProxyLogLevel;
  onLevelChange: (level: ProxyLogLevel) => void;
  limit: number;
}

/**
 * One live `/logs` session. The parent remounts this view when the instance or
 * level changes, so the buffer starts empty without resetting state in effects.
 */
function ProxyLogStreamView({
  instanceId,
  level,
  onLevelChange,
  limit,
}: StreamViewProps) {
  const [entries, setEntries] = useState<ProxyLogEntry[]>([]);
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const [paused, setPaused] = useState(false);
  const [skipped, setSkipped] = useState(0);
  const [query, setQuery] = useState("");
  const [follow, setFollow] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const pausedRef = useRef(false);
  const followRef = useRef(true);
  const scrollerRef = useRef<HTMLDivElement | null>(null);
  const nextIdRef = useRef(0);
  const pendingRef = useRef<ProxyLogEntry[]>([]);
  const skippedRef = useRef(0);

  useEffect(() => {
    pausedRef.current = paused;
  }, [paused]);

  useEffect(() => {
    followRef.current = follow;
  }, [follow]);

  useEffect(() => {
    let disposed = false;
    const socket = new WebSocket(streamUrl(instanceId, level));

    socket.onopen = () => {
      if (disposed) return;
      setStatus("live");
      // Anything buffered while paused (or before open) still belongs to this
      // session; append it once instead of dropping rows on pause.
      if (pendingRef.current.length && !pausedRef.current) {
        const queued = pendingRef.current;
        pendingRef.current = [];
        setEntries((current) => [...current, ...queued].slice(-limit));
      }
    };
    socket.onmessage = (event: MessageEvent) => {
      if (disposed) return;
      const text = typeof event.data === "string" ? event.data : "";
      if (!text) return;
      let messageLevel = level;
      let payload = text;
      try {
        const parsed = JSON.parse(text) as { type?: unknown; payload?: unknown };
        if (typeof parsed.type === "string" && parsed.type) {
          messageLevel = parsed.type as ProxyLogLevel;
        }
        if (typeof parsed.payload === "string") payload = parsed.payload;
      } catch {
        // Older mihomo builds send bare text; treat it as the requested level.
      }
      if (levelRank(messageLevel) < levelRank(level)) return;
      nextIdRef.current += 1;
      const entry = parseProxyLog(payload, messageLevel, nextIdRef.current, Date.now());
      if (pausedRef.current) {
        const next = [...pendingRef.current, entry];
        pendingRef.current = next.length > limit ? next.slice(-limit) : next;
        skippedRef.current = pendingRef.current.length;
        setSkipped(skippedRef.current);
        return;
      }
      setEntries((current) => {
        const next = [...current, entry];
        return next.length > limit ? next.slice(next.length - limit) : next;
      });
    };
    socket.onerror = () => {
      if (!disposed) setStatus("error");
    };
    socket.onclose = () => {
      if (!disposed) {
        setStatus((current) => (current === "error" ? "error" : "closed"));
      }
    };

    return () => {
      disposed = true;
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      socket.close();
    };
  }, [attempt, instanceId, level, limit]);

  const needle = query.trim().toLowerCase();
  const filtered = needle
    ? entries.filter((entry) =>
        [entry.target, entry.rule, entry.outbound, entry.source, entry.message]
          .join(" ")
          .toLowerCase()
          .includes(needle),
      )
    : entries;

  useEffect(() => {
    if (!followRef.current) return;
    const node = scrollerRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [filtered.length]);

  function handleScroll() {
    const node = scrollerRef.current;
    if (!node) return;
    const atBottom = node.scrollHeight - node.scrollTop - node.clientHeight < 24;
    if (atBottom !== followRef.current) setFollow(atBottom);
  }

  function jumpToLatest() {
    setFollow(true);
    followRef.current = true;
    const node = scrollerRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }

  function togglePause() {
    if (!paused) {
      setPaused(true);
      pausedRef.current = true;
      return;
    }
    setPaused(false);
    pausedRef.current = false;
    const queued = pendingRef.current;
    pendingRef.current = [];
    skippedRef.current = 0;
    setSkipped(0);
    if (queued.length) {
      setEntries((current) => [...current, ...queued].slice(-limit));
    }
  }

  function reconnect() {
    setStatus("connecting");
    setAttempt((value) => value + 1);
  }

  const empty =
    status === "connecting" ? (
      <EmptyState
        title="正在连接 mihomo 日志流"
        description="连接成功后，新的请求会实时出现在这里。"
      />
    ) : status === "error" ? (
      <EmptyState
        title="日志流连接失败"
        description="实例可能离线，或控制口不允许日志流；确认实例在线后重试。"
        action={
          <Button size="sm" onClick={reconnect}>
            重新连接
          </Button>
        }
      />
    ) : status === "closed" ? (
      <EmptyState
        title="日志流已断开"
        description="实例重启或控制口关闭了连接；重新连接可继续接收。"
        action={
          <Button size="sm" onClick={reconnect}>
            重新连接
          </Button>
        }
      />
    ) : needle ? (
      <EmptyState
        title="当前搜索没有匹配的日志"
        description="换一个关键词，或清空搜索查看全部日志。"
      />
    ) : (
      <EmptyState
        title="等待新的请求"
        description="mihomo 只推送连接建立后的日志；发起一次请求或等待任务访问站点即可看到。"
      />
    );

  function clearLogs() {
    pendingRef.current = [];
    skippedRef.current = 0;
    setSkipped(0);
    setEntries([]);
  }

  const mobileActions = [
    LEVEL_OPTIONS.map((option) => ({
      key: `level-${option.value}`,
      label: `级别：${option.label}`,
      hint: option.value === level ? "当前" : undefined,
      onSelect: () => onLevelChange(option.value),
    })),
    [
      {
        key: "pause",
        label: paused ? "继续接收" : "暂停接收",
        icon: paused ? (
          <Play size={14} aria-hidden="true" />
        ) : (
          <Pause size={14} aria-hidden="true" />
        ),
        onSelect: togglePause,
      },
      {
        key: "clear",
        label: "清空日志",
        icon: <Trash2 size={14} aria-hidden="true" />,
        disabled: entries.length === 0,
        onSelect: clearLogs,
      },
    ],
  ];

  return (
    <ListTable
      className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-panel border border-line"
      tableKey="proxy-request-logs"
      caption="mihomo 请求日志"
      rows={filtered}
      rowKey={(entry) => String(entry.id)}
      columns={logColumns()}
      status={
        <span className="inline-flex flex-wrap items-center gap-2">
          {statusBadge(status)}
          <span>
            {filtered.length} / {entries.length} 条{paused ? " · 已暂停" : ""}
            {skipped ? ` · 暂停期间缓存 ${skipped} 条` : ""}
          </span>
        </span>
      }
      toolbarStart={
        <>
          <label className="hidden shrink-0 items-center gap-1.5 md:flex">
            <span className="whitespace-nowrap">级别</span>
            <Select
              aria-label="日志最低级别"
              className="h-10 w-[112px] shrink-0 text-xs lg:h-8"
              value={level}
              onChange={(event) => onLevelChange(event.target.value as ProxyLogLevel)}
            >
              {LEVEL_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </label>
          <SearchInput
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onClear={() => setQuery("")}
            clearLabel="清空日志搜索"
            aria-label="搜索请求日志"
            placeholder="搜索目标、规则或出口"
            density="sm"
            className="min-w-0 flex-1 sm:w-[200px] sm:flex-none"
          />
        </>
      }
      toolbarEnd={
        <>
          <div className="hidden items-center gap-2 md:flex">
            <Button size="sm" variant="secondary" onClick={togglePause}>
              {paused ? (
                <Play size={13} aria-hidden="true" />
              ) : (
                <Pause size={13} aria-hidden="true" />
              )}
              {paused ? "继续" : "暂停"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={entries.length === 0}
              onClick={clearLogs}
            >
              <Trash2 size={13} aria-hidden="true" />
              清空
            </Button>
          </div>
          <div className="md:hidden">
            <RowActionsMenu
              label="日志筛选与操作"
              groups={mobileActions}
              trigger={
                <Button size="sm" variant="secondary">
                  <SlidersHorizontal size={13} aria-hidden="true" />
                  筛选与操作
                </Button>
              }
            />
          </div>
        </>
      }
      empty={empty}
      defaultDensity="compact"
      showViewToggle={false}
      toolbarActionsClassName="w-full sm:w-auto"
      mobileCards
      cardTitleKey="target"
      mobileCardsBreakpoint={560}
      manualSorting
      headerTopClassName="top-0"
      scrollerClassName={cn("list-scroll min-h-0 flex-1 overflow-y-auto")}
      scrollContainerRef={scrollerRef}
      onScrollerScroll={handleScroll}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2 text-[11px] text-ink-3">
          <span className="min-w-0 flex-1">
            来自 mihomo /logs 实时流；仅本次打开期间保留最近 {limit} 条，不写入服务端。
          </span>
          <div className="flex items-center gap-2 text-xs text-ink-3">
            <Switch checked={follow} label="自动跟随最新日志" onChange={setFollow} />
            <span>跟随</span>
            {!follow ? (
              <Button
                size="sm"
                variant="secondary"
                className="h-8"
                onClick={jumpToLatest}
              >
                <ArrowDown size={13} aria-hidden="true" />
                跳到最新
              </Button>
            ) : null}
          </div>
        </div>
      }
    />
  );
}

interface ProxyRequestLogsProps {
  instanceId: string;
}

/** Level state lives above the stream so changing it restarts the session. */
export function ProxyRequestLogs({ instanceId }: ProxyRequestLogsProps) {
  const [level, setLevel] = useState<ProxyLogLevel>("info");

  return (
    <div
      className="flex h-[clamp(420px,62dvh,760px)] min-h-0 flex-col"
      role="tabpanel"
      aria-label="请求日志"
    >
      <ProxyLogStreamView
        key={`${instanceId}:${level}`}
        instanceId={instanceId}
        level={level}
        onLevelChange={setLevel}
        limit={PROXY_LOG_LIMIT}
      />
    </div>
  );
}
