import { useCallback, useState } from "react";
import {
  type CardDisplayMode,
  readStoredCardDisplayMode,
  writeStoredCardDisplayMode,
} from "./cardDisplayMode";

export interface UseCardDisplayModeResult {
  cardDisplayMode: CardDisplayMode;
  setCardDisplayMode: (mode: CardDisplayMode) => void;
}

/**
 * 卡片显示密度：默认简洁，显式选择写入本地存储；读取失败或非法值回退简洁，
 * 写入失败仍保留本次会话内存态。
 */
export function useCardDisplayMode(storageKey: string): UseCardDisplayModeResult {
  const [cardDisplayMode, setStoredCardDisplayMode] = useState<CardDisplayMode>(() =>
    readStoredCardDisplayMode(storageKey),
  );
  const setCardDisplayMode = useCallback(
    (mode: CardDisplayMode) => {
      setStoredCardDisplayMode(mode);
      writeStoredCardDisplayMode(storageKey, mode);
    },
    [storageKey],
  );
  return { cardDisplayMode, setCardDisplayMode };
}
