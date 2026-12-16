import * as Dialog from "@radix-ui/react-dialog";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ExternalLink, Play, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  PROXY_UNHEALTHY_EVENT,
  startProxyInstance,
  type ProxyHealthInfo,
} from "../lib/api";
import { Button } from "../components/ui/Button";
import { ErrorNotice } from "../components/ui/ErrorNotice";

function instanceStatusText(health: ProxyHealthInfo): string {
  const instance = health.instance;
  if (!instance) return "";
  if (instance.status === "online") {
    return `匹配的 mihomo 实例「${instance.label}」控制口在线，但该端口不可达；请检查监听配置。`;
  }
  if (instance.startable) {
    return `对应 mihomo 实例「${instance.label}」未运行，可直接启动后重试刚才的操作。`;
  }
  const reasons: Record<string, string> = {
    CONFIG_MISSING: "缺少可读的配置文件",
    HOME_MISSING: "工作目录不存在",
    BINARY_NOT_FOUND: "未找到 mihomo 可执行文件",
  };
  const reason =
    reasons[instance.start_blocked_reason] ??
    (instance.start_blocked_reason
      ? `无法自动启动（${instance.start_blocked_reason}）`
      : "无法自动启动");
  return `对应 mihomo 实例「${instance.label}」未运行，且${reason}；请到代理监控页检查。`;
}

/**
 * Global recovery prompt for ``PROXY_UNHEALTHY`` responses. The API layer
 * dispatches a window event so every start/resume/continue entry point shares
 * the same guidance instead of each page inventing its own dialog.
 */
export function ProxyUnhealthyDialog() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [health, setHealth] = useState<ProxyHealthInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [started, setStarted] = useState(false);

  useEffect(() => {
    function handle(event: Event) {
      const detail = (event as CustomEvent<ProxyHealthInfo>).detail;
      if (!detail || typeof detail !== "object") return;
      setHealth(detail);
      setBusy(false);
      setError("");
      setStarted(false);
    }
    window.addEventListener(PROXY_UNHEALTHY_EVENT, handle);
    return () => window.removeEventListener(PROXY_UNHEALTHY_EVENT, handle);
  }, []);

  const open = health !== null;

  function handleOpenChange(next: boolean) {
    if (!next && !busy) {
      setHealth(null);
      setError("");
      setStarted(false);
    }
  }

  async function handleStart() {
    const instance = health?.instance;
    if (!instance?.startable) return;
    setBusy(true);
    setError("");
    try {
      const result = await startProxyInstance(instance.id);
      setStarted(true);
      setHealth((current) =>
        current
          ? {
              ...current,
              instance: {
                ...instance,
                label: result.instance.label || instance.label,
                status: "online",
                startable: false,
                start_blocked_reason: "ALREADY_ONLINE",
              },
            }
          : current,
      );
      queryClient.invalidateQueries({ queryKey: ["proxies"] });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  function openProxies() {
    const instanceId = health?.instance?.id;
    setHealth(null);
    navigate(
      instanceId ? `/proxies?instance=${encodeURIComponent(instanceId)}` : "/proxies",
    );
  }

  const instance = health?.instance ?? null;
  const canStart = Boolean(instance?.startable) && !started;

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-[65] bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-[70] max-h-[92vh] w-[min(520px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          tabIndex={-1}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-danger-soft text-danger"
                aria-hidden="true"
              >
                <AlertTriangle size={16} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  代理入口不可达
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  本次操作已在启动前被拦截，没有创建或恢复运行。
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭代理提示"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="space-y-3 px-4 py-5 sm:px-6">
            {health ? (
              <dl className="space-y-2 rounded-panel border border-line bg-surface-muted px-3 py-3 text-xs leading-5">
                <div>
                  <dt className="text-ink-3">代理地址</dt>
                  <dd className="mt-0.5 break-all font-mono text-ink">
                    {health.url || "未配置"}
                  </dd>
                </div>
                <div>
                  <dt className="text-ink-3">不可达原因</dt>
                  <dd className="mt-0.5 text-danger">{health.error || "无法连接"}</dd>
                </div>
                {instance ? (
                  <div>
                    <dt className="text-ink-3">匹配实例</dt>
                    <dd className="mt-0.5 text-ink-2">{instanceStatusText(health)}</dd>
                  </div>
                ) : (
                  <p className="text-ink-2">
                    未匹配到本机 mihomo
                    实例；请确认代理已启动，或到代理监控页检查任务代理设置。
                  </p>
                )}
              </dl>
            ) : null}

            {started ? (
              <p
                className="rounded-panel border border-success/30 bg-success-soft px-3 py-2 text-xs leading-5 text-success"
                role="status"
              >
                已启动 mihomo 并等待控制口就绪；请重试刚才的操作。
              </p>
            ) : null}
            {error ? (
              <ErrorNotice title="启动 mihomo 失败" message={error} compact />
            ) : null}
          </div>

          <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-4 sm:px-6">
            <Button variant="secondary" onClick={openProxies} disabled={busy}>
              <ExternalLink size={15} aria-hidden="true" />
              打开代理监控
            </Button>
            {canStart ? (
              <Button
                variant="primary"
                onClick={() => void handleStart()}
                disabled={busy}
              >
                <Play size={15} aria-hidden="true" />
                {busy ? "启动中…" : "启动 mihomo"}
              </Button>
            ) : null}
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
