import { useCallback, useState } from "react";
import { useMediaQuery } from "../../lib/useMediaQuery";
import {
  readStoredListViewMode,
  resolveListViewMode,
  VIEW_MODE_BREAKPOINT,
  writeStoredListViewMode,
  type ListViewMode,
} from "./viewMode";

export interface UseViewModeResult {
  viewMode: ListViewMode;
  setViewMode: (mode: ListViewMode) => void;
  isNarrow: boolean;
  hasExplicitPreference: boolean;
}

/**
 * 断点默认 + 手动持久化：未选择时跟随视口；用户点击后写入本地存储并覆盖后续断点变化。
 * 存储不可用或值非法时回退断点默认，写入失败保留本次会话内存态。
 */
export function useViewMode(
  storageKey: string,
  breakpoint: number = VIEW_MODE_BREAKPOINT,
): UseViewModeResult {
  const isNarrow = useMediaQuery(`(max-width: ${breakpoint}px)`);
  const [storedPreference, setStoredPreference] = useState<ListViewMode | null>(() =>
    readStoredListViewMode(storageKey),
  );
  const viewMode = resolveListViewMode(storedPreference, isNarrow);
  const setViewMode = useCallback(
    (mode: ListViewMode) => {
      setStoredPreference(mode);
      writeStoredListViewMode(storageKey, mode);
    },
    [storageKey],
  );
  return {
    viewMode,
    setViewMode,
    isNarrow,
    hasExplicitPreference: storedPreference !== null,
  };
}
