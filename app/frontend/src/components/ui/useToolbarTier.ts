import { type RefObject, useEffect, useState } from "react";
import {
  DEFAULT_TOOLBAR_TIER_THRESHOLDS,
  resolveToolbarTier,
  type ToolbarTier,
  type ToolbarTierThresholds,
} from "./toolbarTier";

/**
 * 按工具栏容器的实际像素宽度分档，而非按视口宽度猜测：
 * 侧栏折叠、弹窗内嵌或双列布局变化时，容器变宽才露出更多行内动作。
 */
export function useToolbarTier(
  ref: RefObject<HTMLElement | null>,
  thresholds: ToolbarTierThresholds = DEFAULT_TOOLBAR_TIER_THRESHOLDS,
): ToolbarTier {
  const [tier, setTier] = useState<ToolbarTier>("wide");
  const { medium, wide } = thresholds;

  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () =>
      setTier(resolveToolbarTier(element.clientWidth, { medium, wide }));
    update();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(update);
      observer.observe(element);
      return () => observer.disconnect();
    }
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [medium, ref, wide]);

  return tier;
}
