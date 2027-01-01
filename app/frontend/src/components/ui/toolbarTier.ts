export type ToolbarTier = "compact" | "medium" | "wide";

export interface ToolbarTierThresholds {
  readonly medium: number;
  readonly wide: number;
}

/**
 * 试点工具栏阈值按项目实际控件宽度量测；容器尚未测量（0 或非有限值）时
 * 按宽档处理，避免首帧或测试环境把控件闪进“更多操作”。
 */
export const DEFAULT_TOOLBAR_TIER_THRESHOLDS: ToolbarTierThresholds = {
  medium: 740,
  wide: 980,
};

export function resolveToolbarTier(
  width: number | null | undefined,
  thresholds: ToolbarTierThresholds = DEFAULT_TOOLBAR_TIER_THRESHOLDS,
): ToolbarTier {
  if (typeof width !== "number" || !Number.isFinite(width) || width <= 0) {
    return "wide";
  }
  if (width >= thresholds.wide) return "wide";
  if (width >= thresholds.medium) return "medium";
  return "compact";
}
