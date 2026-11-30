/**
 * Only the workbench index owns the full-bleed shell.
 *
 * Child routes such as `/workbench/tasks/:nodeId` are normal pages and must
 * keep the standard page container (max-width, desktop/mobile padding).
 */
export function isWorkbenchFullBleedPath(pathname: string): boolean {
  return /^\/workbench\/?$/.test(pathname);
}
