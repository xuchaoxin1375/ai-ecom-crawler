import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, ExternalLink, RefreshCw } from "lucide-react";

import {
  getProxyInstancePanel,
  installProxyMetacubexd,
  type ProxyInstancePanel,
  type ProxyMetacubexdStatus,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { LoadingState } from "../../components/ui/LoadingState";
import { formatTimestamp } from "./proxyFormat";

type ProxyPanelLayout = "card" | "fill";

interface ProxyPanelProps {
  instanceId: string;
  readOnly: boolean;
  onCopy: (text: string, label: string) => void;
  /** `fill` drops the card header and stretches the iframe inside a dialog. */
  layout?: ProxyPanelLayout;
  /** Bumped by a host toolbar to reload the iframe without remounting. */
  reloadKey?: number;
}

const REASON_TEXT: Record<string, string> = {
  METACUBEXD_NOT_INSTALLED: "应用还没有安装固定版本的 metacubexd 静态面板。",
  PROXY_CONTROLLER_UNREACHABLE: "实例离线或控制口不可达，面板暂时无法转发请求。",
};

function errorText(error: unknown): string {
  if (error && typeof error === "object" && "message" in error) {
    return String((error as { message: unknown }).message);
  }
  return String(error);
}

function InstallDetails({
  status,
  panelHref,
  readOnly,
  installing,
  onCopy,
  onReinstall,
}: {
  status: ProxyMetacubexdStatus;
  panelHref: string;
  readOnly: boolean;
  installing: boolean;
  onCopy: (text: string, label: string) => void;
  onReinstall: () => void;
}) {
  return (
    <>
      <dl className="grid gap-2 border-t border-line px-4 py-3 text-xs sm:grid-cols-2 xl:grid-cols-4">
        <div>
          <dt className="text-ink-3">面板地址</dt>
          <dd className="mt-0.5 flex min-w-0 items-center gap-1">
            <code className="min-w-0 break-all font-mono text-[11px] text-ink-2">
              {panelHref}
            </code>
            <Button
              variant="ghost"
              size="sm"
              aria-label="复制面板地址"
              onClick={() => onCopy(panelHref, "面板地址")}
            >
              <Copy size={13} aria-hidden="true" />
            </Button>
          </dd>
        </div>
        <div>
          <dt className="text-ink-3">共享安装目录</dt>
          <dd className="mt-0.5 break-all font-mono text-ink-2">
            {status.shared_dir || "—"}
          </dd>
        </div>
        <div>
          <dt className="text-ink-3">SHA-256</dt>
          <dd className="mt-0.5 break-all font-mono text-ink-2">{status.sha256}</dd>
        </div>
        <div>
          <dt className="text-ink-3">安装时间 / 文件</dt>
          <dd className="mt-0.5 text-ink-2">
            {formatTimestamp(status.installed_at)}
            {status.file_count ? ` · ${status.file_count} 个文件` : ""}
          </dd>
        </div>
      </dl>
      <div className="border-t border-line px-4 py-3">
        <Button
          variant="ghost"
          size="sm"
          disabled={readOnly || installing}
          onClick={onReinstall}
        >
          <RefreshCw size={14} aria-hidden="true" />
          {installing ? "正在重新安装…" : "重新安装固定版本"}
        </Button>
      </div>
    </>
  );
}

export function ProxyPanel({
  instanceId,
  readOnly,
  onCopy,
  layout = "card",
  reloadKey = 0,
}: ProxyPanelProps) {
  const queryClient = useQueryClient();
  const fill = layout === "fill";
  const [frameKey, setFrameKey] = useState(0);
  const [loadedFrame, setLoadedFrame] = useState("");
  const [notice, setNotice] = useState("");
  const frameId = `${instanceId}-${reloadKey}-${frameKey}`;
  const frameLoaded = loadedFrame === frameId;

  const panel = useQuery({
    queryKey: ["proxies", "panel", instanceId],
    queryFn: ({ signal }) => getProxyInstancePanel(instanceId, signal),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });

  const install = useMutation({
    mutationFn: (force: boolean) => installProxyMetacubexd(force),
    onSuccess: (data) => {
      setNotice(
        data.already_installed
          ? `metacubexd ${data.version} 已安装，面板可直接使用。`
          : `metacubexd ${data.version} 已安装，正在打开面板。`,
      );
      queryClient.invalidateQueries({
        queryKey: ["proxies", "panel", instanceId],
      });
      queryClient.invalidateQueries({
        queryKey: ["proxies", "metacubexd-status"],
      });
    },
    onError: (error) => setNotice(errorText(error)),
  });

  if (panel.isPending && !panel.data) {
    const loading = (
      <LoadingState
        label="正在读取 metacubexd 面板状态"
        description="检查安装版本和当前实例的 controller"
        className={fill ? "border-0 bg-transparent px-0 py-0" : undefined}
      />
    );
    return fill ? (
      <div className="flex h-full items-center justify-center p-4">{loading}</div>
    ) : (
      loading
    );
  }
  if (panel.error && !panel.data) {
    const error = (
      <ErrorNotice
        title="无法读取面板状态"
        message={errorText(panel.error)}
        onRetry={() => panel.refetch()}
      />
    );
    return fill ? <div className="h-full overflow-y-auto p-4">{error}</div> : error;
  }
  if (!panel.data) return null;

  const data: ProxyInstancePanel = panel.data;
  const status = data.metacubexd;
  const reasonText =
    REASON_TEXT[data.reason] || (data.reason ? "面板暂时不可用。" : "");
  const panelHref = data.panel_url
    ? new URL(data.panel_url, window.location.origin).toString()
    : "";
  const panelProps = fill ? {} : ({ role: "tabpanel", "aria-label": "面板" } as const);
  const details = (
    <InstallDetails
      status={status}
      panelHref={panelHref}
      readOnly={readOnly}
      installing={install.isPending}
      onCopy={onCopy}
      onReinstall={() => install.mutate(true)}
    />
  );

  if (!status.installed) {
    return (
      <div
        className={
          fill ? "h-full overflow-y-auto bg-surface p-4 sm:p-5" : "space-y-4 pb-5"
        }
        {...panelProps}
      >
        <section
          className={
            fill
              ? "mx-auto w-full max-w-3xl rounded-panel border border-line bg-surface p-4 sm:p-5"
              : "rounded-panel border border-line bg-surface p-4 sm:p-5"
          }
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold text-ink">metacubexd</h3>
                <Badge tone="warning" dot>
                  未安装 {status.available_version}
                </Badge>
              </div>
              <p className="mt-1 max-w-2xl text-xs leading-5 text-ink-3">
                应用托管固定版本的面板，并把当前实例的 controller
                请求转发到服务端；面板无需填写地址或密钥，也不支持远程 controller。
              </p>
            </div>
            <Button
              variant="primary"
              size="sm"
              disabled={readOnly || install.isPending}
              onClick={() => {
                setNotice("");
                install.mutate(false);
              }}
            >
              <Download size={14} aria-hidden="true" />
              {install.isPending ? "正在安装…" : `安装 ${status.available_version}`}
            </Button>
          </div>
          <dl className="mt-4 grid gap-2 text-xs sm:grid-cols-2 xl:grid-cols-4">
            <div>
              <dt className="text-ink-3">固定版本</dt>
              <dd className="mt-0.5 font-mono text-ink-2">
                {status.available_version}
              </dd>
            </div>
            <div>
              <dt className="text-ink-3">SHA-256</dt>
              <dd className="mt-0.5 break-all font-mono text-ink-2">{status.sha256}</dd>
            </div>
            <div>
              <dt className="text-ink-3">共享安装目录</dt>
              <dd className="mt-0.5 break-all font-mono text-ink-2">
                {status.directory || "安装后写入应用私有目录"}
              </dd>
            </div>
            <div>
              <dt className="text-ink-3">许可</dt>
              <dd className="mt-0.5 text-ink-2">MIT LICENSE 随包保留</dd>
            </div>
          </dl>
        </section>
        {notice ? (
          <div className={fill ? "mx-auto mt-4 w-full max-w-3xl" : ""}>
            <InlineNotice tone={install.isError ? "warning" : "info"} title="安装">
              {notice}
            </InlineNotice>
          </div>
        ) : null}
      </div>
    );
  }

  if (!data.available) {
    return (
      <div
        className={
          fill ? "h-full overflow-y-auto bg-surface p-4 sm:p-5" : "space-y-3 pb-5"
        }
        {...panelProps}
      >
        <section
          className={
            fill
              ? "mx-auto w-full max-w-3xl space-y-3 rounded-panel border border-line bg-surface p-4"
              : "space-y-3 rounded-panel border border-line bg-surface p-4"
          }
        >
          <div>
            <h3 className="text-sm font-semibold text-ink">面板暂时不可用</h3>
            <p className="mt-1 text-xs leading-5 text-ink-3">
              {reasonText || "当前实例没有返回可用的 controller。"}
            </p>
          </div>
          <Button variant="secondary" size="sm" onClick={() => panel.refetch()}>
            <RefreshCw size={14} aria-hidden="true" />
            重试
          </Button>
        </section>
      </div>
    );
  }

  const frame = (
    <iframe
      key={frameId}
      title={`metacubexd · ${data.instance.label}`}
      src={data.panel_url}
      className={
        fill
          ? "h-full w-full border-0"
          : "h-[min(78dvh,900px)] min-h-[520px] w-full border-0"
      }
      referrerPolicy="no-referrer"
      allow="clipboard-read; clipboard-write"
      onLoad={() => setLoadedFrame(frameId)}
    />
  );

  if (fill) {
    return (
      <div className="flex h-full min-h-0 flex-col">
        {readOnly ? (
          <div className="shrink-0 px-3 pt-3">
            <InlineNotice tone="info" title="只读预览">
              面板里的写入操作会被服务端拒绝；查看、切换视图和刷新仍可用。
            </InlineNotice>
          </div>
        ) : null}

        {notice ? (
          <div className="shrink-0 px-3 pt-3">
            <InlineNotice tone={install.isError ? "warning" : "info"} title="安装">
              {notice}
            </InlineNotice>
          </div>
        ) : null}

        <div className="relative hidden min-h-0 flex-1 overflow-hidden bg-white md:block">
          {!frameLoaded ? (
            <div className="absolute inset-x-0 top-0 z-10 border-b border-line bg-surface px-3 py-2 text-xs text-ink-3">
              正在加载 metacubexd…
            </div>
          ) : null}
          {frame}
        </div>

        <section className="min-h-0 flex-1 overflow-y-auto p-4 md:hidden">
          <h3 className="text-sm font-semibold text-ink">metacubexd 面板</h3>
          <p className="mt-1 text-xs leading-5 text-ink-3">
            内嵌面板需要至少 768px
            宽；当前窄屏请在新标签打开，面板自身的窄屏布局由其版本决定。
          </p>
          <Button variant="secondary" size="sm" asChild className="mt-3">
            <a href={panelHref} target="_blank" rel="noreferrer">
              <ExternalLink size={14} aria-hidden="true" />
              在新标签打开面板
            </a>
          </Button>
        </section>

        <details className="shrink-0 border-t border-line bg-surface">
          <summary className="cursor-pointer px-4 py-2.5 text-xs font-medium text-ink-2">
            安装详情
          </summary>
          <div className="max-h-[38dvh] overflow-y-auto">{details}</div>
        </details>
      </div>
    );
  }

  return (
    <div className="space-y-3 pb-5" role="tabpanel" aria-label="面板">
      {readOnly ? (
        <InlineNotice tone="info" title="只读预览">
          面板里的写入操作会被服务端拒绝；查看、切换视图和刷新仍可用。
        </InlineNotice>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <Badge tone="success" dot>
            应用内托管 {status.version}
          </Badge>
          <span className="text-xs text-ink-3">
            自动连接当前实例，secret 由服务端注入
          </span>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setFrameKey((value) => value + 1)}
          >
            <RefreshCw size={14} aria-hidden="true" />
            刷新面板
          </Button>
          <Button variant="secondary" size="sm" asChild>
            <a href={panelHref} target="_blank" rel="noreferrer">
              <ExternalLink size={14} aria-hidden="true" />
              在新标签打开
            </a>
          </Button>
        </div>
      </div>

      <div className="relative hidden overflow-hidden rounded-panel border border-line bg-white md:block">
        {!frameLoaded ? (
          <div className="absolute inset-x-0 top-0 z-10 border-b border-line bg-surface px-3 py-2 text-xs text-ink-3">
            正在加载 metacubexd…
          </div>
        ) : null}
        {frame}
      </div>

      <section className="rounded-panel border border-line bg-surface p-4 md:hidden">
        <h3 className="text-sm font-semibold text-ink">metacubexd 面板</h3>
        <p className="mt-1 text-xs leading-5 text-ink-3">
          内嵌面板需要至少 768px
          宽；当前窄屏请在新标签打开，面板自身的窄屏布局由其版本决定。
        </p>
        <Button variant="secondary" size="sm" asChild className="mt-3">
          <a href={panelHref} target="_blank" rel="noreferrer">
            <ExternalLink size={14} aria-hidden="true" />
            在新标签打开面板
          </a>
        </Button>
      </section>

      <details className="rounded-panel border border-line bg-surface">
        <summary className="cursor-pointer px-4 py-3 text-xs font-medium text-ink-2">
          安装详情
        </summary>
        {details}
      </details>

      {notice ? (
        <InlineNotice tone={install.isError ? "warning" : "info"} title="安装">
          {notice}
        </InlineNotice>
      ) : null}
    </div>
  );
}
