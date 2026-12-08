import * as Dialog from "@radix-ui/react-dialog";
import { RefreshCw, X } from "lucide-react";

import type {
  ProxyWebshareNodeTest,
  ProxyWebshareNodeTestBatch,
  ProxyWebshareNodeTestRequestDetails,
  ProxyWebshareProxy,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { countryLabel, formatTimestamp, proxyKey } from "./proxyFormat";

const DEFAULT_TEST_REQUEST: ProxyWebshareNodeTestRequestDetails = {
  method: "GET",
  url: "https://api.ipify.org?format=json",
  user_agent: "ecom-crawler-proxy-monitor",
  timeout_ms: 10_000,
  connect_timeout_ms: 6_000,
  status_code: null,
};

export interface NodeTestRun {
  mode: "single" | "batch";
  proxyIds: string[];
  status: "running" | "success" | "error";
  results: ProxyWebshareNodeTest[];
  summary: ProxyWebshareNodeTestBatch["summary"] | null;
  error: string;
  startedAt: string;
}

interface NodeTestRow {
  proxyId: string;
  node: ProxyWebshareProxy | undefined;
  result: ProxyWebshareNodeTest | undefined;
}

interface NodeTestResultsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  run: NodeTestRun | null;
  nodes: ProxyWebshareProxy[];
}

function resultColumns(status: NodeTestRun["status"]): DataTableColumn<NodeTestRow>[] {
  return [
    {
      key: "node",
      header: "节点",
      width: 190,
      cell: (row) => (
        <div className="min-w-0">
          <span className="block truncate font-mono text-xs text-ink">
            {row.node ? `${row.node.address}:${row.node.port}` : row.proxyId}
          </span>
          {row.node ? (
            <span className="block truncate text-[10px] text-ink-3">
              {countryLabel(row.node.country)}
              {row.node.city ? ` · ${row.node.city}` : ""}
            </span>
          ) : null}
        </div>
      ),
    },
    {
      key: "response",
      header: "响应",
      width: 100,
      cell: (row) => {
        const request = row.result?.request;
        const label = request
          ? request.status_code === null
            ? "无响应"
            : `HTTP ${request.status_code}`
          : row.result
            ? row.result.ok
              ? "成功"
              : "失败"
            : status === "running"
              ? "等待响应"
              : "无响应";
        return (
          <span
            className={
              request?.status_code === null || !row.result
                ? "text-xs text-ink-3"
                : "text-xs tabular text-ink-2"
            }
          >
            {label}
          </span>
        );
      },
    },
    {
      key: "status",
      header: "状态",
      width: 110,
      cell: (row) => {
        if (row.result) {
          return (
            <div className="flex flex-col items-start gap-0.5">
              <Badge tone={row.result.ok ? "success" : "danger"} dot>
                {row.result.ok ? "可用" : "不可用"}
              </Badge>
              <span
                className="text-[10px] whitespace-nowrap text-ink-3 tabular"
                title={formatTimestamp(row.result.tested_at)}
              >
                {formatTimestamp(row.result.tested_at)}
              </span>
            </div>
          );
        }
        return (
          <Badge tone={status === "running" ? "neutral" : "danger"} dot={false}>
            {status === "running" ? "测试中" : "未完成"}
          </Badge>
        );
      },
    },
    {
      key: "latency",
      header: "延迟",
      width: 80,
      align: "right",
      cell: (row) =>
        row.result ? (
          <span className="text-xs tabular text-ink-2">{row.result.latency_ms} ms</span>
        ) : (
          <span className="text-xs text-ink-3">—</span>
        ),
    },
    {
      key: "exit_ip",
      header: "出口 IP",
      width: 130,
      cell: (row) =>
        row.result?.exit_ip ? (
          <span className="font-mono text-xs text-ink-2">{row.result.exit_ip}</span>
        ) : (
          <span className="text-xs text-ink-3">—</span>
        ),
    },
    {
      key: "error",
      header: "错误",
      width: 190,
      cell: (row) =>
        row.result?.error?.message ? (
          <span
            className="block max-w-[200px] truncate text-xs text-danger"
            title={row.result.error.message}
          >
            {row.result.error.message}
          </span>
        ) : (
          <span className="text-xs text-ink-3">—</span>
        ),
    },
  ];
}

/**
 * Test details stay in one dialog for single and batch runs. The dialog opens
 * as soon as the request starts, so the operator sees which nodes are being
 * tested while the backend probes them.
 */
export function NodeTestResultsDialog({
  open,
  onOpenChange,
  run,
  nodes,
}: NodeTestResultsDialogProps) {
  const nodeMap = new Map(nodes.map((node) => [proxyKey(node), node]));
  const resultMap = new Map(
    (run?.results ?? []).map((result) => [result.proxy_id, result]),
  );
  const rows: NodeTestRow[] = (run?.proxyIds ?? []).map((proxyId) => ({
    proxyId,
    node: nodeMap.get(proxyId),
    result: resultMap.get(proxyId),
  }));
  const summary = run?.summary ?? null;
  const request =
    run?.results.find((result) => result.request)?.request ?? DEFAULT_TEST_REQUEST;
  const running = run?.status === "running";
  const title = run?.mode === "batch" ? "批量节点测试结果" : "单节点测试结果";
  const description =
    run?.mode === "batch"
      ? "逐节点检查 Webshare 出口 IP 和延迟；结果只写内存与审计，不改变缓存的有效性字段。"
      : "检查该节点的出口 IP 和延迟；结果只写内存与审计，不改变缓存的有效性字段。";

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed top-1/2 left-1/2 z-50 flex max-h-[92vh] w-[min(980px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay">
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:gap-6 sm:px-6">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  {title}
                </Dialog.Title>
                <Badge
                  tone={
                    running ? "info" : run?.status === "error" ? "danger" : "success"
                  }
                  dot={false}
                >
                  {running ? "测试中" : run?.status === "error" ? "失败" : "已完成"}
                </Badge>
              </div>
              <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                {description}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭测试结果"
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="min-h-0 flex-1 overflow-y-auto">
            <div className="space-y-3 px-4 py-4 sm:px-5">
              {run ? (
                <div className="rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
                  <div className="font-medium text-ink">请求</div>
                  <div className="mt-0.5 overflow-x-auto">
                    <span className="font-mono whitespace-nowrap text-ink">
                      {request.method} {request.url}
                    </span>
                  </div>
                  <div className="mt-0.5 break-words text-ink-3">
                    User-Agent {request.user_agent} · 读取 {request.timeout_ms / 1000}s
                    / 连接 {request.connect_timeout_ms / 1000}s
                  </div>
                </div>
              ) : null}

              {running ? (
                <div
                  className="flex items-center gap-2 text-sm text-ink-2"
                  role="status"
                >
                  <RefreshCw size={14} className="animate-spin" aria-hidden="true" />
                  正在测试 {run?.proxyIds.length ?? 0} 个节点
                  {run?.mode === "batch" ? "（并发 5）" : ""}…
                </div>
              ) : null}

              {run?.status === "error" ? (
                <ErrorNotice
                  compact
                  title="测试请求失败"
                  message={run.error || "测试请求未完成，请重试。"}
                />
              ) : null}

              {summary ? (
                <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-ink-2">
                  <span>
                    节点 <strong className="tabular">{summary.requested}</strong>
                  </span>
                  <span>
                    可用 <strong className="tabular text-success">{summary.ok}</strong>
                  </span>
                  <span>
                    失败{" "}
                    <strong
                      className={summary.failed > 0 ? "tabular text-danger" : "tabular"}
                    >
                      {summary.failed}
                    </strong>
                  </span>
                  <span>
                    耗时 <strong className="tabular">{summary.duration_ms} ms</strong>
                  </span>
                  {run?.mode === "batch" ? (
                    <span>
                      并发 <strong className="tabular">{summary.concurrency}</strong>
                    </span>
                  ) : null}
                  <span className="text-ink-3">
                    完成于 {formatTimestamp(summary.tested_at)}
                  </span>
                </div>
              ) : null}
            </div>

            <div className="px-4 pb-4 sm:px-5">
              <div className="overflow-hidden rounded-panel border border-line">
                <DataTable
                  caption="节点测试结果"
                  columns={resultColumns(run?.status ?? "running")}
                  rows={rows}
                  rowKey={(row) => row.proxyId}
                  mobileCards
                  cardTitleKey="node"
                  headerTopClassName="top-0"
                  scrollerClassName="max-h-[46vh] overflow-y-auto"
                  empty={
                    <p className="px-4 py-6 text-sm text-ink-3">还没有测试结果。</p>
                  }
                />
              </div>
            </div>
          </div>

          <footer className="flex items-center justify-end border-t border-line px-4 py-3 sm:px-6">
            <Button variant="secondary" onClick={() => onOpenChange(false)}>
              关闭
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
