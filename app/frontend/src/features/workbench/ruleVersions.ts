import type { WorkbenchTaskRuleRecord } from "../../lib/api";

export function versionStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    active: "当前",
    candidate: "待确认",
    superseded: "已替换",
    rejected: "已拒绝",
    retired: "已停用",
  };
  return labels[status] ?? status;
}

export function versionStatusTone(
  status: string,
): "success" | "warning" | "neutral" | "danger" {
  if (status === "active") return "success";
  if (status === "candidate") return "warning";
  if (status === "rejected") return "danger";
  return "neutral";
}

export function validationLabel(status: string | null | undefined): string {
  if (status === "PASSED") return "验证通过";
  if (status === "INCOMPLETE") return "证据不完整";
  if (status === "FAILED") return "验证失败";
  return "未验证";
}

export function validationTone(
  status: string | null | undefined,
): "success" | "warning" | "danger" | "neutral" {
  if (status === "PASSED") return "success";
  if (status === "INCOMPLETE") return "warning";
  if (status === "FAILED") return "danger";
  return "neutral";
}

export function isManualRuleVersion(version: {
  source_build_id?: string | null;
  validation_status?: string | null;
}): boolean {
  return !version.source_build_id && !version.validation_status;
}

export function ruleValidationLabel(version: {
  source_build_id?: string | null;
  validation_status?: string | null;
}): string {
  if (isManualRuleVersion(version)) return "试跑证据";
  return validationLabel(version.validation_status);
}

export function ruleValidationTone(version: {
  source_build_id?: string | null;
  validation_status?: string | null;
}): "success" | "warning" | "danger" | "neutral" | "info" {
  if (isManualRuleVersion(version)) return "info";
  return validationTone(version.validation_status);
}

export function switchBlockedReason(
  version: WorkbenchTaskRuleRecord,
  currentVersion: string | null,
): string | null {
  if (version.is_current) return "已是当前规则";
  if (version.status === "candidate") return "待确认的规则更新在上方处理";
  if (version.status === "rejected") return "验证未通过，不能设为当前";
  if (version.status === "retired") return "已停用，不能设为当前";
  if (version.status !== "active" && version.status !== "superseded") {
    return "该版本状态不可切换";
  }
  if (version.rule_version === currentVersion) return "已是当前规则";
  return null;
}

export function runBlockedReason(
  version: WorkbenchTaskRuleRecord,
  currentVersion: string | null,
): string | null {
  if (version.status === "candidate") return "待确认的规则更新需要先设为当前";
  if (version.status === "rejected") return "验证未通过，不能用于运行";
  if (version.status === "retired") return "已停用，不能用于运行";
  if (version.status !== "active" && version.status !== "superseded") {
    return "该版本状态不能用于运行";
  }
  if (version.is_current || version.rule_version === currentVersion) {
    return "当前版本请直接用页头的启动按钮";
  }
  return null;
}
