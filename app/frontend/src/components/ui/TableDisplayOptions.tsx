import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Info,
  Maximize2,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
} from "lucide-react";
import {
  type KeyboardEvent,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { cn } from "../../lib/cn";
import { AnchoredPopover, type PopoverDismissReason } from "./AnchoredPopover";
import { Button } from "./Button";
import type { DataTableColumn } from "./DataTable";
import { DEFAULT_COLUMN_MAX_WIDTH, DEFAULT_COLUMN_MIN_WIDTH } from "./columnResize";
import type { TablePreferences } from "./tablePreferences";
import type { ColumnAutoFitController } from "./useColumnAutoFit";

interface LegacyTableDisplayOptionsProps<T> {
  mode?: "legacy";
  columns: DataTableColumn<T>[];
  visible: Record<string, boolean>;
  onToggleColumn: (key: string) => void;
  onResetWidths: () => void;
  widthsDefault: boolean;
}

interface FullTableDisplayOptionsProps<T> {
  mode: "full";
  prefs: TablePreferences<T>;
  columns?: DataTableColumn<T>[];
  optionalColumns?: readonly string[];
  fit?: ColumnAutoFitController<string>;
  fitUnavailableReason?: string | null;
  /** Controlled open state for launching the panel from “更多操作”. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  showTrigger?: boolean;
  anchorRef?: RefObject<HTMLElement | null>;
  triggerClassName?: string;
  triggerLabel?: string;
}

export type TableDisplayOptionsProps<T> =
  LegacyTableDisplayOptionsProps<T> | FullTableDisplayOptionsProps<T>;

type DisplayTab = "columns" | "order" | "widths";

const DISPLAY_TABS: readonly { key: DisplayTab; label: string }[] = [
  { key: "columns", label: "显示列" },
  { key: "order", label: "列顺序" },
  { key: "widths", label: "列宽" },
];

function columnLabel<T>(column: DataTableColumn<T>): string {
  return (
    column.label ?? (typeof column.header === "string" ? column.header : column.key)
  );
}

const itemClass =
  "flex min-h-11 cursor-default select-none items-center gap-2 rounded-control px-2 py-1.5 text-sm text-ink outline-none data-[disabled]:pointer-events-none data-[disabled]:opacity-45 data-[highlighted]:bg-surface-muted lg:min-h-8";

function LegacyDisplayOptions<T>({
  columns,
  visible,
  onToggleColumn,
  onResetWidths,
  widthsDefault,
}: LegacyTableDisplayOptionsProps<T>) {
  const hideable = columns.filter((column) => column.hideable);

  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <Button variant="secondary" size="sm" aria-label="显示选项">
          <SlidersHorizontal size={14} aria-hidden="true" />
          显示选项
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={6}
          collisionPadding={12}
          className="z-50 max-h-[var(--radix-dropdown-menu-content-available-height)] w-72 animate-menu-in overflow-y-auto rounded-panel border border-line bg-surface p-2 shadow-overlay"
        >
          <DropdownMenu.Label className="px-2 pb-1.5 pt-1 text-xs font-semibold text-ink-3">
            列
          </DropdownMenu.Label>
          {hideable.length ? (
            hideable.map((column) => (
              <DropdownMenu.CheckboxItem
                key={column.key}
                checked={visible[column.key] !== false}
                onCheckedChange={() => onToggleColumn(column.key)}
                onSelect={(event) => event.preventDefault()}
                className={itemClass}
              >
                <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-[3px] border border-line-strong bg-surface">
                  <DropdownMenu.ItemIndicator>
                    <Check size={12} className="text-accent" aria-hidden="true" />
                  </DropdownMenu.ItemIndicator>
                </span>
                <span className="min-w-0 flex-1 truncate">{columnLabel(column)}</span>
              </DropdownMenu.CheckboxItem>
            ))
          ) : (
            <p className="px-2 py-1.5 text-xs text-ink-3">没有可隐藏的列</p>
          )}

          <DropdownMenu.Separator className="my-1 h-px bg-line" />
          <DropdownMenu.Item
            disabled={widthsDefault}
            onSelect={() => onResetWidths()}
            className={cn(itemClass, "gap-2")}
          >
            <RotateCcw size={14} aria-hidden="true" className="text-ink-3" />
            重置列宽
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/** Port of the reference Display options panel: column visibility and the
 * column-width reset. The view switch stays outside the menu. */
function FullDisplayPanelContent<T>({
  prefs,
  columns,
  fit,
  fitUnavailableReason,
  panelId,
  anchorRef,
  onRequestClose,
}: {
  prefs: TablePreferences<T>;
  columns: readonly DataTableColumn<T>[];
  fit?: ColumnAutoFitController<string>;
  fitUnavailableReason?: string | null;
  panelId: string;
  anchorRef?: RefObject<HTMLElement | null>;
  onRequestClose: (reason: "escape" | "done" | "outside") => void;
}) {
  const [activeTab, setActiveTab] = useState<DisplayTab>("columns");
  const [guideOpen, setGuideOpen] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const baseId = useId();
  const moveButtons = useRef(new Map<string, HTMLButtonElement>());
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const active = document.activeElement;
    previousFocusRef.current =
      active instanceof HTMLElement && active !== document.body ? active : null;
  }, []);

  const tabId = (key: DisplayTab) => `${baseId}-tab-${key}`;
  const tabPanelId = (key: DisplayTab) => `${baseId}-panel-${key}`;
  const guideId = `${baseId}-guide`;
  const fitNoteId = `${baseId}-fit-note`;

  const widthSpecByKey = new Map(
    prefs.widthSpecs.map((spec) => [spec.key, spec] as const),
  );
  const optionalColumns = columns
    .filter((column) => column.hideable)
    .map((column) => column.key);
  const fixedLabels = columns
    .filter((column) => !column.hideable)
    .map((column) => columnLabel(column))
    .join("、");
  const hiddenColumns = new Set(
    columns
      .filter((column) => column.hideable && prefs.visible[column.key] === false)
      .map((column) => column.key),
  );
  const fitReason =
    fitUnavailableReason?.trim() || (!fit ? "当前表格不支持自适应列宽" : "");
  const canFit = Boolean(fit) && !fitReason;
  const fitNotice =
    fitReason ||
    (hiddenColumns.size > 0 ? "隐藏列不参与自适应，重新显示后可单独设置。" : null);

  function focusTab(key: DisplayTab) {
    window.requestAnimationFrame(() => {
      document.getElementById(tabId(key))?.focus();
    });
  }

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") nextIndex = (index + 1) % DISPLAY_TABS.length;
    else if (event.key === "ArrowLeft") {
      nextIndex = (index - 1 + DISPLAY_TABS.length) % DISPLAY_TABS.length;
    } else if (event.key === "Home") nextIndex = 0;
    else if (event.key === "End") nextIndex = DISPLAY_TABS.length - 1;
    if (nextIndex === null) return;
    event.preventDefault();
    const nextTab = DISPLAY_TABS[nextIndex];
    if (!nextTab) return;
    setActiveTab(nextTab.key);
    focusTab(nextTab.key);
  }

  function setMoveButtonRef(
    key: string,
    direction: -1 | 1,
    node: HTMLButtonElement | null,
  ) {
    const refKey = `${key}:${direction}`;
    if (node) moveButtons.current.set(refKey, node);
    else moveButtons.current.delete(refKey);
  }

  function moveColumn(key: string, direction: -1 | 1) {
    const index = prefs.columnOrder.indexOf(key);
    const targetIndex = index + direction;
    if (index < 0 || targetIndex < 0 || targetIndex >= prefs.columnOrder.length) {
      return;
    }
    const column = columns.find((item) => item.key === key);
    prefs.moveColumn(key, direction);
    const focusDirection =
      targetIndex === 0
        ? 1
        : targetIndex === prefs.columnOrder.length - 1
          ? -1
          : direction;
    window.requestAnimationFrame(() => {
      moveButtons.current.get(`${key}:${focusDirection}`)?.focus();
    });
    setAnnouncement(
      `已将“${column ? columnLabel(column) : key}”移动到第 ${targetIndex + 1} 列，共 ${columns.length} 列`,
    );
  }

  function handleFitColumn(column: DataTableColumn<T>) {
    if (!canFit || !fit || hiddenColumns.has(column.key)) return;
    const target = fit.fitColumn(column.key);
    if (target === null) {
      setAnnouncement(`未能计算“${columnLabel(column)}”列的最适合宽度`);
      return;
    }
    setAnnouncement(`已按当前页内容将“${columnLabel(column)}”列宽设为 ${target}px`);
  }

  function handleFitAll() {
    if (!canFit || !fit) return;
    const count = fit.fitVisible();
    if (count <= 0) {
      setAnnouncement("当前页没有可自适应列宽的可见列");
      return;
    }
    setAnnouncement(`已按当前页内容自适应 ${count} 个可见列`);
  }

  function restoreColumns() {
    prefs.resetColumns();
    setAnnouncement("已恢复默认显示列");
    focusTab("columns");
  }

  function restoreOrder() {
    prefs.resetOrder();
    setAnnouncement(`已恢复默认列顺序，共 ${columns.length} 列`);
    focusTab("order");
  }

  function restoreWidths() {
    prefs.resetWidths();
    setAnnouncement("已恢复默认列宽");
    focusTab("widths");
  }

  function restoreAll() {
    prefs.resetAll();
    setAnnouncement("已恢复全部默认设置");
  }

  function handleDismiss(reason: PopoverDismissReason) {
    if (reason === "escape") {
      onRequestClose("escape");
      return;
    }
    // 点击外部时让焦点自然落到被点击元素，不把焦点抢回触发按钮。
    onRequestClose("outside");
  }

  function closeAndRestoreFocus() {
    onRequestClose("done");
  }

  const resetLabel =
    activeTab === "order"
      ? "恢复默认列顺序"
      : activeTab === "widths"
        ? "恢复默认列宽"
        : "恢复默认显示列";
  const resetDisabled =
    activeTab === "order"
      ? prefs.orderIsDefault
      : activeTab === "widths"
        ? prefs.widthsAreDefault
        : prefs.columnsAreDefault;
  const resetTitle =
    activeTab === "order"
      ? "仅恢复默认列顺序，不改变显示列与列宽"
      : activeTab === "widths"
        ? "仅恢复默认列宽，不改变显示列与列顺序"
        : "仅恢复默认显示列，不改变列顺序与列宽";

  return (
    <AnchoredPopover
      id={panelId}
      className="display-panel flex flex-col overflow-visible p-3.5"
      label="显示选项"
      anchorRef={anchorRef}
      fallbackAnchorRef={previousFocusRef}
      maxWidth={360}
      onDismiss={handleDismiss}
    >
      <span className="sr-only" role="status" aria-live="polite">
        {announcement}
      </span>
      <div className="flex flex-none items-center justify-between gap-2.5 mb-2">
        <div className="text-sm font-semibold text-ink">显示选项</div>
        <button
          type="button"
          className={cn(
            "inline-flex h-7 w-7 items-center justify-center rounded-control border border-transparent bg-transparent text-ink-3 transition-colors hover:border-line hover:bg-surface-muted hover:text-ink",
            guideOpen && "border-info/30 bg-info-soft text-info",
          )}
          aria-expanded={guideOpen}
          aria-controls={guideId}
          aria-label={guideOpen ? "收起操作说明" : "展开操作说明"}
          title={guideOpen ? "收起操作说明" : "操作说明"}
          onClick={() => setGuideOpen((open) => !open)}
        >
          <Info size={15} aria-hidden="true" />
        </button>
      </div>

      <div
        className="flex flex-none items-center gap-0.5 mb-2 rounded-control border border-line-strong bg-surface p-0.5"
        role="tablist"
        aria-label="显示选项分区"
      >
        {DISPLAY_TABS.map((tab, index) => (
          <button
            key={tab.key}
            id={tabId(tab.key)}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.key}
            aria-controls={tabPanelId(tab.key)}
            tabIndex={activeTab === tab.key ? 0 : -1}
            className={cn(
              "h-7 flex-1 rounded-[3px] px-2 text-xs font-medium transition-colors",
              activeTab === tab.key
                ? "bg-accent-soft text-accent"
                : "text-ink-3 hover:bg-surface-muted hover:text-ink",
            )}
            onClick={() => setActiveTab(tab.key)}
            onKeyDown={(event) => handleTabKeyDown(event, index)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <div
        id={guideId}
        className="flex-none mb-2 rounded-control border border-info/25 bg-info-soft px-2.5 py-2"
        role="note"
        aria-label="操作说明"
        hidden={!guideOpen}
      >
        {activeTab === "columns" ? (
          <ul className="grid list-disc gap-1 pl-4 text-xs leading-5 text-ink-2">
            <li>
              <span className="font-semibold text-ink">显示列：</span>
              勾选可选列即时生效；固定列不可隐藏。
            </li>
            <li>
              <span className="font-semibold text-ink">保存与恢复：</span>
              显示列与列顺序、列宽共同保存；底栏“恢复默认显示列”只重置显隐，“恢复全部默认”会重置显示列、列顺序与列宽。
            </li>
          </ul>
        ) : activeTab === "order" ? (
          <ul className="grid list-disc gap-1 pl-4 text-xs leading-5 text-ink-2">
            <li>
              <span className="font-semibold text-ink">拖动表头：</span>
              鼠标拖动表头整格排序；触屏或键盘使用每行右侧的上移/下移箭头。
            </li>
            <li>
              <span className="font-semibold text-ink">固定与隐藏：</span>
              选择列、操作列与填充列不参与排序；隐藏列保留在列表中，重新显示后保持相对位置。
            </li>
            <li>
              <span className="font-semibold text-ink">恢复范围：</span>
              底栏“恢复默认列顺序”只重置顺序；“恢复全部默认”会同时重置显示列、列顺序与列宽。
            </li>
          </ul>
        ) : (
          <ul className="grid list-disc gap-1 pl-4 text-xs leading-5 text-ink-2">
            <li>
              <span className="font-semibold text-ink">鼠标与双击：</span>
              拖动表头右缘的短分隔线调整列宽；双击分隔线按表头和当前页内容自适应为最适合列宽。
            </li>
            <li>
              <span className="font-semibold text-ink">最适合：</span>
              列宽页签可逐列点击“最适合”或顶部“全部自适应”，结果夹取到该列最小/最大范围；隐藏列、卡片视图与加载中不可自适应。
            </li>
            <li>
              <span className="font-semibold text-ink">键盘：</span>
              聚焦分隔线后，方向键 ←/→ 每次 8px；Shift + ←/→ 每次 32px；Home/End
              到最小/最大；Enter 恢复默认；Esc 取消拖动。
            </li>
            <li>
              <span className="font-semibold text-ink">恢复范围：</span>
              底栏“恢复默认列宽”只重置列宽；“恢复全部默认”会同时重置显示列、列顺序与列宽。
            </li>
          </ul>
        )}
      </div>

      <div
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
        id={tabPanelId("columns")}
        role="tabpanel"
        aria-labelledby={tabId("columns")}
        hidden={activeTab !== "columns"}
      >
        <div className="flex flex-col gap-0.5">
          <div className="mt-0 mb-1 text-[10px] font-semibold tracking-[0.05em] text-ink-3 uppercase">
            可见列
          </div>
          <div className="flex min-h-8 items-center gap-2 rounded-control px-1.5 text-sm text-ink-3">
            <SlidersHorizontal size={14} aria-hidden="true" />
            <span className="min-w-0 flex-1 truncate">{fixedLabels || "—"}</span>
            <span className="text-[10px]">固定</span>
          </div>
          {optionalColumns.map((key) => {
            const column = columns.find((item) => item.key === key);
            if (!column) return null;
            return (
              <label
                key={key}
                className="flex min-h-9 cursor-pointer items-center gap-2 rounded-control px-1.5 text-sm text-ink-2 hover:bg-surface-muted"
              >
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-accent"
                  checked={prefs.visible[key] !== false}
                  onChange={(event) =>
                    prefs.setColumnVisible(key, event.target.checked)
                  }
                />
                <span className="min-w-0 flex-1 truncate">{columnLabel(column)}</span>
              </label>
            );
          })}
        </div>
      </div>

      <div
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
        id={tabPanelId("order")}
        role="tabpanel"
        aria-labelledby={tabId("order")}
        hidden={activeTab !== "order"}
      >
        <div className="flex flex-col gap-0.5">
          {prefs.columnOrder.map((key, index) => {
            const column = columns.find((item) => item.key === key);
            if (!column) return null;
            const hidden =
              Boolean(column.hideable) && prefs.visible[column.key] === false;
            return (
              <div
                key={key}
                className="grid min-h-9 grid-cols-[minmax(0,1fr)_auto] items-center gap-1.5 rounded-control px-1 hover:bg-surface-muted"
              >
                <span
                  className="truncate text-xs text-ink-2"
                  title={columnLabel(column)}
                >
                  {columnLabel(column)}
                  {hidden ? "（隐藏）" : ""}
                </span>
                <span className="inline-flex gap-px">
                  <button
                    ref={(node) => setMoveButtonRef(key, -1, node)}
                    type="button"
                    className="inline-flex h-7 w-7 items-center justify-center rounded-control border-0 bg-transparent text-ink-3 hover:bg-surface-sunken hover:text-ink disabled:opacity-30"
                    aria-label={`上移${columnLabel(column)}`}
                    title={`上移${columnLabel(column)}`}
                    disabled={index === 0}
                    onClick={() => moveColumn(key, -1)}
                  >
                    <ChevronUp size={13} aria-hidden="true" />
                  </button>
                  <button
                    ref={(node) => setMoveButtonRef(key, 1, node)}
                    type="button"
                    className="inline-flex h-7 w-7 items-center justify-center rounded-control border-0 bg-transparent text-ink-3 hover:bg-surface-sunken hover:text-ink disabled:opacity-30"
                    aria-label={`下移${columnLabel(column)}`}
                    title={`下移${columnLabel(column)}`}
                    disabled={index === prefs.columnOrder.length - 1}
                    onClick={() => moveColumn(key, 1)}
                  >
                    <ChevronDown size={13} aria-hidden="true" />
                  </button>
                </span>
              </div>
            );
          })}
        </div>
      </div>

      <div
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
        id={tabPanelId("widths")}
        role="tabpanel"
        aria-labelledby={tabId("widths")}
        hidden={activeTab !== "widths"}
      >
        <div className="mb-1 flex items-center justify-between gap-2 px-1.5">
          <div className="text-[10px] font-semibold tracking-[0.05em] text-ink-3 uppercase">
            列宽调整
          </div>
          <button
            type="button"
            className="inline-flex h-7 items-center gap-1 rounded-control border border-line bg-surface px-2 text-xs font-medium text-ink transition-colors hover:border-accent hover:bg-accent-soft hover:text-accent disabled:cursor-not-allowed disabled:opacity-45"
            disabled={!canFit}
            aria-describedby={fitNotice ? fitNoteId : undefined}
            title={fitReason || "按表头和当前页可见内容自适应所有可见列"}
            onClick={handleFitAll}
            data-display-fit-all=""
          >
            <Maximize2 size={12} aria-hidden="true" /> 全部自适应
          </button>
        </div>
        {fitNotice ? (
          <p
            id={fitNoteId}
            role="note"
            className="mx-1.5 mb-1.5 text-[10px] leading-4 text-ink-2"
          >
            {fitNotice}
          </p>
        ) : null}
        <div className="flex flex-col gap-0.5">
          {columns.map((column) => {
            const hidden = hiddenColumns.has(column.key);
            const widthSpec = widthSpecByKey.get(column.key);
            const width =
              prefs.widths[column.key] ??
              (typeof column.width === "number" ? column.width : 160);
            const min = widthSpec
              ? widthSpec.minWidth
              : (column.minWidth ?? Math.min(width, DEFAULT_COLUMN_MIN_WIDTH));
            const max = widthSpec
              ? widthSpec.maxWidth
              : (column.maxWidth ?? Math.max(width, DEFAULT_COLUMN_MAX_WIDTH));
            const disabledReason =
              fitReason ||
              (hidden
                ? "隐藏列不参与自适应"
                : !fit
                  ? "当前表格不支持自适应列宽"
                  : !widthSpec?.resizable
                    ? "固定列不参与自适应"
                    : null);
            const label = columnLabel(column);
            return (
              <div
                key={column.key}
                className="grid min-h-9 grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-1.5 rounded-control px-1.5 hover:bg-surface-muted"
                data-display-width-key={column.key}
              >
                <span className="truncate text-xs text-ink" title={label}>
                  {label}
                  {hidden ? (
                    <span className="text-[10px] text-ink-3">（隐藏）</span>
                  ) : null}
                </span>
                <span className="inline-flex items-baseline gap-1.5 text-xs tabular text-ink">
                  {Math.round(width)}px
                  <span className="text-[10px] text-ink-3">
                    {min}–{max}px
                  </span>
                </span>
                <button
                  type="button"
                  className="inline-flex h-7 items-center gap-1 rounded-control border border-line bg-surface px-1.5 text-xs text-ink transition-colors hover:border-accent hover:bg-accent-soft hover:text-accent disabled:cursor-not-allowed disabled:opacity-45"
                  disabled={Boolean(disabledReason)}
                  aria-label={
                    hidden
                      ? `最适合${label}列宽（隐藏列不可用）`
                      : disabledReason
                        ? `最适合${label}列宽（不可用）`
                        : `最适合${label}列宽`
                  }
                  aria-describedby={disabledReason && fitNotice ? fitNoteId : undefined}
                  title={disabledReason || `按当前页内容将${label}设为最适合列宽`}
                  onClick={() => handleFitColumn(column)}
                  data-display-fit-column={column.key}
                >
                  <Maximize2 size={12} aria-hidden="true" /> 最适合
                </button>
              </div>
            );
          })}
        </div>
      </div>

      <div className="mt-3 flex flex-none flex-wrap items-center gap-2 border-t border-line pt-3">
        <Button
          className="h-7 gap-1 px-2 text-xs"
          variant="ghost"
          size="sm"
          disabled={resetDisabled}
          title={resetTitle}
          onClick={
            activeTab === "order"
              ? restoreOrder
              : activeTab === "widths"
                ? restoreWidths
                : restoreColumns
          }
        >
          <RotateCcw size={13} aria-hidden="true" /> {resetLabel}
        </Button>
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          <Button
            className="h-7 gap-1 px-2 text-xs"
            variant="ghost"
            size="sm"
            disabled={prefs.allAreDefault}
            title="恢复显示列、列顺序与列宽的默认设置"
            onClick={restoreAll}
          >
            <RefreshCw size={13} aria-hidden="true" /> 恢复全部默认
          </Button>
          <Button
            className="h-7 gap-1 px-2 text-xs"
            variant="secondary"
            size="sm"
            onClick={closeAndRestoreFocus}
          >
            <Check size={14} aria-hidden="true" /> 完成
          </Button>
        </div>
      </div>
    </AnchoredPopover>
  );
}

function FullDisplayOptions<T>({
  prefs,
  columns = prefs.allColumns,
  fit,
  fitUnavailableReason,
  open,
  onOpenChange,
  showTrigger = true,
  anchorRef,
  triggerClassName,
  triggerLabel = "显示选项",
}: FullTableDisplayOptionsProps<T>) {
  const [internalOpen, setInternalOpen] = useState(false);
  const actualOpen = open ?? internalOpen;
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const panelId = useId();

  useEffect(() => {
    if (!actualOpen) return;
    const active = document.activeElement;
    previousFocusRef.current =
      active instanceof HTMLElement && active !== document.body ? active : null;
  }, [actualOpen]);

  function setOpen(next: boolean) {
    if (open === undefined) setInternalOpen(next);
    onOpenChange?.(next);
  }

  function handleRequestClose(reason: "escape" | "done" | "outside") {
    const target = anchorRef?.current ?? triggerRef.current ?? previousFocusRef.current;
    setOpen(false);
    if (reason !== "outside") {
      window.requestAnimationFrame(() => {
        if (target?.isConnected) target.focus({ preventScroll: true });
      });
    }
  }

  return (
    <>
      {showTrigger ? (
        <button
          ref={triggerRef}
          type="button"
          className={cn(
            "inline-flex h-10 items-center justify-center gap-1.5 whitespace-nowrap rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted lg:h-8",
            triggerClassName,
          )}
          aria-label={triggerLabel}
          aria-haspopup="dialog"
          aria-expanded={actualOpen}
          aria-controls={actualOpen ? panelId : undefined}
          title={triggerLabel}
          onClick={() => setOpen(!actualOpen)}
        >
          <SlidersHorizontal size={14} aria-hidden="true" />
          {triggerLabel}
        </button>
      ) : null}
      {actualOpen ? (
        <FullDisplayPanelContent
          prefs={prefs}
          columns={columns}
          fit={fit}
          fitUnavailableReason={fitUnavailableReason}
          panelId={panelId}
          anchorRef={anchorRef ?? triggerRef}
          onRequestClose={handleRequestClose}
        />
      ) : null}
    </>
  );
}

/**
 * Display options panel: legacy single-level menu stays for unmigrated pages;
 * `mode="full"` renders the three-tab anchored display panel.
 */
export function TableDisplayOptions<T>(props: TableDisplayOptionsProps<T>) {
  if (props.mode === "full") {
    return <FullDisplayOptions {...props} />;
  }
  return <LegacyDisplayOptions {...props} />;
}
