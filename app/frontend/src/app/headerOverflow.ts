/**
 * 页眉状态项的按空间收纳（Priority+）。
 *
 * 页眉右侧原本用固定断点决定显示哪些状态胶囊，窄屏会出现运行时长文字被压掉、
 * 详情页面包屑折行、320 隐藏服务状态的问题。这里改成按实际可用宽决定：
 * 命令入口与服务状态常驻，其余项按优先级从低到高整颗收起并进入“更多”菜单。
 *
 * 约束：
 * - 只整颗收起，不压缩字号、不截断文字、不靠挤压换空间。
 * - 严守优先级：保留的是“高优先级前缀”，不会为了填空而跳过更重要的项。
 * - 判断带余量：可用宽要明显大于所需宽才继续显示，宁可早收，不留临界半格。
 * - 收起时预留“更多”按钮和它的间距。
 */

export type HeaderItemKey = "agent" | "build" | "resources" | "uptime" | "dev";

/** 全部可收纳项。 */
export const HEADER_ITEMS: HeaderItemKey[] = [
  "uptime",
  "dev",
  "agent",
  "build",
  "resources",
];

/** 页眉右侧的视觉顺序；运行时长位于品牌区之后，不在此列。 */
export const HEADER_RIGHT_ITEM_ORDER: HeaderItemKey[] = [
  "dev",
  "agent",
  "build",
  "resources",
];

/** 越靠前越重要；收起顺序从末尾开始（dev → uptime → resources → build → agent）。 */
export const HEADER_ITEM_PRIORITY: HeaderItemKey[] = [
  "agent",
  "build",
  "resources",
  "uptime",
  "dev",
];

export interface HeaderLayoutInput {
  /** 页眉内容盒宽，已扣除左右内边距。 */
  contentWidth: number;
  /** 品牌区宽度（桌面侧栏槽位或移动端菜单加标识）。 */
  brandWidth: number;
  /** 常驻项：命令入口、主题入口与服务状态的宽度。 */
  commandWidth: number;
  themeWidth: number;
  serviceWidth: number;
  /** “更多”按钮宽度，用于收起时预留位置。 */
  moreWidth: number;
  /** 每项的自然宽度；0 表示该项当前无内容（例如资源不可用）。 */
  itemWidths: Partial<Record<HeaderItemKey, number>>;
  /** 右侧各项之间的间距，与 CSS `gap-2` 一致。 */
  gap?: number;
  /** 品牌区与运行时长之间的间距，与 CSS `ml-1 lg:ml-2` 一致。 */
  brandGap?: number;
  /** 右侧状态区左内边距，与 CSS `pl-2` 一致。 */
  rightPadding?: number;
  /** 判断余量：宽度差小于它时按放不下处理，避免临界挤压。 */
  slack?: number;
}

export interface HeaderLayoutResult {
  shown: HeaderItemKey[];
  collapsed: HeaderItemKey[];
}

const DEFAULT_GAP = 8;
const DEFAULT_BRAND_GAP = 4;
const DEFAULT_RIGHT_PADDING = 8;
/**
 * 判断余量。页眉里文字宽度会随字体、缩放和数据位数变化，贴着边界显示
 * 很快就会在下一次渲染或缩放下重新溢出，所以宁可提前收回。20px 比一个
 * 胶囊的内边距略大，能在数据位数变化和 125% 缩放时留出安全距离。
 */
const DEFAULT_SLACK = 20;

export function naturalWidth(
  itemWidths: Partial<Record<HeaderItemKey, number>>,
  key: HeaderItemKey,
): number {
  const width = itemWidths[key];
  return typeof width === "number" && width > 0 ? width : 0;
}

/**
 * 计算当前宽度下常驻显示哪些状态项。
 *
 * 先判断全部项能否放下（保留余量）；放不下时按优先级取最大的可见前缀，
 * 其余项连同“更多”按钮一起计入宽度。
 */
export function selectHeaderItems(input: HeaderLayoutInput): HeaderLayoutResult {
  const gap = input.gap ?? DEFAULT_GAP;
  const brandGap = input.brandGap ?? DEFAULT_BRAND_GAP;
  const rightPadding = input.rightPadding ?? DEFAULT_RIGHT_PADDING;
  const slack = input.slack ?? DEFAULT_SLACK;
  const availableItems = HEADER_ITEM_PRIORITY.filter(
    (key) => naturalWidth(input.itemWidths, key) > 0,
  );
  const budget = Math.max(0, input.contentWidth - input.brandWidth - slack);

  const widthOfSet = (keys: HeaderItemKey[], includeMore: boolean) => {
    const right = HEADER_RIGHT_ITEM_ORDER.filter((key) => keys.includes(key));
    const widths = [
      input.commandWidth,
      ...right.map((key) => naturalWidth(input.itemWidths, key)),
      ...(includeMore ? [input.moreWidth] : []),
      input.themeWidth,
      input.serviceWidth,
    ].filter((width) => width > 0);
    const rightWidth =
      widths.reduce((sum, width) => sum + width, 0) +
      Math.max(0, widths.length - 1) * gap +
      (rightPadding > 0 ? rightPadding : 0);
    const uptimeWidth = keys.includes("uptime")
      ? naturalWidth(input.itemWidths, "uptime") + brandGap
      : 0;
    return uptimeWidth + rightWidth;
  };

  const order = (keys: HeaderItemKey[]) =>
    HEADER_ITEMS.filter((key) => keys.includes(key));

  if (widthOfSet(availableItems, false) <= budget) {
    return { shown: order(availableItems), collapsed: [] };
  }

  for (let count = availableItems.length - 1; count >= 0; count -= 1) {
    const shownPriority = availableItems.slice(0, count);
    // 只要有项被收起，就必须同时放下“更多”按钮。
    if (widthOfSet(shownPriority, true) > budget) continue;
    const shown = order(shownPriority);
    return {
      shown,
      collapsed: order(availableItems.filter((key) => !shown.includes(key))),
    };
  }

  return { shown: [], collapsed: order(availableItems) };
}

/** 比较两次收纳结果是否一致，用于避免重复 setState 引起的渲染循环。 */
export function sameHeaderItems(
  a: readonly HeaderItemKey[],
  b: readonly HeaderItemKey[],
): boolean {
  if (a.length !== b.length) return false;
  const set = new Set(a);
  return b.every((key) => set.has(key));
}
