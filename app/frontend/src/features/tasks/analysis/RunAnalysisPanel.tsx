import { useState, useEffect, useRef, type ComponentType } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ChevronDown,
  CircleCheck,
  CircleX,
  Gauge,
  Info,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Table2,
  Timer,
} from "lucide-react";
import type { TaskAnalysis, TaskSummary } from "../../../lib/api";
import {
  formatClock,
  formatNumber,
  taskStateLabel,
  taskStateTone,
} from "../../../lib/format";
import { cn } from "../../../lib/cn";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { Checkbox, Input } from "../../../components/ui/Input";
import { ErrorNotice } from "../../../components/ui/ErrorNotice";
import { Tabs } from "../../../components/ui/Tabs";
import { AnalysisDataTable } from "./AnalysisDataTable";
import { DiscoveryBudget } from "./DiscoveryBudget";
import { DiscoveryPath } from "./DiscoveryPath";
import { FailureBreakdown } from "./FailureBreakdown";
import { TaskRuntimeFacts } from "./TaskRuntimeFacts";
import { ThroughputChart } from "./ThroughputChart";
import { TimeRangeControl } from "./TimeRangeControl";
import { BucketControl } from "./BucketControl";
import {
  ChartDisplayControls,
  type ChartDisplaySettings,
} from "./ChartDisplayControls";
import { SettingsPanel } from "./SettingsPanel";
import { SeriesLegend, type LegendItem } from "./SeriesLegend";
import { SegmentedControl } from "./SegmentedControl";
import {
  ANIMATION_STYLE_LABELS,
  BUCKET_PRESETS,
  DEFAULT_VISIBILITY,
  ITEM_SERIES,
  MAX_ANALYSIS_POINTS,
  MAX_BUCKET_SECONDS,
  MAX_WINDOW_SECONDS,
  MIN_BUCKET_SECONDS,
  MIN_WINDOW_SECONDS,
  RANGE_PRESETS,
  REQUEST_SERIES,
  bucketLabel,
  formatPercent,
  formatRate,
  formatRunDuration,
  formatWindowDuration,
  isActiveState,
  itemTotal,
  localDateTimeToIso,
  normalizeAnimationStyle,
  normalizeLineWidth,
  normalizeWheelStep,
  requestReasonLabel,
  requestTotal,
  type AnalysisMode,
  type AxisMode,
  type ChartAnimationStyle,
  type ChartMode,
  type LineMode,
  type SeriesVisibility,
} from "./analysis";
import { useRunAnalysis } from "./useRunAnalysis";
import { RunAnalysisSkeleton } from "./RunAnalysisSkeleton";
import { useDelayedFlag } from "../../../lib/liveRefresh";
import { manualRunStats } from "../../../lib/runCounts";
import { usePrefersReducedMotion } from "./useMediaQuery";

interface RunAnalysisPanelProps {
  task: TaskSummary;
}

type WindowChoice = "auto" | "full" | "1800" | "900" | "300" | "duration" | "custom";
type BucketMode = "auto" | "manual";

const WINDOW_CHOICES: readonly WindowChoice[] = [
  "auto",
  "full",
  "1800",
  "900",
  "300",
  "duration",
  "custom",
];

const PREFS_KEY = "ecom.runAnalysisChart.v1";

interface ChartPrefs {
  visibility: SeriesVisibility;
  chartMode: ChartMode;
  windowChoice: WindowChoice;
  /** 旧版桶宽偏好，仅用于迁移到 bucketMode/manualBucketSeconds。 */
  bucketChoice?: "auto" | "60" | "300";
  bucketMode?: BucketMode;
  manualBucketSeconds?: number;
  lineMode: LineMode;
  lineWidth: number;
  showSymbols: boolean;
  splitX: boolean;
  animationEnabled: boolean;
  animationStyle: ChartAnimationStyle;
  axisMode: AxisMode;
  smooth: boolean;
  smoothingBuckets: number;
  mode: AnalysisMode;
  windowDurationSeconds: number;
  windowUnit?: "minute" | "hour";
  wheelWindow: boolean;
  wheelStep: number;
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

const KPI_TONES = {
  accent: "bg-accent-soft text-accent",
  info: "bg-info-soft text-info",
  success: "bg-success-soft text-success",
  danger: "bg-danger-soft text-danger",
  warning: "bg-warning-soft text-warning",
  neutral: "bg-surface-muted text-ink-2",
} as const;

type KpiTone = keyof typeof KPI_TONES;
type IconComponent = ComponentType<{
  size?: number;
  className?: string;
  "aria-hidden"?: boolean | "true";
}>;

function KpiCell({
  icon: Icon,
  tone,
  label,
  value,
  unit,
  hint,
}: {
  icon: IconComponent;
  tone: KpiTone;
  label: string;
  value: string;
  unit?: string;
  hint: string;
}) {
  return (
    <div className="min-w-0 border-b border-r border-line px-3 py-3 last:border-r-0 sm:px-5 xl:border-b-0">
      <div className="flex items-start justify-between gap-2">
        <p className="truncate text-xs font-medium text-ink-3" title={label}>
          {label}
        </p>
        <span
          className={cn(
            "flex h-6 w-6 shrink-0 items-center justify-center rounded-control",
            KPI_TONES[tone],
          )}
        >
          <Icon size={13} aria-hidden="true" />
        </span>
      </div>
      <div className="mt-1 flex min-w-0 flex-wrap items-baseline gap-x-1">
        <span
          className="text-2xl leading-[30px] font-semibold tracking-tight tabular text-ink"
          title={`${value}${unit ? ` ${unit}` : ""}`}
        >
          {value}
        </span>
        {unit ? (
          <span className="shrink-0 text-xs font-medium text-ink-3">{unit}</span>
        ) : null}
      </div>
      <p className="mt-1 text-xs leading-5 text-ink-3" title={hint}>
        {hint}
      </p>
    </div>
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

function NoteCard({
  icon: Icon,
  title,
  points,
}: {
  icon: IconComponent;
  title: string;
  points: string[];
}) {
  return (
    <div className="rounded-control border border-line bg-surface-muted/60 p-3">
      <div className="flex items-center gap-1.5">
        <Icon size={16} className="text-ink-3" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink-2">{title}</h3>
      </div>
      <ul className="mt-1.5 space-y-1">
        {points.map((point) => (
          <li key={point} className="flex gap-1.5 text-sm leading-6 text-ink-2">
            <span
              className="mt-2.5 h-1 w-1 shrink-0 rounded-full bg-ink-3"
              aria-hidden="true"
            />
            <span>{point}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function RunAnalysisPanel({ task }: RunAnalysisPanelProps) {
  const [prefs] = useState(loadPrefs);
  const [mode, setMode] = useState<AnalysisMode>(
    prefs.mode === "cumulative" ? "cumulative" : "rate",
  );
  const [chartMode, setChartMode] = useState<ChartMode>(
    prefs.chartMode === "split" ? "split" : "combined",
  );
  const [visibility, setVisibility] = useState<SeriesVisibility>({
    ...DEFAULT_VISIBILITY,
    ...(prefs.visibility ?? {}),
  });
  const [windowChoice, setWindowChoice] = useState<WindowChoice>(
    WINDOW_CHOICES.includes(prefs.windowChoice as WindowChoice)
      ? (prefs.windowChoice as WindowChoice)
      : "auto",
  );
  const [windowDurationSeconds, setWindowDurationSeconds] = useState(() =>
    Number.isFinite(Number(prefs.windowDurationSeconds))
      ? Math.min(
          MAX_WINDOW_SECONDS,
          Math.max(MIN_WINDOW_SECONDS, Number(prefs.windowDurationSeconds)),
        )
      : 2700,
  );
  const legacyBucketMode: BucketMode =
    prefs.bucketMode === "manual" ||
    prefs.bucketChoice === "60" ||
    prefs.bucketChoice === "300"
      ? "manual"
      : "auto";
  const [bucketMode, setBucketMode] = useState<BucketMode>(legacyBucketMode);
  const [manualBucketSeconds, setManualBucketSeconds] = useState(() => {
    const raw =
      prefs.manualBucketSeconds ??
      (prefs.bucketChoice === "60" || prefs.bucketChoice === "300"
        ? Number(prefs.bucketChoice)
        : 60);
    return Math.min(
      MAX_BUCKET_SECONDS,
      Math.max(MIN_BUCKET_SECONDS, Number.isFinite(raw) ? raw : 60),
    );
  });
  const [lineMode, setLineMode] = useState<LineMode>(
    prefs.lineMode === "straight" ? "straight" : "smooth",
  );
  const [lineWidth, setLineWidth] = useState(() =>
    normalizeLineWidth(prefs.lineWidth ?? 2.5),
  );
  const [showSymbols, setShowSymbols] = useState(prefs.showSymbols ?? true);
  const [splitX, setSplitX] = useState(prefs.splitX ?? false);
  const [animationEnabled, setAnimationEnabled] = useState(
    prefs.animationEnabled ?? true,
  );
  const [animationStyle, setAnimationStyle] = useState<ChartAnimationStyle>(() =>
    normalizeAnimationStyle(prefs.animationStyle),
  );
  const [axisMode, setAxisMode] = useState<AxisMode>(
    prefs.axisMode === "adaptive" ? "adaptive" : "zero",
  );
  const [smooth, setSmooth] = useState(prefs.smooth ?? false);
  const [smoothingBuckets, setSmoothingBuckets] = useState(() => {
    const raw = Math.round(Number(prefs.smoothingBuckets ?? 3));
    return Number.isFinite(raw) ? Math.min(10, Math.max(1, raw)) : 3;
  });
  const [wheelWindow, setWheelWindow] = useState(prefs.wheelWindow ?? false);
  const [wheelStep, setWheelStep] = useState(() => normalizeWheelStep(prefs.wheelStep));
  const wheelThrottleRef = useRef(false);
  const [customStart, setCustomStart] = useState("");
  const [customEnd, setCustomEnd] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(
    () => typeof window === "undefined" || window.innerWidth >= 768,
  );
  const [paused, setPaused] = useState(false);
  const [zoomRange, setZoomRange] = useState({ start: 0, end: 100 });
  const [zoomResetKey, setZoomResetKey] = useState(0);
  const [tableOpen, setTableOpen] = useState(false);
  const [section, setSection] = useState<"overview" | "discovery">("overview");

  const reducedMotion = usePrefersReducedMotion();

  useEffect(() => {
    try {
      const next: Partial<ChartPrefs> = {
        visibility,
        chartMode,
        windowChoice,
        bucketMode,
        manualBucketSeconds,
        lineMode,
        lineWidth,
        showSymbols,
        splitX,
        animationEnabled,
        animationStyle,
        axisMode,
        smooth,
        smoothingBuckets,
        mode,
        windowDurationSeconds,
        wheelWindow,
        wheelStep,
      };
      localStorage.setItem(PREFS_KEY, JSON.stringify(next));
    } catch {
      // 持久化失败不影响当前页面显示。
    }
  }, [
    visibility,
    chartMode,
    windowChoice,
    bucketMode,
    manualBucketSeconds,
    lineMode,
    lineWidth,
    showSymbols,
    splitX,
    animationEnabled,
    animationStyle,
    axisMode,
    smooth,
    smoothingBuckets,
    mode,
    windowDurationSeconds,
    wheelWindow,
    wheelStep,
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
  const bucketSecondsParam = bucketMode === "manual" ? manualBucketSeconds : null;
  const analysisQuery = useRunAnalysis(task, {
    windowSeconds,
    bucketSeconds: bucketSecondsParam,
    start: customStartIso,
    end: customEndIso,
    frozen: paused || windowChoice === "custom",
    enabled: task.state !== "DRAFT" && task.state !== "QUEUED" && rangeValid,
  });

  const analysis = analysisQuery.data;
  const showUpdating = useDelayedFlag(analysisQuery.isFetching);
  const requestsAvailable = analysis?.requests.available ?? false;
  const empty = analysis ? analysis.series.points.length === 0 : false;
  const visibleCount = visibleCountOf(visibility);
  const splitLocked = visibleCount < 2;
  const effectiveChartMode: ChartMode =
    chartMode === "split" && !splitLocked ? "split" : "combined";
  const discovery = task.task_type === "discovery";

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

  function handleZoomChange(start: number, end: number) {
    setZoomRange({ start, end });
    if (active && windowChoice !== "custom") setPaused(true);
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

  const sectionTabs = (
    <Tabs
      items={[
        { key: "overview", label: "分析概览" },
        { key: "discovery", label: "采集路径" },
      ]}
      value={section}
      onChange={(next) => setSection(next as "overview" | "discovery")}
      ariaLabel="运行分析分区"
      size="sm"
      className="h-10 items-center gap-0.5 rounded-control p-0.5 lg:h-8 [&_[role=tab]]:flex [&_[role=tab]]:h-full [&_[role=tab]]:items-center [&_[role=tab]]:px-3 [&_[role=tab]]:py-0 [&_[role=tab]]:text-sm [&_[role=tab][aria-selected=true]]:font-medium [&_[role=tab][aria-selected=true]]:text-accent"
    />
  );

  if (task.state === "DRAFT" || task.state === "QUEUED") {
    return (
      <section className="rounded-panel border border-line bg-surface px-6 py-12 text-center">
        <h2 className="text-xl font-semibold text-ink">运行尚未开始</h2>
        <p className="mx-auto mt-1 max-w-md text-sm leading-6 text-ink-2">
          任务开始后，这里会按时间桶展示产出、失败和请求曲线；排队阶段不画空图。
        </p>
      </section>
    );
  }

  if (!rangeValid && !analysis) {
    return (
      <section className="rounded-panel border border-line bg-surface px-6 py-12 text-center">
        <h2 className="text-xl font-semibold text-ink">时间区间无效</h2>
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

  if (task.task_type === "manual") {
    const manual = analysis.summary.manual ?? manualRunStats(task.counts);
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
        <DiagnosticNotice analysis={analysis} />
        <RequestNotice analysis={analysis} />
        <section className="min-w-0 overflow-hidden rounded-panel border border-line bg-surface shadow-raised">
          <header className="flex flex-wrap items-start gap-x-3 gap-y-3 px-4 pb-3.5 pt-4 sm:px-6 sm:pt-5">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-panel bg-accent-soft text-accent ring-1 ring-accent/15">
              <Activity size={20} aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xl leading-7 font-semibold tracking-tight text-ink">
                  通用记录产出
                </h2>
                <Badge tone={taskStateTone(task.state)}>
                  {taskStateLabel(task.state)}
                </Badge>
              </div>
              <p className="mt-0.5 text-sm leading-6 text-ink-2">
                按页提交的通用记录与匹配统计；更新至{" "}
                {formatClock(analysis.observed_at, true)}。
              </p>
              <p className="mt-0.5 text-xs leading-5 text-ink-3">
                人工规则运行不产生商品级事件，不计算商品有效率、失败率或发现预算。
              </p>
            </div>
            <div className="flex w-full justify-end sm:ml-auto sm:w-auto">
              <Button
                variant="secondary"
                size="sm"
                className="text-sm"
                disabled={analysisQuery.isFetching}
                onClick={() => void analysisQuery.refetch()}
              >
                <RefreshCw
                  size={16}
                  aria-hidden="true"
                  className={analysisQuery.isFetching ? "animate-spin" : undefined}
                />
                刷新
              </Button>
            </div>
          </header>
          <div className="border-t border-line">
            <div className="grid grid-cols-2 xl:grid-cols-4">
              <KpiCell
                icon={Timer}
                tone="accent"
                label="运行时长"
                value={formatRunDuration(analysis.scope.run_seconds)}
                hint="暂停不计入累计时长"
              />
              <KpiCell
                icon={Table2}
                tone="success"
                label="通用记录"
                value={formatNumber(manual.records)}
                unit="条"
                hint={`平均 ${formatRate(analysis.summary.average_throughput_per_minute)} 条/分钟`}
              />
              <KpiCell
                icon={Activity}
                tone="info"
                label="已扫描页"
                value={formatNumber(manual.pages)}
                unit="页"
                hint="每页提交后记录检查点"
              />
              <KpiCell
                icon={CircleCheck}
                tone="success"
                label="匹配"
                value={formatNumber(manual.matched)}
                unit="条"
                hint={`重复 ${formatNumber(manual.duplicates)} · 冲突 ${formatNumber(manual.conflicts)}`}
              />
            </div>
          </div>
        </section>
        <TaskRuntimeFacts analysis={analysis} />
      </div>
    );
  }

  const points = analysis.series.points;
  const resolvedBucketSeconds = analysis.series.bucket_seconds;
  const itemUnit = discovery ? "个" : "件";
  const startedIso = analysis.scope.started_at;
  const observedIso = analysis.observed_at;
  const dataStart = startedIso ?? analysis.scope.first_bucket_at;
  const dataEnd = observedIso ?? analysis.scope.last_bucket_at;

  const rangeStartIso = (() => {
    if (windowChoice === "custom") {
      return analysis.scope.range_start ?? customStartIso ?? dataStart ?? null;
    }
    if (windowSeconds !== null) {
      const endMs = Date.parse(observedIso);
      const startBoundMs = Date.parse(dataStart ?? "");
      if (Number.isFinite(endMs)) {
        const startMs = endMs - windowSeconds * 1000;
        return new Date(
          Number.isFinite(startBoundMs) ? Math.max(startBoundMs, startMs) : startMs,
        ).toISOString();
      }
    }
    return dataStart;
  })();
  const rangeEndIso =
    windowChoice === "custom"
      ? (analysis.scope.range_end ?? customEndIso ?? dataEnd ?? null)
      : dataEnd;

  const rangeOutOfData = (() => {
    if (windowChoice !== "custom" || !customStartIso || !customEndIso) {
      return false;
    }
    const customStartMs = Date.parse(customStartIso);
    const customEndMs = Date.parse(customEndIso);
    const dataStartMs = Date.parse(dataStart ?? "");
    const dataEndMs = Date.parse(dataEnd ?? "");
    return (
      (Number.isFinite(dataStartMs) && customStartMs < dataStartMs) ||
      (Number.isFinite(dataEndMs) && customEndMs > dataEndMs)
    );
  })();

  const resolvedRangeSpanSec = (() => {
    const a = Date.parse(rangeStartIso ?? "");
    const b = Date.parse(rangeEndIso ?? "");
    if (Number.isFinite(a) && Number.isFinite(b) && b > a) {
      return Math.round((b - a) / 1000);
    }
    return Math.max(60, analysis.scope.run_seconds || 60);
  })();
  const effectiveDurationSec =
    windowSeconds ?? Math.max(MIN_WINDOW_SECONDS, resolvedRangeSpanSec);

  const rangeLabel = (() => {
    if (windowChoice === "custom") return "固定区间";
    if (windowChoice === "full") return "整次运行";
    if (windowChoice === "duration") {
      return `最近 ${formatWindowDuration(windowDurationSeconds)}`;
    }
    if (windowChoice === "auto") {
      return active ? `最近 ${formatWindowDuration(900)}` : "整次运行";
    }
    return `最近 ${formatWindowDuration(Number(windowChoice))}`;
  })();

  const relativeWindowSeconds =
    windowChoice === "custom" || windowChoice === "full" ? null : windowSeconds;

  const applyRelativeWindow = (sec: number): string | null => {
    if (sec < MIN_WINDOW_SECONDS) {
      return `不能小于 ${formatWindowDuration(MIN_WINDOW_SECONDS)}。`;
    }
    if (sec > MAX_WINDOW_SECONDS) {
      return `不能大于 ${formatWindowDuration(MAX_WINDOW_SECONDS)}。`;
    }
    if (bucketMode === "manual" && manualBucketSeconds > sec) {
      return `当前手动桶宽 ${formatWindowDuration(
        manualBucketSeconds,
      )} 大于所选窗口；请先缩小桶宽或恢复自动后再切换。`;
    }
    setWindowDurationSeconds(sec);
    setWindowChoice("duration");
    resetZoom();
    return null;
  };

  const applyAbsoluteWindow = (startText: string, endText: string): string | null => {
    const startIso = localDateTimeToIso(startText);
    const endIso = localDateTimeToIso(endText);
    if (!startIso || !endIso) return "请填写完整的开始和结束时间。";
    if (startIso >= endIso) return "结束时间必须晚于开始时间。";
    if (Date.parse(endIso) > new Date().getTime() + 1000) {
      return "结束时间不能晚于当前时间。";
    }
    const duration = (Date.parse(endIso) - Date.parse(startIso)) / 1000;
    if (duration > MAX_WINDOW_SECONDS) {
      return `时间范围不能超过 ${formatWindowDuration(MAX_WINDOW_SECONDS)}。`;
    }
    if (bucketMode === "manual" && manualBucketSeconds > duration) {
      return `当前手动桶宽 ${formatWindowDuration(
        manualBucketSeconds,
      )} 大于所选区间；请先缩小桶宽或恢复自动后再应用。`;
    }
    setCustomStart(startText);
    setCustomEnd(endText);
    setWindowChoice("custom");
    resetZoom();
    return null;
  };

  const applyFullWindow = () => {
    setWindowChoice("full");
    resetZoom();
  };

  const returnToRecent = () => {
    setWindowChoice("auto");
    setPaused(false);
    resetZoom();
  };

  const changeManualBucket = (sec: number): string | null => {
    if (!Number.isFinite(sec) || sec < MIN_BUCKET_SECONDS) {
      return `桶宽不能小于 ${formatWindowDuration(MIN_BUCKET_SECONDS)}。`;
    }
    if (sec > MAX_BUCKET_SECONDS) {
      return `桶宽不能大于 ${formatWindowDuration(MAX_BUCKET_SECONDS)}。`;
    }
    if (sec > effectiveDurationSec) {
      return `桶宽不能大于当前范围 ${formatWindowDuration(
        effectiveDurationSec,
      )}；请缩小桶宽或扩大范围。`;
    }
    setManualBucketSeconds(sec);
    setBucketMode("manual");
    resetZoom();
    return null;
  };

  const changeBucketMode = (next: BucketMode) => {
    if (next === "manual") {
      setManualBucketSeconds(resolvedBucketSeconds);
    }
    setBucketMode(next);
    resetZoom();
  };

  const restoreAutoBucket = () => {
    setBucketMode("auto");
    resetZoom();
  };

  const handleWindowAdjustFactor = (factor: number) => {
    if (wheelThrottleRef.current) return;
    wheelThrottleRef.current = true;
    window.setTimeout(() => {
      wheelThrottleRef.current = false;
    }, 250);
    const base = windowSeconds ?? Math.max(MIN_WINDOW_SECONDS, effectiveDurationSec);
    const minSec =
      bucketMode === "manual"
        ? Math.max(MIN_WINDOW_SECONDS, manualBucketSeconds)
        : MIN_WINDOW_SECONDS;
    const raw = Math.round(base * factor);
    if (!Number.isFinite(raw)) return;
    const next = Math.min(MAX_WINDOW_SECONDS, Math.max(minSec, raw));
    if (!Number.isFinite(next)) return;
    setWindowChoice("duration");
    setWindowDurationSeconds(next);
    resetZoom();
  };

  const recentDetail = (() => {
    const count = analysis.summary.recent_buckets ?? 0;
    const prefix = active ? "最近" : "末尾";
    return `${prefix} ${count} 个桶 · ${formatRate(
      analysis.summary.recent_throughput_per_minute,
    )} ${discovery ? "个" : "件"}/分钟`;
  })();

  const scopeText = `本次运行 · ${taskStateLabel(task.state)} · 数据截至 ${formatClock(
    analysis.observed_at,
    true,
  )} · 每桶 ${bucketLabel(resolvedBucketSeconds)}${showUpdating ? " · 更新中…" : ""}`;
  const modeDescription = `${
    mode === "rate"
      ? `每个时间桶的实际${discovery ? "网址" : "商品"}数；请求指标默认关闭。`
      : `从运行开始累计到当前时间桶；请求指标默认关闭。`
  }${
    mode === "rate" && smooth
      ? ` 图表为 ${smoothingBuckets} 桶移动均值，数据表保留原始桶值。`
      : ""
  } 商品事件与请求尝试按各自开始时间入桶；暂停区间成缺口，不连线、不补零。`;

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
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(
      d.getHours(),
    )}:${pad(d.getMinutes())}`;
  };
  const rangeStartLabel = zoomSlice.length ? fmtRangeLabel(zoomSlice[0].start) : "—";
  const rangeEndLabel = zoomSlice.length
    ? fmtRangeLabel(zoomSlice[zoomSlice.length - 1].start)
    : "—";

  const liveProgress = (() => {
    const last = points[points.length - 1];
    if (!last) return null;
    const startMs = Date.parse(last.start);
    const endMs = Date.parse(last.end);
    const observedMs = Date.parse(analysis.observed_at);
    if (
      !Number.isFinite(startMs) ||
      !Number.isFinite(endMs) ||
      !Number.isFinite(observedMs)
    ) {
      return null;
    }
    const totalSec = Math.max(1, Math.round((endMs - startMs) / 1000));
    const elapsedSec = Math.max(
      0,
      Math.min(totalSec, Math.round((observedMs - startMs) / 1000)),
    );
    if (!last.partial && !(active && elapsedSec > 0)) return null;
    return { elapsedSec, totalSec };
  })();

  const legendItems: LegendItem[] = [
    ...ITEM_SERIES.map((series) => ({
      id: series.key,
      label: series.label,
      color: series.color,
      active: visibility[series.key],
      value: formatNumber(itemTotal(analysis, series.key)),
    })),
    ...REQUEST_SERIES.map((series) => ({
      id: series.key,
      label: series.label,
      color: series.color,
      active: visibility[series.key],
      value: analysis.requests.available
        ? formatNumber(requestTotal(analysis, series.key))
        : "—",
      disabled: !analysis.requests.available,
      title: analysis.requests.available
        ? undefined
        : requestReasonLabel(analysis.requests.reason),
    })),
  ];

  const displayValue: ChartDisplaySettings = {
    showSymbol: showSymbols,
    lineWidth,
    animation: animationEnabled,
    animationStyle,
    splitShowX: splitX,
    wheelAdjust: wheelWindow,
    wheelStep,
  };

  const handleDisplayChange = (patch: Partial<ChartDisplaySettings>) => {
    if (patch.showSymbol !== undefined) setShowSymbols(patch.showSymbol);
    if (patch.lineWidth !== undefined) {
      setLineWidth(normalizeLineWidth(patch.lineWidth));
    }
    if (patch.animation !== undefined) setAnimationEnabled(patch.animation);
    if (patch.animationStyle !== undefined) {
      setAnimationStyle(normalizeAnimationStyle(patch.animationStyle));
    }
    if (patch.splitShowX !== undefined) setSplitX(patch.splitShowX);
    if (patch.wheelAdjust !== undefined) setWheelWindow(patch.wheelAdjust);
    if (patch.wheelStep !== undefined) {
      setWheelStep(normalizeWheelStep(patch.wheelStep));
    }
  };

  const zoomed = zoomRange.start > 0.5 || zoomRange.end < 99.5;
  const errorNotice = analysisQuery.isError ? (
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
  ) : null;

  if (section === "discovery") {
    return (
      <div className="space-y-5">
        {errorNotice}
        <div className="flex justify-end">{sectionTabs}</div>
        <DiscoveryPath
          taskId={task.task_id}
          taskActive={active}
          taskType={task.task_type}
        />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {errorNotice}
      <DiagnosticNotice analysis={analysis} />
      <RequestNotice analysis={analysis} />

      <section className="min-w-0 overflow-hidden rounded-panel border border-line bg-surface shadow-raised">
        <header className="flex flex-wrap items-start gap-x-3 gap-y-3 px-4 pb-3.5 pt-4 sm:px-6 sm:pt-5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-panel bg-accent-soft text-accent ring-1 ring-accent/15">
            <Activity size={20} aria-hidden="true" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl leading-7 font-semibold tracking-tight text-ink">
                产出与失败
              </h2>
              <Badge tone={taskStateTone(task.state)}>
                {taskStateLabel(task.state)}
              </Badge>
              {windowChoice === "custom" ? (
                <Badge tone="info">固定区间</Badge>
              ) : paused && active ? (
                <Badge tone="warning">展示已暂停</Badge>
              ) : null}
            </div>
            <p className="mt-0.5 text-sm leading-6 text-ink-2">{scopeText}</p>
            <p className="mt-0.5 text-xs leading-5 text-ink-3">{modeDescription}</p>
          </div>
          <div className="flex w-full flex-wrap items-center gap-2 sm:ml-auto sm:w-auto sm:justify-end">
            {sectionTabs}
            <Button
              variant="secondary"
              size="sm"
              className="text-sm"
              disabled={!zoomed}
              onClick={resetZoom}
            >
              <RotateCcw size={16} aria-hidden="true" />
              重置视角
            </Button>
            {active && windowChoice !== "custom" ? (
              <Button
                variant={paused ? "primary" : "secondary"}
                size="sm"
                className="text-sm"
                aria-pressed={paused}
                onClick={togglePause}
              >
                {paused ? (
                  <Play size={16} aria-hidden="true" />
                ) : (
                  <Pause size={16} aria-hidden="true" />
                )}
                {paused ? "继续跟随" : "暂停跟随"}
              </Button>
            ) : null}
            <Button
              variant="secondary"
              size="sm"
              className="text-sm"
              disabled={analysisQuery.isFetching}
              onClick={() => void analysisQuery.refetch()}
            >
              <RefreshCw
                size={16}
                aria-hidden="true"
                className={analysisQuery.isFetching ? "animate-spin" : undefined}
              />
              刷新
            </Button>
          </div>
        </header>

        <div className="border-t border-line">
          <div className="grid grid-cols-2 xl:grid-cols-4">
            <KpiCell
              icon={Timer}
              tone="accent"
              label="运行时长"
              value={formatRunDuration(analysis.scope.run_seconds)}
              hint="暂停不计入累计时长"
            />
            <KpiCell
              icon={Gauge}
              tone="info"
              label="平均吞吐"
              value={formatRate(analysis.summary.average_throughput_per_minute)}
              unit={`${itemUnit}/分钟`}
              hint={recentDetail}
            />
            <KpiCell
              icon={CircleCheck}
              tone="success"
              label={discovery ? "有效网址率" : "有效率"}
              value={formatPercent(analysis.summary.yield_rate)}
              hint={`${formatNumber(analysis.summary.valid)} / ${formatNumber(
                analysis.summary.processed,
              )} 已处理`}
            />
            <KpiCell
              icon={CircleX}
              tone="danger"
              label={discovery ? "失败网址率" : "失败率"}
              value={formatPercent(analysis.summary.failure_rate)}
              hint={`${formatNumber(analysis.summary.failed)} / ${formatNumber(
                analysis.summary.processed,
              )} 已处理`}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-x-2 gap-y-2 border-t border-line px-4 py-2.5 max-xl:border-t-0 sm:px-6">
          <SegmentedControl
            label="视图"
            value={effectiveChartMode}
            options={[
              { value: "combined", label: "合图" },
              {
                value: "split",
                label: "分图",
                disabled: splitLocked,
                title: splitLocked
                  ? "至少保留 2 条可见曲线才能分图"
                  : "每条可见曲线一张小表，各自纵轴",
              },
            ]}
            onChange={(value) => setChartMode(value === "split" ? "split" : "combined")}
            ariaLabel="图表视图"
          />
          <SegmentedControl
            label="线型"
            value={lineMode}
            options={[
              { value: "straight", label: "折线" },
              { value: "smooth", label: "曲线" },
            ]}
            onChange={(value) =>
              setLineMode(value === "straight" ? "straight" : "smooth")
            }
            ariaLabel="曲线样式"
          />
          <SegmentedControl
            label="数值"
            value={mode}
            options={[
              { value: "rate", label: "速率" },
              { value: "cumulative", label: "累计" },
            ]}
            onChange={(value) => {
              const next = value === "cumulative" ? "cumulative" : "rate";
              setMode(next);
              if (next === "cumulative") setSmooth(false);
            }}
            ariaLabel="数值模式"
          />
          <Button
            type="button"
            variant="secondary"
            size="sm"
            aria-expanded={settingsOpen}
            aria-controls="analysis-chart-settings"
            onClick={() => setSettingsOpen((v) => !v)}
            className="border-accent/20 bg-accent-soft px-3 text-sm text-accent hover:bg-accent-soft/70"
          >
            <SlidersHorizontal size={16} aria-hidden="true" />
            {settingsOpen ? "收起设置面板" : "高级参数设置"}
            <ChevronDown
              size={14}
              aria-hidden="true"
              className={cn("transition-transform", settingsOpen && "rotate-180")}
            />
          </Button>
          {splitLocked ? (
            <span className="basis-full text-xs leading-5 font-medium text-warning sm:basis-auto">
              {visibleCount === 0
                ? "没有可见系列，开启第二条后可使用分图"
                : "仅 1 条曲线，分图/合图不生效"}
            </span>
          ) : null}
          <span className="ml-auto hidden text-xs leading-5 text-ink-3 lg:inline">
            提示：拖拽图表框选可放大细节；暂停后不会自动推进。
          </span>
        </div>

        <SettingsPanel
          id="analysis-chart-settings"
          open={settingsOpen}
          onClose={() => setSettingsOpen(false)}
        >
          <TimeRangeControl
            mode={windowChoice === "custom" ? "absolute" : "relative"}
            label={rangeLabel}
            rangeStart={rangeStartIso}
            rangeEnd={rangeEndIso}
            pointCount={points.length}
            bucketSeconds={resolvedBucketSeconds}
            windowSeconds={relativeWindowSeconds}
            dataStart={dataStart}
            dataEnd={dataEnd}
            customStart={customStart}
            customEnd={customEnd}
            rangeOutOfData={rangeOutOfData}
            minWindowSec={MIN_WINDOW_SECONDS}
            maxWindowSec={MAX_WINDOW_SECONDS}
            maxHistoryRangeSec={MAX_WINDOW_SECONDS}
            precisionSec={1}
            presets={RANGE_PRESETS}
            onApplyRelative={applyRelativeWindow}
            onApplyAbsolute={applyAbsoluteWindow}
            onApplyFull={applyFullWindow}
            onReturnDefault={returnToRecent}
          />

          <ChartDisplayControls
            value={displayValue}
            onChange={handleDisplayChange}
            splitMode={effectiveChartMode === "split"}
            reducedMotion={reducedMotion}
          />

          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-2.5 text-sm text-ink-2">
            <SegmentedControl
              label="纵轴"
              value={axisMode}
              options={[
                { value: "zero", label: "从零" },
                { value: "adaptive", label: "自适应" },
              ]}
              onChange={(value) =>
                setAxisMode(value === "adaptive" ? "adaptive" : "zero")
              }
              ariaLabel="纵轴范围"
            />
            <label
              htmlFor="analysis-smoothing-toggle"
              className={cn(
                "inline-flex items-center gap-1.5",
                mode === "cumulative"
                  ? "cursor-not-allowed text-ink-3"
                  : "cursor-pointer",
              )}
              title={mode === "cumulative" ? "累计模式不应用平滑" : "仅作用于速率模式"}
            >
              <Checkbox
                id="analysis-smoothing-toggle"
                checked={smooth}
                disabled={mode === "cumulative"}
                onChange={(event) => setSmooth(event.target.checked)}
              />
              平滑均值
            </label>
            <label
              htmlFor="analysis-smoothing-buckets"
              className="inline-flex items-center gap-2"
            >
              <span className={mode === "cumulative" ? "text-ink-3" : ""}>桶数</span>
              <Input
                id="analysis-smoothing-buckets"
                type="number"
                min="1"
                max="10"
                step="1"
                value={smoothingBuckets}
                disabled={!smooth || mode === "cumulative"}
                aria-label="平滑桶数"
                className="h-10 w-16 border-line bg-surface px-2 text-base lg:h-8 lg:text-sm"
                onChange={(event) =>
                  setSmoothingBuckets(
                    Math.max(1, Math.min(10, Number(event.target.value) || 1)),
                  )
                }
              />
            </label>
            <span className="text-xs leading-5 text-ink-3">
              平滑只作用于速率模式；数据表保留原始桶值。显示设置会自动保存。
            </span>
          </div>

          <div className="rounded-control border border-line bg-surface p-2.5">
            <BucketControl
              mode={bucketMode}
              onModeChange={changeBucketMode}
              bucketSeconds={resolvedBucketSeconds}
              manualBucketSeconds={manualBucketSeconds}
              onManualChange={changeManualBucket}
              onRestoreAuto={restoreAutoBucket}
              optionsSec={BUCKET_PRESETS.map((preset) => preset.sec)}
              pointCount={points.length}
              maxPoints={MAX_ANALYSIS_POINTS}
              durationSec={effectiveDurationSec}
              truncated={analysis.scope.truncated}
              liveProgress={liveProgress}
            />
          </div>
        </SettingsPanel>

        <div className="flex flex-wrap items-center gap-2 px-4 pb-2.5 sm:px-6">
          <SeriesLegend
            items={legendItems}
            onToggle={(id) => toggleSeries(id as keyof SeriesVisibility)}
            onAll={setAllSeries}
            onInvert={invertSeries}
            ariaLabel="运行分析曲线开关"
          />
        </div>

        <div className="min-w-0 px-1 pb-1 sm:px-3">
          {paused && active && windowChoice !== "custom" ? (
            <div className="px-3 pb-2 pt-1">
              <div
                className="hint-enter flex flex-wrap items-center gap-2 rounded-panel border border-warning/25 bg-warning-soft px-3 py-2 text-sm leading-5 text-warning"
                role="status"
              >
                <Pause size={16} className="shrink-0" aria-hidden="true" />
                <span className="min-w-0">
                  已暂停跟随 · 数据仍在采集，继续后追上最新数据。
                </span>
                <span className="ml-auto flex flex-wrap items-center gap-1.5">
                  <Button
                    variant="primary"
                    size="sm"
                    className="h-9 px-2.5 text-sm lg:h-8"
                    onClick={resumeFollow}
                  >
                    继续跟随
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    className="h-9 border-warning/30 bg-surface px-2.5 text-sm text-warning lg:h-8"
                    onClick={resetZoom}
                  >
                    重置视角
                  </Button>
                </span>
              </div>
            </div>
          ) : null}

          {visibleCount === 0 ? (
            <div className="mx-3 my-3 flex flex-col items-center justify-center rounded-panel border border-dashed border-line bg-surface-muted px-4 py-10 text-center">
              <p className="text-sm font-semibold text-ink-2">全部系列已隐藏</p>
              <p className="mt-1 text-sm leading-6 text-ink-3">
                点击上方曲线胶囊重新开启任意曲线即可恢复；分图至少需要 2 条可见曲线。
              </p>
            </div>
          ) : empty ? (
            <div className="mx-3 my-3 flex flex-col items-center justify-center rounded-panel border border-dashed border-line bg-surface-muted px-4 py-10 text-center">
              <p className="text-sm font-semibold text-ink-2">还没有可分析的时间桶</p>
              <p className="mt-1 text-sm leading-6 text-ink-3">
                {active
                  ? "任务已开始，等第一个工作项完成后曲线会出现。"
                  : "这次运行没有产生商品级事件；可以查看运行明细或失败项。"}
              </p>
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
              animationStyle={animationStyle}
              zoomResetKey={zoomResetKey}
              onZoomChange={handleZoomChange}
              wheelWindowEnabled={wheelWindow}
              wheelStep={wheelStep}
              onWindowAdjustFactor={handleWindowAdjustFactor}
            />
          )}

          {visibleCount > 0 && points.length >= 1 && !empty ? (
            <div className="flex items-center justify-between gap-3 px-3 pb-2 pt-1 text-xs tabular sm:px-12">
              <span className="font-medium text-accent">{rangeStartLabel}</span>
              <span className="hidden text-center text-ink-3 sm:inline">
                滑条两端为当前可见首尾；缩放只改显示，不改查询窗口
              </span>
              <span className="font-medium text-accent">{rangeEndLabel}</span>
            </div>
          ) : null}
          {points.length === 1 && visibleCount > 0 && !empty ? (
            <p className="px-3 pb-2 text-xs leading-5 font-medium text-warning sm:px-12">
              当前窗口只有 1 个时间桶，无法形成趋势：请增大时间窗口或减小时间桶。
            </p>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-line px-4 py-2.5 text-xs leading-5 text-ink-3 sm:px-6">
          <span>
            每桶 {bucketLabel(resolvedBucketSeconds)} · {formatNumber(points.length)}{" "}
            个时间桶
            {analysis.scope.truncated ? "（已截断）" : ""}
          </span>
          <span className="hidden text-line-strong sm:inline" aria-hidden="true">
            ·
          </span>
          <span>
            可见系列{" "}
            <strong className="font-medium text-ink-2 tabular">{visibleCount}/7</strong>
          </span>
          <span className="hidden text-line-strong sm:inline" aria-hidden="true">
            ·
          </span>
          <span className="hidden sm:inline">
            每条可见曲线对应一条纵轴，轴名与刻度色即系列名与系列色。
          </span>
          <span className="ml-auto">
            <Button
              variant="secondary"
              size="sm"
              className="h-10 px-2.5 text-xs lg:h-8"
              aria-expanded={tableOpen}
              onClick={() => setTableOpen((v) => !v)}
            >
              <Table2 size={16} aria-hidden="true" />
              {tableOpen ? "收起数据表" : "展开数据表"}
            </Button>
          </span>
        </div>

        {tableOpen ? (
          <div className="border-t border-line px-4 py-4 sm:px-6">
            <AnalysisDataTable analysis={analysis} mode={mode} />
          </div>
        ) : null}

        <div className="border-t border-line">
          <details className="group">
            <summary className="mx-3 my-2.5 flex cursor-pointer list-none items-center gap-2.5 rounded-panel border border-accent/20 bg-accent-soft/50 px-3.5 py-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 sm:mx-6">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-accent-soft text-accent">
                <Info size={16} aria-hidden="true" />
              </span>
              <span className="text-sm font-semibold text-ink-2">使用说明</span>
              <span className="hidden text-xs text-ink-3 sm:inline">
                时间窗口、聚合与交互速览
              </span>
              <span className="ml-auto flex items-center gap-1 text-sm font-medium text-accent">
                了解
                <ChevronDown
                  size={16}
                  aria-hidden="true"
                  className="transition-transform duration-200 group-open:rotate-180"
                />
              </span>
            </summary>
            <div className="border-t border-line px-4 pb-4 pt-3 sm:px-6">
              <div className="grid gap-3 sm:grid-cols-3">
                <NoteCard
                  icon={Activity}
                  title="曲线与分图"
                  points={[
                    "分图时每条可见曲线一张小表；只保留 1 条时分图停用并提示原因。",
                    "胶囊与轴同色，关掉系列即收起对应轴；全部隐藏后点胶囊恢复。",
                    `线型在工具栏切换，纵轴与平滑均值在设置面板；动画样式 ${ANIMATION_STYLE_LABELS.drop}/${ANIMATION_STYLE_LABELS.draw}/${ANIMATION_STYLE_LABELS.fade} 只作用于入场。`,
                  ]}
                />
                <NoteCard
                  icon={Timer}
                  title="缩放与暂停"
                  points={[
                    "拖滑条、框选或滚轮缩放即暂停跟随，恢复必须点继续跟随；重置视角回到当前窗口整段。",
                    "滚轮调节窗口默认关闭；开启后按当前窗口收放，可在设置面板调整每格变化。",
                    "固定区间不随刷新移动，点返回最近恢复滚动窗口。",
                  ]}
                />
                <NoteCard
                  icon={Gauge}
                  title="窗口与时间桶"
                  points={[
                    "窗口决定看哪段，时间桶决定每个点覆盖多长；改桶宽不改变查询窗口。",
                    "暂停区间成缺口，不连线、不补零；跨天标签补日期，数据表保留完整时间与原始桶值。",
                    "显示设置自动保存；暂停跟随与缩放为瞬时状态，不跨会话保存。",
                  ]}
                />
              </div>
            </div>
          </details>
        </div>
      </section>

      <TaskRuntimeFacts analysis={analysis} />

      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
        <FailureBreakdown analysis={analysis} taskId={task.task_id} />
        <DiscoveryBudget analysis={analysis} />
      </div>
    </div>
  );
}
