import { ArrowDown } from "lucide-react";

export function TimelineJumpButton({
  visible,
  onClick,
}: {
  visible: boolean;
  onClick: () => void;
}) {
  if (!visible) return null;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="跳到时间线底部"
      title="跳到时间线底部"
      className="absolute right-3 bottom-3 z-20 inline-flex h-10 items-center justify-center gap-1.5 rounded-full border border-line bg-surface/95 px-3 text-xs font-medium text-ink shadow-lg backdrop-blur transition hover:bg-surface-muted focus-visible:ring-2 focus-visible:ring-focus/40 focus-visible:outline-none sm:right-4 sm:bottom-4"
    >
      <ArrowDown size={16} aria-hidden="true" />
      <span className="hidden sm:inline">回到底部</span>
    </button>
  );
}
