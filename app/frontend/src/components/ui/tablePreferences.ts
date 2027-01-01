import { useEffect, useMemo, useRef, useState } from "react";
import type { DataTableColumn } from "./DataTable";
import {
  DEFAULT_COLUMN_MAX_WIDTH,
  DEFAULT_COLUMN_MIN_WIDTH,
  clearColumnWidths,
  clampColumnWidth,
  readColumnWidths,
  writeColumnWidths,
  type ColumnWidthSpec,
} from "./columnResize";

export type TableDensity = "default" | "compact";
export type TableSort = { key: string; direction: "asc" | "desc" } | null;
export type SortValue = string | number | null | undefined;

export interface TablePreferencesOptions<T> {
  tableKey: string;
  columns: DataTableColumn<T>[];
  defaultDensity?: TableDensity;
  /** Controlled sort state. Omit for tables that sort their loaded rows locally. */
  sort?: TableSort;
  onSortChange?: (sort: TableSort) => void;
  /** Baseline sort used to tell whether an explicit reset is available. */
  defaultSort?: TableSort;
}

export interface TableColumnBounds {
  key: string;
  defaultWidth: number;
  minWidth: number;
  maxWidth: number;
  resizable: boolean;
}

export interface TablePreferencesDefaults {
  visible: Record<string, boolean>;
  columnOrder: string[];
  widths: Record<string, number>;
}

export function sortTableRows<T>(
  rows: T[],
  columns: DataTableColumn<T>[],
  sort: TableSort,
): T[] {
  if (!sort) return rows;
  const column = columns.find((item) => item.key === sort.key);
  const valueOf = column?.sortValue;
  if (!valueOf) return rows;
  const direction = sort.direction === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    const left = valueOf(a);
    const right = valueOf(b);
    if (typeof left === "number" && typeof right === "number") {
      return (left - right) * direction;
    }
    return (
      String(left ?? "").localeCompare(String(right ?? ""), "zh-CN", {
        numeric: true,
        sensitivity: "base",
      }) * direction
    );
  });
}

function isFixedPositionColumn<T>(column: DataTableColumn<T>): boolean {
  return (
    column.key === "__select" ||
    column.key === "select" ||
    column.key === "actions" ||
    column.key === "__actions" ||
    column.sticky === "left" ||
    column.sticky === "right"
  );
}

function columnDefaultWidth<T>(column: DataTableColumn<T>): number {
  return typeof column.width === "number" && Number.isFinite(column.width)
    ? column.width
    : 160;
}

function isResizableColumn<T>(column: DataTableColumn<T>): boolean {
  return (
    typeof column.width === "number" &&
    Number.isFinite(column.width) &&
    column.resizable !== false &&
    !isFixedPositionColumn(column)
  );
}

function defaultValueMap<T>(columns: DataTableColumn<T>[]): Record<string, number> {
  return Object.fromEntries(
    columns.map((column) => [column.key, columnDefaultWidth(column)]),
  );
}

function defaultVisibleMap<T>(columns: DataTableColumn<T>[]): Record<string, boolean> {
  return Object.fromEntries(columns.map((column) => [column.key, true]));
}

function orderableKeys<T>(columns: DataTableColumn<T>[]): string[] {
  return columns
    .filter((column) => !isFixedPositionColumn(column))
    .map((column) => column.key);
}

function normalizeOrder(stored: unknown, defaults: string[]): string[] {
  if (!Array.isArray(stored)) return defaults;
  const valid = new Set(defaults);
  const seen = new Set<string>();
  const ordered: string[] = [];
  for (const value of stored) {
    if (typeof value !== "string" || !valid.has(value) || seen.has(value)) continue;
    seen.add(value);
    ordered.push(value);
  }
  for (const key of defaults) {
    if (!seen.has(key)) ordered.push(key);
  }
  return ordered;
}

function reorderColumns<T>(
  columns: DataTableColumn<T>[],
  order: string[],
): DataTableColumn<T>[] {
  const orderable = new Set(orderableKeys(columns));
  const byKey = new Map(columns.map((column) => [column.key, column] as const));
  const movable: DataTableColumn<T>[] = [];
  const seen = new Set<string>();
  for (const key of order) {
    const column = byKey.get(key);
    if (!column || !orderable.has(key) || seen.has(key)) continue;
    seen.add(key);
    movable.push(column);
  }
  for (const column of columns) {
    if (!orderable.has(column.key) || seen.has(column.key)) continue;
    seen.add(column.key);
    movable.push(column);
  }
  let cursor = 0;
  return columns.map((column) =>
    orderable.has(column.key) ? (movable[cursor++] ?? column) : column,
  );
}

function readJson(storageKey: string): Record<string, unknown> | unknown {
  try {
    const raw = localStorage.getItem(storageKey);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function writeJson(storageKey: string, value: unknown): void {
  try {
    localStorage.setItem(storageKey, JSON.stringify(value));
  } catch {
    // Preferences are optional; the in-memory state still works.
  }
}

function removeStorage(storageKey: string): void {
  try {
    localStorage.removeItem(storageKey);
  } catch {
    // Storage can be unavailable in private mode.
  }
}

function readDensity(storageKey: string, fallback: TableDensity): TableDensity {
  try {
    const value = localStorage.getItem(storageKey);
    return value === "default" || value === "compact" ? value : fallback;
  } catch {
    return fallback;
  }
}

function writeDensity(storageKey: string, density: TableDensity): void {
  try {
    localStorage.setItem(storageKey, density);
  } catch {
    // Preferences are optional.
  }
}

function readOrder(storageKey: string, defaults: string[]): string[] {
  return normalizeOrder(readJson(storageKey), defaults);
}

function readVisible(
  storageKey: string,
  columns: DataTableColumn<unknown>[],
): Record<string, boolean> {
  const defaults = defaultVisibleMap(columns);
  const stored = readJson(storageKey);
  if (!stored || typeof stored !== "object" || Array.isArray(stored)) return defaults;
  for (const column of columns) {
    if (column.hideable && (stored as Record<string, unknown>)[column.key] === false) {
      defaults[column.key] = false;
    }
  }
  return defaults;
}

function columnSignature<T>(columns: DataTableColumn<T>[]): string {
  return columns
    .map((column) =>
      [
        column.key,
        column.hideable ? "1" : "0",
        column.width ?? "",
        column.minWidth ?? "",
        column.maxWidth ?? "",
        column.resizable === false ? "0" : "1",
      ].join(":"),
    )
    .join("|");
}

function widthSpecsFor<T>(columns: DataTableColumn<T>[]): ColumnWidthSpec[] {
  return columns
    .filter((column) => isResizableColumn(column))
    .map((column) => ({
      key: column.key,
      defaultWidth: columnDefaultWidth(column),
      minWidth: column.minWidth ?? DEFAULT_COLUMN_MIN_WIDTH,
      maxWidth: column.maxWidth ?? DEFAULT_COLUMN_MAX_WIDTH,
      resizable: true,
    }));
}

function readWidths<T>(
  storageKey: string,
  columns: DataTableColumn<T>[],
  specs: ColumnWidthSpec[],
): Record<string, number> {
  const widths = defaultValueMap(columns);
  const stored = readColumnWidths(storageKey, specs);
  for (const spec of specs) {
    const value = stored[spec.key];
    if (typeof value === "number" && Number.isFinite(value)) {
      widths[spec.key] = value;
    }
  }
  return widths;
}

function persistWidths(
  storageKey: string,
  specs: ColumnWidthSpec[],
  widths: Record<string, number>,
): void {
  const resizable = specs.every((spec) => widths[spec.key] === spec.defaultWidth);
  if (resizable) {
    clearColumnWidths(storageKey);
    return;
  }
  const record: Record<string, number> = {};
  for (const spec of specs) {
    const value = widths[spec.key];
    if (typeof value === "number" && Number.isFinite(value)) {
      record[spec.key] = value;
    }
  }
  writeColumnWidths(storageKey, record);
}

export interface TablePreferences<T> {
  tableKey: string;
  allColumns: DataTableColumn<T>[];
  visibleColumns: DataTableColumn<T>[];
  visible: Record<string, boolean>;
  toggleColumn: (key: string) => void;
  setColumnVisible: (key: string, visible: boolean) => void;
  density: TableDensity;
  setDensity: (density: TableDensity) => void;
  sort: TableSort;
  setSort: (sort: TableSort) => void;
  toggleSort: (key: string) => void;
  resetSort: () => void;
  sortIsDefault: boolean;
  sortRows: (rows: T[]) => T[];
  /** Column order for reorderable data columns (hidden columns keep their slot). */
  columnOrder: string[];
  moveColumn: (key: string, direction: -1 | 1) => void;
  moveColumnTo: (key: string, targetKey: string, edge: "before" | "after") => void;
  resetOrder: () => void;
  orderIsDefault: boolean;
  widths: Record<string, number>;
  widthSpecs: TableColumnBounds[];
  autoFitColumns: Array<{
    key: string;
    width: number;
    min: number;
    max: number;
  }>;
  setWidth: (key: string, width: number) => void;
  setWidths: (nextWidths: Record<string, number>) => void;
  resetWidths: () => void;
  widthsAreDefault: boolean;
  columnsAreDefault: boolean;
  allAreDefault: boolean;
  resetColumns: () => void;
  resetAll: () => void;
  defaults: TablePreferencesDefaults;
}

/**
 * Page-level table preferences: visible columns, column order, column widths,
 * view density and sorting. Legacy storage keys keep their original shape:
 * `.visible.v1` stores a key/boolean map, `.columns.v1` stores a key/width map,
 * `.density.v1` stores the density string and `.order.v1` stores a key list.
 */
export function useTablePreferences<T>({
  tableKey,
  columns,
  defaultDensity = "default",
  sort: controlledSort,
  onSortChange,
  defaultSort = null,
}: TablePreferencesOptions<T>): TablePreferences<T> {
  const visibilityKey = `ecom.table.${tableKey}.visible.v1`;
  const orderKey = `ecom.table.${tableKey}.order.v1`;
  const widthKey = `ecom.table.${tableKey}.columns.v1`;
  const densityKey = `ecom.table.${tableKey}.density.v1`;

  const specs = useMemo(() => widthSpecsFor(columns), [columns]);
  const defaultOrder = useMemo(() => orderableKeys(columns), [columns]);
  const fallbackWidths = useMemo(() => defaultValueMap(columns), [columns]);

  const [visible, setVisible] = useState<Record<string, boolean>>(() =>
    readVisible(visibilityKey, columns as DataTableColumn<unknown>[]),
  );
  const [storedOrder, setStoredOrder] = useState<string[]>(() =>
    readOrder(orderKey, defaultOrder),
  );
  const [widths, setWidthsState] = useState<Record<string, number>>(() =>
    readWidths(widthKey, columns, specs),
  );
  const [density, setDensityState] = useState<TableDensity>(() =>
    readDensity(densityKey, defaultDensity),
  );
  const [internalSort, setInternalSort] = useState<TableSort>(null);
  const sort = controlledSort === undefined ? internalSort : controlledSort;

  const columnsRef = useRef(columns);
  columnsRef.current = columns;
  const specsRef = useRef(specs);
  specsRef.current = specs;
  const defaultOrderRef = useRef(defaultOrder);
  defaultOrderRef.current = defaultOrder;
  const signature = useMemo(() => columnSignature(columns), [columns]);
  const scopeRef = useRef(`${tableKey}\u0000${signature}`);
  const previousTableKeyRef = useRef(tableKey);

  useEffect(() => {
    const nextScope = `${tableKey}\u0000${signature}`;
    if (scopeRef.current === nextScope) return;
    const keyChanged = previousTableKeyRef.current !== tableKey;
    scopeRef.current = nextScope;
    previousTableKeyRef.current = tableKey;
    const cols = columnsRef.current;
    const currentSpecs = specsRef.current;
    if (keyChanged) {
      setVisible(readVisible(visibilityKey, cols as DataTableColumn<unknown>[]));
      setStoredOrder(readOrder(orderKey, defaultOrderRef.current));
      setWidthsState(readWidths(widthKey, cols, currentSpecs));
      setDensityState(readDensity(densityKey, defaultDensity));
      if (controlledSort === undefined) setInternalSort(null);
      return;
    }
    setVisible((current) => {
      const storedRaw = readJson(visibilityKey);
      const stored =
        storedRaw && typeof storedRaw === "object" && !Array.isArray(storedRaw)
          ? (storedRaw as Record<string, unknown>)
          : {};
      let changed = false;
      const next = { ...current };
      for (const column of cols) {
        if (Object.prototype.hasOwnProperty.call(next, column.key)) continue;
        next[column.key] = !(column.hideable && stored[column.key] === false);
        changed = true;
      }
      return changed ? next : current;
    });
    setWidthsState((current) => {
      const storedWidths = readColumnWidths(widthKey, currentSpecs);
      let changed = false;
      const next = { ...current };
      for (const column of cols) {
        if (Object.prototype.hasOwnProperty.call(next, column.key)) continue;
        const stored = storedWidths[column.key];
        next[column.key] =
          typeof stored === "number" && Number.isFinite(stored)
            ? stored
            : columnDefaultWidth(column);
        changed = true;
      }
      return changed ? next : current;
    });
  }, [
    controlledSort,
    defaultDensity,
    densityKey,
    orderKey,
    signature,
    tableKey,
    visibilityKey,
    widthKey,
  ]);

  const columnOrder = useMemo(
    () => normalizeOrder(storedOrder, defaultOrder),
    [defaultOrder, storedOrder],
  );

  const defaults = useMemo<TablePreferencesDefaults>(
    () => ({
      visible: defaultVisibleMap(columns),
      columnOrder: defaultOrder,
      widths: fallbackWidths,
    }),
    [columns, defaultOrder, fallbackWidths],
  );

  const columnsAreDefault = useMemo(() => {
    return columns
      .filter((column) => column.hideable)
      .every((column) => visible[column.key] !== false);
  }, [columns, visible]);

  const orderIsDefault = useMemo(
    () =>
      columnOrder.length === defaultOrder.length &&
      defaultOrder.every((key, index) => columnOrder[index] === key),
    [columnOrder, defaultOrder],
  );

  const widthsAreDefault = useMemo(
    () => specs.every((spec) => widths[spec.key] === spec.defaultWidth),
    [specs, widths],
  );

  const sortIsDefault = useMemo(() => {
    if (!sort && !defaultSort) return true;
    if (!sort || !defaultSort) return false;
    return sort.key === defaultSort.key && sort.direction === defaultSort.direction;
  }, [defaultSort, sort]);

  function setDensity(next: TableDensity) {
    setDensityState(next);
    writeDensity(densityKey, next);
  }

  function setColumnVisible(key: string, nextVisible: boolean) {
    const column = columns.find((item) => item.key === key);
    if (!column?.hideable) return;
    setVisible((current) => {
      const next = { ...current, [key]: nextVisible };
      writeJson(visibilityKey, next);
      return next;
    });
    if (!nextVisible && sort?.key === key) {
      setSort(null);
    }
  }

  function toggleColumn(key: string) {
    const column = columns.find((item) => item.key === key);
    if (!column?.hideable) return;
    setColumnVisible(key, visible[key] === false);
  }

  function setSort(next: TableSort) {
    if (onSortChange) onSortChange(next);
    else setInternalSort(next);
  }

  function toggleSort(key: string) {
    const next: TableSort =
      !sort || sort.key !== key
        ? { key, direction: "asc" }
        : sort.direction === "asc"
          ? { key, direction: "desc" }
          : null;
    setSort(next);
  }

  function resetSort() {
    setSort(defaultSort ?? null);
  }

  function sortRows(rows: T[]): T[] {
    return sortTableRows(rows, columns, sort);
  }

  function moveColumn(key: string, direction: -1 | 1) {
    const keys = normalizeOrder(columnOrder, defaultOrder);
    const index = keys.indexOf(key);
    const nextIndex = index + direction;
    if (index < 0 || nextIndex < 0 || nextIndex >= keys.length) return;
    const next = [...keys];
    const currentKey = next[index];
    const targetKey = next[nextIndex];
    if (!currentKey || !targetKey) return;
    next[index] = targetKey;
    next[nextIndex] = currentKey;
    setStoredOrder(next);
    writeJson(orderKey, next);
  }

  function moveColumnTo(key: string, targetKey: string, edge: "before" | "after") {
    if (key === targetKey) return;
    const current = normalizeOrder(columnOrder, defaultOrder);
    if (!current.includes(key) || !current.includes(targetKey)) return;
    const next = current.filter((item) => item !== key);
    const targetIndex = next.indexOf(targetKey);
    if (targetIndex < 0) return;
    next.splice(edge === "before" ? targetIndex : targetIndex + 1, 0, key);
    const unchanged =
      next.length === columnOrder.length &&
      next.every((item, index) => item === columnOrder[index]);
    if (unchanged) return;
    setStoredOrder(next);
    writeJson(orderKey, next);
  }

  function resetOrder() {
    setStoredOrder(defaultOrder);
    removeStorage(orderKey);
  }

  function setWidths(nextWidths: Record<string, number>) {
    setWidthsState((current) => {
      const next = { ...fallbackWidths, ...current };
      for (const spec of specs) {
        const value = nextWidths[spec.key];
        if (typeof value === "number" && Number.isFinite(value)) {
          next[spec.key] = clampColumnWidth(spec, value);
        }
      }
      persistWidths(widthKey, specs, next);
      return next;
    });
  }

  function setWidth(key: string, width: number) {
    const spec = specs.find((item) => item.key === key);
    if (!spec) return;
    setWidths({ [key]: width });
  }

  function resetWidths() {
    setWidthsState({ ...fallbackWidths });
    clearColumnWidths(widthKey);
  }

  function resetColumns() {
    setVisible(defaultVisibleMap(columns));
    removeStorage(visibilityKey);
  }

  function resetAll() {
    resetColumns();
    resetOrder();
    resetWidths();
  }

  const visibleColumns = useMemo(() => {
    const ordered = reorderColumns(columns, columnOrder);
    return ordered.filter((column) => visible[column.key] !== false);
  }, [columns, columnOrder, visible]);

  return {
    tableKey,
    allColumns: columns,
    visibleColumns,
    visible,
    toggleColumn,
    setColumnVisible,
    density,
    setDensity,
    sort,
    setSort,
    toggleSort,
    resetSort,
    sortIsDefault,
    sortRows,
    columnOrder,
    moveColumn,
    moveColumnTo,
    resetOrder,
    orderIsDefault,
    widths,
    widthSpecs: specs.map((spec) => ({
      key: spec.key,
      defaultWidth: spec.defaultWidth,
      minWidth: spec.minWidth,
      maxWidth: spec.maxWidth,
      resizable: spec.resizable,
    })),
    autoFitColumns: specs.map((spec) => ({
      key: spec.key,
      width: spec.defaultWidth,
      min: spec.minWidth,
      max: spec.maxWidth,
    })),
    setWidth,
    setWidths,
    resetWidths,
    widthsAreDefault,
    columnsAreDefault,
    allAreDefault: columnsAreDefault && orderIsDefault && widthsAreDefault,
    resetColumns,
    resetAll,
    defaults,
  };
}
