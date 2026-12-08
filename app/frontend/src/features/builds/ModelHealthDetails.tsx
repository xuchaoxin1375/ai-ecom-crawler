import type { ReactNode } from "react";
import type { BuildModelHealth } from "../../lib/api";
import { formatNumber, formatTime } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { cn } from "../../lib/cn";
import { probeCodeLabel } from "./modelHealth";

const PROTOCOL_LABELS: Record<string, string> = {
  "chat-completions": "OpenAI Chat Completions",
  responses: "OpenAI Responses",
  messages: "Anthropic Messages",
  opencode: "OpenCode 会话",
};

function protocolLabel(value: string | undefined): string {
  if (!value) return "—";
  return PROTOCOL_LABELS[value] ?? value;
}

function variantLabel(value: string | undefined): string {
  return value ? value : "供应商默认";
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-ink-3">{label}</dt>
      <dd className="mt-0.5 break-words text-xs leading-5 text-ink-2">{children}</dd>
    </div>
  );
}

export function ModelHealthDetails({
  result,
  className,
}: {
  result: BuildModelHealth;
  className?: string;
}) {
  const usage = result.usage;
  const attempts = result.attempts ?? [];
  const providerError = result.provider_error;
  const ok = result.status === "ok";

  return (
    <div
      className={cn(
        "rounded-control border border-line bg-surface-muted px-3 py-3",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Badge tone={ok ? "success" : "danger"} dot={false}>
            {ok ? "可用" : "失败"}
          </Badge>
          <span className="text-xs text-ink-2">
            {ok ? "模型返回了有效响应" : probeCodeLabel(result.code) || "模型请求失败"}
          </span>
        </div>
        <span className="text-[11px] text-ink-3">
          {formatTime(result.checked_at)} · {formatNumber(result.latency_ms)} ms
        </span>
      </div>

      {result.variant_note ? (
        <p className="mt-2 rounded-control border border-warning/30 bg-warning/5 px-2 py-1 text-xs leading-5 text-ink-2">
          {result.variant_note}
        </p>
      ) : null}

      <dl className="mt-3 grid gap-x-4 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
        <Field label="协议">{protocolLabel(result.protocol)}</Field>
        <Field label="HTTP 状态">
          {result.http_status == null ? "—" : result.http_status}
        </Field>
        <Field label="请求 ID">{result.request_id || "—"}</Field>
        <Field label="测试档位">{variantLabel(result.variant)}</Field>
        <Field label="输入 token">
          {usage?.input_tokens == null ? "—" : formatNumber(usage.input_tokens)}
        </Field>
        <Field label="输出 token">
          {usage?.output_tokens == null ? "—" : formatNumber(usage.output_tokens)}
        </Field>
        <Field label="推理 token">
          {usage?.reasoning_tokens == null ? "—" : formatNumber(usage.reasoning_tokens)}
        </Field>
        <Field label="结束原因">{result.finish_reason || "—"}</Field>
        <Field label="目录读取耗时">
          {result.catalog_ms == null ? "—" : `${formatNumber(result.catalog_ms)} ms`}
        </Field>
      </dl>

      {result.output_text ? (
        <div className="mt-3">
          <p className="text-[11px] text-ink-3">输出摘要</p>
          <pre className="mt-1 max-h-36 overflow-auto whitespace-pre-wrap break-words rounded-control border border-line bg-surface px-2 py-1.5 font-mono text-[11px] leading-5 text-ink-2">
            {result.output_text}
          </pre>
        </div>
      ) : null}

      {providerError ? (
        <div className="mt-3 rounded-control border border-danger/25 bg-danger/5 px-2 py-2">
          <p className="text-[11px] font-medium text-ink-2">供应商错误</p>
          <p className="mt-1 break-words text-xs leading-5 text-ink-2">
            {[providerError.type, providerError.code].filter(Boolean).join(" / ") ||
              "未提供错误类型"}
          </p>
          {providerError.message ? (
            <p className="mt-0.5 break-words text-xs leading-5 text-ink-3">
              {providerError.message}
            </p>
          ) : null}
        </div>
      ) : null}

      {result.retry_after != null ? (
        <p className="mt-2 text-xs leading-5 text-ink-3">
          供应商建议约 {Math.ceil(result.retry_after)} 秒后重试。
        </p>
      ) : null}

      {attempts.length ? (
        <div className="mt-3">
          <p className="text-[11px] text-ink-3">尝试记录</p>
          <ol className="mt-1 space-y-1">
            {attempts.map((attempt, index) => (
              <li
                key={`${attempt.protocol ?? "attempt"}-${index}`}
                className="flex flex-wrap gap-x-3 gap-y-1 text-[11px] leading-5 text-ink-3"
              >
                <span>第 {index + 1} 次</span>
                {attempt.max_tokens_field ? (
                  <span>{attempt.max_tokens_field}</span>
                ) : null}
                <span>档位 {variantLabel(attempt.variant)}</span>
                {attempt.variant_style ? <span>{attempt.variant_style}</span> : null}
                <span>
                  {attempt.status === "ok"
                    ? "成功"
                    : probeCodeLabel(attempt.code) || "失败"}
                </span>
                {attempt.http_status != null ? (
                  <span>HTTP {attempt.http_status}</span>
                ) : null}
                {attempt.request_id ? <span>{attempt.request_id}</span> : null}
                {attempt.latency_ms != null ? (
                  <span>{formatNumber(attempt.latency_ms)} ms</span>
                ) : null}
                {attempt.provider_error?.message ? (
                  <span className="basis-full break-words">
                    错误：{attempt.provider_error.message}
                  </span>
                ) : null}
              </li>
            ))}
          </ol>
        </div>
      ) : null}
    </div>
  );
}
