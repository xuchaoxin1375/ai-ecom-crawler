import * as Dialog from "@radix-ui/react-dialog";
import { Check, Copy, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { SystemAccess } from "../../lib/api";
import type { Tone } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { cn } from "../../lib/cn";

export async function copyText(value: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value);
    return;
  }
  const textarea = document.createElement("textarea");
  textarea.value = value;
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  textarea.remove();
  if (!copied) throw new Error("浏览器拒绝了复制操作");
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function isLoopbackClient(): boolean {
  if (typeof window === "undefined") return true;
  const host = window.location.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  return host === "localhost" || host === "127.0.0.1" || host === "::1";
}

export function currentOrigin(): string {
  return typeof window === "undefined" ? "" : window.location.origin;
}

export function workerLabel(worker: string): string {
  if (worker === "managed") return "托管 worker";
  if (worker === "external") return "外部 worker";
  if (worker === "read-only") return "只读预览";
  return worker || "未知";
}

export function accessLabel(access: SystemAccess): string {
  if (!access.lan_capable) return "仅本机";
  return access.lan_enabled ? "局域网开放" : "局域网关闭";
}

export function accessTone(access: SystemAccess): Tone {
  if (!access.lan_capable) return "neutral";
  return access.lan_enabled ? "success" : "warning";
}

export function CopyButton({
  value,
  label,
  className,
}: {
  value: string;
  label: string;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 2000);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copy() {
    try {
      await copyText(value);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      className={cn("shrink-0", className)}
      aria-label={`复制${label}`}
      title={copied ? "已复制" : `复制${label}`}
      onClick={() => void copy()}
    >
      {copied ? (
        <Check size={14} aria-hidden="true" />
      ) : (
        <Copy size={14} aria-hidden="true" />
      )}
      <span className="sr-only sm:not-sr-only">{copied ? "已复制" : "复制"}</span>
    </Button>
  );
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  busy,
  destructive = false,
  onOpenChange,
  onConfirm,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  busy: boolean;
  destructive?: boolean;
  onOpenChange: (open: boolean) => void;
  onConfirm: () => void;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 w-[min(480px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 rounded-overlay border border-line bg-surface shadow-overlay"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("system-confirm-cancel")?.focus();
          }}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div>
              <Dialog.Title className="text-lg leading-7 font-semibold text-ink">
                {title}
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                {description}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭确认对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>
          <div className="flex justify-end gap-2 px-4 py-4 sm:px-6">
            <Button
              id="system-confirm-cancel"
              disabled={busy}
              onClick={() => onOpenChange(false)}
            >
              取消
            </Button>
            <Button
              variant={destructive ? "danger" : "primary"}
              disabled={busy}
              onClick={onConfirm}
            >
              {busy ? "处理中…" : confirmLabel}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function TokenDialog({
  open,
  token,
  onOpenChange,
  onReload,
}: {
  open: boolean;
  token: string | null;
  onOpenChange: (open: boolean) => void;
  onReload: () => void;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 w-[min(560px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 rounded-overlay border border-line bg-surface shadow-overlay">
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div>
              <Dialog.Title className="text-lg leading-7 font-semibold text-ink">
                新的访问密钥
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                只显示这一次。关闭或刷新后无法再次查看；请先复制保存。
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭密钥对话框"
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>
          <div className="space-y-3 px-4 py-5 sm:px-6">
            <code className="block break-all rounded-control border border-line bg-surface-muted px-3 py-3 font-mono text-sm text-ink">
              {token || "正在生成…"}
            </code>
            <InlineNotice tone="warning" title="接下来会发生什么">
              所有设备都需要用新密钥重新登录。你正在使用的浏览器会在重新加载后进入登录页。
            </InlineNotice>
          </div>
          <div className="flex flex-wrap justify-end gap-2 border-t border-line px-4 py-4 sm:px-6">
            {token ? <CopyButton value={token} label="新访问密钥" /> : null}
            <Button onClick={() => onOpenChange(false)}>稍后重新加载</Button>
            <Button variant="primary" onClick={onReload} disabled={!token}>
              我已保存，重新加载
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
