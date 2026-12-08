import * as Dialog from "@radix-ui/react-dialog";
import { Eye, EyeOff, KeyRound, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import type {
  SubscriptionAccount,
  SubscriptionProvider,
  SubscriptionProviderID,
} from "../../lib/api";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Input, Select } from "../../components/ui/Input";

interface SubscriptionAccountDialogProps {
  open: boolean;
  mode: "create" | "edit";
  providers: SubscriptionProvider[];
  initialProvider?: SubscriptionProviderID;
  account?: SubscriptionAccount | null;
  busy?: boolean;
  error?: string;
  onOpenChange: (open: boolean) => void;
  onSubmit: (payload: {
    provider: SubscriptionProviderID;
    label: string;
    api_key?: string;
  }) => void;
}

export function SubscriptionAccountDialog({
  open,
  mode,
  providers,
  initialProvider = "opencode-go",
  account,
  busy = false,
  error = "",
  onOpenChange,
  onSubmit,
}: SubscriptionAccountDialogProps) {
  const [provider, setProvider] = useState<SubscriptionProviderID>(
    (account?.provider as SubscriptionProviderID) ?? initialProvider,
  );
  const [label, setLabel] = useState(account?.label ?? "");
  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);

  const editing = mode === "edit";
  const title = editing ? "编辑订阅账号" : "添加订阅账号";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedLabel = label.trim();
    const trimmedKey = apiKey.trim();
    if (!trimmedLabel) return;
    if (!editing && !trimmedKey) return;
    onSubmit({
      provider,
      label: trimmedLabel,
      ...(trimmedKey ? { api_key: trimmedKey } : {}),
    });
  }

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-[min(560px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay">
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent"
                aria-hidden="true"
              >
                <KeyRound size={16} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  {title}
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  key 只保存在本机服务，保存后不再回显；页面只显示末四位。
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭账号对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <form onSubmit={submit}>
            <div className="space-y-4 px-4 py-5 sm:px-6">
              <div className="grid gap-4 sm:grid-cols-2">
                <label
                  htmlFor="subscription-provider"
                  className="block min-w-0 space-y-1 text-sm text-ink-2"
                >
                  <span className="font-medium text-ink">供应商</span>
                  <Select
                    id="subscription-provider"
                    value={provider}
                    disabled={editing || busy}
                    onChange={(event) =>
                      setProvider(event.target.value as SubscriptionProviderID)
                    }
                  >
                    {providers.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.label}
                      </option>
                    ))}
                  </Select>
                </label>
                <label
                  htmlFor="subscription-label"
                  className="block min-w-0 space-y-1 text-sm text-ink-2"
                >
                  <span className="font-medium text-ink">账号名称</span>
                  <Input
                    id="subscription-label"
                    value={label}
                    maxLength={60}
                    required
                    placeholder="例如：主账号"
                    disabled={busy}
                    onChange={(event) => setLabel(event.target.value)}
                  />
                </label>
              </div>

              <label
                htmlFor="subscription-api-key"
                className="block space-y-1 text-sm text-ink-2"
              >
                <span className="font-medium text-ink">
                  API key{editing ? "（留空表示不更换）" : ""}
                </span>
                <div className="flex gap-2">
                  <Input
                    id="subscription-api-key"
                    type={showKey ? "text" : "password"}
                    value={apiKey}
                    required={!editing}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={
                      editing ? account?.key_hint || "留空保留原 key" : "粘贴订阅 key"
                    }
                    disabled={busy}
                    onChange={(event) => setApiKey(event.target.value)}
                  />
                  <Button
                    type="button"
                    variant="ghost"
                    className="h-9 shrink-0"
                    aria-label={showKey ? "隐藏 API key" : "显示 API key"}
                    onClick={() => setShowKey((value) => !value)}
                  >
                    {showKey ? (
                      <EyeOff size={15} aria-hidden="true" />
                    ) : (
                      <Eye size={15} aria-hidden="true" />
                    )}
                    {showKey ? "隐藏" : "显示"}
                  </Button>
                </div>
              </label>

              <div className="rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-3">
                <p>保存前会调用上游用量接口验证；验证失败不会写入。</p>
                <p>替换已有 key 会清空该账号的历史趋势。</p>
                <p>OpenCode Go 和 CommandCode GOAT 的 key 各自独立，可添加多个账号。</p>
              </div>

              {error ? <ErrorNotice title="保存失败" message={error} compact /> : null}
            </div>

            <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-4 sm:px-6">
              <Dialog.Close asChild>
                <Button type="button" variant="ghost" disabled={busy}>
                  取消
                </Button>
              </Dialog.Close>
              <Button type="submit" variant="primary" disabled={busy}>
                {busy ? "验证中…" : editing ? "保存修改" : "保存并验证"}
              </Button>
            </footer>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
