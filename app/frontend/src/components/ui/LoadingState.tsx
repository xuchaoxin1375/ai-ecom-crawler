import { Loader2 } from "lucide-react";

import { cn } from "../../lib/cn";

interface LoadingStateProps {
  label: string;
  description?: string;
  className?: string;
}

/**
 * Visible loading feedback for waits that are long enough to feel like a
 * blank page. Use it instead of an unlabeled skeleton when the user needs to
 * know what is happening.
 */
export function LoadingState({ label, description, className }: LoadingStateProps) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      className={cn(
        "flex items-start gap-3 rounded-panel border border-line bg-surface px-4 py-4 text-sm",
        className,
      )}
    >
      <Loader2
        size={18}
        className="mt-0.5 shrink-0 animate-spin text-accent"
        aria-hidden="true"
      />
      <div className="min-w-0">
        <p className="font-medium text-ink">{label}</p>
        {description ? (
          <p className="mt-0.5 text-xs leading-5 text-ink-3">{description}</p>
        ) : null}
      </div>
    </div>
  );
}
