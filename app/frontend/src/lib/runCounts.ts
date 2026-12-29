export type RunCountsLike = Record<string, number | undefined> | null | undefined;

export interface ManualRunStats {
  records: number;
  pages: number;
  matched: number;
  duplicates: number;
  conflicts: number;
  failed: number;
  excluded: number;
  pending: number;
  inFlight: number;
}

function amount(value: unknown): number {
  const number = Number(value ?? 0);
  return Number.isFinite(number) && number > 0 ? number : 0;
}

export function isManualRunType(taskType?: string | null): boolean {
  return taskType === "manual";
}

/**
 * Normalize the manual-run counter contract. Manual runs commit generic
 * records per page and never populate product counters such as
 * `valid_products` or `processed_products`.
 */
export function manualRunStats(counts?: RunCountsLike): ManualRunStats {
  const value = counts ?? {};
  return {
    records: amount(value.records),
    pages: amount(value.pages),
    matched: amount(value.matched),
    duplicates: amount(value.duplicates),
    conflicts: amount(value.conflicts),
    failed: amount(value.failed),
    excluded: amount(value.excluded),
    pending: amount(value.pending),
    inFlight: amount(value.in_flight),
  };
}
