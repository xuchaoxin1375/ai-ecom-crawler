import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, Pause, Play, RefreshCw, RotateCcw, Settings } from "lucide-react";
import type { TaskAnalysis, TaskSummary } from "../../../lib/api";
import {
  formatClock,
  formatNumber,
  formatTime,
  taskStateLabel,
} from "../../../lib/format";
import { ErrorNotice } from "../../../components/ui/ErrorNotice";
import { AnalysisDataTable } from "./AnalysisDataTable";
import { DiscoveryBudget } from "./DiscoveryBudget";
import { DiscoveryPath } from "./DiscoveryPath";
import { FailureBreakdown } from "./FailureBreakdown";
import { TaskRuntimeFacts } from "./TaskRuntimeFacts";
import { ThroughputChart } from "./ThroughputChart";
import {
  DEFAULT_VISIBILITY,
  ITEM_SERIES,
  REQUEST_SERIES,
  durationSeconds,
  formatPercent,
  formatRate,
  formatRunDuration,
  formatWindowDuration,
  isActiveState,
  itemTotal,
  localDateTimeToIso,
  requestReasonLabel,
  requestTotal,
  toLocalDateTimeInput,
  type AnalysisMode,
  type AxisMode,
  type ChartMode,
  type LineMode,
  type SeriesVisibility,
  type WindowUnit,
} from "./analysis";
import { useRunAnalysis } from "./useRunAnalysis";
import { RunAnalysisSkeleton } from "./RunAnalysisSkeleton";
import { useDelayedFlag } from "../../../lib/liveRefresh";

interface RunAnalysisPanelProps {
  task: TaskSummary;
}

type WindowChoice = "auto" | "full" | "1800" | "900" | "300" | "duration" | "custom";
type BucketChoice = "auto" | "60" | "300";

const WINDOW_OPTIONS: { value: WindowChoice; label: string }[] = [
  { value: "auto", label: "自动" },
  { value: "full", label: "全览" },
  { value: "1800", label: "最近 30 分钟" },
  { value: "900", label: "最近 15 分钟" },
  { value: "300", label: "最近 5 分钟" },
  { value: "duration", label: "最近时长" },
  { value: "custom", label: "自定义区间" },
];

const BUCKET_OPTIONS: { value: BucketChoice; label: string }[] = [
  { value: "auto", label: "自动" },
  { value: "60", label: "1 分钟" },
  { value: "300", label: "5 分钟" },
];

const PREFS_KEY = "ecom.runAnalysisChart.v1";

interface ChartPrefs {
  visibility: SeriesVisibility;
  chartMode: ChartMode;
  windowChoice: WindowChoice;
  bucketChoice: BucketChoice;
  lineMode: LineMode;
  lineWidth: number;
  showSymbols: boolean;
  splitX: boolean;
  animationEnabled: boolean;
  axisMode: AxisMode;
  smooth: boolean;
  smoothingBuckets: number;
  mode: AnalysisMode;
  windowDurationSeconds: number;
  windowUnit: WindowUnit;
  wheelWindow: boolean;
}

function loadPrefs(): Partial<ChartPrefs> {
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Partial<ChartPrefs>;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function visibleCountOf(visibility: SeriesVisibility): number {
  return [...ITEM_SERIES, ...REQUEST_SERIES].filter((s) => visibility[s.key]).length;
}

function Kpi({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail: string;
}) {
  return (
    <div className="rounded-panel border border-line bg-surface px-4 py-3">
      <p className="text-xs text-ink-3">{label}</p>
      <p className="mt-1 text-[22px] leading-7 font-semibold tabular text-ink">
        {value}
      </p>
      <p className="mt-0.5 text-[11px] leading-4 text-ink-3">{detail}</p>
    </div>
  );
}

function LegendChip({
  label,
  color,
  count,
  active,
  disabled,
  title,
  onClick,
}: {
  label: string;
  color: string;
  count: number;
  active: boolean;
  disabled?: boolean;
  title?: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      aria-disabled={disabled || undefined}
      title={title}
      onClick={onClick}
      className={`inline-flex min-h-11 items-center gap-2 rounded-full border px-3 text-xs transition-all sm:min-h-8 ${
        disabled
          ? "cursor-not-allowed border-line bg-surface-muted text-ink-3 opacity-60"
          : active
            ? "border-line-strong bg-surface text-ink shadow-raised hover:-translate-y-px"
            : "border-line bg-surface-muted text-ink-2 opacity-60 hover:text-ink"
      }`}
    >
      <span
        className="h-2.5 w-2.5 shrink-0 rounded-full"
        style={{ backgroundColor: color }}
        aria-hidden="true"
      />
      <span>{label}</span>
      <span className="tabular text-[11px] text-ink-3">{formatNumber(count)}</span>
    </button>
  );
}

function DiagnosticNotice({ analysis }: { analysis: TaskAnalysis }) {
  const diagnostic = analysis.diagnostics[0];
  if (!diagnostic || diagnostic.code === "request_log_truncated") return null;
  const danger = diagnostic.tone === "danger";
  return (
    <div
      className={`flex flex-wrap items-center justify-between gap-2 rounded-panel border px-4 py-3 text-sm leading-6 ${
        danger
          ? "border-danger/25 bg-danger-soft text-danger"
          : "border-warning/25 bg-warning-soft text-warning"
      }`}
      role="status"
    >
      <p>
        <strong className="font-semibold">{diagnostic.title}</strong>
        <span className="ml-2">{diagnostic.detail}</span>
      </p>
      {diagnostic.action_view === "data_failed" ? (
        <Link className="shrink-0 underline" to="?items=failed">
          查看失败项
        </Link>
      ) : diagnostic.action_view === "detail" ? (
        <Link className="shrink-0 underline" to="?view=detail">
          查看运行明细
        </Link>
      ) : null}
    </div>
  );
}

function RequestNotice({ analysis }: { analysis: TaskAnalysis }) {
  if (analysis.requests.available && !analysis.requests.truncated) return null;
  if (analysis.requests.truncated) {
    return (
      <div
        className="rounded-panel border border-warning/25 bg-warning-soft px-4 py-3 text-sm leading-6 text-warning"
        role="status"
      >
        请求记录达到容量上限，图表只覆盖已记录的部分。
      </div>
    );
  }
  return (
    <div
      className="rounded-panel border border-line bg-surface-muted px-4 py-3 text-sm leading-6 text-ink-2"
      role="status"
    >
      {requestReasonLabel(analysis.requests.reason)}
      {analysis.requests.reason === "legacy" ? (
        <span className="ml-1 text-ink-3">请求数、重试和 429 曲线只对新运行可用。</span>
      ) : null}
    </div>
  );
}

export function RunAnalysisPanel({ task }: RunAnalysisPanelProps) {
  const [prefs] = useState(loadPrefs);
  const [mode, setMode] = useState<AnalysisMode>(prefs.mode ?? "rate");
  const [chartMode, setChartMode] = useState<ChartMode>(prefs.chartMode ?? "combined");
  const [visibility, setVisibility] = useState<SeriesVisibility>({
    ...DEFAULT_VISIBILITY,
    ...(prefs.visibility ?? {}),
  });
  const [windowChoice, setWindowChoice] = useState<WindowChoice>(
    prefs.windowChoice ?? "auto",
  );
  const [bucketChoice, setBucketChoice] = useState<BucketChoice>(
    prefs.bucketChoice ?? "auto",
  );
  const [windowDurationSeconds, setWindowDurationSeconds] = useState(
    prefs.windowDurationSeconds ?? 2700,
  );
  const [windowUnit, setWindowUnit] = useState<WindowUnit>(
    prefs.windowUnit ?? "minute",
  );
  const [wheelWindow, setWheelWindow] = useState(prefs.wheelWindow ?? false);
  const wheelThrottleRef = useRef(false);
  const [customStart, setCustomStart] = useState("");
  const [customEnd, setCustomEnd] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(
    () => typeof window === "undefined" || window.innerWidth >= 768,
  );
  const [lineMode, setLineMode] = useState<LineMode>(prefs.lineMode ?? "smooth");
  const [lineWidth, setLineWidth] = useState(prefs.lineWidth ?? 2.5);
  const [showSymbols, setShowSymbols] = useState(prefs.showSymbols ?? true);
  const [splitX, setSplitX] = useState(prefs.splitX ?? false);
  const [animationEnabled, setAnimationEnabled] = useState(
    prefs.animationEnabled ?? true,
  );
  const [axisMode, setAxisMode] = useState<AxisMode>(prefs.axisMode ?? "zero");
  const [smooth, setSmooth] = useState(prefs.smooth ?? false);
  const [smoothingBuckets, setSmoothingBuckets] = useState(prefs.smoothingBuckets ?? 3);
  const [paused, setPaused] = useState(false);
  const [zoomRange, setZoomRange] = useState({ start: 0, end: 100 });
  const [zoomResetKey, setZoomResetKey] = useState(0);
  const [tableOpen, setTableOpen] = useState(false);
  const [section, setSection] = useState<"overview" | "discovery">("overview");

  const reducedMotion = useMemo(
    () =>
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    [],
  );

  useEffect(() => {
    try {
      const next: ChartPrefs = {
        visibility,
        chartMode,
        windowChoice,
        bucketChoice,
        lineMode,
        lineWidth,
        showSymbols,
        splitX,
        animationEnabled,
        axisMode,
        smooth,
        smoothingBuckets,
        mode,
        windowDurationSeconds,
        windowUnit,
        wheelWindow,
      };
      localStorage.setItem(PREFS_KEY, JSON.stringify(next));
    } catch {
      // 持久化失败不影响当前页面显示。
    }
  }, [
    visibility,
    chartMode,
    windowChoice,
    bucketChoice,
    lineMode,
    lineWidth,
    showSymbols,
    splitX,
    animationEnabled,
    axisMode,
    smooth,
    smoothingBuckets,
    mode,
    windowDurationSeconds,
    windowUnit,
    wheelWindow,
  ]);

  const active = isActiveState(task.state);
  const autoWindow = active ? 900 : null;
  const customStartIso =
    windowChoice === "custom" ? localDateTimeToIso(customStart) : null;
  const customEndIso = windowChoice === "custom" ? localDateTimeToIso(customEnd) : null;
  const rangeValid =
    windowChoice !== "custom" ||
    Boolean(customStartIso && customEndIso && customStartIso < customEndIso);
  const windowSeconds =
    windowChoice === "custom"
      ? null
      : windowChoice === "duration"
        ? windowDurationSeconds
        : windowChoice === "auto"
          ? autoWindow
          : windowChoice === "full"
            ? null
            : Number(windowChoice);
  const bucketSeconds = bucketChoice === "auto" ? null : Number(bucketChoice);
  const analysisQuery = useRunAnalysis(task, {
    windowSeconds,
    bucketSeconds,
    start: customStartIso,
    end: customEndIso,
    frozen: paused || windowChoice === "custom",
    enabled: task.state !== "DRAFT" && task.state !== "QUEUED" && rangeValid,
  });

  const analysis = analysisQuery.data;
  const showUpdating = useDelayedFlag(analysisQuery.isFetching);
  const requestsAvailable = analysis?.requests.available ?? false;
  const empty = analysis && analysis.series.points.length === 0;
  const visibleCount = visibleCountOf(visibility);
  const splitLocked = visibleCount < 2;
  const effectiveChartMode: ChartMode =
    chartMode === "split" && !splitLocked ? "split" : "combined";
  const discovery = task.task_type === "discovery";
  const recentDetail = useMemo(() => {
    if (!analysis) return "";
    const count = analysis.summary.recent_buckets ?? 0;
    const prefix = active ? "最近" : "末尾";
    return `${prefix} ${count} 个桶 · ${formatRate(
      analysis.summary.recent_throughput_per_minute,
    )} ${discovery ? "个" : "件"}/分钟`;
  }, [active, analysis, discovery]);

  function availableKeys(): Array<keyof SeriesVisibility> {
    const itemKeys = ITEM_SERIES.map((s) => s.key);
    return requestsAvailable
      ? [...itemKeys, ...REQUEST_SERIES.map((s) => s.key)]
      : itemKeys;
  }

  function applyVisibility(next: SeriesVisibility) {
    if (visibleCountOf(next) < 2) setChartMode("combined");
    setVisibility(next);
  }

  function toggleSeries(key: keyof SeriesVisibility) {
    const isItem = ITEM_SERIES.some((series) => series.key === key);
    if (!isItem && !requestsAvailable) return;
    applyVisibility({ ...visibility, [key]: !visibility[key] });
  }

  function setAllSeries(on: boolean) {
    const next = { ...visibility };
    for (const key of availableKeys()) next[key] = on;
    applyVisibility(next);
  }

  function invertSeries() {
    const next = { ...visibility };
    for (const key of availableKeys()) next[key] = !next[key];
    applyVisibility(next);
  }

  function resetZoom() {
    setZoomRange({ start: 0, end: 100 });
    setZoomResetKey((v) => v + 1);
  }

  function chooseWindow(value: WindowChoice) {
    if (value === "custom") {
      const seedStart =
        customStart ||
        toLocalDateTimeInput(analysis?.scope.started_at ?? task.started_at);
      const seedEnd =
        customEnd ||
        toLocalDateTimeInput(
          analysis?.observed_at ?? task.finished_at ?? new Date().toISOString(),
        );
      setCustomStart(seedStart);
      setCustomEnd(seedEnd);
    }
    setWindowChoice(value);
    resetZoom();
  }

  function chooseBucket(value: BucketChoice) {
    setBucketChoice(value);
    resetZoom();
  }

  function handleZoomChange(start: number, end: number) {
    setZoomRange({ start, end });
    setPaused(true);
  }

  function applyQuickRange(hours: number | null) {
    const endMs = Date.parse(analysis?.observed_at ?? "");
    const startBoundMs = Date.parse(analysis?.scope.started_at ?? "");
    if (!Number.isFinite(endMs)) return;
    const startMs =
      hours === null || !Number.isFinite(startBoundMs)
        ? startBoundMs
        : Math.max(startBoundMs, endMs - hours * 3600_000);
    if (!Number.isFinite(startMs)) return;
    setCustomStart(toLocalDateTimeInput(new Date(startMs).toISOString()));
    setCustomEnd(toLocalDateTimeInput(new Date(endMs).toISOString()));
    resetZoom();
  }

  function handleWindowAdjustFactor(factor: number) {
    if (wheelThrottleRef.current) return;
    wheelThrottleRef.current = true;
    window.setTimeout(() => {
      wheelThrottleRef.current = false;
    }, 250);
    const fallbackBase =
      windowChoice === "custom" && customStartIso && customEndIso
        ? Math.round(
            (new Date(customEndIso).getTime() - new Date(customStartIso).getTime()) /
              1000,
          )
        : (analysis?.scope.run_seconds ?? 900);
    const base = windowSeconds ?? fallbackBase;
    const next = Math.min(2592000, Math.max(60, Math.round((base * factor) / 60) * 60));
    setWindowChoice("duration");
    setWindowDurationSeconds(next);
    resetZoom();
  }

  function resumeFollow() {
    const wasPaused = paused;
    setPaused(false);
    if (wasPaused && active) void analysisQuery.refetch();
  }

  function togglePause() {
    if (paused) resumeFollow();
    else setPaused(true);
  }

  if (task.state === "DRAFT" || task.state === "QUEUED") {
    return (
      <section className="rounded-panel border border-line bg-surface px-6 py-12 text-center">
        <h2 className="text-[17px] font-semibold text-ink">运行尚未开始</h2>
        <p className="mx-auto mt-1 max-w-md text-sm leading-6 text-ink-2">
          任务开始后，这里会按时间桶展示产出、失败和请求曲线；排队阶段不画空图。
        </p>
      </section>
    );
  }

  if (!rangeValid && !analysis) {
    return (
      <section className="rounded-panel border border-line bg-surface px-6 py-12 text-center">
        <h2 className="text-[17px] font-semibold text-ink">时间区间无效</h2>
        <p className="mx-auto mt-1 max-w-md text-sm leading-6 text-ink-2">
          结束时间需晚于开始时间。请调整自定义区间，再重新读取运行分析。
        </p>
      </section>
    );
  }

  if (analysisQuery.isPending && !analysis) {
    return <RunAnalysisSkeleton />;
  }

  // A failed background refresh keeps the previous analysis on screen (with an
  // inline retry below); only a load with no data at all becomes a full error.
  if (!analysis) {
    return (
      <ErrorNotice
        title="读取运行分析失败"
        message={
          analysisQuery.error instanceof Error
            ? analysisQuery.error.message
            : "分析服务暂时不可用。"
        }
        onRetry={() => void analysisQuery.refetch()}
      />
    );
  }

  const bucketLabel = analysis.series.bucket_seconds >= 300 ? "5 分钟" : "1 分钟";
  const scopeText = `本次运行 · ${taskStateLabel(task.state)} · ${formatClock(
    analysis.observed_at,
    true,
  )} · ${bucketLabel}桶${showUpdating ? " · 更新中…" : ""}`;
  const itemUnit = discovery ? "个" : "件";
  const points = analysis.series.points;
  const zoomSlice = (() => {
    if (!points.length) return points;
    const a = Math.floor((zoomRange.start / 100) * points.length);
    const b = Math.max(a + 1, Math.ceil((zoomRange.end / 100) * points.length));
    return points.slice(a, Math.min(b, points.length));
  })();
  const crossDayRun = (() => {
    if (points.length < 2) return false;
    const a = new Date(points[0].start);
    const b = new Date(points[points.length - 1].start);
    return (
      a.getFullYear() !== b.getFullYear() ||
      a.getMonth() !== b.getMonth() ||
      a.getDate() !== b.getDate()
    );
  })();
  const fmtRangeLabel = (iso: string) => {
    if (!crossDayRun) return formatClock(iso);
    const d = new Date(iso);
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };
  const rangeStartLabel = zoomSlice.length ? fmtRangeLabel(zoomSlice[0].start) : "—";
  const rangeEndLabel = zoomSlice.length
    ? fmtRangeLabel(zoomSlice[zoomSlice.length - 1].start)
    : "—";
  const windowText =
    windowChoice === "custom"
      ? "自定义区间"
      : windowChoice === "duration"
        ? `最近 ${formatWindowDuration(windowDurationSeconds)}`
        : windowChoice === "auto"
          ? active
            ? "自动（最近 15 分钟）"
            : "整次运行"
          : windowChoice === "full"
            ? "整次运行"
            : `最近 ${Number(windowChoice) / 60} 分钟`;
  const allAvailableVisible = availableKeys().every((k) => visibility[k]);
  const anyAvailableVisible = availableKeys().some((k) => visibility[k]);

  const controlButtonClass =
    "inline-flex h-11 items-center gap-1.5 rounded-control border border-line bg-surface px-3 text-xs font-medium text-ink-2 hover:text-ink disabled:opacity-50 sm:h-8";

  return (
    <div className="space-y-5">
      {analysisQuery.isError ? (
        <ErrorNotice
          title="更新运行分析失败"
          message={
            analysisQuery.error instanceof Error
              ? `${analysisQuery.error.message} 当前显示上次读取的数据。`
              : "当前显示上次读取的数据。"
          }
          compact
          onRetry={() => void analysisQuery.refetch()}
        />
      ) : null}

      <div
        className="inline-flex rounded-control border border-line-strong bg-surface p-0.5"
        role="tablist"
        aria-label="运行分析分区"
      >
        {(
          [
            ["overview", "分析概览"],
            ["discovery", "采集路径"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={section === key}
            className={`h-11 rounded-[3px] px-3 text-xs font-medium sm:h-8 ${
              section === key
                ? "bg-accent-soft text-accent"
                : "text-ink-2 hover:text-ink"
            }`}
            onClick={() => setSection(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {section === "overview" ? (
        <>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Kpi
              label="运行时长"
              value={formatRunDuration(analysis.scope.run_seconds)}
              detail="暂停不计入累计时长"
            />
            <Kpi
              label="平均吞吐"
              value={`${formatRate(analysis.summary.average_throughput_per_minute)} ${itemUnit}/分钟`}
              detail={recentDetail}
            />
            <Kpi
              label={discovery ? "有效网址率" : "有效率"}
              value={formatPercent(analysis.summary.yield_rate)}
              detail={`${formatNumber(analysis.summary.valid)} / ${formatNumber(
                analysis.summary.processed,
              )} 已处理`}
            />
            <Kpi
              label={discovery ? "失败网址率" : "失败率"}
              value={formatPercent(analysis.summary.failure_rate)}
              detail={`${formatNumber(analysis.summary.failed)} / ${formatNumber(
                analysis.summary.processed,
              )} 已处理`}
            />
          </div>

          <TaskRuntimeFacts analysis={analysis} />

          <DiagnosticNotice analysis={analysis} />
          <RequestNotice analysis={analysis} />

          {empty ? (
            <section className="rounded-panel border border-line bg-surface px-6 py-10 text-center">
              <h2 className="text-[17px] font-semibold text-ink">
                还没有可分析的时间桶
              </h2>
              <p className="mx-auto mt-1 max-w-md text-sm leading-6 text-ink-2">
                {active
                  ? "任务已开始，等第一个工作项完成后曲线会出现。"
                  : "这次运行没有产生商品级事件；可以查看运行明细或失败项。"}
              </p>
            </section>
          ) : (
            <section className="rounded-panel border border-line bg-surface shadow-raised">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3 sm:px-5">
                <div className="min-w-0">
                  <h2 className="text-[17px] leading-6 font-semibold text-ink">
                    产出与失败
                  </h2>
                  <p className="mt-0.5 text-xs leading-5 text-ink-3">
                    <span className="mr-2">{scopeText}</span>
                  </p>
                  <p className="mt-0.5 text-xs leading-5 text-ink-3">
                    {mode === "rate"
                      ? `每个时间桶的实际${discovery ? "网址" : "商品"}数；请求指标默认关闭。`
                      : `从运行开始累计到当前时间桶；请求指标默认关闭。`}
                    {mode === "rate" && smooth
                      ? ` 图表为 ${smoothingBuckets} 桶移动均值，数据表保留原始桶值。`
                      : ""}
                    {
                      " 商品事件与请求尝试按各自开始时间入桶；暂停区间成缺口，不连线、不补零。"
                    }
                  </p>
                </div>
                <div className="flex flex-wrap items-end gap-2">
                  <label className="flex flex-col gap-1 text-[11px] text-ink-3">
                    时间窗口
                    <select
                      className="h-11 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink sm:h-8"
                      value={windowChoice}
                      onChange={(e) => chooseWindow(e.target.value as WindowChoice)}
                    >
                      {WINDOW_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-1 text-[11px] text-ink-3">
                    时间桶
                    <select
                      className="h-11 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink sm:h-8"
                      value={bucketChoice}
                      onChange={(e) => chooseBucket(e.target.value as BucketChoice)}
                    >
                      {BUCKET_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  {windowChoice === "duration" ? (
                    <>
                      <label className="flex flex-col gap-1 text-[11px] text-ink-3">
                        窗口时长
                        <input
                          type="number"
                          min="1"
                          step="any"
                          aria-label="窗口时长数值"
                          className="h-11 w-20 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink sm:h-8"
                          value={Number(
                            (
                              windowDurationSeconds /
                              (windowUnit === "hour" ? 3600 : 60)
                            ).toFixed(2),
                          )}
                          onChange={(e) =>
                            setWindowDurationSeconds(
                              durationSeconds(Number(e.target.value), windowUnit),
                            )
                          }
                        />
                      </label>
                      <div
                        className="flex h-11 items-center rounded-control border border-line bg-surface-muted p-0.5 sm:h-8"
                        role="group"
                        aria-label="窗口时长单位"
                      >
                        {(
                          [
                            ["minute", "分钟"],
                            ["hour", "小时"],
                          ] as Array<[WindowUnit, string]>
                        ).map(([value, label]) => (
                          <button
                            key={value}
                            type="button"
                            aria-pressed={windowUnit === value}
                            className={`h-full rounded-[3px] px-2 text-xs font-medium ${
                              windowUnit === value
                                ? "bg-surface text-accent shadow-raised"
                                : "text-ink-2 hover:text-ink"
                            }`}
                            onClick={() => setWindowUnit(value)}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    </>
                  ) : null}
                  <button
                    type="button"
                    className={controlButtonClass}
                    onClick={resetZoom}
                  >
                    <RotateCcw size={13} aria-hidden="true" />
                    重置视角
                  </button>
                  <button
                    type="button"
                    className={`${controlButtonClass} ${
                      paused
                        ? "border-warning/40 bg-warning-soft text-warning"
                        : "border-accent/40 bg-accent-soft text-accent"
                    }`}
                    aria-pressed={paused}
                    onClick={togglePause}
                  >
                    {paused ? (
                      <Play size={13} aria-hidden="true" />
                    ) : (
                      <Pause size={13} aria-hidden="true" />
                    )}
                    {paused ? "继续跟随" : "暂停跟随"}
                  </button>
                  <button
                    type="button"
                    className={controlButtonClass}
                    onClick={() => void analysisQuery.refetch()}
                    disabled={analysisQuery.isFetching}
                  >
                    <RefreshCw
                      size={13}
                      aria-hidden="true"
                      className={analysisQuery.isFetching ? "animate-spin" : undefined}
                    />
                    刷新
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5 sm:px-5">
                <span className="text-[11px] text-ink-3">图例控制</span>
                <label className="inline-flex items-center gap-1.5 text-xs text-ink-2">
                  <input
                    type="checkbox"
                    checked={allAvailableVisible}
                    ref={(el) => {
                      if (el)
                        el.indeterminate = !allAvailableVisible && anyAvailableVisible;
                    }}
                    onChange={(e) => setAllSeries(e.target.checked)}
                  />
                  全部
                </label>
                <button
                  type="button"
                  className="inline-flex h-11 items-center rounded-control border border-line bg-surface px-2.5 text-xs font-medium text-ink-2 hover:text-ink sm:h-8"
                  onClick={invertSeries}
                >
                  反选
                </button>
                <div
                  className="inline-flex h-11 items-center rounded-control border border-line bg-surface-muted p-0.5 sm:h-8"
                  role="group"
                  aria-label="线条样式"
                >
                  {(["straight", "smooth"] as LineMode[]).map((value) => (
                    <button
                      key={value}
                      type="button"
                      aria-pressed={lineMode === value}
                      className={`h-full rounded-[3px] px-2.5 text-xs font-medium ${
                        lineMode === value
                          ? "bg-surface text-accent shadow-raised"
                          : "text-ink-2 hover:text-ink"
                      }`}
                      onClick={() => setLineMode(value)}
                    >
                      {value === "straight" ? "折线" : "曲线"}
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  className="inline-flex h-11 items-center gap-1.5 rounded-control border border-line bg-surface px-3 text-xs font-medium text-ink-2 hover:text-ink sm:h-8"
                  aria-expanded={settingsOpen}
                  aria-controls="analysis-chart-settings"
                  onClick={() => setSettingsOpen((v) => !v)}
                >
                  <Settings size={13} aria-hidden="true" />
                  {settingsOpen ? "收起设置面板" : "展开设置面板"}
                  <ChevronDown
                    size={13}
                    aria-hidden="true"
                    className={settingsOpen ? "rotate-180" : undefined}
                  />
                </button>
                <div
                  className="inline-flex h-11 items-center rounded-control border border-line bg-surface-muted p-0.5 sm:h-8"
                  role="group"
                  aria-label="数值模式"
                >
                  {(["rate", "cumulative"] as AnalysisMode[]).map((value) => (
                    <button
                      key={value}
                      type="button"
                      aria-pressed={mode === value}
                      className={`h-full rounded-[3px] px-2.5 text-xs font-medium ${
                        mode === value
                          ? "bg-surface text-accent shadow-raised"
                          : "text-ink-2 hover:text-ink"
                      }`}
                      onClick={() => {
                        setMode(value);
                        if (value === "cumulative") setSmooth(false);
                      }}
                    >
                      {value === "rate" ? "速率" : "累计"}
                    </button>
                  ))}
                </div>
                <p className="ml-auto hidden text-[11px] text-ink-3 xl:block">
                  提示：拖动滑条、框选或滚轮缩放即暂停跟随（数据仍在采集）；滑条两端时间常驻显示。
                </p>
              </div>

              <div
                id="analysis-chart-settings"
                hidden={!settingsOpen}
                className="mx-4 mt-3 rounded-panel border border-line bg-surface-muted px-3 py-3 sm:mx-5"
              >
                <div className="flex flex-wrap items-center gap-x-5 gap-y-3 text-xs text-ink-2">
                  <label
                    className={`inline-flex items-center gap-1.5 ${
                      splitLocked ? "cursor-not-allowed text-ink-3" : ""
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={effectiveChartMode === "split"}
                      disabled={splitLocked}
                      onChange={(e) =>
                        setChartMode(e.target.checked ? "split" : "combined")
                      }
                    />
                    <span>分图</span>
                  </label>
                  {splitLocked ? (
                    <span className="text-[11px] font-semibold text-warning">
                      {visibleCount === 0
                        ? "没有可见系列，开启第二条后可使用分图"
                        : "仅 1 条曲线，分图/合图不生效，当前视图保持不变"}
                    </span>
                  ) : null}
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={showSymbols}
                      onChange={(e) => setShowSymbols(e.target.checked)}
                    />
                    <span>节点</span>
                  </label>
                  <label className="flex items-center gap-2">
                    <span className="text-[11px] text-ink-3">线宽</span>
                    <input
                      type="range"
                      min="1"
                      max="5"
                      step="0.5"
                      value={lineWidth}
                      aria-label="线宽"
                      className="w-24 accent-accent"
                      onChange={(e) => setLineWidth(Number(e.target.value))}
                    />
                    <output className="w-7 tabular text-[11px] text-ink-3">
                      {lineWidth.toFixed(1)}
                    </output>
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={splitX}
                      onChange={(e) => setSplitX(e.target.checked)}
                    />
                    <span>分图X轴</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={animationEnabled && !reducedMotion}
                      disabled={reducedMotion}
                      onChange={(e) => setAnimationEnabled(e.target.checked)}
                    />
                    <span>入场动画</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={wheelWindow}
                      onChange={(e) => setWheelWindow(e.target.checked)}
                    />
                    <span>滚轮调节窗口</span>
                  </label>
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3 text-xs text-ink-2">
                  <div
                    className="flex items-center gap-2"
                    role="group"
                    aria-label="纵轴范围"
                  >
                    <span className="text-[11px] text-ink-3">纵轴</span>
                    <div className="inline-flex h-11 items-center rounded-control border border-line bg-surface p-0.5 sm:h-8">
                      {(["zero", "adaptive"] as AxisMode[]).map((value) => (
                        <button
                          key={value}
                          type="button"
                          aria-pressed={axisMode === value}
                          className={`h-full rounded-[3px] px-2.5 font-medium ${
                            axisMode === value
                              ? "bg-accent-soft text-accent"
                              : "text-ink-2 hover:text-ink"
                          }`}
                          onClick={() => setAxisMode(value)}
                        >
                          {value === "zero" ? "从零" : "自适应"}
                        </button>
                      ))}
                    </div>
                  </div>
                  <label className="inline-flex items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={smooth}
                      disabled={mode === "cumulative"}
                      title={
                        mode === "cumulative"
                          ? "累计模式不应用平滑"
                          : "仅作用于速率模式"
                      }
                      onChange={(e) => setSmooth(e.target.checked)}
                    />
                    <span>平滑均值</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5">
                    <span className="text-[11px] text-ink-3">桶数</span>
                    <input
                      type="number"
                      min="1"
                      max="10"
                      step="1"
                      value={smoothingBuckets}
                      disabled={!smooth || mode === "cumulative"}
                      aria-label="平滑桶数"
                      className="h-11 w-14 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink sm:h-8"
                      onChange={(e) =>
                        setSmoothingBuckets(
                          Math.max(1, Math.min(10, Number(e.target.value) || 1)),
                        )
                      }
                    />
                  </label>
                  <span className="text-[11px] text-ink-3">
                    平滑只作用于速率模式；数据表始终保留原始桶值。显示设置会自动保存，刷新不丢失。
                  </span>
                </div>
              </div>

              {windowChoice === "custom" ? (
                <div className="border-b border-line px-4 py-3 sm:px-5">
                  <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
                    <label className="flex flex-col gap-1 text-[11px] text-ink-3">
                      开始时间（本地）
                      <input
                        type="datetime-local"
                        step="1"
                        min={toLocalDateTimeInput(analysis.scope.started_at)}
                        max={toLocalDateTimeInput(analysis.observed_at)}
                        className="h-11 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink sm:h-8"
                        value={customStart}
                        onChange={(e) => setCustomStart(e.target.value)}
                      />
                    </label>
                    <span className="pb-2 text-xs text-ink-3" aria-hidden="true">
                      至
                    </span>
                    <label className="flex flex-col gap-1 text-[11px] text-ink-3">
                      结束时间（本地）
                      <input
                        type="datetime-local"
                        step="1"
                        min={toLocalDateTimeInput(analysis.scope.started_at)}
                        max={toLocalDateTimeInput(analysis.observed_at)}
                        className="h-11 rounded-control border border-line-strong bg-surface px-2 text-xs text-ink sm:h-8"
                        value={customEnd}
                        onChange={(e) => setCustomEnd(e.target.value)}
                      />
                    </label>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px] text-ink-3">
                    <span>
                      数据范围 {formatTime(analysis.scope.started_at)} –{" "}
                      {formatTime(analysis.observed_at)}（按日志时间）
                    </span>
                    <span className="inline-flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        className="rounded-control border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-2 hover:text-ink"
                        onClick={() => applyQuickRange(1)}
                      >
                        最近 1 小时
                      </button>
                      <button
                        type="button"
                        className="rounded-control border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-2 hover:text-ink"
                        onClick={() => applyQuickRange(6)}
                      >
                        最近 6 小时
                      </button>
                      <button
                        type="button"
                        className="rounded-control border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-2 hover:text-ink"
                        onClick={() => applyQuickRange(null)}
                      >
                        整次运行
                      </button>
                    </span>
                    {!rangeValid ? (
                      <span className="text-xs text-danger" role="alert">
                        结束时间需晚于开始时间。
                      </span>
                    ) : customStartIso &&
                      customEndIso &&
                      (Date.parse(customStartIso) <
                        Date.parse(analysis.scope.started_at ?? "") ||
                        Date.parse(customEndIso) > Date.parse(analysis.observed_at)) ? (
                      <span className="font-semibold text-warning">
                        超出数据范围的部分没有数据点。
                      </span>
                    ) : (
                      <span>固定区间，不跟随新数据。</span>
                    )}
                  </div>
                </div>
              ) : null}

              <p
                className="flex flex-wrap gap-x-4 gap-y-1 px-4 pt-2.5 text-[11px] text-ink-3 sm:px-5"
                aria-live="polite"
              >
                <span>
                  窗口{" "}
                  <strong className="font-semibold text-ink-2">{windowText}</strong>
                </span>
                <span>
                  时间桶{" "}
                  <strong className="font-semibold text-ink-2">{bucketLabel}</strong>
                </span>
                <span>
                  点数{" "}
                  <strong className="font-semibold text-ink-2">
                    约 {points.length} 点
                  </strong>
                </span>
                <span>
                  单位{" "}
                  <strong className="font-semibold text-ink-2">
                    {mode === "rate" ? "每桶实际件/次" : "累计件/次"}
                  </strong>
                </span>
                <span>
                  可见系列{" "}
                  <strong className="font-semibold text-ink-2">{visibleCount}/7</strong>
                </span>
                <span>
                  缩放 {rangeStartLabel} – {rangeEndLabel}
                </span>
                <span className={paused ? "font-semibold text-warning" : undefined}>
                  {paused ? "已暂停跟随" : active ? "跟随最新数据" : "静态复核"}
                </span>
              </p>

              {paused ? (
                <div
                  className="mx-4 mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning sm:mx-5"
                  role="status"
                >
                  <span>
                    已暂停跟随：视图停留在当前区间，后台仍在采集新桶。点击「继续跟随」回到实时跟随（视角不重置）。
                  </span>
                  <button
                    type="button"
                    className="inline-flex h-11 items-center rounded-control border border-warning/40 bg-surface px-2.5 text-xs font-medium sm:h-8"
                    onClick={resumeFollow}
                  >
                    继续跟随
                  </button>
                </div>
              ) : null}

              <div className="flex flex-wrap items-center gap-2 px-4 pt-3 sm:px-5">
                {ITEM_SERIES.map((series) => (
                  <LegendChip
                    key={series.key}
                    label={series.label}
                    color={series.color}
                    count={itemTotal(analysis, series.key)}
                    active={visibility[series.key]}
                    onClick={() => toggleSeries(series.key)}
                  />
                ))}
                <span
                  className="mx-1 hidden h-4 w-px bg-line sm:block"
                  aria-hidden="true"
                />
                {REQUEST_SERIES.map((series) => (
                  <LegendChip
                    key={series.key}
                    label={series.label}
                    color={series.color}
                    count={requestTotal(analysis, series.key)}
                    active={visibility[series.key]}
                    disabled={!analysis.requests.available}
                    title={
                      analysis.requests.available
                        ? undefined
                        : requestReasonLabel(analysis.requests.reason)
                    }
                    onClick={() => toggleSeries(series.key)}
                  />
                ))}
              </div>
              <p className="px-4 pt-1.5 text-[11px] leading-5 text-ink-3 sm:px-5">
                每条可见曲线对应一条纵轴（轴名与刻度色即系列名与系列色，关掉曲线即收起其轴，互不共用）；
                {analysis.requests.available
                  ? "请求打开后可与产出同图（合图），或在设置面板切成分图小表。"
                  : "请求曲线只对有请求记录的运行可用。"}
              </p>

              <div className="px-2 pb-2 pt-3 sm:px-3">
                {visibleCount === 0 ? (
                  <div className="rounded-control border border-dashed border-line bg-surface-muted px-4 py-10 text-center text-sm text-ink-3">
                    全部系列已隐藏。点击上方胶囊重新开启任意曲线即可恢复。
                  </div>
                ) : (
                  <ThroughputChart
                    analysis={analysis}
                    mode={mode}
                    chartMode={effectiveChartMode}
                    visibility={visibility}
                    lineMode={lineMode}
                    lineWidth={lineWidth}
                    showSymbols={showSymbols}
                    axisMode={axisMode}
                    smooth={smooth}
                    smoothingBuckets={smoothingBuckets}
                    splitX={splitX}
                    animationEnabled={animationEnabled}
                    zoomResetKey={zoomResetKey}
                    onZoomChange={handleZoomChange}
                    wheelWindowEnabled={wheelWindow}
                    onWindowAdjustFactor={handleWindowAdjustFactor}
                  />
                )}
                {visibleCount > 0 && points.length >= 2 ? (
                  <>
                    <div className="flex justify-between px-2 pt-1 text-xs font-semibold tabular text-accent">
                      <span>{rangeStartLabel}</span>
                      <span>{rangeEndLabel}</span>
                    </div>
                  </>
                ) : null}
                {points.length === 1 && visibleCount > 0 ? (
                  <p className="px-2 pt-1 text-[11px] font-semibold text-warning">
                    当前窗口只有 1 个时间桶，无法形成趋势：请增大时间窗口或减小时间桶。
                  </p>
                ) : null}
              </div>

              <div className="border-t border-line px-4 py-2.5 sm:px-5">
                <button
                  type="button"
                  className="text-xs font-medium text-accent hover:underline"
                  aria-expanded={tableOpen}
                  onClick={() => setTableOpen((v) => !v)}
                >
                  {tableOpen ? "收起数据表" : "展开数据表"}
                </button>
              </div>
              {tableOpen ? (
                <div className="border-t border-line px-4 py-4 sm:px-5">
                  <AnalysisDataTable analysis={analysis} mode={mode} />
                </div>
              ) : null}

              <details className="border-t border-line px-4 py-3 sm:px-5">
                <summary className="cursor-pointer text-xs font-semibold text-ink-2">
                  使用说明
                  <span className="ml-2 font-normal text-ink-3">
                    曲线开关与分图、缩放与暂停、时间桶口径速览
                  </span>
                </summary>
                <div className="grid gap-x-6 gap-y-3 pt-3 text-xs leading-6 text-ink-2 md:grid-cols-3">
                  <div>
                    <p className="font-semibold text-ink">曲线与分图</p>
                    <p>
                      分图时每条可见曲线一张小表；只保留 1
                      条时分图停用并提示原因。胶囊与轴同色，关掉系列即收起对应轴。
                    </p>
                  </div>
                  <div>
                    <p className="font-semibold text-ink">缩放与暂停</p>
                    <p>
                      拖滑条、框选或滚轮缩放即暂停跟随，恢复必须点「继续跟随」；重置视角回到当前窗口整段。
                    </p>
                  </div>
                  <div>
                    <p className="font-semibold text-ink">窗口与时间桶</p>
                    <p>
                      点数约等于窗口除以桶宽；暂停区间成缺口，不连线、不补零。数据表保留原始桶值。
                    </p>
                  </div>
                </div>
              </details>
            </section>
          )}

          <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
            <FailureBreakdown analysis={analysis} taskId={task.task_id} />
            <DiscoveryBudget analysis={analysis} />
          </div>
        </>
      ) : (
        <DiscoveryPath
          taskId={task.task_id}
          taskActive={active}
          taskType={task.task_type}
        />
      )}
    </div>
  );
}
