import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, RefreshCw, X } from "lucide-react";
import { useState } from "react";

import { getProxyInstancePanel, type ProxyInstanceSummary } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Select } from "../../components/ui/Input";
import { ProxyPanel } from "./ProxyPanel";

interface ProxyPanelDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  instanceId: string;
  instances: ProxyInstanceSummary[];
  onSelectInstance: (instanceId: string) => void;
  readOnly: boolean;
  onCopy: (text: string, label: string) => void;
}

/**
 * The panel is a work surface rather than a sixth detail tab. It opens beside
 * the app navigation, below the fixed header, and keeps the online instance
 * switcher in its own toolbar so changing instances does not require closing
 * the dialog first.
 */
export function ProxyPanelDialog({
  open,
  onOpenChange,
  instanceId,
  instances,
  onSelectInstance,
  readOnly,
  onCopy,
}: ProxyPanelDialogProps) {
  const [reloadKey, setReloadKey] = useState(0);
  const panel = useQuery({
    queryKey: ["proxies", "panel", instanceId],
    queryFn: ({ signal }) => getProxyInstancePanel(instanceId, signal),
    enabled: open && Boolean(instanceId),
    refetchInterval: open ? 30_000 : false,
    refetchIntervalInBackground: false,
  });

  const data = panel.data;
  const label =
    data?.instance.label ??
    instances.find((item) => item.id === instanceId)?.label ??
    "当前实例";
  const panelHref = data?.panel_url
    ? new URL(data.panel_url, window.location.origin).toString()
    : "";
  const description = data
    ? data.available
      ? "自动连接当前实例，secret 由服务端注入"
      : "当前实例暂时不可用，面板代理无法连接。"
    : "正在读取面板状态和在线实例。";

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed inset-x-2 top-[4.5rem] bottom-2 z-50 flex flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none lg:right-4 lg:bottom-4 lg:left-[calc(var(--sidebar-slot)_+_1rem)]"
          onOpenAutoFocus={(event) => {
            // Land on the instance switcher, not directly inside the iframe.
            event.preventDefault();
            const select = document.getElementById("proxy-panel-instance");
            if (select instanceof HTMLSelectElement && !select.disabled) {
              select.focus();
            } else {
              document.getElementById("proxy-panel-close")?.focus();
            }
          }}
          onCloseAutoFocus={(event) => {
            // The panel tab is the trigger and stays selected until the URL
            // changes; return focus there instead of leaving it on <body>.
            const trigger = document.querySelector<HTMLElement>(
              '[role="tab"][data-tab-key="panel"]',
            );
            if (trigger) {
              event.preventDefault();
              trigger.focus();
            }
          }}
        >
          <header className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 py-3 sm:px-5">
            <div className="min-w-0">
              <Dialog.Title className="text-[18px] leading-6 font-semibold text-ink">
                metacubexd 面板
              </Dialog.Title>
              <Dialog.Description className="mt-0.5 text-xs leading-5 text-ink-3 text-balance">
                {description}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                id="proxy-panel-close"
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭 metacubexd 面板"
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line px-4 py-2 sm:px-5">
            <label className="flex w-full min-w-0 items-center gap-2 text-xs text-ink-3 sm:w-auto">
              <span className="hidden shrink-0 sm:inline">实例</span>
              <Select
                id="proxy-panel-instance"
                aria-label="切换面板实例"
                className="h-10 w-full text-xs sm:w-[min(220px,52vw)] lg:h-8"
                value={instanceId}
                disabled={instances.length === 0}
                onChange={(event) => {
                  if (event.target.value !== instanceId) {
                    setReloadKey(0);
                    onSelectInstance(event.target.value);
                  }
                }}
              >
                {instances.length === 0 ? (
                  <option value={instanceId}>正在发现在线实例…</option>
                ) : (
                  instances.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.label}
                    </option>
                  ))
                )}
              </Select>
            </label>

            {data ? (
              data.available ? (
                <Badge tone="success" dot>
                  应用内托管 {data.metacubexd.version}
                </Badge>
              ) : data.metacubexd.installed ? (
                <Badge tone="warning" dot>
                  实例不可用
                </Badge>
              ) : (
                <Badge tone="warning" dot>
                  未安装 {data.metacubexd.available_version}
                </Badge>
              )
            ) : (
              <span className="text-xs text-ink-3">读取中</span>
            )}

            <div className="ml-auto flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setReloadKey((value) => value + 1)}
              >
                <RefreshCw size={14} aria-hidden="true" />
                刷新
              </Button>
              {panelHref ? (
                <Button variant="secondary" size="sm" asChild>
                  <a href={panelHref} target="_blank" rel="noreferrer">
                    <ExternalLink size={14} aria-hidden="true" />
                    <span className="hidden sm:inline">在新标签打开</span>
                    <span className="sm:hidden">新标签</span>
                  </a>
                </Button>
              ) : (
                <Button variant="secondary" size="sm" disabled>
                  <ExternalLink size={14} aria-hidden="true" />
                  <span className="hidden sm:inline">在新标签打开</span>
                  <span className="sm:hidden">新标签</span>
                </Button>
              )}
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-hidden">
            {instanceId ? (
              <ProxyPanel
                key={instanceId}
                instanceId={instanceId}
                readOnly={readOnly}
                onCopy={onCopy}
                layout="fill"
                reloadKey={reloadKey}
              />
            ) : (
              <p className="px-4 py-6 text-sm text-ink-3">正在选择在线实例…</p>
            )}
          </div>

          <span className="sr-only" aria-live="polite">
            {data?.available ? `${label} 面板已连接` : ""}
          </span>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
