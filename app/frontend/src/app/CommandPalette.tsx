import * as Dialog from "@radix-ui/react-dialog";
import { Search } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { cn } from "../lib/cn";
import { filterCommands, type AppCommand, type CommandGroup } from "./commands";

const GROUP_ORDER: CommandGroup[] = ["页面", "操作"];
const GROUP_IDS: Record<CommandGroup, string> = {
  页面: "pages",
  操作: "actions",
};

interface CommandPaletteProps {
  open: boolean;
  commands: AppCommand[];
  onOpenChange: (open: boolean) => void;
  onReturnFocus?: () => void;
}

export function CommandPalette({
  open,
  commands,
  onOpenChange,
  onReturnFocus,
}: CommandPaletteProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const baseId = useId();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  const filtered = useMemo(() => filterCommands(commands, query), [commands, query]);
  const safeIndex = filtered.length ? Math.min(activeIndex, filtered.length - 1) : -1;
  const active = safeIndex >= 0 ? filtered[safeIndex] : null;
  const activeId = active ? `${baseId}-option-${active.id}` : undefined;
  const listId = `${baseId}-list`;

  const groups = useMemo(
    () =>
      GROUP_ORDER.map((group) => ({
        group,
        items: filtered.filter((command) => command.group === group),
      })).filter((entry) => entry.items.length > 0),
    [filtered],
  );

  useEffect(() => {
    if (!open || !activeId) return;
    document.getElementById(activeId)?.scrollIntoView?.({ block: "nearest" });
  }, [activeId, open]);

  function changeQuery(value: string) {
    setQuery(value);
    setActiveIndex(0);
  }

  function execute(command: AppCommand) {
    onOpenChange(false);
    command.run();
  }

  function handleInputKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;
    if (!filtered.length) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((current) => (current + 1) % filtered.length);
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((current) => (current - 1 + filtered.length) % filtered.length);
      return;
    }
    if (event.key === "Home") {
      event.preventDefault();
      setActiveIndex(0);
      return;
    }
    if (event.key === "End") {
      event.preventDefault();
      setActiveIndex(filtered.length - 1);
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (active) execute(active);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-[70] bg-ink/35" />
        <Dialog.Content
          id="command-palette"
          className="animate-dialog-in fixed left-1/2 top-[72px] z-[70] flex max-h-[calc(100dvh-88px)] w-[calc(100vw-16px)] -translate-x-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay sm:top-[12vh] sm:max-h-[min(680px,calc(100dvh-96px))] sm:w-[min(680px,calc(100vw-24px))]"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            inputRef.current?.focus();
          }}
          onCloseAutoFocus={(event) => {
            if (!onReturnFocus) return;
            event.preventDefault();
            const active = document.activeElement;
            const paletteOpen = document
              .getElementById("command-palette")
              ?.contains(active);
            if (active && active !== document.body && !paletteOpen) return;
            onReturnFocus();
          }}
        >
          <Dialog.Title className="sr-only">命令面板</Dialog.Title>
          <Dialog.Description className="sr-only">
            搜索页面或操作，使用上下方向键选择，回车执行，Esc 关闭。
          </Dialog.Description>

          <div className="flex h-12 shrink-0 items-center gap-2.5 border-b border-line px-3.5 transition-colors focus-within:border-accent focus-within:bg-surface-muted">
            <Search size={16} className="shrink-0 text-ink-3" aria-hidden="true" />
            <input
              ref={inputRef}
              role="combobox"
              aria-expanded={filtered.length > 0}
              aria-controls={filtered.length ? listId : undefined}
              aria-activedescendant={activeId}
              aria-autocomplete="list"
              aria-label="搜索命令"
              autoComplete="off"
              spellCheck={false}
              placeholder="搜索页面或运行命令…"
              value={query}
              onChange={(event) => changeQuery(event.target.value)}
              onKeyDown={handleInputKeyDown}
              className="h-full min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-ink-3 focus-visible:outline-none"
            />
            <kbd className="shrink-0 rounded border border-line bg-surface-muted px-1.5 py-0.5 font-mono text-[10px] text-ink-3">
              Esc
            </kbd>
          </div>

          {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions */}
          <div
            className="min-h-0 flex-1 overflow-y-auto p-1.5"
            onMouseDown={(event) => event.preventDefault()}
          >
            {filtered.length ? (
              <div id={listId} role="listbox" aria-label="命令">
                {groups.map((entry) => (
                  <div
                    key={entry.group}
                    role="group"
                    aria-labelledby={`${baseId}-group-${GROUP_IDS[entry.group]}`}
                  >
                    <div
                      id={`${baseId}-group-${GROUP_IDS[entry.group]}`}
                      className="px-2.5 pt-2 pb-1 text-[10px] font-semibold tracking-[0.08em] text-ink-3 uppercase"
                    >
                      {entry.group}
                    </div>
                    {entry.items.map((command) => {
                      const index = filtered.indexOf(command);
                      const isActive = command.id === active?.id;
                      // Options are reached through the combobox's
                      // aria-activedescendant, not individual Tab stops.
                      return (
                        // eslint-disable-next-line jsx-a11y/click-events-have-key-events
                        <div
                          key={command.id}
                          id={`${baseId}-option-${command.id}`}
                          role="option"
                          aria-selected={isActive}
                          tabIndex={-1}
                          className={cn(
                            "flex min-h-9 cursor-pointer items-center gap-2.5 rounded-control px-3 py-1.5 text-ink-2 transition-colors",
                            isActive && "bg-accent-soft text-ink",
                          )}
                          onMouseMove={() => setActiveIndex(index)}
                          onClick={() => execute(command)}
                        >
                          <span
                            className={cn(
                              "min-w-0 flex-1 truncate text-sm",
                              command.tone === "danger" && "text-danger",
                            )}
                          >
                            {command.label}
                          </span>
                          {isActive ? (
                            <span
                              className="shrink-0 text-[10px] text-ink-3"
                              aria-hidden="true"
                            >
                              Enter
                            </span>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            ) : (
              <div className="px-3 py-10 text-center" role="status">
                <p className="text-sm font-medium text-ink">没有匹配的命令</p>
                <p className="mt-1 text-xs leading-5 text-ink-3">
                  试试“任务”“构建”“设置”或 workbench。
                </p>
              </div>
            )}
          </div>

          <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-line bg-surface-muted px-3.5 py-2 text-[10.5px] text-ink-3">
            <span className="tabular">{filtered.length} 个命令</span>
            <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
              <span>↑↓ 选择</span>
              <span>Enter 执行</span>
              <span>Esc 关闭</span>
            </span>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
