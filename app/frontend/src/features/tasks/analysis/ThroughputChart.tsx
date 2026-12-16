import { useEffect, useRef, useState } from "react";
import type { EChartsCoreOption } from "echarts/core";
import type { TaskAnalysis } from "../../../lib/api";
import { Button } from "../../../components/ui/Button";
import { formatClock, formatNumber } from "../../../lib/format";
import {
  ITEM_SERIES,
  REQUEST_SERIES,
  axisSeriesOrder,
  formatPointValue,
  movingAverage,
  requestCounts,
  type AnalysisMode,
  type AxisMode,
  type ChartAnimationStyle,
  type ChartMode,
  type LineMode,
  type SeriesVisibility,
} from "./analysis";
import { colorForToken, readChartTheme, type ChartTheme } from "./chartTheme";
import { loadChartRuntime, type ChartInstance } from "./chartRuntime";
import { usePrefersReducedMotion } from "./useMediaQuery";

interface ThroughputChartProps {
  analysis: TaskAnalysis;
  mode: AnalysisMode;
  chartMode: ChartMode;
  visibility: SeriesVisibility;
  lineMode: LineMode;
  lineWidth: number;
  showSymbols: boolean;
  axisMode: AxisMode;
  smooth: boolean;
  smoothingBuckets: number;
  splitX: boolean;
  animationEnabled: boolean;
  animationStyle: ChartAnimationStyle;
  zoomResetKey: number;
  onZoomChange: (start: number, end: number) => void;
  wheelWindowEnabled: boolean;
  wheelStep: number;
  onWindowAdjustFactor: (factor: number) => void;
}

const TEST_MODE = import.meta.env.MODE === "test";
const CHART_FONT_SIZE = 12;
const TOOLTIP_HEADING_SIZE = 14;
const CHART_FONT_FAMILY =
  'ui-sans-serif, system-ui, -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif';
const CHART_REVEAL_CLASS = "chart-reveal";
const CHART_ENTER_CLASS = "chart-enter";
const DROP_ENTRY_DURATION_MS = 900;
const DROP_ENTRY_DELAY_MS = 50;
const UPDATE_DURATION_MS = 300;

type SeriesDef = (typeof ITEM_SERIES)[number] | (typeof REQUEST_SERIES)[number];

function isRequestSeries(s: SeriesDef): boolean {
  return REQUEST_SERIES.some((r) => r.key === s.key);
}

function seriesValues(
  values: number[],
  smooth: boolean,
  mode: AnalysisMode,
  buckets: number,
): number[] {
  return smooth && mode === "rate" ? movingAverage(values, buckets) : values;
}

function valuesOf(
  analysis: TaskAnalysis,
  s: SeriesDef,
  mode: AnalysisMode,
  smooth: boolean,
  smoothingBuckets: number,
): number[] {
  const points = analysis.series.points;
  const raw = isRequestSeries(s)
    ? points.map((p) => requestCounts(p, s.key as never, mode))
    : points.map((p) => formatPointValue(p, s.key as never, mode));
  return seriesValues(raw, smooth, mode, smoothingBuckets);
}

function hexA(hex: string, a: number): string {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return hex;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

function areaGradient(color: string): Record<string, unknown> {
  return {
    color: {
      type: "linear",
      x: 0,
      y: 0,
      x2: 0,
      y2: 1,
      colorStops: [
        { offset: 0, color: hexA(color, 0.2) },
        { offset: 1, color: hexA(color, 0.01) },
      ],
    },
  };
}

function tooltipFormatter(
  mode: AnalysisMode,
  analysis: TaskAnalysis,
  theme: ChartTheme,
) {
  const itemSuffix =
    analysis.scope.task_type === "discovery"
      ? mode === "rate"
        ? " 个/分钟"
        : " 个"
      : mode === "rate"
        ? " 件/分钟"
        : " 件";
  const requestSuffix = mode === "rate" ? " 次/分钟" : " 次";
  return (params: unknown) => {
    const rows = Array.isArray(params) ? params : [params];
    if (!rows.length) return "";
    const first = rows[0] as { axisValueLabel?: string; axisValue?: string };
    const title = first.axisValueLabel ?? first.axisValue ?? "";
    const lines = rows
      .map((row) => {
        const item = row as { marker?: string; seriesName?: string; value?: unknown };
        const isRequest = REQUEST_SERIES.some((s) => s.label === item.seriesName);
        const suffix = isRequest ? requestSuffix : itemSuffix;
        const value =
          item.value === null || item.value === undefined
            ? "—"
            : formatNumber(Number(item.value));
        return `<div style="display:flex;align-items:center;gap:8px;justify-content:space-between;min-width:168px;line-height:20px"><span>${item.marker ?? ""}${item.seriesName ?? ""}</span><strong style="font-variant-numeric:tabular-nums">${value}${suffix}</strong></div>`;
      })
      .join("");
    return `<div style="font-family:${CHART_FONT_FAMILY};font-size:${CHART_FONT_SIZE}px"><div style="margin-bottom:4px;color:${theme.ink};font-size:${TOOLTIP_HEADING_SIZE}px;font-weight:600">${title}</div><div style="color:${theme.ink3};margin-bottom:4px;font-size:${CHART_FONT_SIZE}px">${mode === "rate" ? "每桶实际值" : "累计值"} · 按本地时间</div>${lines}</div>`;
  };
}

function xAxisOption(
  points: TaskAnalysis["series"]["points"],
  theme: ChartTheme,
  show: boolean,
  narrow: boolean,
): Record<string, unknown> {
  // 跨天（检查点续跑可横跨数日）时只写 HH:MM 会在午夜回绕、看起来乱序；跨本地日期时补 MM-DD。
  const first = points[0] ? new Date(points[0].start) : null;
  const last = points.length ? new Date(points[points.length - 1].start) : null;
  const crossDay =
    first !== null &&
    last !== null &&
    (first.getFullYear() !== last.getFullYear() ||
      first.getMonth() !== last.getMonth() ||
      first.getDate() !== last.getDate());
  const pad = (n: number) => String(n).padStart(2, "0");
  const labels = points.map((p) => {
    if (!crossDay) return formatClock(p.start);
    const d = new Date(p.start);
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  });
  return {
    type: "category" as const,
    data: labels,
    boundaryGap: false,
    axisLine: { lineStyle: { color: theme.lineStrong } },
    axisTick: { show: false },
    axisLabel: {
      show,
      color: theme.ink3,
      fontSize: CHART_FONT_SIZE,
      fontFamily: CHART_FONT_FAMILY,
      hideOverlap: true,
      interval: points.length <= 16 ? 0 : "auto",
      rotate: narrow ? 90 : 0,
      margin: 10,
    },
    splitLine: { show: false },
  };
}

interface AxisSpec {
  name: string;
  color: string;
  axisShow: boolean;
  ticksShow: boolean;
  side: "left" | "right";
  offset: number;
  axisMode: AxisMode;
  theme: ChartTheme;
}

function valueAxis(spec: AxisSpec): Record<string, unknown> {
  const { name, color, axisShow, ticksShow, side, offset, axisMode, theme } = spec;
  return {
    type: "value" as const,
    name: ticksShow ? name : "",
    nameGap: 12,
    position: side,
    offset,
    show: axisShow,
    nameTextStyle: {
      color,
      fontSize: CHART_FONT_SIZE,
      fontFamily: CHART_FONT_FAMILY,
      fontWeight: 600,
    },
    ...(axisMode === "adaptive" ? { scale: true } : { min: 0 }),
    minInterval: 1,
    splitLine:
      side === "left"
        ? { lineStyle: { color: theme.line, type: "dashed", opacity: 0.72 } }
        : { show: false },
    axisLine: { show: ticksShow, lineStyle: { color } },
    axisTick: { show: false },
    axisLabel: {
      show: ticksShow,
      color,
      fontSize: CHART_FONT_SIZE,
      fontFamily: CHART_FONT_FAMILY,
      fontWeight: 600,
      margin: 6,
    },
  };
}

function seriesOptionFor(
  analysis: TaskAnalysis,
  s: SeriesDef,
  theme: ChartTheme,
  props: Pick<
    ThroughputChartProps,
    "mode" | "lineMode" | "lineWidth" | "showSymbols" | "smooth" | "smoothingBuckets"
  >,
  yAxisIndex: number,
  withArea: boolean,
  symbolSize: number,
): Record<string, unknown> {
  const color = colorForToken(theme, s.color);
  const dotted = "dotted" in s && s.dotted;
  return {
    name: s.label,
    type: "line",
    yAxisIndex,
    data: valuesOf(analysis, s, props.mode, props.smooth, props.smoothingBuckets),
    showSymbol: props.showSymbols,
    symbol: "circle",
    symbolSize: props.showSymbols ? symbolSize : 0,
    smooth: props.lineMode === "smooth" ? 0.42 : false,
    connectNulls: false,
    lineStyle: {
      width: props.lineWidth,
      color,
      type: dotted ? "dotted" : s.dashed ? "dashed" : "solid",
    },
    itemStyle: { color, borderColor: theme.surface, borderWidth: 1.2 },
    areaStyle: withArea ? areaGradient(color) : undefined,
    emphasis: { focus: "series" },
    z: s.key === "processed" ? 3 : 2,
  };
}

function tooltipOption(
  analysis: TaskAnalysis,
  mode: AnalysisMode,
  theme: ChartTheme,
): Record<string, unknown> {
  return {
    trigger: "axis",
    confine: true,
    backgroundColor: theme.surface,
    borderColor: theme.lineStrong,
    borderWidth: 1,
    padding: [8, 10],
    textStyle: {
      color: theme.ink,
      fontSize: CHART_FONT_SIZE,
      fontFamily: CHART_FONT_FAMILY,
    },
    formatter: tooltipFormatter(mode, analysis, theme),
    axisPointer: {
      type: "line",
      lineStyle: { color: theme.lineStrong, type: "dashed" },
    },
  };
}

const insideZoom = () => ({
  type: "inside" as const,
  zoomOnMouseWheel: false,
  moveOnMouseMove: false,
  brushSelect: false,
  preventDefaultMouseWheel: true,
});

function stopChartAnimation(chart: ChartInstance): void {
  try {
    const zr = chart.getZr() as unknown as {
      animation?: { stop?: () => void };
      storage?: {
        getDisplayList?: (
          update?: boolean,
          includeIgnore?: boolean,
        ) => Array<{
          stopAnimation?: (scope?: string, forwardToLast?: boolean) => void;
        }>;
      };
      refreshImmediately?: (noAnimationUpdate?: boolean) => void;
    };
    const list = zr.storage?.getDisplayList?.(false, true) ?? [];
    for (const element of list) {
      try {
        element.stopAnimation?.(undefined, true);
      } catch {
        // 单个元素没有动画时忽略。
      }
    }
    zr.animation?.stop?.();
    zr.refreshImmediately?.(true);
  } catch {
    // 尚无进行中的动画时忽略。
  }
}

function raiseOption(option: EChartsCoreOption): EChartsCoreOption {
  const series = (option as { series?: Array<Record<string, unknown>> }).series;
  if (!Array.isArray(series)) return option;
  const raised = series.map((entry) => {
    if (!entry || entry.type !== "line" || !Array.isArray(entry.data)) {
      return entry;
    }
    let top: number | null = null;
    for (const value of entry.data as unknown[]) {
      if (typeof value === "number" && Number.isFinite(value)) {
        top = top === null ? value : Math.max(top, value);
      }
    }
    if (top === null) return entry;
    return {
      ...entry,
      data: (entry.data as unknown[]).map((value) =>
        typeof value === "number" && Number.isFinite(value) ? top : value,
      ),
    };
  });
  return { ...option, series: raised } as EChartsCoreOption;
}

function staticOption(option: EChartsCoreOption, animation = false): EChartsCoreOption {
  return {
    ...option,
    animation,
    animationDuration: 0,
    animationDurationUpdate: 0,
  } as EChartsCoreOption;
}

function animatedUpdateOption(
  option: EChartsCoreOption,
  updateDuration: number,
): EChartsCoreOption {
  return {
    ...option,
    animation: true,
    animationDuration: 0,
    animationDurationUpdate: updateDuration,
    animationEasingUpdate: "cubicOut",
  } as EChartsCoreOption;
}

export function ThroughputChart(props: ThroughputChartProps) {
  const { analysis, mode, chartMode, visibility } = props;
  const wrapRef = useRef<HTMLDivElement>(null);
  const mainRef = useRef<HTMLDivElement>(null);
  const sliderRef = useRef<HTMLDivElement>(null);
  const miniRefs = useRef(new Map<string, HTMLDivElement>());
  const chartsRef = useRef(new Map<string, ChartInstance>());
  const runtimeRef = useRef<Awaited<ReturnType<typeof loadChartRuntime>> | null>(null);
  const observerRef = useRef<ResizeObserver | null>(null);
  const programmaticRef = useRef(false);
  const internalZoomRef = useRef({ start: 0, end: 100 });
  const onZoomRef = useRef(props.onZoomChange);
  const pointsLenRef = useRef(0);
  const wheelAdjustRef = useRef(props.onWindowAdjustFactor);
  const wheelEnabledRef = useRef(props.wheelWindowEnabled);
  const wheelStepRef = useRef(props.wheelStep);
  const dropTimersRef = useRef<number[]>([]);
  const cssCleanupsRef = useRef(new Map<HTMLElement, () => void>());
  const appliedMetaRef = useRef<{
    generation: number;
    structureKey: string;
    animationEnabled: boolean;
    animationStyle: ChartAnimationStyle;
  } | null>(null);

  useEffect(() => {
    onZoomRef.current = props.onZoomChange;
    pointsLenRef.current = analysis.series.points.length;
    wheelAdjustRef.current = props.onWindowAdjustFactor;
    wheelEnabledRef.current = props.wheelWindowEnabled;
    wheelStepRef.current = props.wheelStep;
  });

  const reducedMotion = usePrefersReducedMotion();
  const effectiveAnimation = props.animationEnabled && !reducedMotion;

  const clearPendingDrop = () => {
    for (const timer of dropTimersRef.current) window.clearTimeout(timer);
    dropTimersRef.current = [];
  };

  const clearCssAnimation = (element: HTMLElement | null) => {
    if (!element) return;
    const cleanup = cssCleanupsRef.current.get(element);
    if (cleanup) {
      cleanup();
      cssCleanupsRef.current.delete(element);
    }
    element.classList.remove(CHART_REVEAL_CLASS, CHART_ENTER_CLASS);
  };

  const clearAllCssAnimations = () => {
    for (const element of [...cssCleanupsRef.current.keys()]) {
      clearCssAnimation(element);
    }
  };

  const playCssAnimation = (element: HTMLElement, className: string) => {
    clearCssAnimation(element);
    void element.offsetWidth;
    element.classList.add(className);
    const onEnd = (event: AnimationEvent) => {
      if (event.target !== element) return;
      element.removeEventListener("animationend", onEnd);
      cssCleanupsRef.current.delete(element);
      element.classList.remove(className);
    };
    element.addEventListener("animationend", onEnd);
    cssCleanupsRef.current.set(element, () => {
      element.removeEventListener("animationend", onEnd);
      element.classList.remove(className);
    });
  };

  // 滚轮调节窗口（可选，默认关）：关闭时只阻止 ECharts 收到滚轮，页面正常滚动；
  // 开启后拦截默认滚动，上滚收窄、下滚放大，步进来自显示设置。
  useEffect(() => {
    if (TEST_MODE) return;
    const el = wrapRef.current;
    if (!el) return;
    const onWheel = (event: WheelEvent) => {
      event.stopPropagation();
      if (!wheelEnabledRef.current) {
        return;
      }
      event.preventDefault();
      const step = Math.min(0.95, Math.max(0.5, wheelStepRef.current || 0.8));
      wheelAdjustRef.current(event.deltaY > 0 ? 1 / step : step);
    };
    el.addEventListener("wheel", onWheel, { capture: true, passive: false });
    return () => el.removeEventListener("wheel", onWheel, { capture: true });
  }, []);

  const [generation, setGeneration] = useState(0);
  const [error, setError] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [narrow, setNarrow] = useState(false);

  const hasPoints = analysis.series.points.length > 0;
  const points = analysis.series.points;
  const visibleSeries: SeriesDef[] = [
    ...ITEM_SERIES.filter((s) => visibility[s.key]),
    ...REQUEST_SERIES.filter((s) => visibility[s.key]),
  ];
  const split = chartMode === "split" && visibleSeries.length >= 2;

  function dispatchZoomAll(start: number, end: number, exceptKey?: string) {
    programmaticRef.current = true;
    chartsRef.current.forEach((inst, key) => {
      if (key === exceptKey) return;
      try {
        inst.dispatchAction({ type: "dataZoom", start, end });
      } catch {
        // 图表正在切换时忽略一次同步。
      }
    });
    programmaticRef.current = false;
  }

  function handleUserZoom(start: number, end: number, exceptKey?: string) {
    internalZoomRef.current = { start, end };
    dispatchZoomAll(start, end, exceptKey);
    onZoomRef.current(start, end);
  }

  function bindEvents(key: string, inst: ChartInstance) {
    const holder = inst as unknown as { __raBound?: boolean };
    if (holder.__raBound) return;
    holder.__raBound = true;
    inst.on("datazoom", (e: unknown) => {
      if (programmaticRef.current) return;
      const batch = (e as { batch?: Array<{ start?: number; end?: number }> }).batch;
      const first = batch?.[0] ?? (e as { start?: number; end?: number });
      const start = first.start ?? internalZoomRef.current.start;
      const end = first.end ?? internalZoomRef.current.end;
      handleUserZoom(start, end, key);
    });
  }

  function attachBrush(el: HTMLDivElement | null, key: string) {
    if (!el || el.dataset.brushBound) return;
    el.dataset.brushBound = "1";
    const overlay = document.createElement("div");
    overlay.className = "chart-box-zoom-overlay";
    el.appendChild(overlay);
    let start: { x: number; y: number } | null = null;
    el.addEventListener("pointerdown", (e) => {
      if (e.pointerType !== "mouse" || e.button !== 0) return;
      const r = el.getBoundingClientRect();
      start = { x: e.clientX - r.left, y: e.clientY - r.top };
      overlay.style.display = "block";
      overlay.style.left = `${start.x}px`;
      overlay.style.top = `${start.y}px`;
      overlay.style.width = "0px";
      overlay.style.height = "0px";
    });
    const onMove = (e: PointerEvent) => {
      if (!start) return;
      const r = el.getBoundingClientRect();
      const x = e.clientX - r.left;
      const y = e.clientY - r.top;
      overlay.style.left = `${Math.min(start.x, x)}px`;
      overlay.style.top = `${Math.min(start.y, y)}px`;
      overlay.style.width = `${Math.abs(x - start.x)}px`;
      overlay.style.height = `${Math.abs(y - start.y)}px`;
    };
    const onUp = (e: PointerEvent) => {
      if (!start) return;
      const r = el.getBoundingClientRect();
      const x1 = Math.min(start.x, e.clientX - r.left);
      const x2 = Math.max(start.x, e.clientX - r.left);
      start = null;
      overlay.style.display = "none";
      if (x2 - x1 < 24) return;
      const inst = chartsRef.current.get(key);
      const n = pointsLenRef.current;
      if (!inst || !n) return;
      const leftPx = inst.convertToPixel({ xAxisIndex: 0 }, 0) as number | null;
      const rightPx = inst.convertToPixel({ xAxisIndex: 0 }, n - 1) as number | null;
      if (leftPx === null || rightPx === null || rightPx <= leftPx) return;
      const sPct = Math.max(
        0,
        Math.min(100, ((x1 - leftPx) / (rightPx - leftPx)) * 100),
      );
      const ePct = Math.max(
        0,
        Math.min(100, ((x2 - leftPx) / (rightPx - leftPx)) * 100),
      );
      if (ePct - sPct < 1) return;
      programmaticRef.current = true;
      try {
        inst.dispatchAction({ type: "dataZoom", start: sPct, end: ePct });
      } catch {
        // 忽略切换瞬间失败，后续同步会补齐。
      }
      programmaticRef.current = false;
      handleUserZoom(sPct, ePct, key);
    };
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("pointercancel", onUp);
  }

  function disposeInstance(key: string) {
    const inst = chartsRef.current.get(key);
    if (!inst) return;
    const el = inst.getDom();
    clearCssAnimation(el);
    try {
      inst.dispose();
    } catch {
      // 卸载瞬间实例可能已释放。
    }
    chartsRef.current.delete(key);
  }

  function ensureInstance(
    key: string,
    el: HTMLDivElement | null | undefined,
  ): ChartInstance | null {
    if (!el || !runtimeRef.current) return null;
    const existing = chartsRef.current.get(key);
    if (existing) {
      if (existing.getDom() === el) return existing;
      disposeInstance(key);
    }
    const inst = runtimeRef.current.init(el, undefined, { renderer: "canvas" });
    chartsRef.current.set(key, inst);
    bindEvents(key, inst);
    attachBrush(el, key);
    observerRef.current?.observe(el);
    return inst;
  }

  function applyOption(
    inst: ChartInstance,
    option: EChartsCoreOption,
    replay: boolean,
    style: ChartAnimationStyle,
  ) {
    const el = inst.getDom();
    if (!el) return;
    if (!effectiveAnimation) {
      clearCssAnimation(el);
      stopChartAnimation(inst);
      inst.setOption(staticOption(option), { notMerge: true });
      return;
    }

    if (replay) {
      clearCssAnimation(el);
      stopChartAnimation(inst);
      if (style === "draw") {
        inst.setOption(staticOption(option), { notMerge: true });
        playCssAnimation(el, CHART_REVEAL_CLASS);
        return;
      }
      if (style === "fade") {
        inst.setOption(staticOption(option), { notMerge: true });
        playCssAnimation(el, CHART_ENTER_CLASS);
        return;
      }
      inst.setOption(staticOption(raiseOption(option)), { notMerge: true });
      const timer = window.setTimeout(() => {
        dropTimersRef.current = dropTimersRef.current.filter(
          (candidate) => candidate !== timer,
        );
        if (![...chartsRef.current.values()].includes(inst)) return;
        try {
          inst.setOption(animatedUpdateOption(option, DROP_ENTRY_DURATION_MS), {
            notMerge: false,
          });
        } catch {
          // 容器在延迟期间卸载时忽略。
        }
      }, DROP_ENTRY_DELAY_MS);
      dropTimersRef.current.push(timer);
      return;
    }

    inst.setOption(animatedUpdateOption(option, UPDATE_DURATION_MS), {
      notMerge: false,
    });
  }

  // 初始化（合图/分图切换或重试时重建实例；系列增减由 ensureInstance 补建）
  useEffect(() => {
    if (TEST_MODE || !hasPoints) return;
    let cancelled = false;
    const charts = chartsRef.current;
    clearPendingDrop();
    void (async () => {
      try {
        const runtime = await loadChartRuntime();
        if (cancelled) return;
        runtimeRef.current = runtime;
        observerRef.current = new ResizeObserver(() => {
          chartsRef.current.forEach((inst) => {
            const el = inst.getDom();
            if (el && el.clientWidth > 0 && el.clientHeight > 0) {
              inst.resize({ width: el.clientWidth, height: el.clientHeight });
            }
          });
          const w = wrapRef.current?.clientWidth ?? 0;
          if (w > 0) setNarrow(w < 640);
        });
        if (wrapRef.current) observerRef.current.observe(wrapRef.current);
        if (!split) ensureInstance("main", mainRef.current);
        if (points.length >= 2) ensureInstance("slider", sliderRef.current);
        appliedMetaRef.current = null;
        setGeneration((v) => v + 1);
      } catch {
        if (!cancelled) setError(true);
      }
    })();
    return () => {
      cancelled = true;
      clearPendingDrop();
      clearAllCssAnimations();
      observerRef.current?.disconnect();
      observerRef.current = null;
      charts.forEach((inst) => {
        try {
          inst.dispose();
        } catch {
          // 忽略卸载阶段异常。
        }
      });
      charts.clear();
      runtimeRef.current = null;
      appliedMetaRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chartMode, hasPoints, retryKey]);

  // 重置视角：程序化回到当前窗口整段（不改变暂停状态，暂停由面板决定）
  const firstResetRef = useRef(true);
  useEffect(() => {
    if (firstResetRef.current) {
      firstResetRef.current = false;
      return;
    }
    internalZoomRef.current = { start: 0, end: 100 };
    dispatchZoomAll(0, 100);
  }, [props.zoomResetKey]);

  useEffect(() => {
    if (TEST_MODE || !generation || !hasPoints) return;
    clearPendingDrop();
    const theme = readChartTheme(wrapRef.current ?? document.documentElement);
    const { start: zStart, end: zEnd } = internalZoomRef.current;
    const styleProps = {
      mode: props.mode,
      lineMode: props.lineMode,
      lineWidth: props.lineWidth,
      showSymbols: props.showSymbols,
      smooth: props.smooth,
      smoothingBuckets: props.smoothingBuckets,
    };
    const hiddenSlider = {
      type: "slider" as const,
      show: false,
      start: zStart,
      end: zEnd,
    };
    const visibleKey = visibleSeries.map((s) => s.key).join(",");
    const structureKey = `${chartMode}|${visibleKey}|${props.splitX ? "x" : "n"}|${
      narrow ? "n" : "w"
    }`;
    const previousMeta = appliedMetaRef.current;
    const replay =
      previousMeta === null ||
      previousMeta.generation !== generation ||
      previousMeta.structureKey !== structureKey ||
      previousMeta.animationEnabled !== effectiveAnimation ||
      previousMeta.animationStyle !== props.animationStyle;
    appliedMetaRef.current = {
      generation,
      structureKey,
      animationEnabled: effectiveAnimation,
      animationStyle: props.animationStyle,
    };

    if (!split) {
      for (const key of [...chartsRef.current.keys()]) {
        if (key.startsWith("mini:")) disposeInstance(key);
      }
      const inst = ensureInstance("main", mainRef.current);
      if (inst) {
        // 严格对应：一条可见曲线对应一条纵轴（轴数=可见系列数），首条在左、其余右侧错开，轴名即系列名、刻度色即系列色，关一条收一条。
        const axisStep = narrow ? 36 : 44;
        const allSeries: SeriesDef[] = [...ITEM_SERIES, ...REQUEST_SERIES];
        const ordered = axisSeriesOrder(visibility)
          .map((key) => allSeries.find((s) => s.key === key))
          .filter((s): s is SeriesDef => Boolean(s));
        const series = ordered.map((s, idx) =>
          seriesOptionFor(
            analysis,
            s,
            theme,
            styleProps,
            idx,
            s.key === "processed",
            narrow ? 4 : 5,
          ),
        );
        const yAxis: Array<Record<string, unknown>> = ordered.map((s, idx) =>
          valueAxis({
            name: s.label,
            color: colorForToken(theme, s.color),
            axisShow: true,
            ticksShow: true,
            side: idx === 0 ? "left" : "right",
            offset: idx === 0 ? 0 : (idx - 1) * axisStep,
            axisMode: props.axisMode,
            theme,
          }),
        );
        const rightAxes = Math.max(0, ordered.length - 1);
        const option: EChartsCoreOption = {
          textStyle: { fontFamily: CHART_FONT_FAMILY },
          tooltip: tooltipOption(analysis, mode, theme),
          grid: {
            left: 10,
            right: 16 + rightAxes * axisStep + (narrow ? 0 : 10),
            top: 34,
            bottom: narrow ? 56 : 26,
            containLabel: true,
          },
          xAxis: xAxisOption(points, theme, true, narrow),
          yAxis: yAxis as never,
          series: series as never,
          dataZoom: [insideZoom(), hiddenSlider],
        };
        applyOption(inst, option, replay, props.animationStyle);
        requestAnimationFrame(() => inst.resize());
      }
    } else {
      if (chartsRef.current.has("main")) disposeInstance("main");
      const visibleKeys = new Set(visibleSeries.map((s) => `mini:${s.key}`));
      for (const key of [...chartsRef.current.keys()]) {
        if (key.startsWith("mini:") && !visibleKeys.has(key)) {
          disposeInstance(key);
        }
      }
      visibleSeries.forEach((s) => {
        const el = miniRefs.current.get(s.key);
        const inst = ensureInstance(`mini:${s.key}`, el);
        if (!inst) return;
        const color = colorForToken(theme, s.color);
        const option: EChartsCoreOption = {
          textStyle: { fontFamily: CHART_FONT_FAMILY },
          tooltip: tooltipOption(analysis, mode, theme),
          grid: {
            left: 8,
            right: 10,
            top: 24,
            bottom: props.splitX ? (narrow ? 52 : 22) : 6,
            containLabel: true,
          },
          xAxis: xAxisOption(points, theme, props.splitX, narrow),
          yAxis: [
            valueAxis({
              name: s.label,
              color,
              axisShow: true,
              ticksShow: true,
              side: "left",
              offset: 0,
              axisMode: props.axisMode,
              theme,
            }),
          ] as never,
          series: [
            seriesOptionFor(analysis, s, theme, styleProps, 0, true, narrow ? 4 : 5),
          ] as never,
          dataZoom: [insideZoom(), hiddenSlider],
        };
        applyOption(inst, option, replay, props.animationStyle);
        requestAnimationFrame(() => inst.resize());
      });
    }

    if (points.length >= 2 && visibleSeries.length > 0) {
      const sinst = ensureInstance("slider", sliderRef.current);
      if (sinst) {
        const sliderColor = colorForToken(
          theme,
          (visibleSeries[0] ?? ITEM_SERIES[0]).color,
        );
        const option: EChartsCoreOption = {
          animation: false,
          textStyle: { fontFamily: CHART_FONT_FAMILY },
          grid: { left: 10, right: 16, top: 4, bottom: 2, containLabel: true },
          xAxis: {
            type: "category",
            data: points.map((p) => formatClock(p.start)),
            boundaryGap: false,
            axisLine: { show: false },
            axisTick: { show: false },
            axisLabel: { show: false },
            splitLine: { show: false },
          },
          yAxis: [{ type: "value", show: false, min: 0, max: 1 }],
          series: [
            {
              name: "__range",
              type: "line",
              data: points.map(() => 0),
              showSymbol: false,
              lineStyle: { opacity: 0 },
              itemStyle: { opacity: 0 },
              tooltip: { show: false },
              silent: true,
            },
          ],
          tooltip: { show: false },
          dataZoom: [
            {
              type: "slider",
              show: true,
              height: 22,
              bottom: 2,
              showDetail: false,
              brushSelect: true,
              borderColor: "transparent",
              backgroundColor: theme.surfaceMuted,
              fillerColor: hexA(sliderColor, 0.18),
              handleStyle: {
                color: sliderColor,
                borderColor: theme.surface,
              },
              moveHandleStyle: { color: sliderColor },
              textStyle: {
                color: theme.ink3,
                fontSize: CHART_FONT_SIZE,
                fontFamily: CHART_FONT_FAMILY,
              },
              start: zStart,
              end: zEnd,
            },
          ],
        };
        sinst.setOption(option, { notMerge: true });
        requestAnimationFrame(() => sinst.resize());
      }
    } else if (chartsRef.current.has("slider")) {
      disposeInstance("slider");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    analysis,
    props.axisMode,
    chartMode,
    generation,
    narrow,
    props.lineMode,
    props.lineWidth,
    mode,
    props.showSymbols,
    props.smooth,
    props.smoothingBuckets,
    props.splitX,
    props.animationStyle,
    effectiveAnimation,
    visibility,
    retryKey,
  ]);

  if (!hasPoints) {
    return (
      <div className="flex h-[220px] items-center justify-center rounded-control border border-dashed border-line bg-surface-muted text-sm text-ink-3">
        还没有可绘制的时间桶。
      </div>
    );
  }

  if (TEST_MODE) {
    return (
      <div
        className="flex h-[220px] items-center justify-center rounded-control border border-line bg-surface-muted text-xs text-ink-3"
        data-testid="analysis-chart-placeholder"
      >
        图表在浏览器中渲染；下方数据表提供同样的数据。
      </div>
    );
  }

  return (
    <div ref={wrapRef} className="space-y-3">
      {error ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-panel border border-warning/25 bg-warning-soft px-4 py-3 text-sm leading-6 text-warning">
          <span>图表加载失败；下方数据表仍可查看。</span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            className="h-10 border-warning/30 bg-surface px-2.5 text-sm text-warning hover:bg-warning-soft/70 lg:h-8"
            onClick={() => {
              setError(false);
              setRetryKey((v) => v + 1);
            }}
          >
            重试图表
          </Button>
        </div>
      ) : null}
      {/* 两分支容器必须用不同 key：同位置 div 会被 React 复用同一 DOM 节点，ECharts 的命令式子节点会与 React 删除冲突（removeChild 崩溃）。 */}
      {split ? (
        <div key="throughput-split" className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {visibleSeries.map((s) => (
            <div
              key={s.key}
              ref={(el) => {
                if (el) miniRefs.current.set(s.key, el);
                else miniRefs.current.delete(s.key);
              }}
              className={`relative w-full ${props.splitX ? "h-[190px]" : "h-[150px]"}`}
              role="img"
              aria-label={`${s.label}曲线（分图）。完整数值见下方数据表。`}
            />
          ))}
        </div>
      ) : (
        <div
          key="throughput-main"
          ref={mainRef}
          className="relative h-[300px] w-full sm:h-[460px]"
          role="img"
          aria-label="产出与失败曲线。完整数值见下方数据表。"
        />
      )}
      {points.length >= 2 && visibleSeries.length > 0 ? (
        <div
          ref={sliderRef}
          className="h-[52px] w-full"
          role="img"
          aria-label="底部时间区间滑条"
        />
      ) : null}
    </div>
  );
}
