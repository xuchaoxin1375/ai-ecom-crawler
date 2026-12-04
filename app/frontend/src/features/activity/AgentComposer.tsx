import { useEffect, useRef, useState, type PointerEvent } from "react";
import { CircleAlert, Send, Square } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { Textarea } from "../../components/ui/Input";
import { cn } from "../../lib/cn";

export interface AgentComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  busy?: boolean;
  disabled?: boolean;
  disabledReason?: string;
  placeholder?: string;
  hint?: string;
  maxLength?: number;
  allowEmpty?: boolean;
  sendLabel?: string;
  onStop?: () => void;
  stopBusy?: boolean;
  stopLabel?: string;
  stopReason?: string;
}

export function AgentComposerForm({
  value,
  onChange,
  onSend,
  busy = false,
  disabled = false,
  disabledReason,
  placeholder,
  hint,
  maxLength = 4000,
  allowEmpty = false,
  sendLabel = "发送并继续",
  onStop,
  stopBusy = false,
  stopLabel = "停止本轮",
  stopReason,
}: AgentComposerProps) {
  const canSend = !disabled && !busy && (allowEmpty || Boolean(value.trim()));
  const locked = disabled || busy;
  const noticeRef = useRef<HTMLParagraphElement | null>(null);
  const deniedTimer = useRef<number | null>(null);
  const [denied, setDenied] = useState(false);

  useEffect(
    () => () => {
      if (deniedTimer.current !== null) {
        window.clearTimeout(deniedTimer.current);
      }
    },
    [],
  );

  function rejectInput(event: PointerEvent<HTMLDivElement>) {
    if (!locked) return;
    event.preventDefault();
    event.stopPropagation();
    setDenied(true);
    noticeRef.current?.focus({ preventScroll: true });
    if (deniedTimer.current !== null) {
      window.clearTimeout(deniedTimer.current);
    }
    deniedTimer.current = window.setTimeout(() => setDenied(false), 620);
  }

  return (
    <form
      className="border-t border-line bg-surface-muted/45 px-4 py-3 sm:px-5"
      onSubmit={(event) => {
        event.preventDefault();
        if (canSend) onSend();
      }}
    >
      {disabled && disabledReason ? (
        <p
          ref={noticeRef}
          tabIndex={-1}
          className={cn(
            "mb-2 flex items-start gap-2 rounded-control border px-3 py-2 text-xs leading-5 transition-colors focus-visible:outline-none",
            disabled || denied
              ? "border-danger/30 bg-danger-soft text-danger"
              : "border-warning/25 bg-warning-soft text-warning",
          )}
          role="status"
          aria-live="polite"
        >
          <CircleAlert size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>
            <span className="font-semibold">当前不能输入：</span>
            {disabledReason}
          </span>
        </p>
      ) : null}
      <label
        className="mb-1 block text-xs font-medium text-ink-3"
        htmlFor="build-conversation-input"
      >
        给 Agent 的补充指令
      </label>
      <div
        data-testid="agent-composer-input-shell"
        data-denied={denied ? "true" : undefined}
        className={cn(
          "relative rounded-control",
          locked && "cursor-not-allowed",
          disabled && "composer-locked",
          denied && "composer-denied",
        )}
        onPointerDown={rejectInput}
      >
        {locked ? (
          <div
            className="absolute inset-0 z-10 cursor-not-allowed rounded-control"
            onPointerDown={rejectInput}
            aria-hidden="true"
          />
        ) : null}
        <Textarea
          id="build-conversation-input"
          rows={3}
          maxLength={maxLength}
          value={value}
          placeholder={placeholder}
          disabled={locked}
          tabIndex={locked ? -1 : undefined}
          aria-disabled={locked || undefined}
          className={
            locked ? "cursor-not-allowed bg-surface-muted text-ink-3" : undefined
          }
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
              event.preventDefault();
              if (canSend) onSend();
            }
          }}
        />
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 max-w-2xl text-[11px] leading-5 text-ink-3">
          {hint ?? "发送会继续调用模型并产生费用；Ctrl/⌘ + Enter 发送。"}
        </p>
        <div className="flex items-center gap-2">
          <span className="font-mono text-[11px] text-ink-3">
            {value.length}/{maxLength}
          </span>
          {onStop ? (
            <Button
              size="sm"
              type="button"
              variant="secondary"
              onClick={onStop}
              disabled={stopBusy}
              title={stopReason}
            >
              <Square size={12} aria-hidden="true" />
              {stopBusy ? "停止中…" : stopLabel}
            </Button>
          ) : null}
          <Button size="sm" type="submit" variant="primary" disabled={!canSend}>
            <Send size={13} aria-hidden="true" />
            {busy ? "发送中…" : sendLabel}
          </Button>
        </div>
      </div>
    </form>
  );
}
