export const probeErrorLabels: Record<string, string> = {
  MODEL_UNAVAILABLE: "模型不可用，请检查套餐权限和模型 ID",
  INVALID_KEY: "API key 无效或没有调用权限",
  QUOTA_EXHAUSTED: "套餐额度或 credits 已耗尽",
  FORBIDDEN: "供应商拒绝访问",
  RATE_LIMITED: "触发限流，请稍后重试",
  INVALID_REQUEST: "请求参数不被该模型支持",
  TIMEOUT: "请求超时",
  CONNECTION_ERROR: "连接失败或超时",
  NO_OUTPUT: "未收到有效输出",
  PROVIDER_ERROR: "供应商返回错误",
  VARIANT_NOT_APPLIED: "档位参数未被供应商接受，已回退默认档位",
};

export function probeCodeLabel(code: string | null | undefined): string {
  if (!code) return "";
  return probeErrorLabels[code] ?? code;
}

export function modelRef(id: string, variant: string): string {
  return variant ? `${id}#${variant}` : id;
}
