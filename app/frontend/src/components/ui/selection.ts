/**
 * 切换给定条目的勾选状态；不在 ids 中的已选项保持不变。
 * 供选择停靠条“反选当前页（N）”使用：只反转当前页可选项，保留其他页与筛选外已选。
 */
export function invertSelectionIds<T>(
  selected: ReadonlySet<T>,
  ids: readonly T[],
): Set<T> {
  const next = new Set(selected);
  for (const id of ids) {
    if (next.has(id)) next.delete(id);
    else next.add(id);
  }
  return next;
}

export interface SelectionScopeSummary {
  selected: number;
  inFilter: number;
  outsideFilter: number;
}

export function summarizeSelection(
  selectedKeys: ReadonlySet<string>,
  filterKeys: readonly string[],
  keyOf: (key: string) => string = (key) => key,
): SelectionScopeSummary {
  const filter = new Set(filterKeys.map(keyOf));
  let inFilter = 0;
  let outsideFilter = 0;
  for (const key of selectedKeys) {
    if (filter.has(key)) inFilter += 1;
    else outsideFilter += 1;
  }
  return { selected: inFilter + outsideFilter, inFilter, outsideFilter };
}
