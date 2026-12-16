import { useId } from "react";
import { Checkbox } from "../../../components/ui/Input";
import { Switch } from "../../../components/ui/Switch";
import { cn } from "../../../lib/cn";
import {
  ANIMATION_STYLE_HINTS,
  ANIMATION_STYLE_LABELS,
  CHART_ANIMATION_STYLES,
  LINE_WIDTH_MAX,
  LINE_WIDTH_MIN,
  LINE_WIDTH_STEP,
  WHEEL_STEP_MAX,
  WHEEL_STEP_MIN,
  WHEEL_STEP_STEP,
  normalizeWheelStep,
  type ChartAnimationStyle,
} from "./analysis";

export interface ChartDisplaySettings {
  showSymbol: boolean;
  lineWidth: number;
  animation: boolean;
  animationStyle: ChartAnimationStyle;
  splitShowX: boolean;
  wheelAdjust: boolean;
  wheelStep: number;
}

export function ChartDisplayControls({
  value,
  onChange,
  splitMode,
  reducedMotion = false,
}: {
  value: ChartDisplaySettings;
  onChange: (patch: Partial<ChartDisplaySettings>) => void;
  /** 只在分图模式显示逐图横轴开关；切走时保留偏好。 */
  splitMode: boolean;
  reducedMotion?: boolean;
}) {
  const motionDisabled = !value.animation || reducedMotion;
  const idPrefix = useId();
  const splitXId = `${idPrefix}-split-x`;
  const symbolId = `${idPrefix}-symbols`;
  const animationId = `${idPrefix}-animation`;
  const animationHint =
    reducedMotion && value.animation
      ? "系统已开启减少动态效果，图表动画与界面过渡暂不播放"
      : !value.animation
        ? "动画已关闭：图表入场、实时更新与界面过渡立即切换"
        : ANIMATION_STYLE_HINTS[value.animationStyle];

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-ink-2">
        <span className="font-semibold text-ink">显示</span>

        {splitMode ? (
          <label
            htmlFor={splitXId}
            className="inline-flex cursor-pointer items-center gap-1.5"
          >
            <Checkbox
              id={splitXId}
              checked={value.splitShowX}
              onChange={(event) => onChange({ splitShowX: event.target.checked })}
            />
            分图X轴
          </label>
        ) : null}

        <label
          htmlFor={symbolId}
          className="inline-flex cursor-pointer items-center gap-1.5"
        >
          <Checkbox
            id={symbolId}
            checked={value.showSymbol}
            onChange={(event) => onChange({ showSymbol: event.target.checked })}
          />
          节点
        </label>

        <label className="inline-flex items-center gap-2">
          <span>线宽</span>
          <input
            type="range"
            min={LINE_WIDTH_MIN}
            max={LINE_WIDTH_MAX}
            step={LINE_WIDTH_STEP}
            value={value.lineWidth}
            onChange={(event) => onChange({ lineWidth: Number(event.target.value) })}
            aria-label="线宽"
            className="h-3.5 w-24 accent-accent"
          />
          <span className="w-6 text-right tabular text-xs text-ink-3">
            {value.lineWidth}
          </span>
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-line pt-2.5 text-sm text-ink-2">
        <span className="font-semibold text-ink">动画</span>
        <label
          htmlFor={animationId}
          className="inline-flex cursor-pointer items-center gap-1.5"
          title={
            reducedMotion
              ? "系统已开启减少动态效果：图表动画与界面过渡暂不播放"
              : "关闭后图表入场、实时更新与界面过渡都不再播放动画"
          }
        >
          <Checkbox
            id={animationId}
            checked={value.animation}
            onChange={(event) => onChange({ animation: event.target.checked })}
          />
          启用
        </label>
        <div
          className={cn(
            "inline-flex h-10 items-center rounded-control border border-line bg-surface-muted p-0.5 lg:h-8",
            motionDisabled && "opacity-40",
          )}
          role="group"
          aria-label="动画样式"
          aria-disabled={motionDisabled}
        >
          {CHART_ANIMATION_STYLES.map((style) => {
            const active = value.animationStyle === style;
            return (
              <button
                key={style}
                type="button"
                aria-pressed={active}
                aria-disabled={motionDisabled}
                disabled={motionDisabled}
                title={
                  style === "drop"
                    ? "曲线从顶部落入"
                    : style === "draw"
                      ? "从左向右展开"
                      : "整图渐显"
                }
                onClick={() => onChange({ animationStyle: style })}
                className={cn(
                  "inline-flex h-full items-center rounded-control px-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-not-allowed",
                  active && !motionDisabled
                    ? "bg-surface text-accent shadow-raised"
                    : "text-ink-2",
                )}
              >
                {ANIMATION_STYLE_LABELS[style]}
              </button>
            );
          })}
        </div>
        <span className="text-xs leading-5 text-ink-3" role="status">
          {animationHint}
        </span>
      </div>

      <div className="flex flex-col gap-2 border-t border-line pt-2.5 text-sm">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="font-semibold text-ink">滚轮调节窗口</span>
          <span className="text-xs leading-5 text-ink-3">
            开启后：按当前窗口收放；关闭时滚轮不影响图表，页面正常滚动
          </span>
          <div className="ml-auto shrink-0">
            <Switch
              checked={value.wheelAdjust}
              label="滚轮调节窗口"
              onChange={(checked) => onChange({ wheelAdjust: checked })}
            />
          </div>
        </div>
        <div
          className={cn(
            "flex flex-wrap items-center gap-2",
            !value.wheelAdjust && "opacity-40",
          )}
          aria-disabled={!value.wheelAdjust}
        >
          <span className="w-20 text-ink-2">每格变化</span>
          <input
            type="range"
            min={WHEEL_STEP_MIN}
            max={WHEEL_STEP_MAX}
            step={WHEEL_STEP_STEP}
            value={value.wheelStep}
            disabled={!value.wheelAdjust}
            aria-label="滚轮每格变化"
            onChange={(event) =>
              onChange({
                wheelStep: normalizeWheelStep(Number(event.target.value)),
              })
            }
            className="h-3.5 w-40 min-w-0 accent-accent disabled:cursor-not-allowed sm:w-56"
          />
          <span className="w-12 tabular text-ink-3">
            {Math.round(value.wheelStep * 100)}%
          </span>
          <span className="text-xs leading-5 text-ink-3">数值越小，每格变化越剧烈</span>
        </div>
      </div>
    </div>
  );
}
