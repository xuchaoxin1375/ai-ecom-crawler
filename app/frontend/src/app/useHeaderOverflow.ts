import { useLayoutEffect, useRef, useState, type RefObject } from "react";

import {
  HEADER_ITEMS,
  HEADER_ITEM_PRIORITY,
  sameHeaderItems,
  selectHeaderItems,
  type HeaderItemKey,
} from "./headerOverflow";

const ALL_ITEMS: HeaderItemKey[] = HEADER_ITEMS;
const FALLBACK_MORE_WIDTH = 36;
const FALLBACK_THEME_WIDTH = 36;
const RESIZE_DEBOUNCE_MS = 80;
const ITEM_GAP = 8;
/** 页眉宽度变化超过该值时，视为换了布局场景，重新做完整判断。 */
const WIDTH_EPSILON = 2;

function widthOf(element: Element | null): number {
  return element ? element.getBoundingClientRect().width : 0;
}

function widest(root: ParentNode, selector: string): number {
  let widestWidth = 0;
  root.querySelectorAll(selector).forEach((element) => {
    const width = element.getBoundingClientRect().width;
    if (width > widestWidth) widestWidth = width;
  });
  return widestWidth;
}

function padding(
  style: CSSStyleDeclaration,
  side: "paddingLeft" | "paddingRight",
): number {
  return Number.parseFloat(style[side] || "0") || 0;
}

/**
 * 按页眉实际可用宽决定常驻哪些状态项。
 *
 * 两道判断：
 * 1. 预算判断：用隐藏测量行的自然宽度做 Priority+，并保留余量，宁可早收；
 * 2. 溢出兜底：渲染后页眉仍然溢出（字体、缩放或文案比预估宽）时，
 *    按优先级继续收掉最低的项。该宽度下的上限会被记住，避免预算判断
 *    又把刚收掉的项加回来、形成来回切换。
 *
 * 两道判断必须在不同时机执行：预算判断在数据或宽度变化时算，溢出兜底在
 * **渲染完成后**用真实 DOM 算，否则会读到上一帧的布局，误收或多收。
 *
 * 测量行用 `position: fixed` 加 `min-width: max-content` 锚定视口，
 * 不参与文档滚动宽度，也不会被视口宽度压窄。
 *
 * @param revision 仅在“某项是否有数据”变化时递增，用于强制重算。
 */
export function useHeaderOverflow(
  headerRef: RefObject<HTMLElement | null>,
  revision: number,
): HeaderItemKey[] {
  const [shown, setShown] = useState<HeaderItemKey[]>(ALL_ITEMS);
  const shownRef = useRef<HeaderItemKey[]>(ALL_ITEMS);
  /** 溢出兜底得到的当前宽度下的可见项上限；页眉宽度明显变化时清空。 */
  const capRef = useRef<{ width: number; limit: number } | null>(null);

  const publish = (next: HeaderItemKey[]) => {
    if (sameHeaderItems(shownRef.current, next)) return;
    shownRef.current = next;
    setShown(next);
  };

  useLayoutEffect(() => {
    const header = headerRef.current;
    if (!header) return;

    const compute = () => {
      const headerWidth = header.getBoundingClientRect().width;
      // 无布局环境（jsdom）不收起任何项，保证内容仍可达。
      if (headerWidth <= 0) {
        publish(ALL_ITEMS);
        return;
      }
      if (
        capRef.current &&
        Math.abs(capRef.current.width - header.clientWidth) > WIDTH_EPSILON
      ) {
        capRef.current = null;
      }
      const style = getComputedStyle(header);
      const measure = header.querySelector("[data-header-measure-root]");
      const itemWidths: Partial<Record<HeaderItemKey, number>> = {};
      for (const key of ALL_ITEMS) {
        itemWidths[key] = widthOf(
          measure?.querySelector(`[data-header-measure="${key}"]`) ?? null,
        );
      }
      const selection = selectHeaderItems({
        contentWidth:
          headerWidth - padding(style, "paddingLeft") - padding(style, "paddingRight"),
        brandWidth: widest(header, "[data-header-brand]"),
        commandWidth: widthOf(header.querySelector("[data-header-command]")),
        themeWidth:
          widthOf(header.querySelector("[data-header-theme]")) || FALLBACK_THEME_WIDTH,
        serviceWidth: widthOf(header.querySelector("[data-header-service]")),
        moreWidth:
          widthOf(header.querySelector("[data-header-more]")) ||
          widthOf(measure?.querySelector("[data-header-more]") ?? null) ||
          FALLBACK_MORE_WIDTH,
        itemWidths,
      });

      const cap = capRef.current;
      if (!cap || selection.shown.length <= cap.limit) {
        publish(selection.shown);
        return;
      }
      const keep = new Set(
        HEADER_ITEM_PRIORITY.filter((key) => selection.shown.includes(key)).slice(
          0,
          cap.limit,
        ),
      );
      publish(HEADER_ITEMS.filter((key) => keep.has(key)));
    };

    let timer = 0;
    const schedule = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(compute, 0);
    };

    compute();
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(compute);
    observer?.observe(header);
    header
      .querySelectorAll("[data-header-brand], [data-header-measure-root]")
      .forEach((element) => observer?.observe(element));

    const onResize = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(compute, RESIZE_DEBOUNCE_MS);
    };
    window.addEventListener("resize", onResize);

    // 字体加载完成后文案宽度会变；只注册一次，不写进 compute 内部，
    // 否则已 resolved 的 promise 会形成微任务自循环。
    if (typeof document !== "undefined" && document.fonts?.ready) {
      void document.fonts.ready.then(() => {
        capRef.current = null;
        schedule();
      });
    }

    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", onResize);
      window.clearTimeout(timer);
    };
  }, [headerRef, revision]);

  // 渲染后兜底：此时 DOM 已经是本帧的可见集合，溢出了才继续收。
  useLayoutEffect(() => {
    const header = headerRef.current;
    if (!header || header.clientWidth <= 0) return;
    const overflow = header.scrollWidth - (header.clientWidth + 1);
    if (overflow <= 0) return;
    const current = [...shownRef.current];
    let remaining = overflow;
    for (const key of [...HEADER_ITEM_PRIORITY].reverse()) {
      if (remaining <= 0) break;
      if (!current.includes(key)) continue;
      remaining -=
        widthOf(header.querySelector(`[data-header-item="${key}"]`)) + ITEM_GAP;
      current.splice(current.indexOf(key), 1);
    }
    capRef.current = { width: header.clientWidth, limit: current.length };
    publish(current);
  });

  return shown;
}
