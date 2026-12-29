import { RefreshCw } from "lucide-react";
import type { ManualSamplePreview } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Input, Select } from "../../components/ui/Input";
import { formatTime } from "../../lib/format";
import { normalizeEntryUrl } from "./manualUi";

interface ManualSampleBarProps {
  readOnly: boolean;
  taskEntryUrl?: string;
  sampleUrl: string;
  onSampleUrlChange: (value: string) => void;
  engine: "static" | "browser";
  onEngineChange: (engine: "static" | "browser") => void;
  busy: boolean;
  onFetch: () => void;
  preview: ManualSamplePreview | null;
  error: { message: string; code?: string } | null;
  hasPreviousSample: boolean;
}

export function ManualSampleBar({
  readOnly,
  taskEntryUrl = "",
  sampleUrl,
  onSampleUrlChange,
  engine,
  onEngineChange,
  busy,
  onFetch,
  preview,
  error,
  hasPreviousSample,
}: ManualSampleBarProps) {
  const sample = preview?.sample ?? null;
  const entry = taskEntryUrl.trim();
  const entryMatchesSample =
    !entry ||
    !sampleUrl.trim() ||
    normalizeEntryUrl(sampleUrl) === normalizeEntryUrl(entry);
  return (
    <section
      aria-label="样本抓取"
      className="rounded-panel border border-line bg-surface px-3 py-2.5"
    >
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-[220px] flex-1">
          <label
            htmlFor="manual-sample-url"
            className="mb-1 block text-[11px] font-medium text-ink-2"
          >
            样本地址
          </label>
          <Input
            id="manual-sample-url"
            className="h-8 px-2 font-mono text-xs"
            placeholder="默认使用任务入口地址"
            value={sampleUrl}
            disabled={readOnly || busy}
            onChange={(event) => onSampleUrlChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !readOnly && !busy) {
                event.preventDefault();
                onFetch();
              }
            }}
          />
        </div>
        <div className="w-[132px] shrink-0">
          <label
            htmlFor="manual-sample-engine"
            className="mb-1 block text-[11px] font-medium text-ink-2"
          >
            抓取引擎
          </label>
          <Select
            id="manual-sample-engine"
            className="h-8 px-2 text-xs"
            value={engine}
            disabled={readOnly || busy}
            onChange={(event) =>
              onEngineChange(event.target.value === "browser" ? "browser" : "static")
            }
          >
            <option value="static">静态 HTML</option>
            <option value="browser">浏览器渲染</option>
          </Select>
        </div>
        <Button
          size="sm"
          variant="secondary"
          disabled={readOnly || busy}
          title={
            readOnly ? "只读服务不能抓取样本" : "按任务站点范围、代理与限速抓取单页样本"
          }
          onClick={onFetch}
        >
          <RefreshCw
            size={13}
            className={busy ? "animate-spin" : undefined}
            aria-hidden="true"
          />
          {busy ? "正在抓取样本…" : "抓取样本"}
        </Button>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-ink-3">
        {sample ? (
          <>
            <Badge tone={sample.stale ? "warning" : "success"} dot={false}>
              {sample.stale ? "旧样本" : "当前样本"}
            </Badge>
            <span>HTTP {sample.status}</span>
            <span>{sample.engine === "browser" ? "浏览器渲染" : "静态 HTML"}</span>
            <span>抓取于 {formatTime(sample.fetched_at)}</span>
            <span className="max-w-full truncate font-mono" title={sample.final_url}>
              {sample.final_url}
            </span>
          </>
        ) : (
          <span>
            还没有可用样本；抓取成功后才能预览、点选与试跑。默认地址为任务入口，也可以输入任务站点范围内的公开样本页。
          </span>
        )}
      </div>
      {entry ? (
        <div className="mt-1.5 space-y-1 text-[11px] leading-4 text-ink-3">
          <p className="break-all">
            正式运行入口：<span className="font-mono text-ink-2">{entry}</span>
          </p>
          {!entryMatchesSample ? (
            <p className="text-warning" role="status">
              当前样本地址与正式运行入口不同；正式运行仍从任务入口开始，请确认入口页也是同一类列表页。
            </p>
          ) : null}
        </div>
      ) : null}
      {error ? (
        <div className="mt-2">
          <ErrorNotice
            compact
            title="样本抓取失败"
            message={`${error.message}${error.code ? `（${error.code}）` : ""}${
              hasPreviousSample
                ? "；已保留上一张样本并标记为旧样本，可重试、更换公开样本地址或切换浏览器渲染。"
                : ""
            }`}
            onRetry={readOnly || busy ? undefined : onFetch}
          />
        </div>
      ) : null}
    </section>
  );
}
