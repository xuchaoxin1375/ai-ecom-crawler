import type { DataTableColumn } from "./DataTable";
import { Checkbox } from "./Input";
import type { RowSelection } from "./useRowSelection";

/**
 * Shared row-selection configuration for DataTable/ListTable.
 *
 * The selection state stays in `useRowSelection`; this adapter only renders
 * the standard 44px selection column, labels and disabled-row behaviour.
 * `selectableRows` lets a caller exclude rows (for example the current rule
 * version) from the header select-all without removing them from the table.
 */
export interface TableSelection<T> {
  selection: RowSelection<T>;
  /** Accessible name for the header checkbox. */
  selectAllLabel: string;
  /** Accessible name for a row checkbox. */
  rowLabel: (row: T) => string;
  /** Rows the header checkbox toggles; defaults to all table rows. */
  selectableRows?: T[];
  /** Non-empty reason disables the row checkbox and becomes its title. */
  disabledReason?: (row: T) => string | null | undefined;
}

export function SelectionSelectAll<T>({
  config,
  rows,
}: {
  config: TableSelection<T>;
  rows: T[];
}) {
  const selectableRows =
    config.selectableRows ??
    (config.disabledReason
      ? rows.filter((row) => !config.disabledReason?.(row))
      : rows);
  return (
    <Checkbox
      aria-label={config.selectAllLabel}
      checked={config.selection.allSelected(selectableRows)}
      indeterminate={config.selection.someSelected(selectableRows)}
      disabled={selectableRows.length === 0}
      onChange={() => config.selection.toggleVisible(selectableRows)}
    />
  );
}

export function RowSelectionCheckbox<T>({
  config,
  row,
}: {
  config: TableSelection<T>;
  row: T;
}) {
  const reason = config.disabledReason?.(row) || "";
  const label = reason ? `${config.rowLabel(row)}（${reason}）` : config.rowLabel(row);
  return (
    <Checkbox
      aria-label={label}
      checked={reason ? false : config.selection.isSelected(row)}
      disabled={Boolean(reason)}
      title={reason || undefined}
      onChange={() => config.selection.toggle(config.selection.keyOf(row))}
    />
  );
}

export function selectionColumn<T>(
  config: TableSelection<T>,
  rows: T[],
): DataTableColumn<T> {
  return {
    key: "__select",
    header: <SelectionSelectAll config={config} rows={rows} />,
    label: "选择",
    width: 44,
    minWidth: 44,
    maxWidth: 44,
    resizable: false,
    hideable: false,
    sticky: "left",
    headerClassName: "px-2",
    cellClassName: "px-2",
    skeleton: false,
    cell: (row) => <RowSelectionCheckbox config={config} row={row} />,
  };
}
