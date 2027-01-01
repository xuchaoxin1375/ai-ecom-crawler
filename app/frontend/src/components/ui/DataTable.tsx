/* eslint-disable jsx-a11y/no-noninteractive-tabindex -- A horizontally
   scrollable table region needs a keyboard entry point. */
import {
  Fragment,
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  type RefObject,
  type UIEvent as ReactUIEvent,
  type WheelEvent as ReactWheelEvent,
} from "react";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { cn } from "../../lib/cn";
import { ColumnResizeHandle } from "./ColumnResizeHandle";
import {
  DEFAULT_COLUMN_MAX_WIDTH,
  DEFAULT_COLUMN_MIN_WIDTH,
  useColumnWidths,
  type ColumnWidthSpec,
} from "./columnResize";
import { selectionColumn, type TableSelection } from "./tableSelection";
import type { TableDensity, TableSort } from "./tablePreferences";
import type { ColumnHeaderDragProps } from "./useColumnOrderDrag";

export interface TableCellContext {
  /** Compact view: render one primary line per cell. */
  compact: boolean;
}

export type DataTableHeaderAppearance = "default" | "preview";

export interface DataTableColumn<T> {
  key: string;
  header: ReactNode;
  /** Header shown in the compact single-line view; falls back to header. */
  compactHeader?: ReactNode;
  /** Human-readable name for Display options, sorting and resize handles. */
  label?: string;
  /** Pixel width for resizable tables; percentage strings remain supported. */
  width?: number | string;
  minWidth?: number;
  maxWidth?: number;
  /** Set false for checkbox/action columns that must keep their width. */
  resizable?: boolean;
  /** Keeps the column fixed at the left or right edge while scrolling. */
  sticky?: "left" | "right";
  /** Can be unchecked in Display options. Keep identity/actions non-hideable. */
  hideable?: boolean;
  sortable?: boolean;
  sortValue?: (row: T) => string | number | null | undefined;
  align?: "left" | "right";
  cell: (row: T, context: TableCellContext) => ReactNode;
  headerClassName?: string;
  cellClassName?: string;
  /** Set false for checkbox/action columns that should stay blank while loading. */
  skeleton?: boolean;
}

interface DataTableProps<T> {
  caption: string;
  columns: DataTableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  /** Standard 44px select column; state stays in useRowSelection. */
  selection?: TableSelection<T>;
  loading?: boolean;
  loadingRows?: number;
  empty?: ReactNode;
  rowClassName?: string | ((row: T) => string);
  density?: TableDensity;
  /** Enables column resizing and persists widths under this table key. */
  resizeKey?: string;
  /** Fits columns to the container; set false for wide field views that scroll. */
  fillWidth?: boolean;
  sort?: TableSort;
  onSort?: (key: string) => void;
  onSortChange?: (sort: TableSort) => void;
  /** Switches to cards when the table container is narrower than 700px. */
  mobileCards?: boolean;
  /** Overrides the 700px container threshold used by `mobileCards`. */
  mobileCardsBreakpoint?: number;
  /** Card title column; defaults to the first data column. */
  cardTitleKey?: string;
  /** Accessible label for a clickable row. */
  rowAriaLabel?: (row: T) => string;
  /** Row selection click; nested controls are ignored. */
  onRowClick?: (row: T) => void;
  /** Row double-click, e.g. opening the row's detail page; nested controls are ignored. */
  onRowDoubleClick?: (row: T) => void;
  /** Row context menu; nested controls still bubble here. */
  onRowContextMenu?: (event: ReactMouseEvent<HTMLElement>, row: T) => void;
  /** Sticky offset for the header, e.g. top-0 inside an embedded pane. */
  headerTopClassName?: string;
  /** Extra classes for the scroll container, e.g. h-full overflow-auto. */
  scrollerClassName?: string;
  /** Extra vertical padding for embedded panes that need a denser row. */
  cellPaddingClassName?: string;
  /**
   * "preview" uses the compact, muted header band shared by data previews.
   * The default keeps the standard list header used elsewhere in the app.
   */
  headerAppearance?: DataTableHeaderAppearance;
  /** Extra classes for the <table>, e.g. text-xs for dense preview tables. */
  tableClassName?: string;
  /** Scroll and wheel hooks for infinite lists that live inside the table. */
  onScrollerScroll?: (event: ReactUIEvent<HTMLDivElement>) => void;
  onScrollerWheel?: (event: ReactWheelEvent<HTMLDivElement>) => void;
  /** Lets an infinite list reset or observe the table's scroll container. */
  scrollContainerRef?: RefObject<HTMLDivElement | null>;
  onWidthsCustomizedChange?: (customized: boolean) => void;
  onResetWidthsReady?: (reset: () => void) => void;
  /** Controlled column widths from useTablePreferences; legacy resizeKey mode stays intact. */
  columnWidths?: Record<string, number>;
  onColumnWidthsChange?: (widths: Record<string, number>) => void;
  onResetColumnWidths?: () => void;
  /** Double-click on a resize separator fits the column; omitted falls back to reset. */
  onAutoFitColumn?: (key: string) => void;
  /** Header drag props for column reordering (shared useColumnOrderDrag). */
  getHeaderDragProps?: (key: string) => ColumnHeaderDragProps<string>;
  dragLiveMessage?: string;
  /** Lets the page observe the <table> for auto-fit measurement. */
  tableRef?: RefObject<HTMLTableElement | null>;
  /** Extra row key handler, e.g. ContextMenu/Shift+F10 for the shared row menu. */
  onRowKeyDown?: (event: ReactKeyboardEvent<HTMLElement>, row: T) => void;
}

type RenderEntry<T> =
  { kind: "column"; column: DataTableColumn<T> } | { kind: "filler"; id: string };

interface ScrollEdges {
  left: boolean;
  right: boolean;
}

export function DataTable<T>({
  caption,
  columns,
  rows,
  rowKey,
  selection,
  loading = false,
  loadingRows = 6,
  empty,
  rowClassName,
  density = "default",
  resizeKey,
  fillWidth = true,
  sort,
  onSort,
  onSortChange,
  mobileCards = false,
  mobileCardsBreakpoint = 700,
  cardTitleKey,
  rowAriaLabel,
  onRowClick,
  onRowDoubleClick,
  onRowContextMenu,
  headerTopClassName,
  scrollerClassName,
  cellPaddingClassName,
  headerAppearance = "default",
  tableClassName,
  onScrollerScroll,
  onScrollerWheel,
  scrollContainerRef,
  onWidthsCustomizedChange,
  onResetWidthsReady,
  columnWidths,
  onColumnWidthsChange,
  onResetColumnWidths,
  onAutoFitColumn,
  getHeaderDragProps,
  dragLiveMessage,
  tableRef: externalTableRef,
  onRowKeyDown,
}: DataTableProps<T>) {
  const tableColumns = selection
    ? [selectionColumn(selection, rows), ...columns]
    : columns;
  const selectColumn = tableColumns.find(
    (column) =>
      column.key === "__select" || column.key === "select" || column.sticky === "left",
  );
  const actionColumn = tableColumns.find((column) => column.sticky === "right");
  const resizable = Boolean(resizeKey || columnWidths);
  const controlledWidths = columnWidths !== undefined;
  const needsContainerWidth = resizable || mobileCards;
  const storageKey = resizeKey ? `ecom.table.${resizeKey}.columns.v1` : undefined;
  const specs: ColumnWidthSpec[] = resizable
    ? tableColumns.map((column) => ({
        key: column.key,
        defaultWidth: typeof column.width === "number" ? column.width : 160,
        minWidth: column.minWidth ?? DEFAULT_COLUMN_MIN_WIDTH,
        maxWidth: column.maxWidth ?? DEFAULT_COLUMN_MAX_WIDTH,
        resizable: column.resizable !== false && typeof column.width === "number",
      }))
    : [];
  const internalWidths = useColumnWidths(
    controlledWidths ? undefined : storageKey,
    specs,
  );
  const widths = columnWidths ?? internalWidths.widths;
  const isCustomized = controlledWidths
    ? specs.some((spec) => spec.resizable && widths[spec.key] !== spec.defaultWidth)
    : internalWidths.isCustomized;

  const scrollerRef = useRef<HTMLDivElement | null>(null);
  const tableRef = useRef<HTMLTableElement | null>(null);
  const setTableElement = useCallback(
    (node: HTMLTableElement | null) => {
      tableRef.current = node;
      if (externalTableRef) externalTableRef.current = node;
    },
    [externalTableRef],
  );
  const colRefs = useRef(new Map<string, HTMLTableColElement>());
  const setScrollerNode = useCallback(
    (node: HTMLDivElement | null) => {
      scrollerRef.current = node;
      if (scrollContainerRef) scrollContainerRef.current = node;
    },
    [scrollContainerRef],
  );
  const [overflowing, setOverflowing] = useState(resizable);
  const [containerWidth, setContainerWidth] = useState(0);
  const [scrollEdges, setScrollEdges] = useState<ScrollEdges>({
    left: false,
    right: false,
  });
  const frozen = isCustomized;

  useEffect(() => {
    if (!needsContainerWidth) return;
    const scroller = scrollerRef.current;
    if (!scroller) return;
    let frame = 0;
    const update = () => {
      frame = 0;
      const max = scroller.scrollWidth - scroller.clientWidth;
      setContainerWidth((current) =>
        current === scroller.clientWidth ? current : scroller.clientWidth,
      );
      setOverflowing(max > 1);
      setScrollEdges((current) => {
        const left = scroller.scrollLeft > 1;
        const right = scroller.scrollLeft < max - 1;
        return current.left === left && current.right === right
          ? current
          : { left, right };
      });
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update);
    };
    update();
    scroller.addEventListener("scroll", schedule, { passive: true });
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(schedule);
    observer?.observe(scroller);
    if (scroller.firstElementChild) observer?.observe(scroller.firstElementChild);
    return () => {
      cancelAnimationFrame(frame);
      scroller.removeEventListener("scroll", schedule);
      observer?.disconnect();
    };
  }, [needsContainerWidth]);

  useEffect(() => {
    onWidthsCustomizedChange?.(isCustomized);
  }, [isCustomized, onWidthsCustomizedChange]);

  const fixedTotal = tableColumns.reduce((sum, column) => {
    if (column.resizable === false || typeof column.width !== "number") {
      return sum + (typeof column.width === "number" ? column.width : 0);
    }
    return sum;
  }, 0);
  const resizableDefaultTotal = tableColumns.reduce((sum, column) => {
    if (column.resizable === false || typeof column.width !== "number") return sum;
    return sum + column.width;
  }, 0);

  // Distribute the available width without rounding past it: floor each
  // proportional width, then hand the remaining pixels to the rightmost
  // columns. A 1px overshoot otherwise creates a horizontal scrollbar in a
  // fixed-height pane, which in turn steals height from the rows.
  const scaledBaselines: Record<string, number> = {};
  if (fillWidth && containerWidth > 0 && resizableDefaultTotal > 0) {
    const available = Math.max(0, containerWidth - fixedTotal);
    const adjustable = tableColumns.filter(
      (column) => typeof column.width === "number" && column.resizable !== false,
    );
    let allocated = 0;
    for (const column of adjustable) {
      const min = column.minWidth ?? DEFAULT_COLUMN_MIN_WIDTH;
      const max = column.maxWidth ?? DEFAULT_COLUMN_MAX_WIDTH;
      const ideal =
        ((typeof column.width === "number" ? column.width : 0) /
          resizableDefaultTotal) *
        available;
      const width = Math.min(max, Math.max(min, Math.floor(ideal)));
      scaledBaselines[column.key] = width;
      allocated += width;
    }
    let remainder = available - allocated;
    for (let index = adjustable.length - 1; index >= 0 && remainder > 0; index -= 1) {
      const column = adjustable[index];
      const max = column.maxWidth ?? DEFAULT_COLUMN_MAX_WIDTH;
      const current = scaledBaselines[column.key];
      const add = Math.min(remainder, Math.max(0, max - current));
      scaledBaselines[column.key] = current + add;
      remainder -= add;
    }
  }

  function baselineWidth(column: DataTableColumn<T>): number | undefined {
    if (typeof column.width !== "number" || column.resizable === false) {
      return undefined;
    }
    if (!fillWidth) return column.width;
    if (containerWidth <= 0 || resizableDefaultTotal <= 0) return column.width;
    return scaledBaselines[column.key] ?? column.width;
  }

  function columnWidth(column: DataTableColumn<T>): number | string | undefined {
    if (!resizable) return column.width;
    if (typeof column.width !== "number" || column.resizable === false) {
      return column.width;
    }
    const baseline = baselineWidth(column) ?? column.width;
    if (frozen) return widths[column.key] ?? baseline;
    return baseline;
  }

  function baseWidths(): Record<string, number> {
    const base: Record<string, number> = {};
    for (const column of tableColumns) {
      const current = columnWidth(column);
      if (typeof current === "number") base[column.key] = current;
    }
    return base;
  }

  function previewWidth(key: string, width: number) {
    const column = tableColumns.find((item) => item.key === key);
    if (!column || typeof column.width !== "number" || column.resizable === false) {
      return;
    }
    const clamped = Math.round(
      Math.max(
        column.minWidth ?? DEFAULT_COLUMN_MIN_WIDTH,
        Math.min(column.maxWidth ?? DEFAULT_COLUMN_MAX_WIDTH, width),
      ),
    );
    colRefs.current.get(key)?.style.setProperty("width", `${clamped}px`);
    const current = columnWidth(column);
    const nextTotal =
      totalWidth - (typeof current === "number" ? current : 0) + clamped;
    tableRef.current?.style.setProperty("min-width", `${Math.round(nextTotal)}px`);
  }

  function commitAllWidths(next: Record<string, number>) {
    if (controlledWidths) onColumnWidthsChange?.(next);
    else internalWidths.commitAll(next);
  }

  function commitWidth(key: string, width: number) {
    if (controlledWidths) onColumnWidthsChange?.({ ...widths, [key]: width });
    else internalWidths.commit(key, width);
  }

  function commitColumn(key: string, width: number) {
    if (!frozen) {
      const base = baseWidths();
      base[key] = width;
      commitAllWidths(base);
      return;
    }
    commitWidth(key, width);
  }

  function baselineWidths(): Record<string, number> {
    const baseline: Record<string, number> = {};
    for (const column of tableColumns) {
      const width = baselineWidth(column);
      if (typeof width === "number") baseline[column.key] = width;
    }
    return baseline;
  }

  function resetColumn(key: string) {
    if (!frozen) return;
    const baseline = baselineWidths();
    const target = baseline[key];
    if (typeof target !== "number") return;
    const next = { ...widths, [key]: target };
    const matchesBaseline = tableColumns.every((column) => {
      if (!(column.key in baseline)) return true;
      return next[column.key] === baseline[column.key];
    });
    if (matchesBaseline) {
      resetAllColumns();
      return;
    }
    commitWidth(key, target);
  }

  function resetAllColumns() {
    if (controlledWidths) onResetColumnWidths?.();
    else internalWidths.resetAll();
  }

  useEffect(() => {
    onResetWidthsReady?.(resetAllColumns);
  });

  function widthStyle(column: DataTableColumn<T>) {
    const width = columnWidth(column);
    if (typeof width === "number") return { width: `${width}px` };
    return width ? { width } : undefined;
  }

  const totalWidth = tableColumns.reduce((sum, column) => {
    const width = columnWidth(column);
    return sum + (typeof width === "number" ? width : 0);
  }, 0);

  const stickyIndex = tableColumns.findIndex((column) => column.sticky === "right");
  const fillerIndex = resizable
    ? stickyIndex >= 0
      ? stickyIndex
      : tableColumns.length
    : -1;
  const renderEntries: RenderEntry<T>[] = [];
  tableColumns.forEach((column, index) => {
    if (resizable && index === fillerIndex) {
      renderEntries.push({ kind: "filler", id: "__filler" });
    }
    renderEntries.push({ kind: "column", column });
  });
  if (resizable && fillerIndex === tableColumns.length) {
    renderEntries.push({ kind: "filler", id: "__filler" });
  }

  const compact = density === "compact";
  const cellPadding = cn(compact ? "px-3 py-1.5" : "px-4 py-3", cellPaddingClassName);
  const previewHeader = headerAppearance === "preview";
  const headerPadding = previewHeader ? "h-9 px-3 py-0" : "h-10 px-3 py-0";
  const headerCellClass = previewHeader
    ? "border-b border-line bg-surface-muted text-[11px] font-semibold tracking-[0.06em] whitespace-nowrap text-ink-3 uppercase"
    : "border-b border-line bg-surface text-sm font-medium whitespace-nowrap text-ink";
  const headerFillerClass = previewHeader
    ? "border-b border-line bg-surface-muted"
    : "border-b border-line bg-surface";
  const headerTopClass =
    headerTopClassName ?? (resizable && overflowing ? "top-0" : "top-0 lg:top-14");
  const scrollerClass = cn(
    "table-scroll max-w-full",
    resizable && !overflowing
      ? "overflow-x-auto lg:overflow-x-visible"
      : "overflow-x-auto",
    scrollerClassName,
  );

  function columnLabel(column: DataTableColumn<T>): string {
    return (
      column.label ?? (typeof column.header === "string" ? column.header : column.key)
    );
  }

  function isInteractiveTarget(target: EventTarget | null): boolean {
    return (
      target instanceof Element &&
      target.closest(
        "a, button, input, select, textarea, label, [contenteditable='true'], [role='button'], [role='menuitem']",
      ) !== null
    );
  }

  function handleRowClick(event: ReactMouseEvent<HTMLElement>, row: T) {
    if (!onRowClick || isInteractiveTarget(event.target)) return;
    onRowClick(row);
  }

  function handleRowDoubleClick(event: ReactMouseEvent<HTMLElement>, row: T) {
    if (!onRowDoubleClick || isInteractiveTarget(event.target)) return;
    onRowDoubleClick(row);
  }

  function handleRowKeyDown(event: ReactKeyboardEvent<HTMLElement>, row: T) {
    onRowKeyDown?.(event, row);
    if (event.defaultPrevented) return;
    if (!onRowClick || event.target !== event.currentTarget) return;
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    onRowClick(row);
  }

  function stickyClasses(column: DataTableColumn<T>, header: boolean): string {
    if (column.sticky === "right") {
      return cn(
        "right-0",
        header ? "z-20 bg-surface" : "z-[2] bg-inherit",
        scrollEdges.right && "shadow-[-6px_0_8px_-6px_rgba(16,24,20,0.18)]",
      );
    }
    if (column.sticky === "left") {
      return cn(
        "left-0",
        header ? "z-20 bg-surface" : "z-[2] bg-inherit",
        scrollEdges.left && "shadow-[6px_0_8px_-6px_rgba(16,24,20,0.18)]",
      );
    }
    return "";
  }

  const lastResizableColumn = [...tableColumns]
    .reverse()
    .find(
      (column) =>
        column !== selectColumn &&
        column !== actionColumn &&
        typeof column.width === "number" &&
        column.resizable !== false,
    );

  function renderHeaderCell(column: DataTableColumn<T>) {
    const width = columnWidth(column);
    const label = columnLabel(column);
    const headerContent = compact
      ? (column.compactHeader ?? column.header)
      : column.header;
    const active = sort?.key === column.key;
    const direction = active ? (sort?.direction === "asc" ? "asc" : "desc") : null;
    const sorted = Boolean(column.sortable && onSort);
    const SortIcon =
      direction === "asc" ? ArrowUp : direction === "desc" ? ArrowDown : ArrowUpDown;
    const isSelect = column === selectColumn;
    const isAction = column === actionColumn;
    const dragProps =
      getHeaderDragProps && !isSelect && !isAction
        ? getHeaderDragProps(column.key)
        : undefined;
    const header = sorted ? (
      <button
        type="button"
        className={cn(
          "flex min-h-7 min-w-0 items-center gap-1 pr-2 text-left transition-colors hover:text-accent focus-visible:text-accent",
          column.align === "right" && "ml-auto justify-end",
        )}
        aria-label={`按「${label}」排序`}
        title={`按「${label}」排序`}
        onClick={() => onSort?.(column.key)}
      >
        <span className="truncate">{headerContent}</span>
        <SortIcon
          size={13}
          className={cn("shrink-0", active ? "text-accent" : "text-ink-3")}
          aria-hidden="true"
        />
      </button>
    ) : (
      headerContent
    );
    const handle =
      resizable && column.resizable !== false && typeof width === "number" ? (
        <ColumnResizeHandle
          label={label}
          width={width}
          minWidth={column.minWidth ?? DEFAULT_COLUMN_MIN_WIDTH}
          maxWidth={column.maxWidth ?? DEFAULT_COLUMN_MAX_WIDTH}
          isLast={column === lastResizableColumn}
          onAutoFit={
            onAutoFitColumn && !isSelect && !isAction
              ? () => onAutoFitColumn(column.key)
              : undefined
          }
          onPreview={(next) => previewWidth(column.key, next)}
          onCommit={(next) => commitColumn(column.key, next)}
          onReset={() => resetColumn(column.key)}
        />
      ) : null;

    return (
      <th
        key={column.key}
        scope="col"
        data-column-key={column.key}
        aria-sort={
          column.sortable
            ? active
              ? sort?.direction === "asc"
                ? "ascending"
                : "descending"
              : "none"
            : undefined
        }
        {...(dragProps ?? {})}
        className={cn(
          "sticky z-10 align-middle",
          headerCellClass,
          headerTopClass,
          stickyClasses(column, true),
          headerPadding,
          isSelect && "col-check",
          isAction && "col-actions",
          dragProps && "cursor-grab select-none",
          column.align === "right" ? "text-right" : "text-left",
          column.headerClassName,
        )}
      >
        {header}
        {handle}
      </th>
    );
  }

  function renderBodyCell(column: DataTableColumn<T>, content: ReactNode) {
    const isSelect = column === selectColumn;
    const isAction = column === actionColumn;
    return (
      <td
        key={column.key}
        className={cn(
          cellPadding,
          "border-b border-line align-middle",
          column.align === "right" ? "text-right tabular" : "text-left",
          column.sticky && "sticky",
          stickyClasses(column, false),
          isSelect && "col-check",
          isAction && "col-actions",
          column.cellClassName,
        )}
      >
        {content}
      </td>
    );
  }

  const dataColumns = tableColumns.filter(
    (column) => column !== selectColumn && column !== actionColumn,
  );
  const dataColumnCount = dataColumns.length;
  // Cards stack fields vertically; beyond a handful of data columns the table
  // with horizontal scrolling stays more compact and scannable.
  const cards =
    mobileCards &&
    containerWidth > 0 &&
    containerWidth < mobileCardsBreakpoint &&
    dataColumnCount <= 6;
  const titleColumn =
    (cardTitleKey
      ? dataColumns.find((column) => column.key === cardTitleKey)
      : undefined) ??
    dataColumns[0] ??
    tableColumns[0];
  const bodyColumns = dataColumns.filter((column) => column !== titleColumn);
  const sortableColumns = tableColumns.filter((column) => column.sortable);
  const cardSortValue =
    sort && sortableColumns.some((column) => column.key === sort.key)
      ? `${sort.key}:${sort.direction}`
      : "";
  const cardPadding = density === "compact" ? "px-4 py-2.5" : "px-4 py-3.5";

  function renderCardToolbar() {
    if (!selectColumn && !(sortableColumns.length && onSortChange)) return null;
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface px-4 py-2">
        {selectColumn ? (
          <label className="flex min-h-11 items-center gap-2 text-xs text-ink-3">
            {selectColumn.header}
            全选
          </label>
        ) : (
          <span />
        )}
        {sortableColumns.length && onSortChange ? (
          <label className="flex items-center gap-1.5 text-xs text-ink-3">
            排序
            <select
              aria-label="排序"
              className="h-9 max-w-[190px] rounded-control border border-line-strong bg-surface px-2 text-xs text-ink"
              value={cardSortValue}
              onChange={(event) => {
                const value = event.target.value;
                if (!value) {
                  onSortChange(null);
                  return;
                }
                const [key, direction] = value.split(":");
                onSortChange({
                  key,
                  direction: direction === "desc" ? "desc" : "asc",
                });
              }}
            >
              <option value="">默认顺序</option>
              {sortableColumns.flatMap((column) => [
                <option key={`${column.key}:asc`} value={`${column.key}:asc`}>
                  {columnLabel(column)} 升序
                </option>,
                <option key={`${column.key}:desc`} value={`${column.key}:desc`}>
                  {columnLabel(column)} 降序
                </option>,
              ])}
            </select>
          </label>
        ) : null}
      </div>
    );
  }

  if (cards) {
    return (
      <div
        ref={setScrollerNode}
        className={cn("max-w-full bg-surface", scrollerClassName)}
        aria-busy={loading || undefined}
        onScroll={onScrollerScroll}
        onWheel={onScrollerWheel}
      >
        {renderCardToolbar()}
        {loading ? (
          <ul className="divide-y divide-line" aria-label={caption}>
            {Array.from({ length: loadingRows }, (_, index) => (
              <li key={`card-skeleton-${index}`} className={cardPadding}>
                <div className="h-4 w-2/3 animate-pulse rounded bg-surface-sunken" />
                <div className="mt-3 h-3 w-full animate-pulse rounded bg-surface-sunken" />
                <div className="mt-2 h-3 w-4/5 animate-pulse rounded bg-surface-sunken" />
              </li>
            ))}
          </ul>
        ) : rows.length ? (
          <ul className="divide-y divide-line" aria-label={caption}>
            {rows.map((row) => (
              // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- Only clickable when onRowClick is set; Enter/Space are handled.
              <li
                key={rowKey(row)}
                className={cn(
                  cardPadding,
                  "bg-surface transition-colors hover:bg-surface-muted/60",
                  onRowClick && "cursor-pointer",
                  typeof rowClassName === "function" ? rowClassName(row) : rowClassName,
                )}
                onClick={onRowClick ? (event) => handleRowClick(event, row) : undefined}
                onDoubleClick={
                  onRowDoubleClick
                    ? (event) => handleRowDoubleClick(event, row)
                    : undefined
                }
                onContextMenu={
                  onRowContextMenu ? (event) => onRowContextMenu(event, row) : undefined
                }
                onKeyDown={
                  onRowClick || onRowKeyDown
                    ? (event) => handleRowKeyDown(event, row)
                    : undefined
                }
                tabIndex={onRowClick ? 0 : undefined}
                aria-label={rowAriaLabel?.(row)}
              >
                <div className="flex items-start gap-3">
                  {selectColumn ? (
                    <label className="flex h-11 w-11 shrink-0 items-center justify-center">
                      {selectColumn.cell(row, { compact })}
                    </label>
                  ) : null}
                  <div className="min-w-0 flex-1 [&_.truncate]:overflow-visible [&_.truncate]:whitespace-normal [&_.truncate]:text-clip">
                    {titleColumn ? titleColumn.cell(row, { compact }) : null}
                  </div>
                  {actionColumn ? (
                    <div className="shrink-0">
                      {actionColumn.cell(row, { compact })}
                    </div>
                  ) : null}
                </div>
                {bodyColumns.length ? (
                  <dl
                    className={cn(
                      "mt-2.5 grid grid-cols-[68px_minmax(0,1fr)] gap-x-3 text-xs",
                      density === "compact" ? "gap-y-1" : "gap-y-1.5",
                    )}
                  >
                    {bodyColumns.map((column) => (
                      <Fragment key={column.key}>
                        <dt className="text-ink-3">{columnLabel(column)}</dt>
                        <dd className="min-w-0 text-ink-2">
                          {column.cell(row, { compact })}
                        </dd>
                      </Fragment>
                    ))}
                  </dl>
                ) : null}
              </li>
            ))}
          </ul>
        ) : (
          empty
        )}
      </div>
    );
  }

  return (
    <div
      ref={setScrollerNode}
      className={scrollerClass}
      role="region"
      aria-label={caption}
      tabIndex={0}
      onScroll={onScrollerScroll}
      onWheel={onScrollerWheel}
    >
      {dragLiveMessage !== undefined ? (
        <span
          className="sr-only"
          aria-live="polite"
          role={dragLiveMessage ? "status" : undefined}
        >
          {dragLiveMessage}
        </span>
      ) : null}
      <table
        ref={setTableElement}
        className={cn(
          "ecom-data-table w-full table-fixed border-separate border-spacing-0 text-sm",
          tableClassName,
        )}
        style={resizable ? { minWidth: `${Math.round(totalWidth)}px` } : undefined}
        data-header-appearance={headerAppearance}
        aria-busy={loading || undefined}
      >
        <caption className="sr-only">{caption}</caption>
        <colgroup>
          {renderEntries.map((entry) =>
            entry.kind === "filler" ? (
              <col key={entry.id} />
            ) : (
              <col
                key={entry.column.key}
                ref={(element) => {
                  if (!resizable || typeof entry.column.width !== "number") {
                    return;
                  }
                  if (element) colRefs.current.set(entry.column.key, element);
                  else colRefs.current.delete(entry.column.key);
                }}
                style={widthStyle(entry.column)}
              />
            ),
          )}
        </colgroup>
        <thead>
          <tr>
            {renderEntries.map((entry) =>
              entry.kind === "filler" ? (
                <th
                  key={entry.id}
                  aria-hidden="true"
                  className={cn(
                    "col-filler sticky z-10",
                    headerFillerClass,
                    headerTopClass,
                    headerPadding,
                  )}
                />
              ) : (
                renderHeaderCell(entry.column)
              ),
            )}
          </tr>
        </thead>
        <tbody>
          {loading
            ? Array.from({ length: loadingRows }, (_, rowIndex) => (
                <tr key={`skeleton-${rowIndex}`} className="bg-surface">
                  {renderEntries.map((entry) =>
                    entry.kind === "filler" ? (
                      <td
                        key={entry.id}
                        aria-hidden="true"
                        className={cn(cellPadding, "col-filler border-b border-line")}
                      />
                    ) : (
                      <td
                        key={entry.column.key}
                        className={cn(
                          cellPadding,
                          "border-b border-line",
                          entry.column.cellClassName,
                          entry.column === selectColumn && "col-check",
                          entry.column === actionColumn && "col-actions",
                          entry.column.sticky &&
                            cn("sticky", stickyClasses(entry.column, false)),
                        )}
                      >
                        {entry.column.skeleton === false ? null : (
                          <div
                            className={cn(
                              "h-3 animate-pulse rounded bg-surface-sunken",
                              entry.column.align === "right" ? "ml-auto" : "",
                              entry.column.key === tableColumns[0]?.key
                                ? "w-3/4"
                                : "w-1/2",
                            )}
                          />
                        )}
                      </td>
                    ),
                  )}
                </tr>
              ))
            : rows.map((row) => (
                <tr
                  key={rowKey(row)}
                  className={cn(
                    "bg-surface transition-colors duration-150 hover:bg-surface-muted",
                    onRowClick && "cursor-pointer",
                    typeof rowClassName === "function"
                      ? rowClassName(row)
                      : rowClassName,
                  )}
                  onClick={
                    onRowClick ? (event) => handleRowClick(event, row) : undefined
                  }
                  onDoubleClick={
                    onRowDoubleClick
                      ? (event) => handleRowDoubleClick(event, row)
                      : undefined
                  }
                  onContextMenu={
                    onRowContextMenu
                      ? (event) => onRowContextMenu(event, row)
                      : undefined
                  }
                  onKeyDown={
                    onRowClick || onRowKeyDown
                      ? (event) => handleRowKeyDown(event, row)
                      : undefined
                  }
                  tabIndex={onRowClick ? 0 : undefined}
                  aria-label={rowAriaLabel?.(row)}
                >
                  {renderEntries.map((entry) =>
                    entry.kind === "filler" ? (
                      <td
                        key={entry.id}
                        aria-hidden="true"
                        className={cn(cellPadding, "col-filler border-b border-line")}
                      />
                    ) : (
                      renderBodyCell(entry.column, entry.column.cell(row, { compact }))
                    ),
                  )}
                </tr>
              ))}
          {!loading && rows.length === 0 ? (
            <tr>
              <td colSpan={renderEntries.length} className="p-0">
                {empty}
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
