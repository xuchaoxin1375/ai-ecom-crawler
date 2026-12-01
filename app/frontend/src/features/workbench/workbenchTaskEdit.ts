import type { WorkbenchDefinition, WorkbenchNodeBuild } from "../../lib/api";

export const ACTIVE_BUILD_STATES = new Set([
  "QUEUED",
  "CREATED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
  "VALIDATING",
]);

/**
 * URL edits are only safe before a rule is written. The tree payload carries
 * a server-computed reason because the latest build alone may miss an older
 * successful candidate; detail pages fall back to the build they already have.
 */
export function taskUrlLockReason(
  definition: WorkbenchDefinition | null | undefined,
  build: WorkbenchNodeBuild | null | undefined,
  urlLockReason?: string | null,
): string {
  if (!definition) return "任务缺少配置，暂时不能修改 URL。";
  if (urlLockReason) return urlLockReason;
  if (definition.rule_version) {
    return "任务已生成规则，URL 已锁定；如需换站点请新建任务。";
  }
  if (build && ACTIVE_BUILD_STATES.has(build.state)) {
    return "构建进行中，结束后可修改 URL。";
  }
  if (build && build.state === "FINISHED" && build.outcome === "succeeded") {
    return "已生成候选规则，URL 已锁定；如需换站点请新建任务。";
  }
  return "";
}
