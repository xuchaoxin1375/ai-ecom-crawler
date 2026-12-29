import type { TaskSummary } from "../../lib/api";

/**
 * Whether the run's result data is no longer available for preview.
 *
 * Product runs can still preview from products.jsonl when only the CSV is
 * cleared, so both the result CSV and the product stream must be gone.
 * Discovery runs list items from task_items, which process.products removes.
 */
export function taskResultsUnavailable(task: TaskSummary): boolean {
  const cleanup = task.cleanup;
  const components = cleanup?.cleared_components ?? {};
  const hasComponentDetail = Object.keys(components).length > 0;
  const csvCleared =
    Boolean(components["results.csv"]) ||
    (!hasComponentDetail && Boolean(cleanup?.results_cleared_at));
  const productsStreamCleared =
    Boolean(components["process.products"]) ||
    (!hasComponentDetail && Boolean(cleanup?.details_cleared_at));
  if (task.task_type === "manual") {
    return (
      csvCleared ||
      Boolean(components["results.records"]) ||
      (!hasComponentDetail && Boolean(cleanup?.results_cleared_at))
    );
  }
  return task.task_type === "discovery"
    ? productsStreamCleared
    : csvCleared && productsStreamCleared;
}
