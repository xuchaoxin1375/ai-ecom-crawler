import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown, X } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Input, Select } from "../../../components/ui/Input";
import { formatNumber } from "../../../lib/format";
import { cn } from "../../../lib/cn";
import {
  BUCKET_PRESETS,
  DURATION_UNITS,
  DURATION_UNIT_LABELS,
  DURATION_UNIT_SECONDS,
  MAX_ANALYSIS_POINTS,
  MAX_BUCKET_SECONDS,
  MIN_BUCKET_SECONDS,
  bucketLabel,
  countBuckets,
  durationValueLabel,
  formatWindowDuration,
  naturalDurationUnit,
  parseDurationInput,
  type DurationPreset,
  type WindowUnit,
} from "./analysis";
import { ChartPopover } from "./ChartPopover";
import { useInSettingsSheet } from "./SettingsPanel";

function BucketLiveProgress({
  elapsedSec,
  totalSec,
}: {
  elapsedSec: number;
  totalSec: number;
}) {
  const total = Math.max(1, Math.round(totalSec));
  const elapsed = Math.max(0, Math.min(total, Math.round(elapsedSec)));
  const pct = Math.min(100, (elapsed / total) * 100);
  const fillRef = useRef<HTMLElement | null>(null);
  const previousRef = useRef(elapsed);

  useLayoutEffect(() => {
    const fill = fillRef.current;
    if (!fill) return;
    const previous = previousRef.current;
    if (elapsed < previous) {
      // 满桶后归零进入下一桶：直接落位，不让进度条倒着扫回去。
      fill.style.transition = "none";
      fill.style.width = `${pct}%`;
      void fill.offsetWidth;
      fill.style.transition = "";
    } else {
      fill.style.width = `${pct}%`;
    }
    previousRef.current = elapsed;
  }, [elapsed, pct]);

  return (
    <span
      className="bucket-live"
      role="progressbar"
      aria-label="末桶收集进度"
      aria-valuemin={0}
      aria-valuemax={total}
      aria-valuenow={elapsed}
      aria-valuetext={`${elapsed}/${total} 秒`}
      title="最后一个桶的收集进度；满桶后归零进入下一桶"
    >
      <span className="bucket-live-dot" aria-hidden="true" />
      <span className="bucket-live-label">末桶</span>
      <span className="bucket-live-track" aria-hidden="true">
        <i ref={fillRef} className="bucket-live-fill" style={{ width: `${pct}%` }} />
      </span>
      <span className="bucket-live-text">
        {elapsed}/{total}
      </span>
    </span>
  );
}

export interface BucketControlProps {
  mode: "auto" | "manual";
  onModeChange: (mode: "auto" | "manual") => void;
  bucketSeconds: number;
  manualBucketSeconds: number;
  onManualChange: (sec: number) => string | null;
  onRestoreAuto: () => void;
  optionsSec?: readonly number[];
  pointCount: number;
  maxPoints?: number;
  durationSec?: number;
  truncated?: boolean;
  liveProgress?: { elapsedSec: number; totalSec: number } | null;
  minBucketSec?: number;
  maxBucketSec?: number;
  disabled?: boolean;
}

export function BucketControl({
  mode,
  onModeChange,
  bucketSeconds,
  manualBucketSeconds,
  onManualChange,
  onRestoreAuto,
  optionsSec,
  pointCount,
  maxPoints = MAX_ANALYSIS_POINTS,
  durationSec,
  truncated = false,
  liveProgress = null,
  minBucketSec = MIN_BUCKET_SECONDS,
  maxBucketSec = MAX_BUCKET_SECONDS,
  disabled = false,
}: BucketControlProps) {
  const nestedInSheet = useInSettingsSheet();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const returnFocusRef = useRef(false);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [unit, setUnit] = useState<WindowUnit>("minute");
  const [error, setError] = useState<string | null>(null);
  const popoverId = useId();
  const previewId = useId();
  const errorId = useId();

  const currentSec = mode === "manual" ? manualBucketSeconds : bucketSeconds;
  const maxByDuration =
    typeof durationSec === "number" && Number.isFinite(durationSec) && durationSec > 0
      ? Math.min(maxBucketSec, Math.max(minBucketSec, durationSec))
      : maxBucketSec;
  const allowedUnits = DURATION_UNITS.filter(
    (candidate) =>
      candidate === "second" ||
      maxByDuration >= DURATION_UNIT_SECONDS[candidate] - 1e-9,
  );
  const effectiveUnit = allowedUnits.includes(unit) ? unit : allowedUnits[0];

  const visiblePresets: readonly DurationPreset[] = BUCKET_PRESETS.filter((preset) => {
    if (preset.sec < minBucketSec || preset.sec > maxBucketSec) return false;
    if (
      typeof durationSec === "number" &&
      durationSec > 0 &&
      preset.sec > durationSec
    ) {
      return false;
    }
    if (optionsSec && !optionsSec.includes(preset.sec)) return false;
    return true;
  });
  const groups = (["分钟", "小时"] as const)
    .map((group) => ({
      group,
      items: visiblePresets.filter((preset) => preset.group === group),
    }))
    .filter((group) => group.items.length > 0);

  const parsedDraftSec = parseDurationInput(text, effectiveUnit);
  const preview =
    parsedDraftSec === null
      ? `可填范围 ${formatWindowDuration(minBucketSec)}–${formatWindowDuration(maxByDuration)}`
      : `≈ ${formatWindowDuration(parsedDraftSec)} · 当前范围约 ${countBuckets(
          durationSec && durationSec > 0 ? durationSec : currentSec,
          parsedDraftSec,
        )} 个桶`;

  const openPopover = () => {
    const nextUnit = naturalDurationUnit(currentSec, allowedUnits);
    setUnit(nextUnit);
    setText(durationValueLabel(currentSec, nextUnit));
    setError(null);
    setOpen(true);
  };

  useEffect(() => {
    if (open || !returnFocusRef.current) return;
    returnFocusRef.current = false;
    triggerRef.current?.focus({ preventScroll: true });
  }, [open]);

  const close = (returnFocus = true) => {
    returnFocusRef.current = returnFocus;
    setOpen(false);
    setError(null);
  };

  const commitSec = (sec: number): void => {
    if (sec < minBucketSec) {
      setError(`桶宽不能细于 ${formatWindowDuration(minBucketSec)}；请增大桶宽。`);
      return;
    }
    if (sec > maxBucketSec) {
      setError(`桶宽不能大于 ${formatWindowDuration(maxBucketSec)} 的后端上限。`);
      return;
    }
    if (typeof durationSec === "number" && durationSec > 0 && sec > durationSec) {
      setError(
        `桶宽不能大于当前范围 ${formatWindowDuration(durationSec)}；请缩小桶宽或扩大范围。`,
      );
      return;
    }
    const message = onManualChange(sec);
    if (message) {
      setError(message);
      return;
    }
    setError(null);
    close(true);
  };

  const applyCustom = () => {
    const sec = parseDurationInput(text, effectiveUnit);
    if (sec === null) {
      setError("请输入大于 0 的桶宽。");
      return;
    }
    commitSec(sec);
  };

  const handleUnitChange = (nextUnit: WindowUnit) => {
    const current = parseDurationInput(text, effectiveUnit);
    setUnit(nextUnit);
    if (current !== null) {
      setText(durationValueLabel(current, nextUnit));
    }
    setError(null);
  };

  const hint =
    mode === "auto"
      ? "自动：服务端按运行跨度选择 1 分钟或 5 分钟桶；直接改桶宽即转手动。"
      : "手动锁定：桶宽不随窗口或自动刷新变化；可点桶宽弹层恢复自动。";
  const warning = truncated
    ? `当前只显示最近 ${formatNumber(maxPoints)} 个桶，超过 ${formatNumber(
        maxPoints,
      )} 个桶的渲染上限；请增大桶宽或缩小范围。`
    : pointCount > 300
      ? `当前 ${formatNumber(pointCount)} 个桶，超过 300 个桶的交互预警；建议增大桶宽或缩小范围。`
      : pointCount === 1
        ? "当前范围不足 2 个桶，仅 1 个桶；请缩小桶宽或增大窗口。"
        : "";

  return (
    <div className={cn("bucket-group", disabled && "opacity-50")}>
      <div className="bucket-row">
        <div className="bucket-item bucket-item-head">
          <span className="text-sm font-semibold text-ink">聚合粒度</span>
          <div className="bucket-mode-group" role="group" aria-label="聚合粒度模式">
            {(
              [
                ["auto", "自动"],
                ["manual", "手动"],
              ] as const
            ).map(([value, label]) => {
              const active = mode === value;
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={active}
                  disabled={disabled}
                  title={
                    value === "auto"
                      ? "服务端按运行跨度自动选择桶宽"
                      : "锁定当前桶宽；窗口变化时不自动改桶"
                  }
                  onClick={() => onModeChange(value)}
                >
                  {label}
                </button>
              );
            })}
          </div>
        </div>

        <span className="bucket-divider" aria-hidden="true" />

        <div className="bucket-item">
          <span className="bucket-label">桶宽</span>
          <button
            ref={triggerRef}
            type="button"
            disabled={disabled}
            aria-haspopup="dialog"
            aria-expanded={open}
            aria-controls={open ? popoverId : undefined}
            aria-label={`聚合桶宽：${bucketLabel(currentSec)}；点击调整`}
            onClick={() => (open ? close(true) : openPopover())}
            className="bucket-trigger"
            title="点击选择聚合桶宽预设或输入自定义数值"
          >
            <span className="bucket-trigger-value">{bucketLabel(currentSec)}</span>
            <ChevronDown size={14} aria-hidden="true" />
          </button>
        </div>

        <span className="bucket-divider" aria-hidden="true" />

        <div className="bucket-item">
          <span className="bucket-label">桶数</span>
          <span className="bucket-readout">
            <span className="bucket-count">{formatNumber(pointCount)}</span>
            <span className="bucket-readout-sep" aria-hidden="true">
              /
            </span>
            <span className="bucket-target">上限 {formatNumber(maxPoints)} 桶</span>
          </span>
        </div>
      </div>

      <div className="bucket-foot">
        {liveProgress ? (
          <BucketLiveProgress
            elapsedSec={liveProgress.elapsedSec}
            totalSec={liveProgress.totalSec}
          />
        ) : null}
        <p className="bucket-note">{hint}</p>
      </div>
      <p className="bucket-warn" role="status">
        {warning}
      </p>

      <ChartPopover
        open={open}
        onClose={close}
        triggerRef={triggerRef}
        titleId={popoverId}
        kind="bucket"
        nestedInSheet={nestedInSheet}
        width={400}
        initialFocusSelector='button[data-bucket-preset][aria-pressed="true"]:not([disabled])'
      >
        <div className="flex items-start justify-between gap-2 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <h3
              id={`${popoverId}-heading`}
              className="text-base font-semibold text-ink"
            >
              聚合桶宽
            </h3>
            <p className="mt-0.5 text-xs leading-5 text-ink-3">
              只改变每个点覆盖的时长与桶数，不改变时间范围
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            aria-label="关闭聚合桶宽"
            className="h-10 w-10 shrink-0 p-0 lg:h-8 lg:w-8"
            onClick={() => close(true)}
          >
            <X size={16} aria-hidden="true" />
          </Button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
          {groups.length > 0 ? (
            groups.map(({ group, items }) => (
              <section key={group} className="mb-3">
                <div className="mb-1 text-xs font-medium text-ink-3">{group}</div>
                <div className="bucket-preset-grid">
                  {items.map((preset) => {
                    const active = Math.abs(preset.sec - currentSec) < 0.5;
                    return (
                      <button
                        key={preset.sec}
                        type="button"
                        data-bucket-preset="true"
                        aria-pressed={active}
                        onClick={() => {
                          // React Compiler 把 commitSec 上溯到 ChartPopover 的 ref 参数；
                          // 此处只在点击事件里关闭弹层并在 effect 中归还焦点。
                          // eslint-disable-next-line react-hooks/refs
                          commitSec(preset.sec);
                        }}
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
            ))
          ) : (
            <p className="mb-3 rounded-control border border-line bg-surface-muted/70 px-2.5 py-2 text-xs leading-5 text-ink-3">
              当前范围没有标准档位，可直接输入自定义桶宽。
            </p>
          )}

          <div className="rounded-control border border-line bg-surface-muted/70 p-2.5">
            <div className="mb-1.5 text-xs font-medium text-ink-2">自定义桶宽</div>
            <div className="flex items-center gap-1.5">
              <Input
                type="text"
                inputMode="decimal"
                autoComplete="off"
                value={text}
                onChange={(event) => {
                  setText(event.target.value);
                  if (error) setError(null);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    applyCustom();
                  }
                }}
                aria-label="自定义桶宽数值"
                aria-invalid={Boolean(error)}
                aria-describedby={error ? `${previewId} ${errorId}` : previewId}
                className="h-10 min-w-0 flex-1 border-line bg-surface px-2.5 text-base lg:h-8 lg:text-sm"
              />
              <Select
                value={effectiveUnit}
                onChange={(event) => handleUnitChange(event.target.value as WindowUnit)}
                aria-label="自定义桶宽单位"
                className="h-10 w-auto border-line bg-surface px-2 text-base lg:h-8 lg:text-sm"
              >
                {allowedUnits.map((value) => (
                  <option key={value} value={value}>
                    {DURATION_UNIT_LABELS[value]}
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

          {error ? (
            <p
              id={errorId}
              role="alert"
              className="mt-2 rounded-control bg-warning-soft px-2.5 py-2 text-sm font-medium text-warning"
            >
              {error}
            </p>
          ) : null}

          <p className="mt-2 text-xs leading-5 text-ink-3">
            预设仅列当前范围有效档位；切单位会换算数值并保持时长。
          </p>
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-line px-4 py-2.5">
          <span className="text-xs leading-5 text-ink-3">
            点选或应用后立即生效并转为手动锁定。
          </span>
          {mode === "manual" ? (
            <Button
              variant="secondary"
              size="sm"
              className="h-10 shrink-0 px-2.5 text-sm lg:h-8"
              onClick={() => {
                onRestoreAuto();
                close(true);
              }}
            >
              恢复自动
            </Button>
          ) : null}
        </div>
      </ChartPopover>
    </div>
  );
}
