/* eslint-disable jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex -- Cards expose row click/keyboard selection and context menu like table rows. */
import {
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  useState,
} from "react";
import { ChevronRight } from "lucide-react";
import { cn } from "../../lib/cn";
import type { CardDisplayMode } from "./cardDisplayMode";
import { CardDetailPanel } from "./CardDetailPanel";
import type { DataTableColumn } from "./DataTable";
import { RowActionsMenu } from "./DropdownMenu";
import {
  flattenRowActionGroups,
  type RowActionGroups,
  type RowActionItem,
} from "./rowActions";
import { RowSelectionCheckbox, type TableSelection } from "./tableSelection";

export interface TableCardsProps<T> {
  caption: string;
  /** Fixed card field columns; for detailed mode all fields show in this order. */
  columns: DataTableColumn<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  selection?: TableSelection<T>;
  cardDisplayMode: CardDisplayMode;
  titleKey: string;
  summaryKeys?: readonly string[];
  detailedKeys?: readonly string[];
  loading?: boolean;
  loadingRows?: number;
  empty?: ReactNode;
  rowClassName?: string | ((row: T) => string);
  rowAriaLabel?: (row: T) => string;
  onRowClick?: (row: T) => void;
  onRowDoubleClick?: (row: T) => void;
  onRowContextMenu?: (event: ReactMouseEvent<HTMLElement>, row: T) => void;
  onRowKeyDown?: (event: ReactKeyboardEvent<HTMLElement>, row: T) => void;
  /** Shared row action groups also used by table quick/context/⋯ entries. */
  getRowActions?: (row: T) => RowActionGroups;
  rowBusy?: (row: T) => boolean;
  rowActionsLabel?: (row: T) => string;
  /** Navigates to the full detail page after CardDetailPanel finishes closing. */
  onOpenFullDetail?: (row: T) => void;
}

function isInteractiveTarget(target: EventTarget | null): boolean {
  return (
    target instanceof Element &&
    target.closest(
      "a, button, input, select, textarea, label, [contenteditable='true'], [role='button'], [role='menuitem']",
    ) !== null
  );
}

function columnLabel<T>(column: DataTableColumn<T>): string {
  return (
    column.label ?? (typeof column.header === "string" ? column.header : column.key)
  );
}

function titleTextFor<T>(
  columns: readonly DataTableColumn<T>[],
  titleKey: string,
  row: T,
  fallback: (row: T) => string,
): string {
  const column = columns.find((item) => item.key === titleKey);
  if (column && typeof column.sortValue === "function") {
    const value = column.sortValue(row);
    if (value !== null && value !== undefined && String(value).trim()) {
      return String(value);
    }
  }
  return fallback(row);
}

function FieldValue<T>({ column, row }: { column: DataTableColumn<T>; row: T }) {
  return <>{column.cell(row, { compact: true })}</>;
}

/**
 * 共享卡片视图：只由列定义与固定摘要/详细键派生，不保留独立顶部控制条；
 * 简洁卡片通过共享 CardDetailPanel 查看其余字段与操作，详细卡片按固定字段顺序展示全部业务字段。
 */
export function TableCards<T>({
  caption,
  columns,
  rows,
  rowKey,
  selection,
  cardDisplayMode,
  titleKey,
  summaryKeys,
  detailedKeys,
  loading = false,
  loadingRows = 6,
  empty,
  rowClassName,
  rowAriaLabel,
  onRowClick,
  onRowDoubleClick,
  onRowContextMenu,
  onRowKeyDown,
  getRowActions,
  rowBusy,
  rowActionsLabel,
  onOpenFullDetail,
}: TableCardsProps<T>) {
  const [detailRow, setDetailRow] = useState<T | null>(null);
  const titleColumn = columns.find((column) => column.key === titleKey);
  const summaryFieldKeys =
    summaryKeys ??
    columns
      .filter((column) => column.key !== titleKey)
      .slice(0, 4)
      .map((column) => column.key);
  const detailFieldKeys =
    detailedKeys ??
    columns.filter((column) => column.key !== titleKey).map((column) => column.key);
  const compactRemainingKeys = columns
    .filter(
      (column) => column.key !== titleKey && !summaryFieldKeys.includes(column.key),
    )
    .map((column) => column.key);
  const detailed = cardDisplayMode === "detailed";

  function handleRowActivate(event: ReactKeyboardEvent<HTMLElement>, row: T) {
    onRowKeyDown?.(event, row);
    if (event.defaultPrevented) return;
    if (!onRowClick || event.target !== event.currentTarget) return;
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    onRowClick(row);
  }

  function renderCardActions(row: T) {
    const groups = getRowActions?.(row) ?? [];
    const hasActions = groups.some((group) => group.length > 0);
    if (!hasActions) return null;
    return (
      <div className="shrink-0">
        <RowActionsMenu
          label={
            rowActionsLabel?.(row) ??
            `操作 ${titleTextFor(columns, titleKey, row, rowKey)}`
          }
          groups={groups}
          busy={rowBusy?.(row)}
          trigger={
            <button
              type="button"
              className="flex h-7 w-7 items-center justify-center rounded-control text-ink-3 transition-colors hover:bg-surface-muted hover:text-ink data-[state=open]:bg-surface-muted data-[state=open]:text-ink disabled:pointer-events-none disabled:opacity-40"
              aria-label={
                rowActionsLabel?.(row) ??
                `操作 ${titleTextFor(columns, titleKey, row, rowKey)}`
              }
              title="更多操作"
            >
              <span aria-hidden="true">⋯</span>
            </button>
          }
        />
      </div>
    );
  }

  function renderFieldList(row: T, keys: readonly string[]) {
    const fields = keys
      .map((key) => columns.find((column) => column.key === key))
      .filter((column): column is DataTableColumn<T> => Boolean(column));
    if (fields.length === 0) return null;
    return (
      <dl className="mt-2 grid grid-cols-[76px_minmax(0,1fr)] gap-x-3 gap-y-1.5 border-t border-line pt-2 text-xs">
        {fields.map((column) => (
          <div key={column.key} className="contents">
            <dt className="text-ink-3">{columnLabel(column)}</dt>
            <dd className="min-w-0 text-ink-2">
              <FieldValue column={column} row={row} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }

  if (loading) {
    return (
      <div
        className="min-h-0 flex-1 overflow-y-auto bg-surface p-2"
        aria-busy="true"
        aria-label={caption}
      >
        <ul
          className="grid grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-2"
          aria-label={caption}
        >
          {Array.from({ length: loadingRows }, (_, index) => (
            <li
              key={`card-skeleton-${index}`}
              className="rounded-panel border border-line bg-surface p-3"
            >
              <div className="h-4 w-2/3 animate-pulse rounded bg-surface-sunken" />
              <div className="mt-3 h-3 w-full animate-pulse rounded bg-surface-sunken" />
              <div className="mt-2 h-3 w-4/5 animate-pulse rounded bg-surface-sunken" />
            </li>
          ))}
        </ul>
      </div>
    );
  }

  if (rows.length === 0) {
    return <div className="min-h-0 flex-1 overflow-y-auto bg-surface p-4">{empty}</div>;
  }

  const detailCategories = detailRow
    ? compactRemainingKeys
        .map((key) => columns.find((column) => column.key === key))
        .filter((column): column is DataTableColumn<T> => Boolean(column))
    : [];
  const detailActions = detailRow
    ? flattenRowActionGroups(getRowActions?.(detailRow) ?? [])
    : [];

  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-surface p-2">
      <ul
        className="grid grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-2"
        aria-label={caption}
      >
        {rows.map((row) => {
          const selected = selection?.selection.isSelected(row) ?? false;
          const customClass =
            typeof rowClassName === "function" ? rowClassName(row) : rowClassName;
          return (
            <li
              key={rowKey(row)}
              className={cn(
                "flex flex-col rounded-panel border border-line bg-surface p-3 shadow-raised transition-colors hover:border-line-strong",
                selected && "border-accent bg-accent-soft",
                onRowClick && "cursor-pointer",
                customClass,
              )}
              data-display-mode={cardDisplayMode}
              aria-label={rowAriaLabel?.(row)}
              tabIndex={onRowClick ? 0 : undefined}
              onClick={
                onRowClick
                  ? (event) => {
                      if (isInteractiveTarget(event.target)) return;
                      onRowClick(row);
                    }
                  : undefined
              }
              onDoubleClick={
                onRowDoubleClick
                  ? (event) => {
                      if (isInteractiveTarget(event.target)) return;
                      onRowDoubleClick(row);
                    }
                  : undefined
              }
              onContextMenu={
                onRowContextMenu ? (event) => onRowContextMenu(event, row) : undefined
              }
              onKeyDown={
                onRowClick || onRowKeyDown
                  ? (event) => handleRowActivate(event, row)
                  : undefined
              }
            >
              <div className="flex items-start gap-2">
                {selection ? (
                  <span className="flex h-7 w-5 shrink-0 items-center justify-center">
                    <RowSelectionCheckbox config={selection} row={row} />
                  </span>
                ) : null}
                <div className="min-w-0 flex-1">
                  {titleColumn ? (
                    <FieldValue column={titleColumn} row={row} />
                  ) : (
                    <span className="font-semibold text-ink">
                      {titleTextFor(columns, titleKey, row, rowKey)}
                    </span>
                  )}
                </div>
                {renderCardActions(row)}
              </div>
              {detailed
                ? renderFieldList(row, detailFieldKeys)
                : renderFieldList(row, summaryFieldKeys)}
              {detailed ? (
                onOpenFullDetail ? (
                  <div className="mt-2 flex justify-end border-t border-line pt-2">
                    <button
                      type="button"
                      className="inline-flex h-8 items-center justify-center rounded-control border border-line-strong bg-surface px-2.5 text-xs font-medium text-ink transition-colors hover:bg-surface-muted"
                      onClick={(event) => {
                        event.stopPropagation();
                        onOpenFullDetail(row);
                      }}
                    >
                      查看详情
                    </button>
                  </div>
                ) : null
              ) : (
                <button
                  type="button"
                  className="mt-2 flex h-9 w-full items-center justify-between rounded-control border border-line bg-surface px-2.5 text-xs font-medium text-ink transition-colors hover:bg-surface-muted"
                  aria-haspopup="dialog"
                  onClick={(event) => {
                    event.stopPropagation();
                    setDetailRow(row);
                  }}
                >
                  <span>更多字段与操作</span>
                  <ChevronRight size={14} aria-hidden="true" />
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {detailRow ? (
        <CardDetailPanel
          title={`${titleTextFor(columns, titleKey, detailRow, rowKey)} · 更多字段与操作`}
          onClose={() => setDetailRow(null)}
          onOpenDetail={
            onOpenFullDetail
              ? () => {
                  const row = detailRow;
                  setDetailRow(null);
                  onOpenFullDetail(row);
                }
              : undefined
          }
          closeLabel="关闭更多字段与操作"
        >
          {detailCategories.length > 0 ? (
            <dl className="grid grid-cols-[88px_minmax(0,1fr)] gap-x-3 gap-y-2 text-sm">
              {detailCategories.map((column) => (
                <div key={column.key} className="contents">
                  <dt className="text-xs text-ink-3">{columnLabel(column)}</dt>
                  <dd className="min-w-0 text-ink-2">
                    <FieldValue column={column} row={detailRow} />
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-sm text-ink-3">暂无更多字段。</p>
          )}
          {detailActions.length > 0 ? (
            <div className="mt-4 flex flex-col gap-1 border-t border-line pt-3">
              <h3 className="text-xs font-semibold text-ink-3">操作</h3>
              {detailActions.map((action: RowActionItem) => {
                const disabled = Boolean(action.disabled);
                const reason = action.disabledReason ?? action.hint;
                return (
                  <button
                    key={action.key}
                    type="button"
                    className={cn(
                      "flex min-h-10 w-full items-center gap-2 rounded-control border-0 bg-transparent px-2 py-1.5 text-left text-sm transition-colors hover:bg-surface-muted",
                      disabled
                        ? "cursor-not-allowed text-ink-3"
                        : action.danger
                          ? "text-danger hover:bg-danger-soft"
                          : "text-ink",
                    )}
                    aria-disabled={disabled || undefined}
                    onClick={() => {
                      if (disabled) return;
                      setDetailRow(null);
                      action.onSelect();
                    }}
                  >
                    <span
                      className={cn(
                        "flex h-4 w-4 shrink-0 items-center justify-center",
                        disabled
                          ? "text-line-strong"
                          : action.danger
                            ? "text-danger"
                            : "text-ink-3",
                      )}
                      aria-hidden="true"
                    >
                      {action.icon}
                    </span>
                    <span className="min-w-0 flex-1">{action.label}</span>
                    {reason ? (
                      <span className="max-w-[45%] truncate text-[11px] text-ink-3">
                        {reason}
                      </span>
                    ) : null}
                  </button>
                );
              })}
            </div>
          ) : null}
        </CardDetailPanel>
      ) : null}
    </div>
  );
}
