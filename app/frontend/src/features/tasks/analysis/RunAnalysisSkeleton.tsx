import { Loader2 } from "lucide-react";

/**
 * First-load placeholder for run analysis. Used by both the lazy-chunk
 * Suspense fallback and the panel's pending state so the layout does not
 * jump between two different skeletons before data arrives.
 */
export function RunAnalysisSkeleton() {
  return (
    <div className="space-y-5" aria-busy="true">
      <p role="status" className="flex items-center gap-2 text-xs text-ink-3">
        <Loader2 size={14} className="animate-spin text-accent" aria-hidden="true" />
        正在读取运行分析…
      </p>
      <div className="space-y-5" aria-hidden="true">
        <div className="h-[150px] animate-pulse rounded-panel border border-line bg-surface" />
        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          {[0, 1, 2, 3].map((item) => (
            <div
              key={item}
              className="h-24 animate-pulse rounded-panel border border-line bg-surface"
            />
          ))}
        </div>
        <div className="h-[360px] animate-pulse rounded-panel border border-line bg-surface" />
      </div>
    </div>
  );
}
