import { cn } from "../../lib/cn";

export interface AgentTurnNavItem {
  id: string;
  index: number;
  label: string;
  excerpt: string;
  time: string;
}

export function AgentTurnRail({
  items,
  activeId,
  onJump,
}: {
  items: AgentTurnNavItem[];
  activeId: string | null;
  onJump: (item: AgentTurnNavItem) => void;
}) {
  if (items.length < 2) return null;

  return (
    <nav
      aria-label="轮次导航"
      className="group/turnrail relative hidden w-10 shrink-0 items-center justify-center lg:order-2 lg:flex"
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 right-full w-3 group-hover/turnrail:pointer-events-auto"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none invisible absolute right-full top-1/2 z-30 mr-3 w-64 -translate-y-1/2 opacity-0 transition-[opacity,visibility] duration-150 group-focus-within/turnrail:pointer-events-auto group-focus-within/turnrail:visible group-focus-within/turnrail:opacity-100 group-hover/turnrail:pointer-events-auto group-hover/turnrail:visible group-hover/turnrail:opacity-100"
      >
        <ol className="max-h-[min(60vh,340px)] list-none space-y-0.5 overflow-y-auto rounded-panel border border-line bg-surface p-1 shadow-overlay">
          {items.map((item) => {
            const active = item.id === activeId;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  tabIndex={-1}
                  onClick={() => onJump(item)}
                  className={cn(
                    "flex w-full items-start gap-2 rounded-control px-2 py-1.5 text-left text-xs transition-colors",
                    active
                      ? "bg-accent-soft text-ink"
                      : "text-ink-2 hover:bg-surface-muted hover:text-ink",
                  )}
                >
                  <span className="mt-0.5 shrink-0 font-mono text-[10px] text-ink-3">
                    #{item.index}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{item.label}</span>
                    {item.excerpt ? (
                      <span className="mt-0.5 block truncate text-[10px] leading-4 text-ink-3">
                        {item.excerpt}
                      </span>
                    ) : null}
                  </span>
                  <span className="mt-0.5 shrink-0 font-mono text-[10px] text-ink-3">
                    {item.time}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>

      <div className="relative flex flex-col items-end gap-2 py-2">
        <span
          aria-hidden="true"
          className="absolute top-2 bottom-2 right-[9px] w-px bg-line"
        />
        {items.map((item) => {
          const active = item.id === activeId;
          return (
            <button
              key={item.id}
              type="button"
              aria-current={active ? "location" : undefined}
              aria-label={`第 ${item.index} 轮：${item.label}${
                item.excerpt ? `，${item.excerpt}` : ""
              }${item.time ? `，${item.time}` : ""}`}
              onClick={() => onJump(item)}
              className="relative flex h-6 w-8 items-center justify-end rounded-control focus-visible:bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/40"
            >
              <span
                className={cn(
                  "block h-0.5 rounded-full transition-[width,background-color] duration-150",
                  active ? "w-5 bg-accent" : "w-3 bg-line-strong",
                )}
              />
            </button>
          );
        })}
      </div>
    </nav>
  );
}
