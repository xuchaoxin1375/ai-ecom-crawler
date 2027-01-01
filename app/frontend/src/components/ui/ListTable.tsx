import {
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  type RefObject,
  type UIEvent as ReactUIEvent,
} from "react";
import { RotateCcw, SlidersHorizontal } from "lucide-react";
import { cn } from "../../lib/cn";
import { DataTable, type DataTableColumn } from "./DataTable";
import { TableDisplayOptions } from "./TableDisplayOptions";
import { TableToolbar } from "./TableToolbar";
import { TableViewToggle, densityViewOptions } from "./TableViewToggle";
import { ToolbarInlineAction } from "./ToolbarInlineAction";
import { ToolbarMoreSheet, type ToolbarMoreSheetItem } from "./ToolbarMoreSheet";
import { planToolbarOverflow } from "./toolbarOverflow";
import type { ToolbarTier, ToolbarTierThresholds } from "./toolbarTier";
import { useToolbarTier } from "./useToolbarTier";
import { useColumnAutoFit } from "./useColumnAutoFit";
import { useColumnOrderDrag } from "./useColumnOrderDrag";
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
  defaultSort?: TableSort;
  /** Rows are already sorted by the caller; header clicks do not reorder them. */
  manualSorting?: boolean;
  status?: ReactNode;
  /** Leading/trailing toolbar nodes, or a render function receiving the measured tier. */
  toolbarStart?: ReactNode | ((tier: ToolbarTier) => ReactNode);
  toolbarEnd?: ReactNode | ((tier: ToolbarTier) => ReactNode);
  /** Extra row between the toolbar and the table (for active filter chips, status strips). */
  subHeader?: ReactNode;
  /** Extra sections rendered inside the “更多操作” popover/sheet. */
  moreSections?: ReactNode;
  /** Overrides the container width thresholds used for toolbar tiering. */
  toolbarThresholds?: ToolbarTierThresholds;
  /** Extra reason shown when column auto-fit is unavailable (loading/empty/card mode). */
  fitUnavailableReason?: string | null;
  /** Extra classes for the right-hand toolbar action group. */
  toolbarActionsClassName?: string;
  /** Secondary toolbar actions that collapse into “更多操作” on compact toolbars. */
  moreActions?:
    ToolbarMoreSheetItem[] | ((tier: ToolbarTier) => ToolbarMoreSheetItem[]);
  footer?: ReactNode;
  showToolbar?: boolean;
  showViewToggle?: boolean;
  showDisplayOptions?: boolean;
  /** Opt into the shared three-tab anchored display panel. */
  displayOptionsMode?: "legacy" | "full";
  /** Sticky offset inside the table scroller; defaults to the container top. */
  headerTopClassName?: string;
  headerAppearance?: "default" | "preview";
  className?: string;
  tableClassName?: string;
  scrollerClassName?: string;
  cellPaddingClassName?: string;
  rowAriaLabel?: (row: T) => string;
  onRowClick?: (row: T) => void;
  onRowDoubleClick?: (row: T) => void;
  onRowContextMenu?: (event: ReactMouseEvent<HTMLElement>, row: T) => void;
  onRowKeyDown?: (event: ReactKeyboardEvent<HTMLElement>, row: T) => void;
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
  defaultSort,
  manualSorting = false,
  status,
  toolbarStart,
  toolbarEnd,
  subHeader,
  moreSections: customMoreSections,
  toolbarThresholds,
  fitUnavailableReason,
  toolbarActionsClassName,
  moreActions,
  footer,
  showToolbar = true,
  showViewToggle = true,
  showDisplayOptions = true,
  displayOptionsMode = "legacy",
  headerTopClassName = "top-0",
  headerAppearance = "default",
  className,
  tableClassName,
  scrollerClassName,
  cellPaddingClassName,
  rowAriaLabel,
  onRowClick,
  onRowDoubleClick,
  onRowContextMenu,
  onRowKeyDown,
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
    defaultSort,
  });
  const tableRef = useRef<HTMLTableElement | null>(null);
  const toolbarRef = useRef<HTMLDivElement | null>(null);
  const moreTriggerRef = useRef<HTMLButtonElement | null>(null);
  const [moreOpen, setMoreOpen] = useState(false);
  const [displayOpen, setDisplayOpen] = useState(false);
  const tier = useToolbarTier(toolbarRef, toolbarThresholds);
  const fullDisplay = displayOptionsMode === "full";
  const resolvedToolbarStart =
    typeof toolbarStart === "function" ? toolbarStart(tier) : toolbarStart;
  const resolvedToolbarEnd =
    typeof toolbarEnd === "function" ? toolbarEnd(tier) : toolbarEnd;
  const resolvedMoreActions =
    typeof moreActions === "function" ? moreActions(tier) : moreActions;

  const fit = useColumnAutoFit<string>({
    tableRef,
    columns: table.autoFitColumns,
    setWidth: table.setWidth,
  });
  const drag = useColumnOrderDrag<string>({
    getLabel: (key) =>
      (() => {
        const column = columns.find((item) => item.key === key);
        if (!column) return key;
        return (
          column.label ??
          (typeof column.header === "string" ? column.header : column.key)
        );
      })(),
    onMove: (key, targetKey, edge) => table.moveColumnTo(key, targetKey, edge),
  });

  const visibleRows = manualSorting ? rows : table.sortRows(rows);
  const inlineViewToggle = tier === "wide";
  const inlineDisplay = !fullDisplay || tier !== "compact";
  const inlineResetSort = !table.sortIsDefault && tier !== "compact";

  const moreItems: ToolbarMoreSheetItem[] = [];
  if (!inlineResetSort && !table.sortIsDefault) {
    moreItems.push({
      id: "reset-sort",
      label: "重置排序",
      icon: <RotateCcw size={14} aria-hidden="true" />,
      description: "恢复默认排序顺序",
      onSelect: () => table.resetSort(),
    });
  }
  if (fullDisplay && !inlineDisplay && showDisplayOptions) {
    moreItems.push({
      id: "display-options",
      label: "显示选项",
      icon: <SlidersHorizontal size={14} aria-hidden="true" />,
      description: "列显隐、列顺序与列宽",
      onSelect: () => setDisplayOpen(true),
    });
  }
  if (resolvedMoreActions?.length) moreItems.push(...resolvedMoreActions);

  const densityMoreSection =
    showViewToggle && !inlineViewToggle ? (
      <div className="flex flex-col gap-2 rounded-control border border-line bg-surface-muted p-3">
        <span className="text-xs font-semibold text-ink-3">列表视图</span>
        <TableViewToggle
          value={table.density}
          options={densityViewOptions}
          onChange={table.setDensity}
          className="w-full [&>div]:flex [&>div]:w-full [&>div>button]:flex-1 [&>span]:hidden"
        />
      </div>
    ) : null;
  const hasMoreSections = Boolean(densityMoreSection || customMoreSections);
  const morePlan = planToolbarOverflow(moreItems, hasMoreSections);
  const showToolbarContent =
    status != null ||
    toolbarStart != null ||
    toolbarEnd != null ||
    showViewToggle ||
    showDisplayOptions ||
    hasMoreSections ||
    morePlan.showMore ||
    morePlan.inlineItem != null;
  const renderToolbar = showToolbar && showToolbarContent;

  const displayOptions = showDisplayOptions ? (
    fullDisplay ? (
      <TableDisplayOptions
        mode="full"
        prefs={table}
        columns={columns}
        fit={fit}
        fitUnavailableReason={
          fitUnavailableReason ?? (loading ? "正在读取记录，加载完成后可用" : null)
        }
        showTrigger={inlineDisplay}
        open={displayOpen}
        onOpenChange={setDisplayOpen}
        anchorRef={moreTriggerRef}
        triggerClassName="h-10 lg:h-8"
      />
    ) : (
      <TableDisplayOptions
        columns={columns}
        visible={table.visible}
        onToggleColumn={table.toggleColumn}
        onResetWidths={() => table.resetWidths()}
        widthsDefault={table.widthsAreDefault}
      />
    )
  ) : null;

  return (
    <section className={cn("min-w-0", className)}>
      {renderToolbar ? (
        <TableToolbar
          label={`${caption}工具栏`}
          toolbarRef={toolbarRef}
          className="shrink-0 gap-2 border-b border-line px-3 py-2.5 sm:gap-3 sm:px-4"
          actionsClassName={toolbarActionsClassName}
          leading={
            <>
              {status != null ? (
                <div
                  className="whitespace-nowrap pr-2 max-[359px]:hidden"
                  role="status"
                >
                  {status}
                </div>
              ) : null}
              {resolvedToolbarStart}
            </>
          }
          actions={
            <>
              {resolvedToolbarEnd}
              {inlineResetSort ? (
                <button
                  type="button"
                  className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted lg:h-8"
                  onClick={() => table.resetSort()}
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  重置排序
                </button>
              ) : null}
              {showViewToggle && inlineViewToggle ? (
                <TableViewToggle
                  value={table.density}
                  options={densityViewOptions}
                  onChange={table.setDensity}
                />
              ) : null}
              {displayOptions}
              {morePlan.inlineItem ? (
                <ToolbarInlineAction item={morePlan.inlineItem} />
              ) : null}
              <ToolbarMoreSheet
                open={moreOpen}
                onOpenChange={setMoreOpen}
                items={morePlan.moreItems}
                triggerRef={moreTriggerRef}
                showTrigger={morePlan.showMore}
                label="更多操作"
                triggerLabel="更多"
                triggerClassName="h-10 lg:h-8"
                onBeforeOpen={() => setDisplayOpen(false)}
              >
                {densityMoreSection}
                {customMoreSections}
              </ToolbarMoreSheet>
            </>
          }
        />
      ) : null}
      {subHeader}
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
        columnWidths={table.widths}
        onColumnWidthsChange={table.setWidths}
        onResetColumnWidths={table.resetWidths}
        onAutoFitColumn={(key) => {
          fit.fitColumn(key);
        }}
        getHeaderDragProps={drag.getHeaderProps}
        dragLiveMessage={drag.liveMessage}
        tableRef={tableRef}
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
        onRowKeyDown={onRowKeyDown}
        headerTopClassName={headerTopClassName}
        headerAppearance={headerAppearance}
        tableClassName={tableClassName}
        scrollerClassName={scrollerClassName}
        cellPaddingClassName={cellPaddingClassName}
        onScrollerScroll={onScrollerScroll}
        scrollContainerRef={scrollContainerRef}
      />
      {footer}
    </section>
  );
}
