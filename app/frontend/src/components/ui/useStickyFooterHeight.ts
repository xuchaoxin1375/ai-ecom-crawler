import { useLayoutEffect, useState } from "react";

/**
 * 测量吸底表尾的实时高度（仅 `position: sticky` 时计入）。
 * 页面把它写入 `--sticky-footer-height`，批量条据此停靠在分页底栏上方，
 * 不把吸底表尾顶离视口底部。
 */
export function useStickyFooterHeight(): [
  (element: HTMLElement | null) => void,
  number,
] {
  const [element, setElement] = useState<HTMLElement | null>(null);
  const [height, setHeight] = useState(0);

  useLayoutEffect(() => {
    if (!element) return;
    const update = () => {
      const sticky = window.getComputedStyle(element).position === "sticky";
      setHeight(sticky ? Math.ceil(element.getBoundingClientRect().height) : 0);
    };
    update();
    const resizeObserver =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    resizeObserver?.observe(element);
    const mutationObserver =
      typeof MutationObserver === "undefined" ? null : new MutationObserver(update);
    mutationObserver?.observe(element, {
      attributes: true,
      attributeFilter: ["class", "style"],
    });
    window.addEventListener("resize", update);
    return () => {
      resizeObserver?.disconnect();
      mutationObserver?.disconnect();
      window.removeEventListener("resize", update);
    };
  }, [element]);

  return [setElement, element ? height : 0];
}
