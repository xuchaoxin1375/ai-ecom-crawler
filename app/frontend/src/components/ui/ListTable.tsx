import {
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  type RefObject,
  type UIEvent as ReactUIEvent,
} from "react";

import { cn } from "../../lib/cn";
import { DataTable, type DataTableColumn } from "./DataTable";
import { TableDisplayOptions } from "./TableDisplayOptions";
import { TableViewToggle, densityViewOptions } from "./TableViewToggle";
import {
  useTablePreferences,
  type TableDensity,
  type TableSort,
} from "./tablePreferences";
import type { TableSelection } from "./tableSelection";

export interface ListTableProps<T> {
  /** Stable key for column widths, density and visible-column preferences. */
  tableKey: string;
  caption: string;
  columns: DataTableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  selection?: TableSelection<T>;
  empty?: ReactNode;
  loading?: boolean;
  loadingRows?: number;
  rowClassName?: string | ((row: T) => string);
  mobileCards?: boolean;
  cardTitleKey?: string;
  /** Overrides the 700px container threshold used by `mobileCards`. */
  mobileCardsBreakpoint?: number;
  defaultDensity?: TableDensity;
  /** Controlled sort for server-side lists; omit for local sorting. */
  sort?: TableSort;
  onSortChange?: (sort: TableSort) => void;
  /** Rows are already sorted by the caller; header clicks do not reorder them. */
  manualSorting?: boolean;
  status?: ReactNode;
  toolbarStart?: ReactNode;
  toolbarEnd?: ReactNode;
  /** Extra classes for the right-hand toolbar action group. */
  toolbarActionsClassName?: string;
  footer?: ReactNode;
  showToolbar?: boolean;
  showViewToggle?: boolean;
  showDisplayOptions?: boolean;
  /** Sticky offset inside the table scroller; defaults to the container top. */
  headerTopClassName?: string;
  className?: string;
  tableClassName?: string;
  scrollerClassName?: string;
  cellPaddingClassName?: string;
  rowAriaLabel?: (row: T) => string;
  onRowClick?: (row: T) => void;
  onRowDoubleClick?: (row: T) => void;
  onRowContextMenu?: (event: ReactMouseEvent<HTMLElement>, row: T) => void;
  fillWidth?: boolean;
  /** Lets live lists observe the table scroller for follow/pause behavior. */
  onScrollerScroll?: (event: ReactUIEvent<HTMLDivElement>) => void;
  scrollContainerRef?: RefObject<HTMLDivElement | null>;
}

/**
 * Standard list block: preferences, view switch, Display options and DataTable.
 *
 * DataTable owns the table grid. ListTable owns the repeated list-page
 * composition so pages do not have to recreate the toolbar and geometry
 * defaults. The table header is sticky to the scroller by default; callers
 * that render a full-height pane should pass the pane's sticky offset.
 */
export function ListTable<T>({
  tableKey,
  caption,
  columns,
  rows,
  rowKey,
  selection,
  empty,
  loading = false,
  loadingRows,
  rowClassName,
  mobileCards = false,
  cardTitleKey,
  mobileCardsBreakpoint,
  defaultDensity = "default",
  sort,
  onSortChange,
  manualSorting = false,
  status,
  toolbarStart,
  toolbarEnd,
  toolbarActionsClassName,
  footer,
  showToolbar = true,
  showViewToggle = true,
  showDisplayOptions = true,
  headerTopClassName = "top-0",
  className,
  tableClassName,
  scrollerClassName,
  cellPaddingClassName,
  rowAriaLabel,
  onRowClick,
  onRowDoubleClick,
  onRowContextMenu,
  fillWidth,
  onScrollerScroll,
  scrollContainerRef,
}: ListTableProps<T>) {
  const table = useTablePreferences({
    tableKey,
    columns,
    defaultDensity,
    sort,
    onSortChange,
  });
  const [widthsCustomized, setWidthsCustomized] = useState(false);
  const resetWidthsRef = useRef<() => void>(() => {});
  const visibleRows = manualSorting ? rows : table.sortRows(rows);
  const showToolbarContent =
    status != null ||
    toolbarStart != null ||
    toolbarEnd != null ||
    showViewToggle ||
    showDisplayOptions;
  const renderToolbar = showToolbar && showToolbarContent;

  return (
    <section className={cn("min-w-0", className)}>
      {renderToolbar ? (
        <div
          role="toolbar"
          aria-label={`${caption}工具栏`}
          className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-2.5"
        >
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2 text-xs text-ink-3">
            {status != null ? (
              <div className="whitespace-nowrap pr-2" role="status">
                {status}
              </div>
            ) : null}
            {toolbarStart}
          </div>
          <div
            className={cn("flex flex-wrap items-center gap-2", toolbarActionsClassName)}
          >
            {toolbarEnd}
            {showViewToggle ? (
              <TableViewToggle
                value={table.density}
                options={densityViewOptions}
                onChange={table.setDensity}
              />
            ) : null}
            {showDisplayOptions ? (
              <TableDisplayOptions
                columns={columns}
                visible={table.visible}
                onToggleColumn={table.toggleColumn}
                onResetWidths={() => resetWidthsRef.current()}
                widthsDefault={!widthsCustomized}
              />
            ) : null}
          </div>
        </div>
      ) : null}
      <DataTable
        caption={caption}
        columns={table.visibleColumns}
        rows={visibleRows}
        rowKey={rowKey}
        selection={selection}
        loading={loading}
        loadingRows={loadingRows}
        empty={empty}
        rowClassName={rowClassName}
        density={table.density}
        resizeKey={tableKey}
        fillWidth={fillWidth}
        sort={table.sort}
        onSort={table.toggleSort}
        onSortChange={table.setSort}
        mobileCards={mobileCards}
        cardTitleKey={cardTitleKey}
        mobileCardsBreakpoint={mobileCardsBreakpoint}
        rowAriaLabel={rowAriaLabel}
        onRowClick={onRowClick}
        onRowDoubleClick={onRowDoubleClick}
        onRowContextMenu={onRowContextMenu}
        headerTopClassName={headerTopClassName}
        tableClassName={tableClassName}
        scrollerClassName={scrollerClassName}
        cellPaddingClassName={cellPaddingClassName}
        onScrollerScroll={onScrollerScroll}
        scrollContainerRef={scrollContainerRef}
        onWidthsCustomizedChange={setWidthsCustomized}
        onResetWidthsReady={(reset) => {
          resetWidthsRef.current = reset;
        }}
      />
      {footer}
    </section>
  );
}
