import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  getBuildTraceSettings,
  setBuildTraceSettings,
  type BuildTraceSettings,
} from "../../lib/api";
import { Button } from "../../components/ui/Button";
import { Input } from "../../components/ui/Input";
import { formatNumber } from "../../lib/format";

const DEFAULTS: BuildTraceSettings = {
  reasoning_limit: 12000,
  reasoning_total_limit: 100000,
};

const REASONING_LIMIT_MIN = 1000;
const REASONING_LIMIT_MAX = 100000;
const REASONING_TOTAL_MIN = 10000;
const REASONING_TOTAL_MAX = 1000000;

interface Draft {
  reasoning_limit: string;
  reasoning_total_limit: string;
}

function initialDraft(settings: BuildTraceSettings): Draft {
  return {
    reasoning_limit: String(settings.reasoning_limit),
    reasoning_total_limit: String(settings.reasoning_total_limit),
  };
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function parseDraft(draft: Draft): { settings: BuildTraceSettings; error: string } {
  const reasoningLimit = Number(draft.reasoning_limit);
  const reasoningTotal = Number(draft.reasoning_total_limit);
  if (
    !Number.isInteger(reasoningLimit) ||
    reasoningLimit < REASONING_LIMIT_MIN ||
    reasoningLimit > REASONING_LIMIT_MAX
  ) {
    return {
      settings: DEFAULTS,
      error: `单段思考上限必须是 ${formatNumber(
        REASONING_LIMIT_MIN,
      )}–${formatNumber(REASONING_LIMIT_MAX)} 的整数。`,
    };
  }
  if (
    !Number.isInteger(reasoningTotal) ||
    reasoningTotal < REASONING_TOTAL_MIN ||
    reasoningTotal > REASONING_TOTAL_MAX
  ) {
    return {
      settings: DEFAULTS,
      error: `思考总量上限必须是 ${formatNumber(
        REASONING_TOTAL_MIN,
      )}–${formatNumber(REASONING_TOTAL_MAX)} 的整数。`,
    };
  }
  if (reasoningTotal < reasoningLimit) {
    return {
      settings: DEFAULTS,
      error: "思考总量上限不能小于单段思考上限。",
    };
  }
  return {
    settings: {
      reasoning_limit: reasoningLimit,
      reasoning_total_limit: reasoningTotal,
    },
    error: "",
  };
}

export function BuildTraceLimitsSettings({ readOnly }: { readOnly: boolean }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["build-trace-settings"],
    queryFn: ({ signal }) => getBuildTraceSettings(signal),
  });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [notice, setNotice] = useState("");
  const save = useMutation({
    mutationFn: (settings: BuildTraceSettings) => setBuildTraceSettings(settings),
    onSuccess: (data) => {
      queryClient.setQueryData(["build-trace-settings"], data);
      setDraft(null);
      setNotice("已保存；之后写入的构建 trace 和实时思考块使用新上限。");
    },
  });
  const { mutate: saveSettings, isPending, isError, error, reset } = save;
  const currentDraft = draft ?? (query.data ? initialDraft(query.data) : null);

  if (query.isPending) {
    return (
      <section className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-6">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">
          构建 Trace 限制
        </h2>
        <p className="mt-2 text-sm text-ink-2" role="status">
          正在读取构建 trace 限制…
        </p>
      </section>
    );
  }
  if (query.isError || !query.data || !currentDraft) {
    return (
      <section className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-6">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">
          构建 Trace 限制
        </h2>
        <p className="mt-2 text-sm text-danger" role="alert">
          读取构建 trace 限制失败：{errorText(query.error)}
        </p>
      </section>
    );
  }

  const parsed = parseDraft(currentDraft);
  const changed =
    !parsed.error &&
    (parsed.settings.reasoning_limit !== query.data.reasoning_limit ||
      parsed.settings.reasoning_total_limit !== query.data.reasoning_total_limit);

  function change(key: keyof Draft, value: string) {
    setDraft((current) => {
      const base = current ?? (query.data ? initialDraft(query.data) : null);
      return base ? { ...base, [key]: value } : null;
    });
    setNotice("");
    reset();
  }

  function restoreDefaults() {
    setDraft(initialDraft(DEFAULTS));
    setNotice("已填入默认值，点击「保存限制」后生效。");
    reset();
  }

  return (
    <section className="rounded-panel border border-line bg-surface">
      <header className="border-b border-line px-4 py-4 sm:px-6">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">
          构建 Trace 限制
        </h2>
        <p className="mt-1 text-sm leading-6 text-ink-2">
          控制之后写入的 trace
          和实时思考块保留多少内容。默认较宽松；调低会截断较早内容，已有 trace
          不会重写。
        </p>
      </header>
      <div className="grid gap-4 px-4 py-4 sm:px-6 lg:grid-cols-2">
        <div className="space-y-1 text-sm text-ink-2">
          <label className="font-medium text-ink" htmlFor="build-trace-reasoning-limit">
            单段思考上限（字符）
          </label>
          <Input
            id="build-trace-reasoning-limit"
            inputMode="numeric"
            disabled={readOnly || isPending}
            aria-invalid={Boolean(parsed.error)}
            aria-describedby="build-trace-reasoning-limit-hint"
            value={currentDraft.reasoning_limit}
            onChange={(event) => change("reasoning_limit", event.target.value)}
          />
          <p
            id="build-trace-reasoning-limit-hint"
            className="text-xs leading-5 text-ink-3"
          >
            单条 reasoning 最多保留；实时思考块也使用这个值。默认{" "}
            {formatNumber(DEFAULTS.reasoning_limit)} 字符。
          </p>
        </div>
        <div className="space-y-1 text-sm text-ink-2">
          <label
            className="font-medium text-ink"
            htmlFor="build-trace-reasoning-total-limit"
          >
            思考总量上限（字符）
          </label>
          <Input
            id="build-trace-reasoning-total-limit"
            inputMode="numeric"
            disabled={readOnly || isPending}
            aria-invalid={Boolean(parsed.error)}
            aria-describedby="build-trace-reasoning-total-limit-hint"
            value={currentDraft.reasoning_total_limit}
            onChange={(event) => change("reasoning_total_limit", event.target.value)}
          />
          <p
            id="build-trace-reasoning-total-limit-hint"
            className="text-xs leading-5 text-ink-3"
          >
            写入 trace 时超出会从最早轮次开始丢弃，优先保留最近思考。默认{" "}
            {formatNumber(DEFAULTS.reasoning_total_limit)} 字符。
          </p>
        </div>
      </div>
      {parsed.error ? (
        <p className="px-4 pb-2 text-xs leading-5 text-danger sm:px-6" role="alert">
          {parsed.error}
        </p>
      ) : null}
      {isError ? (
        <p className="px-4 pb-2 text-xs leading-5 text-danger sm:px-6" role="alert">
          保存失败：{errorText(error)}
        </p>
      ) : null}
      {notice ? (
        <p className="px-4 pb-2 text-xs leading-5 text-success sm:px-6" role="status">
          {notice}
        </p>
      ) : null}
      {readOnly ? (
        <p className="px-4 pb-2 text-xs leading-5 text-ink-3 sm:px-6">
          只读预览不能修改构建 trace 限制。
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2 border-t border-line px-4 py-4 sm:px-6">
        <Button
          variant="primary"
          disabled={readOnly || isPending || !changed}
          onClick={() => saveSettings(parsed.settings)}
        >
          {isPending ? "保存中…" : "保存限制"}
        </Button>
        <Button
          variant="secondary"
          disabled={readOnly || isPending}
          onClick={restoreDefaults}
        >
          恢复默认值
        </Button>
      </div>
    </section>
  );
}
