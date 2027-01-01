import { type RefObject, useLayoutEffect } from "react";

type AnchoredTarget = { readonly current: HTMLElement | null };

export interface AnchoredPopoverHorizontalInput {
  anchorLeft: number | null;
  containerLeft: number | null;
  containerWidth: number;
  isNarrow: boolean;
  maxWidth: number;
  margin: number;
  narrowInset: number;
  viewportWidth: number;
  rightBoundary: number;
}

export interface AnchoredPopoverHorizontal {
  left: number;
  width: number;
}

/** 计算锚定气泡的水平位置与宽度（视口坐标）。 */
export function computeAnchoredPopoverHorizontal({
  anchorLeft,
  containerLeft,
  containerWidth,
  isNarrow,
  maxWidth,
  margin,
  narrowInset,
  viewportWidth,
  rightBoundary,
}: AnchoredPopoverHorizontalInput): AnchoredPopoverHorizontal {
  if (isNarrow && containerLeft !== null) {
    const width = Math.max(0, Math.min(maxWidth, containerWidth - narrowInset * 2));
    return { left: containerLeft + narrowInset, width };
  }

  const boundedRight = Math.max(margin, Math.min(viewportWidth, rightBoundary));
  const width = Math.max(
    0,
    Math.min(maxWidth, viewportWidth - margin * 2, boundedRight - margin),
  );
  const preferredLeft = anchorLeft !== null ? anchorLeft : margin;
  const maxLeft = Math.max(margin, boundedRight - margin - width);
  const left = Math.min(Math.max(preferredLeft, margin), maxLeft);
  return { left, width };
}

/**
 * 推开式抽屉打开时，气泡右缘停在抽屉左侧，保持“主内容与抽屉并列”的空间关系。
 * 宿主用 `data-popover-drawer="push"` 标记推开式抽屉容器。
 */
function findRightBoundary(viewportWidth: number): number {
  const drawer = document.querySelector<HTMLElement>('[data-popover-drawer="push"]');
  if (!drawer) return viewportWidth;
  const rect = drawer.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return viewportWidth;
  return Math.min(viewportWidth, viewportWidth - rect.width);
}

/**
 * 非模态气泡面板的定位：以触发按钮为锚点，渲染时写入绝对定位、最大高度与箭头位置。
 */
export function useAnchoredPopover({
  panelRef,
  anchorRef,
  fallbackAnchorRef,
  maxWidth,
  gap = 12,
  margin = 12,
  narrowInset = 8,
  flipThreshold = 300,
}: {
  panelRef: RefObject<HTMLElement | null>;
  anchorRef?: AnchoredTarget;
  fallbackAnchorRef?: AnchoredTarget;
  maxWidth: number;
  gap?: number;
  margin?: number;
  narrowInset?: number;
  flipThreshold?: number;
}) {
  useLayoutEffect(() => {
    const panel = panelRef.current;
    if (!panel) return;
    const offsetParent = panel.offsetParent;
    // 只有真正的定位祖先才按容器内绝对坐标计算；body/静态祖先改为视口 fixed。
    const container =
      offsetParent instanceof HTMLElement &&
      offsetParent !== document.body &&
      offsetParent !== document.documentElement &&
      getComputedStyle(offsetParent).position !== "static"
        ? offsetParent
        : null;
    let frame = 0;

    const updatePosition = () => {
      frame = 0;
      const anchor = anchorRef?.current ?? fallbackAnchorRef?.current ?? null;
      const anchorRect = anchor?.isConnected ? anchor.getBoundingClientRect() : null;
      const viewportWidth = document.documentElement.clientWidth || window.innerWidth;
      const viewportHeight = window.innerHeight;
      const isNarrow =
        typeof window.matchMedia === "function"
          ? window.matchMedia("(max-width: 640px)").matches
          : false;
      const containerRect = container ? container.getBoundingClientRect() : null;
      const containerLeft =
        container && containerRect ? containerRect.left + container.clientLeft : null;
      const containerTop =
        container && containerRect ? containerRect.top + container.clientTop : 0;
      const containerBottom =
        container && containerRect
          ? containerRect.top + container.clientTop + container.clientHeight
          : viewportHeight;
      const rightBoundary = isNarrow ? viewportWidth : findRightBoundary(viewportWidth);

      const { left, width } = computeAnchoredPopoverHorizontal({
        anchorLeft: anchorRect ? anchorRect.left : null,
        containerLeft,
        containerWidth: container?.clientWidth ?? 0,
        isNarrow,
        maxWidth,
        margin,
        narrowInset,
        viewportWidth,
        rightBoundary,
      });

      const topbarHeight =
        Number.parseFloat(
          getComputedStyle(document.documentElement).getPropertyValue("--topbar-h"),
        ) || 56;
      const minTop = topbarHeight + margin;
      const spaceBelow = anchorRect
        ? viewportHeight - (anchorRect.bottom + gap) - margin
        : viewportHeight - margin - minTop;
      const spaceAbove = anchorRect ? anchorRect.top - gap - minTop : 0;
      const placeAbove = Boolean(
        anchorRect && spaceBelow < flipThreshold && spaceAbove > spaceBelow,
      );
      const available = Math.max(0, Math.floor(placeAbove ? spaceAbove : spaceBelow));

      panel.dataset.placement = placeAbove ? "above" : "below";
      panel.dataset.anchored = anchorRect ? "true" : "false";
      panel.style.width = `${width}px`;
      panel.style.maxHeight = `${available}px`;
      panel.style.top = "auto";
      panel.style.bottom = "auto";
      panel.style.right = "auto";

      if (!containerRect) {
        panel.style.position = "fixed";
        panel.style.left = `${left}px`;
        if (!anchorRect) panel.style.top = `${minTop}px`;
        else if (placeAbove) {
          panel.style.bottom = `${viewportHeight - anchorRect.top + gap}px`;
        } else panel.style.top = `${anchorRect.bottom + gap}px`;
      } else {
        const leftInContainer = left - (containerLeft ?? 0);
        panel.style.position = "absolute";
        panel.style.left = `${leftInContainer}px`;
        if (!anchorRect) panel.style.top = `${containerRect.height + gap}px`;
        else if (placeAbove) {
          panel.style.bottom = `${containerBottom - anchorRect.top + gap}px`;
        } else panel.style.top = `${anchorRect.bottom - containerTop + gap}px`;
      }

      const edge = Math.min(18, width / 2);
      const arrowCenter = anchorRect
        ? anchorRect.left + anchorRect.width / 2 - left
        : width / 2;
      const arrowX = Math.min(
        Math.max(arrowCenter, edge),
        Math.max(edge, width - edge),
      );
      panel.style.setProperty("--popover-arrow-x", `${arrowX}px`);
    };

    const schedule = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(updatePosition);
    };

    updatePosition();
    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, true);
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(schedule);
    const anchor = anchorRef?.current ?? fallbackAnchorRef?.current;
    if (anchor) observer?.observe(anchor);
    if (container) observer?.observe(container);
    observer?.observe(document.documentElement);
    if (document.body) observer?.observe(document.body);
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule, true);
      observer?.disconnect();
    };
    // The panel mounts together with this hook; positioning re-runs when anchors or geometry change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anchorRef, fallbackAnchorRef, maxWidth, gap, margin, narrowInset, flipThreshold]);
}
