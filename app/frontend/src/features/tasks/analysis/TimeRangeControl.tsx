import { useId, useRef, useState } from "react";
import { ChevronDown, Clock, X } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Input, Select } from "../../../components/ui/Input";
import { Tabs } from "../../../components/ui/Tabs";
import { formatNumber } from "../../../lib/format";
import { cn } from "../../../lib/cn";
import {
  DURATION_UNITS,
  DURATION_UNIT_LABELS,
  MAX_WINDOW_SECONDS,
  MIN_WINDOW_SECONDS,
  PRESET_GROUPS,
  RANGE_PRESETS,
  bucketLabel,
  countBuckets,
  durationValueLabel,
  formatShortDateTime,
  formatWindowDuration,
  localDateTimeToIso,
  naturalDurationUnit,
  parseDurationInput,
  toLocalDateTimeInput,
  type DurationPreset,
  type WindowUnit,
} from "./analysis";
import { ChartPopover } from "./ChartPopover";
import { useInSettingsSheet } from "./SettingsPanel";

type Tab = "relative" | "absolute";

export interface TimeRangeControlProps {
  mode: Tab;
  label: string;
  rangeStart: string | null;
  rangeEnd: string | null;
  pointCount: number;
  bucketSeconds: number;
  windowSeconds: number | null;
  dataStart: string | null;
  dataEnd: string | null;
  customStart: string;
  customEnd: string;
  rangeOutOfData?: boolean;
  minWindowSec?: number;
  maxWindowSec?: number;
  maxHistoryRangeSec?: number;
  precisionSec?: number;
  presets?: readonly DurationPreset[];
  onApplyRelative: (sec: number) => string | null;
  onApplyAbsolute: (startText: string, endText: string) => string | null;
  onApplyFull: () => void;
  onReturnDefault: () => void;
  disabled?: boolean;
  className?: string;
}

function durationBetween(start: string | null, end: string | null): number | null {
  if (!start || !end) return null;
  const a = Date.parse(start);
  const b = Date.parse(end);
  if (!Number.isFinite(a) || !Number.isFinite(b) || b <= a) return null;
  return Math.round((b - a) / 1000);
}

export function TimeRangeControl({
  mode,
  label,
  rangeStart,
  rangeEnd,
  pointCount,
  bucketSeconds,
  windowSeconds,
  dataStart,
  dataEnd,
  customStart,
  customEnd,
  rangeOutOfData = false,
  minWindowSec = MIN_WINDOW_SECONDS,
  maxWindowSec = MAX_WINDOW_SECONDS,
  maxHistoryRangeSec = MAX_WINDOW_SECONDS,
  precisionSec = 1,
  presets = RANGE_PRESETS,
  onApplyRelative,
  onApplyAbsolute,
  onApplyFull,
  onReturnDefault,
  disabled = false,
  className,
}: TimeRangeControlProps) {
  const nestedInSheet = useInSettingsSheet();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<Tab>(mode);
  const [customText, setCustomText] = useState("");
  const [customUnit, setCustomUnit] = useState<WindowUnit>("minute");
  const [startText, setStartText] = useState("");
  const [endText, setEndText] = useState("");
  const [now, setNow] = useState(() => new Date().getTime());
  const [error, setError] = useState<string | null>(null);
  const popoverId = useId();
  const previewId = useId();
  const startInputId = useId();
  const endInputId = useId();

  const dataStartIso = dataStart ?? rangeStart;
  const dataEndIso = dataEnd ?? rangeEnd;

  const seedDuration = (() => {
    if (windowSeconds && windowSeconds > 0) return windowSeconds;
    const span = durationBetween(rangeStart, rangeEnd);
    if (span && span > 0) return span;
    return 15 * 60;
  })();

  const seedDraftDuration = (seconds: number) => {
    const unit = naturalDurationUnit(seconds, DURATION_UNITS);
    setCustomUnit(unit);
    setCustomText(durationValueLabel(seconds, unit));
  };

  const seedAbsolute = () => {
    setStartText(
      customStart || (dataStartIso ? toLocalDateTimeInput(dataStartIso) : ""),
    );
    setEndText(customEnd || (dataEndIso ? toLocalDateTimeInput(dataEndIso) : ""));
  };

  const openPopover = () => {
    setTab(mode);
    seedDraftDuration(seedDuration);
    seedAbsolute();
    setNow(new Date().getTime());
    setError(null);
    setOpen(true);
  };

  const close = (returnFocus = true) => {
    setOpen(false);
    setError(null);
    if (returnFocus) {
      triggerRef.current?.focus({ preventScroll: true });
    }
  };

  const groups = PRESET_GROUPS.map((group) => ({
    group,
    items: presets.filter(
      (preset) =>
        preset.group === group &&
        preset.sec >= minWindowSec &&
        preset.sec <= maxWindowSec,
    ),
  })).filter((group) => group.items.length > 0);

  const fullActive = mode === "relative" && windowSeconds === null;
  const parsedDraftSec = parseDurationInput(customText, customUnit);
  const preview =
    parsedDraftSec === null
      ? `可填范围 ${formatWindowDuration(minWindowSec)}–${formatWindowDuration(maxWindowSec)}`
      : `≈ ${formatWindowDuration(parsedDraftSec)} · 按当前桶宽约 ${countBuckets(
          parsedDraftSec,
          bucketSeconds,
        )} 个桶`;

  const applyRelative = (sec: number) => {
    if (sec < minWindowSec) {
      setError(`不能小于 ${formatWindowDuration(minWindowSec)}。`);
      return;
    }
    if (sec > maxWindowSec) {
      setError(`不能大于 ${formatWindowDuration(maxWindowSec)}。`);
      return;
    }
    const message = onApplyRelative(sec);
    if (message) {
      setError(message);
      return;
    }
    close(true);
  };

  const applyCustom = () => {
    const sec = parseDurationInput(customText, customUnit);
    if (sec === null) {
      setError("请输入大于 0 的时长。");
      return;
    }
    applyRelative(sec);
  };

  const applyFull = () => {
    onApplyFull();
    close(true);
  };

  const applyAbsolute = () => {
    if (!startText || !endText) {
      setError("请填写完整的开始和结束时间。");
      return;
    }
    const startIso = localDateTimeToIso(startText);
    const endIso = localDateTimeToIso(endText);
    if (!startIso || !endIso) {
      setError("请填写完整的开始和结束时间。");
      return;
    }
    if (startIso >= endIso) {
      setError("结束时间必须晚于开始时间。");
      return;
    }
    if (Date.parse(endIso) > new Date().getTime() + 1000) {
      setError("结束时间不能晚于当前时间。");
      return;
    }
    const duration = (Date.parse(endIso) - Date.parse(startIso)) / 1000;
    if (duration < precisionSec) {
      setError(`时间范围至少需要 ${precisionSec} 秒。`);
      return;
    }
    if (duration > maxHistoryRangeSec) {
      setError(`时间范围不能超过 ${formatWindowDuration(maxHistoryRangeSec)}。`);
      return;
    }
    const message = onApplyAbsolute(startText, endText);
    if (message) {
      setError(message);
      return;
    }
    close(true);
  };

  const quickAbsolute = (sec: number) => {
    const anchor = Date.parse(dataEndIso ?? "") || new Date().getTime();
    const end = Math.floor(anchor / (precisionSec * 1000)) * precisionSec * 1000;
    const start = end - sec * 1000;
    setStartText(toLocalDateTimeInput(new Date(start).toISOString()));
    setEndText(toLocalDateTimeInput(new Date(end).toISOString()));
    setError(null);
  };

  const handleUnitChange = (nextUnit: WindowUnit) => {
    const currentSec = parseDurationInput(customText, customUnit);
    setCustomUnit(nextUnit);
    if (currentSec !== null) {
      setCustomText(durationValueLabel(currentSec, nextUnit));
    }
    setError(null);
  };

  const nowInput = toLocalDateTimeInput(new Date(now).toISOString());

  return (
    <div
      className={cn("flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1", className)}
    >
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? popoverId : undefined}
        aria-label={`时间范围：${label}，${formatShortDateTime(
          rangeStart,
          true,
        )} 至 ${formatShortDateTime(rangeEnd, true)}；点击调整`}
        title="点击调整时间范围"
        onClick={() => (open ? close(true) : openPopover())}
        className="inline-flex h-10 items-center gap-1.5 rounded-control border border-line bg-surface px-3 text-sm font-medium text-ink-2 shadow-raised transition hover:border-accent/30 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-not-allowed disabled:opacity-50 lg:h-8"
      >
        <Clock size={16} className="text-accent" aria-hidden="true" />
        <span className="whitespace-nowrap">{label}</span>
        <ChevronDown size={14} className="text-ink-3" aria-hidden="true" />
      </button>

      <span className="text-xs text-ink-3 tabular">
        {formatShortDateTime(rangeStart)} → {formatShortDateTime(rangeEnd)}
      </span>
      <span className="rounded-full border border-line bg-surface px-2 py-0.5 text-xs font-medium text-ink-2">
        {mode === "absolute" ? "固定区间" : "桶级"}
      </span>
      <span className="text-xs text-ink-3">
        {formatNumber(pointCount)} 个桶 · 每桶 {bucketLabel(bucketSeconds)}
      </span>

      <ChartPopover
        open={open}
        onClose={close}
        triggerRef={triggerRef}
        titleId={popoverId}
        kind="range"
        nestedInSheet={nestedInSheet}
        width={400}
      >
        <div className="flex items-start justify-between gap-2 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <h3
              id={`${popoverId}-heading`}
              className="text-base font-semibold text-ink"
            >
              时间范围
            </h3>
            <p className="mt-0.5 text-xs leading-5 text-ink-3">
              相对窗口与固定区间互斥，切换页签不会自动应用
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            aria-label="关闭时间范围"
            className="h-10 w-10 shrink-0 p-0 lg:h-8 lg:w-8"
            onClick={() => close(true)}
          >
            <X size={16} aria-hidden="true" />
          </Button>
        </div>

        <div className="px-4 pt-3">
          <Tabs
            items={[
              { key: "relative", label: "最近" },
              { key: "absolute", label: "精确区间" },
            ]}
            value={tab}
            onChange={(next) => {
              setTab(next as Tab);
              setError(null);
            }}
            ariaLabel="时间范围模式"
            size="sm"
            className="grid h-10 grid-cols-2 gap-0.5 rounded-control p-0.5 lg:h-8 [&_[role=tab]]:flex [&_[role=tab]]:h-full [&_[role=tab]]:items-center [&_[role=tab]]:justify-center [&_[role=tab]]:px-3 [&_[role=tab]]:py-0 [&_[role=tab]]:text-sm [&_[role=tab][aria-selected=true]]:font-medium [&_[role=tab][aria-selected=true]]:text-accent"
          />
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
          {tab === "relative" ? (
            <div role="tabpanel" aria-label="最近">
              {groups.map(({ group, items }) => (
                <section key={group} className="mb-3">
                  <div className="mb-1 text-xs font-medium text-ink-3">{group}</div>
                  <div className="grid grid-cols-3 gap-1.5">
                    {items.map((preset) => {
                      const active =
                        mode === "relative" && windowSeconds === preset.sec;
                      return (
                        <button
                          key={preset.sec}
                          type="button"
                          aria-pressed={active}
                          onClick={() => applyRelative(preset.sec)}
                          className={cn(
                            "min-h-10 rounded-control border px-2 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 lg:min-h-8",
                            active
                              ? "border-accent/30 bg-accent-soft text-accent"
                              : "border-line bg-surface text-ink-2 hover:bg-surface-muted",
                          )}
                        >
                          {preset.label}
                        </button>
                      );
                    })}
                  </div>
                </section>
              ))}

              <section className="mb-3">
                <div className="mb-1 text-xs font-medium text-ink-3">全程</div>
                <button
                  type="button"
                  aria-pressed={fullActive}
                  onClick={applyFull}
                  className={cn(
                    "min-h-10 w-full rounded-control border px-2 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 lg:min-h-8",
                    fullActive
                      ? "border-accent/30 bg-accent-soft text-accent"
                      : "border-line bg-surface text-ink-2 hover:bg-surface-muted",
                  )}
                >
                  整次运行
                </button>
              </section>

              <div className="rounded-control border border-line bg-surface-muted/70 p-2.5">
                <div className="mb-1.5 text-xs font-medium text-ink-2">自定义时长</div>
                <div className="flex items-center gap-1.5">
                  <Input
                    type="text"
                    inputMode="decimal"
                    autoComplete="off"
                    value={customText}
                    onChange={(event) => {
                      setCustomText(event.target.value);
                      if (error) setError(null);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                        applyCustom();
                      }
                    }}
                    aria-label="自定义时长数值"
                    aria-invalid={Boolean(error)}
                    aria-describedby={previewId}
                    className="h-10 min-w-0 flex-1 border-line bg-surface px-2.5 text-base lg:h-8 lg:text-sm"
                  />
                  <Select
                    value={customUnit}
                    onChange={(event) =>
                      handleUnitChange(event.target.value as WindowUnit)
                    }
                    aria-label="自定义时长单位"
                    className="h-10 w-auto border-line bg-surface px-2 text-base lg:h-8 lg:text-sm"
                  >
                    {DURATION_UNITS.map((unit) => (
                      <option key={unit} value={unit}>
                        {DURATION_UNIT_LABELS[unit]}
                      </option>
                    ))}
                  </Select>
                  <Button
                    variant="secondary"
                    size="sm"
                    className="h-10 border-accent/20 bg-accent-soft px-3 text-sm text-accent hover:bg-accent-soft/70 lg:h-8"
                    onClick={applyCustom}
                  >
                    应用
                  </Button>
                </div>
                <p id={previewId} className="mt-1.5 text-xs leading-5 text-ink-3">
                  {preview}
                </p>
              </div>

              <p className="mt-2 text-xs leading-5 text-ink-3">
                相对窗口以数据截止时间为终点；整次运行查看本次全部数据。
              </p>
            </div>
          ) : (
            <div role="tabpanel" aria-label="精确区间">
              <div className="mb-2 flex flex-wrap items-center gap-1.5">
                {[15 * 60, 60 * 60, 6 * 60 * 60].map((sec) => (
                  <button
                    key={sec}
                    type="button"
                    onClick={() => quickAbsolute(sec)}
                    className="min-h-10 rounded-control border border-line bg-surface px-2.5 py-1.5 text-sm font-medium text-ink-2 transition-colors hover:bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 lg:min-h-8"
                  >
                    最近 {formatWindowDuration(sec)}
                  </button>
                ))}
              </div>

              <div className="space-y-2">
                <label htmlFor={startInputId} className="block">
                  <span className="mb-1 block text-xs font-medium text-ink-2">
                    开始时间（本地）
                  </span>
                  <Input
                    id={startInputId}
                    type="datetime-local"
                    step={precisionSec}
                    value={startText}
                    max={endText || undefined}
                    onChange={(event) => setStartText(event.target.value)}
                    aria-label="开始时间（本地）"
                    className="h-10 w-full border-line bg-surface px-2.5 text-base lg:h-8 lg:text-sm"
                  />
                </label>
                <label htmlFor={endInputId} className="block">
                  <span className="mb-1 block text-xs font-medium text-ink-2">
                    结束时间（右界不含）
                  </span>
                  <Input
                    id={endInputId}
                    type="datetime-local"
                    step={precisionSec}
                    value={endText}
                    min={startText || undefined}
                    max={nowInput}
                    onChange={(event) => setEndText(event.target.value)}
                    aria-label="结束时间（本地）"
                    className="h-10 w-full border-line bg-surface px-2.5 text-base lg:h-8 lg:text-sm"
                  />
                </label>
              </div>

              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  size="sm"
                  className="h-10 px-3 text-sm lg:h-8"
                  onClick={applyAbsolute}
                >
                  应用区间
                </Button>
                {mode === "absolute" ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    className="h-10 px-3 text-sm lg:h-8"
                    onClick={() => {
                      onReturnDefault();
                      close(true);
                    }}
                  >
                    返回最近
                  </Button>
                ) : null}
              </div>

              <div className="mt-3 rounded-control border border-line bg-surface-muted/70 px-2.5 py-2 text-xs leading-5 text-ink-3">
                <div>
                  当前生效：{formatShortDateTime(rangeStart, true)} →{" "}
                  {formatShortDateTime(rangeEnd, true)}
                </div>
                <div className="mt-0.5">
                  数据范围 {formatShortDateTime(dataStart, true)} –{" "}
                  {formatShortDateTime(dataEnd, true)}；最多{" "}
                  {formatWindowDuration(maxHistoryRangeSec)}，结束时间不能晚于当前时间。
                </div>
                {rangeOutOfData ? (
                  <div className="mt-0.5 font-medium text-warning">
                    超出数据范围的部分没有数据点。
                  </div>
                ) : null}
              </div>

              <p className="mt-2 text-xs leading-5 text-ink-3">
                固定区间不随刷新移动；应用后会暂停自动推进，点「返回最近」恢复滚动窗口。
              </p>
            </div>
          )}

          {error ? (
            <p
              role="alert"
              className="mt-2 rounded-control bg-warning-soft px-2.5 py-2 text-sm font-medium text-warning"
            >
              {error}
            </p>
          ) : null}
        </div>

        <div className="border-t border-line px-4 py-2.5 text-xs leading-5 text-ink-3">
          触发器始终显示当前范围与实际起止；面板关闭后状态回到触发器。
        </div>
      </ChartPopover>
    </div>
  );
}
