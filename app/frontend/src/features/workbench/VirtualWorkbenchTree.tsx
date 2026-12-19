import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type RefObject,
} from "react";
import { defaultRangeExtractor, useVirtualizer } from "@tanstack/react-virtual";
import type { WorkbenchNode } from "../../lib/api";

export function VirtualWorkbenchTree({
  rows,
  scrollRef,
  enabled,
  compact,
  draggedNodeId,
  renderRow,
}: {
  rows: Array<{ node: WorkbenchNode; depth: number }>;
  scrollRef: RefObject<HTMLDivElement | null>;
  enabled: boolean;
  compact: boolean;
  draggedNodeId: string | null;
  renderRow: (
    node: WorkbenchNode,
    depth: number,
    onNavigate: (event: ReactKeyboardEvent<HTMLButtonElement>) => void,
  ) => ReactNode;
}) {
  const [focusedNodeId, setFocusedNodeId] = useState<string | null>(null);
  const [focusTarget, setFocusTarget] = useState<string | null>(null);
  const rowIndices = useMemo(
    () => new Map(rows.map(({ node }, index) => [node.node_id, index])),
    [rows],
  );
  const rowKey = useCallback((index: number) => rows[index].node.node_id, [rows]);
  // TanStack Virtual owns the scroll subscription for this subtree.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: rows.length,
    enabled,
    getScrollElement: () => scrollRef.current,
    getItemKey: rowKey,
    estimateSize: (index) =>
      rows[index].node.node_type === "group" ? (compact ? 25 : 29) : compact ? 27 : 47,
    overscan: 8,
    rangeExtractor: (range) => {
      const indices = new Set(defaultRangeExtractor(range));
      for (const id of [draggedNodeId, focusedNodeId, focusTarget]) {
        const index = id === null ? undefined : rowIndices.get(id);
        if (index !== undefined) indices.add(index);
      }
      return [...indices].sort((left, right) => left - right);
    },
  });
  useEffect(() => {
    if (!focusTarget) return;
    const row = scrollRef.current?.querySelector(
      `[data-tree-node-id="${CSS.escape(focusTarget)}"] [data-tree-select]`,
    );
    if (row instanceof HTMLElement) row.focus();
    setFocusTarget(null);
  }, [focusTarget, scrollRef]);

  function navigate(event: ReactKeyboardEvent, index: number) {
    const destinations: Record<string, number | undefined> = {
      ArrowUp: index - 1,
      ArrowDown: index + 1,
      Home: 0,
      End: rows.length - 1,
    };
    const destination = destinations[event.key];
    if (destination === undefined) return;
    event.preventDefault();
    const target = rows[destination];
    if (target) setFocusTarget(target.node.node_id);
  }

  return (
    <div className="relative" style={{ height: virtualizer.getTotalSize() }}>
      {virtualizer.getVirtualItems().map(({ index, key, start }) => {
        const { node, depth } = rows[index];
        return (
          <div
            key={key}
            data-index={index}
            ref={virtualizer.measureElement}
            className="absolute left-0 top-0 w-full"
            style={{ transform: `translateY(${start}px)` }}
            onFocusCapture={() => setFocusedNodeId(node.node_id)}
            onBlurCapture={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget))
                setFocusedNodeId(null);
            }}
          >
            {renderRow(node, depth, (event) => navigate(event, index))}
          </div>
        );
      })}
    </div>
  );
}
