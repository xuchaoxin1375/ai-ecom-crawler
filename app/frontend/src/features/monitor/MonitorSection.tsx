import type { ReactNode } from "react";

export function MonitorSection({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-panel border border-line bg-surface">
      <header className="flex flex-wrap items-start gap-3 border-b border-line px-4 py-4 sm:px-6">
        <div className="min-w-0 flex-1">
          <h2 className="text-[17px] leading-6 font-semibold text-ink">{title}</h2>
          {description ? (
            <p className="mt-1 text-sm leading-6 text-ink-2">{description}</p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>
        ) : null}
      </header>
      {children}
    </section>
  );
}
