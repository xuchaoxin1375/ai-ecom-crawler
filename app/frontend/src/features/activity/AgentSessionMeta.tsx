import { Cpu, KeyRound, Layers } from "lucide-react";
import type { BuildStatus } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { buildModelLabel } from "../sites/build";

function contextLabel(mode: string | null | undefined): string {
  switch ((mode || "").toLowerCase()) {
    case "replay":
      return "回放上下文";
    case "fork":
      return "沿用旧会话";
    case "none":
      return "独立会话";
    default:
      return mode || "独立会话";
  }
}

function contextTitle(build: BuildStatus): string {
  const parts = [contextLabel(build.context_mode)];
  if (build.context_source_build_id) {
    parts.push(`源构建 ${build.context_source_build_id}`);
  }
  if (build.context_source_session_id) {
    parts.push(`源会话 ${build.context_source_session_id}`);
  }
  return parts.join(" · ");
}

function tokenText(build: BuildStatus): string {
  const usage = build.token_usage;
  if (!usage) return "";
  const input = usage.input ?? 0;
  const output = (usage.output ?? 0) + (usage.reasoning ?? 0);
  return `输入 ${formatNumber(input)} · 输出 ${formatNumber(output)}`;
}

/**
 * Compact model and session facts for the conversation header.
 *
 * The full values stay in the build facts panel and in hover titles; the
 * timeline keeps one wrapping line so narrow viewports do not grow a second
 * header.
 */
export function AgentSessionMeta({ build }: { build: BuildStatus | null }) {
  if (!build) return null;
  const model = buildModelLabel(build);
  const tokens = tokenText(build);
  if (!model && !build.session_id && !build.context_mode && !tokens) {
    return null;
  }
  return (
    <div
      role="group"
      aria-label="模型与会话信息"
      className="mt-1 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-[11px] leading-5 text-ink-3"
    >
      {model ? (
        <span className="inline-flex min-w-0 items-center gap-1" title={model}>
          <Cpu className="shrink-0" size={11} aria-hidden="true" />
          <span className="max-w-[280px] truncate">{model}</span>
        </span>
      ) : null}
      {build.session_id ? (
        <span
          className="inline-flex min-w-0 items-center gap-1"
          title={`会话 ${build.session_id}`}
        >
          <KeyRound className="shrink-0" size={11} aria-hidden="true" />
          <span className="max-w-[160px] truncate font-mono">{build.session_id}</span>
        </span>
      ) : null}
      <span className="inline-flex items-center gap-1" title={contextTitle(build)}>
        <Layers className="shrink-0" size={11} aria-hidden="true" />
        {contextLabel(build.context_mode)}
      </span>
      {tokens ? (
        <span
          className="hidden items-center gap-1 tabular xl:inline-flex"
          title="本次构建累计 tokens"
        >
          {tokens}
        </span>
      ) : null}
    </div>
  );
}
