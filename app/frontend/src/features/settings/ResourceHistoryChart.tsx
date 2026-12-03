import { ChevronDown, Pause, Play, RotateCcw, SlidersHorizontal } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import type { SystemResourceHistory } from "../../lib/api";
import { cn } from "../../lib/cn";
import { formatClock } from "../../lib/format";
import { ResourceHistoryCanvas } from "./ResourceHistoryCanvas";
import {
  RESOURCE_SERIES,
  latestValue,
  percent,
  persistSettings,
  rangeIndexes,
  readSettings,
  timeWindowLabel,
  type MetricKey,
  type ResourceChartSettings,
} from "./resourceChart";

function SeriesSwatch({ dash }: { dash?: string }) {
  return (
    <svg viewBox="0 0 20 4" className="h-2.5 w-5 shrink-0" aria-hidden="true">
      <line
        x1="0"
        x2="20"
        y1="2"
        y2="2"
        stroke="currentColor"
        strokeWidth="2"
        strokeDasharray={dash}
        strokeLinecap="round"
      />
    </svg>
  );
}

function SegmentedOption({
  active,
  children,
  onClick,
  label,
}: {
  active: boolean;
  children: string;
  onClick: () => void;
  label: string;
}) {
  return (
    <button
      type="button"
      className={cn(
        "rounded-control px-2 py-0.5 text-[11px] font-medium transition-colors",
        active
          ? "bg-accent-soft text-accent"
          : "text-ink-2 hover:bg-surface-muted hover:text-ink",
      )}
      aria-pressed={active}
      aria-label={label}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function CheckOption({
  checked,
  label,
  onChange,
}: {
  checked: boolean;
  label: string;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="inline-flex items-center gap-1.5 text-[11px] text-ink-2">
      <input
        type="checkbox"
        checked={checked}
        className="h-3.5 w-3.5 rounded border-line"
        style={{ accentColor: "var(--color-accent)" }}
        onChange={(event) => onChange(event.target.checked)}
      />
      {label}
    </label>
  );
}

function lineSwatchColor(key: MetricKey): string {
  return RESOURCE_SERIES.find((series) => series.key === key)?.color ?? "currentColor";
}

export function ResourceHistoryChart({
  history,
}: {
  history: SystemResourceHistory | undefined;
}) {
  const [settings, setSettings] = useState<ResourceChartSettings>(readSettings);
  const [paused, setPaused] = useState(false);
  const [frozenHistory, setFrozenHistory] = useState<SystemResourceHistory | null>(
    null,
  );
  const [zoom, setZoom] = useState<[number, number]>([0, 100]);
  const [settingsOpen, setSettingsOpen] = useState(
    () => typeof window === "undefined" || window.innerWidth >= 768,
  );
  const activeHistory = paused ? frozenHistory : history;
  const points = activeHistory?.points ?? [];
  const windowSeconds = activeHistory?.window_seconds ?? 300;
  const sampleInterval = activeHistory?.sample_interval_seconds ?? 5;
  const diskInterval = activeHistory?.disk_sample_interval_seconds ?? 30;
  const visibleCount = RESOURCE_SERIES.filter(
    (series) => settings.visible[series.key],
  ).length;
  const range = rangeIndexes(activeHistory ?? undefined, zoom[0], zoom[1]);
  const rangeStart = points[range.start]?.sampled_at;
  const rangeEnd = points[range.end]?.sampled_at;
  const zoomChanged = zoom[0] > 0 || zoom[1] < 100;
  const animationToken = `${settings.smooth}-${settings.showSymbols}-${settings.animation}-${visibleCount}`;

  useEffect(() => {
    persistSettings(settings);
  }, [settings]);

  const updateSettings = useCallback((patch: Partial<ResourceChartSettings>) => {
    setSettings((previous) => ({
      ...previous,
      ...patch,
      visible: patch.visible ?? previous.visible,
    }));
  }, []);

  const toggleSeries = useCallback((key: MetricKey) => {
    setSettings((previous) => ({
      ...previous,
      visible: {
        ...previous.visible,
        [key]: !previous.visible[key],
      },
    }));
  }, []);

  const handleZoomChange = useCallback(
    (start: number, end: number) => {
      const nextStart = Math.max(0, Math.min(start, end - 1));
      const nextEnd = Math.min(100, Math.max(end, nextStart + 1));
      setZoom([nextStart, nextEnd]);
      if (!paused) {
        setPaused(true);
        setFrozenHistory(history ?? null);
      }
    },
    [history, paused],
  );

  function togglePaused() {
    if (paused) {
      setPaused(false);
      setFrozenHistory(null);
      return;
    }
    setPaused(true);
    setFrozenHistory(history ?? null);
  }

  function resetZoom() {
    setZoom([0, 100]);
  }

  function setAllVisible(visible: boolean) {
    setSettings((previous) => ({
      ...previous,
      visible: {
        cpu_percent: visible,
        memory_percent: visible,
        disk_percent: visible,
      },
    }));
  }

  function invertVisible() {
    setSettings((previous) => ({
      ...previous,
      visible: {
        cpu_percent: !previous.visible.cpu_percent,
        memory_percent: !previous.visible.memory_percent,
        disk_percent: !previous.visible.disk_percent,
      },
    }));
  }

  const hasPoints = points.length > 0;

  return (
    <section
      className="mt-4 border-t border-line pt-4"
      aria-labelledby="resource-history-heading"
    >
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <div className="min-w-0">
          <h4 id="resource-history-heading" className="text-xs font-semibold text-ink">
            最近 {timeWindowLabel(windowSeconds)}负载
          </h4>
          <p className="mt-0.5 text-xs text-ink-3">
            窗口 {timeWindowLabel(windowSeconds)} · 每 {Math.round(sampleInterval)}{" "}
            秒采样 · 当前 {points.length} 点 · 磁盘每 {Math.round(diskInterval)}{" "}
            秒刷新并沿用最近值
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {zoomChanged ? (
            <button
              type="button"
              className="inline-flex items-center gap-1 rounded-control border border-line bg-surface px-2 py-1 text-[11px] text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink"
              onClick={resetZoom}
              title="恢复完整时间区间"
            >
              <RotateCcw size={12} aria-hidden="true" />
              重置视角
            </button>
          ) : null}
          <button
            type="button"
            className={cn(
              "inline-flex items-center gap-1 rounded-control border px-2 py-1 text-[11px] font-medium transition-colors",
              paused
                ? "border-accent/30 bg-accent-soft text-accent hover:bg-accent-soft/80"
                : "border-line bg-surface text-ink-2 hover:bg-surface-muted hover:text-ink",
            )}
            aria-pressed={paused}
            title={paused ? "继续接收新采样点" : "暂停图表推进，服务端仍继续采样"}
            onClick={togglePaused}
            disabled={!hasPoints}
          >
            {paused ? (
              <Play size={12} aria-hidden="true" />
            ) : (
              <Pause size={12} aria-hidden="true" />
            )}
            {paused ? "继续" : "暂停"}
          </button>
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded-control border border-line bg-surface px-2 py-1 text-[11px] text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink"
            aria-expanded={settingsOpen}
            aria-controls="resource-chart-settings"
            onClick={() => setSettingsOpen((open) => !open)}
          >
            <SlidersHorizontal size={12} aria-hidden="true" />
            显示设置
            <ChevronDown
              size={12}
              aria-hidden="true"
              className={cn("transition-transform", settingsOpen && "rotate-180")}
            />
          </button>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-x-1 gap-y-1">
        {RESOURCE_SERIES.map((series) => {
          const enabled = settings.visible[series.key];
          return (
            <button
              key={series.key}
              type="button"
              className={cn(
                "inline-flex items-center gap-1 rounded-control px-1.5 py-1 text-[11px] transition-colors hover:bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/40",
                enabled ? "text-ink-2" : "text-ink-3",
              )}
              style={{ color: enabled ? lineSwatchColor(series.key) : undefined }}
              aria-pressed={enabled}
              aria-label={`${series.label} 当前 ${percent(latestValue(points, series.key))}，${enabled ? "隐藏" : "显示"}该系列`}
              title={`${series.label}：${enabled ? "点击隐藏" : "点击显示"}`}
              onClick={() => toggleSeries(series.key)}
            >
              <SeriesSwatch dash={series.legendDash} />
              <span className={cn(!enabled && "line-through")}>{series.label}</span>
              <span className="font-medium tabular text-ink">
                {percent(latestValue(points, series.key))}
              </span>
            </button>
          );
        })}
        <span className="mx-1 hidden h-4 w-px bg-line sm:block" aria-hidden="true" />
        <button
          type="button"
          className="rounded-control px-1.5 py-1 text-[11px] text-ink-3 hover:bg-surface-muted hover:text-ink"
          onClick={() => setAllVisible(visibleCount !== RESOURCE_SERIES.length)}
        >
          {visibleCount === RESOURCE_SERIES.length ? "全部隐藏" : "全部显示"}
        </button>
        <button
          type="button"
          className="rounded-control px-1.5 py-1 text-[11px] text-ink-3 hover:bg-surface-muted hover:text-ink"
          onClick={invertVisible}
        >
          反选
        </button>
        <span className="ml-auto text-[11px] text-ink-3" role="status">
          {visibleCount === 0 ? "已隐藏全部系列" : `显示 ${visibleCount} 项`}
        </span>
      </div>

      {settingsOpen ? (
        <div
          id="resource-chart-settings"
          className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-control border border-line bg-surface-muted px-2.5 py-2 text-[11px] text-ink-2"
        >
          <span className="font-medium text-ink-3">样式</span>
          <div
            className="inline-flex items-center rounded-control border border-line bg-surface p-0.5"
            role="group"
            aria-label="曲线类型"
          >
            <SegmentedOption
              active={!settings.smooth}
              label="使用折线"
              onClick={() => updateSettings({ smooth: false })}
            >
              折线
            </SegmentedOption>
            <SegmentedOption
              active={settings.smooth}
              label="使用曲线"
              onClick={() => updateSettings({ smooth: true })}
            >
              曲线
            </SegmentedOption>
          </div>
          <CheckOption
            checked={settings.showSymbols}
            label="节点"
            onChange={(checked) => updateSettings({ showSymbols: checked })}
          />
          <CheckOption
            checked={settings.animation}
            label="动画"
            onChange={(checked) => updateSettings({ animation: checked })}
          />
          <label className="inline-flex items-center gap-1.5">
            线宽
            <input
              type="range"
              aria-label="线宽"
              min="1"
              max="3"
              step="0.5"
              value={settings.lineWidth}
              className="h-1 w-16 cursor-pointer"
              style={{ accentColor: "var(--color-accent)" }}
              onChange={(event) =>
                updateSettings({ lineWidth: Number(event.target.value) })
              }
            />
            <span className="w-6 tabular text-ink-3">
              {settings.lineWidth.toFixed(1)}
            </span>
          </label>
        </div>
      ) : null}

      {paused ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-control border border-warning/20 bg-warning-soft px-2.5 py-1.5 text-[11px] text-warning">
          <span role="status">已暂停自动推进 · 服务端仍在采集</span>
          <button
            type="button"
            className="rounded-control border border-warning/30 bg-surface px-2 py-0.5 font-medium text-warning hover:bg-warning-soft/80"
            onClick={togglePaused}
          >
            继续
          </button>
        </div>
      ) : null}

      {hasPoints ? (
        <div className="mt-3">
          <ResourceHistoryCanvas
            history={activeHistory as SystemResourceHistory}
            settings={settings}
            zoom={zoom}
            animationToken={animationToken}
            onZoomChange={handleZoomChange}
          />
          <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-[10px] text-ink-3">
            <span>
              时间区间{" "}
              <strong className="font-medium text-ink-2">
                {rangeStart ? formatClock(rangeStart, true) : "—"}
              </strong>{" "}
              –{" "}
              <strong className="font-medium text-ink-2">
                {rangeEnd ? formatClock(rangeEnd, true) : "—"}
              </strong>
            </span>
            <span>
              当前 {range.count} / {points.length} 点
            </span>
          </div>
        </div>
      ) : (
        <p className="mt-3 text-xs text-ink-3" role="status">
          正在积累采样数据；服务启动并完成第一次采样后会显示曲线。
        </p>
      )}
      {points.length === 1 ? (
        <p className="mt-1 text-[11px] text-ink-3" role="status">
          目前只有 1 个采样点，继续运行后才会形成趋势。
        </p>
      ) : null}
    </section>
  );
}
