import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import {
  emptyTrash,
  getSystemInfo,
  getTrash,
  purgeTrashItem,
  restoreTrashItem,
  saveTrashSettings,
  type TrashItem,
  type TrashKind,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { BulkActionBar } from "../../components/ui/BulkActionBar";
import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Input } from "../../components/ui/Input";
import { PageHeader } from "../../components/ui/PageHeader";
import { useRowSelection } from "../../components/ui/useRowSelection";
import { formatBytes, formatNumber, formatTime } from "../../lib/format";

const KIND_LABELS: Record<TrashKind, string> = {
  run: "运行",
  task: "任务",
  task_config: "任务配置",
  rule_version: "规则版本",
};

const KIND_FILTERS: Array<{ key: "" | TrashKind; label: string }> = [
  { key: "", label: "全部" },
  { key: "run", label: "运行" },
  { key: "task", label: "任务" },
  { key: "task_config", label: "任务配置" },
  { key: "rule_version", label: "规则版本" },
];

const STATUS_LABELS: Record<string, string> = {
  READY: "可还原",
  FAILED: "有残留",
  RESTORED: "已还原",
  PURGED: "已清除",
};

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  phrase?: string;
  busy?: boolean;
  onOpenChange: (open: boolean) => void;
  onConfirm: () => void;
}

function TrashConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  phrase,
  busy = false,
  onOpenChange,
  onConfirm,
}: ConfirmDialogProps) {
  const [value, setValue] = useState("");
  const ready = !phrase || value.trim() === phrase;
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 w-[min(520px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 rounded-overlay border border-line bg-surface p-5 shadow-overlay focus:outline-none">
          <Dialog.Title className="text-[18px] leading-7 font-semibold text-ink">
            {title}
          </Dialog.Title>
          <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
            {description}
          </Dialog.Description>
          {phrase ? (
            <label className="mt-4 block space-y-1.5 text-xs text-ink-2">
              <span>输入「{phrase}」以确认</span>
              <Input
                value={value}
                onChange={(event) => setValue(event.target.value)}
                autoComplete="off"
                disabled={busy}
              />
            </label>
          ) : null}
          <div className="mt-5 flex justify-end gap-2">
            <Button type="button" onClick={() => onOpenChange(false)} disabled={busy}>
              取消
            </Button>
            <Button
              type="button"
              variant="danger"
              onClick={onConfirm}
              disabled={busy || !ready}
            >
              {busy ? "处理中…" : confirmLabel}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function TrashPage() {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<"" | TrashKind>("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [purgeTarget, setPurgeTarget] = useState<TrashItem | null>(null);
  const [bulkPurge, setBulkPurge] = useState(false);
  const [emptyOpen, setEmptyOpen] = useState(false);
  const [retentionDraft, setRetentionDraft] = useState<string | null>(null);
  const [quotaDraft, setQuotaDraft] = useState<string | null>(null);

  const systemQuery = useQuery({
    queryKey: ["system"],
    queryFn: ({ signal }) => getSystemInfo(signal),
    refetchOnWindowFocus: false,
  });
  const readOnly =
    systemQuery.isPending || Boolean(systemQuery.data?.runtime.read_only);
  const trashQuery = useQuery({
    queryKey: ["trash", kind],
    queryFn: ({ signal }) => getTrash(kind ? { kind } : {}, signal),
    refetchOnWindowFocus: false,
  });
  const items = trashQuery.data?.items ?? [];
  const selection = useRowSelection(items, (item) => item.trash_id);
  const retentionDays =
    retentionDraft ?? String(trashQuery.data?.settings.retention_days ?? 7);
  const quotaGb =
    quotaDraft ??
    String(
      Math.round(
        ((trashQuery.data?.settings.quota_bytes ?? 20 * 1024 ** 3) / 1024 ** 3) * 10,
      ) / 10,
    );

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["trash"] });
    await queryClient.invalidateQueries({ queryKey: ["trash-summary"] });
    await queryClient.invalidateQueries({ queryKey: ["workbench"] });
  }

  async function restore(item: TrashItem) {
    if (readOnly) return;
    setBusy(`restore:${item.trash_id}`);
    setError("");
    setNotice("");
    try {
      const result = await restoreTrashItem(item.trash_id);
      setNotice([`已还原「${item.label}」。`, ...(result.warnings ?? [])].join(" "));
      selection.remove([item.trash_id]);
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  async function purge(item: TrashItem) {
    if (readOnly) return;
    setBusy(`purge:${item.trash_id}`);
    setError("");
    setNotice("");
    try {
      await purgeTrashItem(item.trash_id);
      setNotice(`已彻底删除「${item.label}」。`);
      selection.remove([item.trash_id]);
      setPurgeTarget(null);
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  async function purgeSelected() {
    if (readOnly || selection.selectedCount === 0) return;
    setBusy("purge:bulk");
    setError("");
    setNotice("");
    const failures: string[] = [];
    for (const item of selection.selectedRows) {
      try {
        await purgeTrashItem(item.trash_id);
        selection.remove([item.trash_id]);
      } catch (exc) {
        failures.push(
          `${item.label}：${exc instanceof Error ? exc.message : String(exc)}`,
        );
      }
    }
    setBulkPurge(false);
    setNotice(
      failures.length
        ? `已处理部分条目；失败：${failures.join("；")}`
        : "已彻底删除所选条目。",
    );
    await refresh();
    setBusy("");
  }

  async function restoreSelected() {
    if (readOnly || selection.selectedCount === 0) return;
    setBusy("restore:bulk");
    setError("");
    setNotice("");
    const warnings: string[] = [];
    for (const item of selection.selectedRows) {
      try {
        const result = await restoreTrashItem(item.trash_id);
        warnings.push(...(result.warnings ?? []));
        selection.remove([item.trash_id]);
      } catch (exc) {
        warnings.push(
          `${item.label}：${exc instanceof Error ? exc.message : String(exc)}`,
        );
      }
    }
    setNotice(["已处理所选条目。", ...warnings].join(" "));
    await refresh();
    setBusy("");
  }

  async function emptyAll() {
    if (readOnly) return;
    setBusy("empty");
    setError("");
    setNotice("");
    try {
      const result = await emptyTrash("清空回收站");
      setNotice(
        `已清空 ${formatNumber(result.purged)} 项，释放 ${formatBytes(result.bytes)}。${
          result.errors.length ? ` 失败：${result.errors.join("；")}` : ""
        }`,
      );
      selection.clear();
      setEmptyOpen(false);
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  async function saveSettings() {
    if (readOnly) return;
    setBusy("settings");
    setError("");
    setNotice("");
    try {
      const days = Math.max(1, Math.min(90, Number(retentionDays) || 7));
      const gb = Math.max(0, Number(quotaGb) || 0);
      const result = await saveTrashSettings({
        retention_days: days,
        quota_bytes: Math.round(gb * 1024 ** 3),
      });
      setRetentionDraft(String(result.settings.retention_days));
      setQuotaDraft(
        String(Math.round((result.settings.quota_bytes / 1024 ** 3) * 10) / 10),
      );
      setNotice("回收站设置已保存。");
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  const summary = trashQuery.data;
  const allVisibleSelected = selection.allSelected(items);
  const someVisibleSelected = selection.someSelected(items);

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="系统设置"
        title="回收站"
        description="删除记录默认进入回收站，保留 7 天后自动清除。清理过程数据和采集结果不会进入回收站。"
        actions={
          <Button
            type="button"
            variant="danger"
            onClick={() => setEmptyOpen(true)}
            disabled={readOnly || items.length === 0 || busy === "empty"}
          >
            <Trash2 size={14} aria-hidden="true" />
            清空回收站
          </Button>
        }
      />

      {error ? <ErrorNotice title="回收站操作失败" message={error} compact /> : null}
      {notice ? <InlineNotice tone="success">{notice}</InlineNotice> : null}

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-panel border border-line bg-surface px-4 py-3">
          <p className="text-xs text-ink-3">当前占用</p>
          <p className="mt-1 text-lg font-semibold text-ink tabular">
            {summary ? formatBytes(summary.bytes) : "—"}
          </p>
        </div>
        <div className="rounded-panel border border-line bg-surface px-4 py-3">
          <p className="text-xs text-ink-3">可还原条目</p>
          <p className="mt-1 text-lg font-semibold text-ink tabular">
            {summary ? formatNumber(items.length) : "—"}
          </p>
        </div>
        <div className="rounded-panel border border-line bg-surface px-4 py-3">
          <p className="text-xs text-ink-3">最近到期</p>
          <p className="mt-1 text-sm font-medium text-ink">
            {summary?.next_expires_at ? formatTime(summary.next_expires_at) : "—"}
          </p>
        </div>
        <div className="rounded-panel border border-line bg-surface px-4 py-3">
          <p className="text-xs text-ink-3">保留期限</p>
          <p className="mt-1 text-sm font-medium text-ink tabular">
            {summary ? `${summary.settings.retention_days} 天` : "—"}
          </p>
        </div>
      </section>

      {summary?.quota_exceeded ? (
        <InlineNotice tone="warning">
          回收站占用已超过容量提示阈值；可以彻底删除旧条目或清空回收站。
        </InlineNotice>
      ) : null}

      <section className="rounded-panel border border-line bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
          <div className="flex flex-wrap gap-1" role="tablist" aria-label="回收站类型">
            {KIND_FILTERS.map((filter) => (
              <button
                key={filter.key || "all"}
                type="button"
                role="tab"
                aria-selected={kind === filter.key}
                className={
                  kind === filter.key
                    ? "rounded-control bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent"
                    : "rounded-control px-2.5 py-1 text-xs text-ink-3 hover:bg-surface-muted hover:text-ink"
                }
                onClick={() => {
                  setKind(filter.key);
                  selection.clear();
                }}
              >
                {filter.label}
              </button>
            ))}
          </div>
          <p className="text-xs text-ink-3">
            {summary
              ? `共 ${formatNumber(items.length)} 项 · ${formatBytes(summary.bytes)}`
              : "正在读取…"}
          </p>
        </div>

        {trashQuery.isPending ? (
          <p className="px-4 py-8 text-sm text-ink-3" role="status">
            正在读取回收站…
          </p>
        ) : trashQuery.isError ? (
          <ErrorNotice
            title="读取回收站失败"
            message={
              trashQuery.error instanceof Error
                ? trashQuery.error.message
                : "无法读取回收站。"
            }
            compact
            onRetry={() => void trashQuery.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            title="回收站是空的"
            description="删除运行记录、任务或规则版本时选择“移入回收站”，条目会出现在这里。"
          />
        ) : (
          <>
            <div className="divide-y divide-line md:hidden">
              <div className="flex items-center gap-2 px-4 py-2 text-xs text-ink-3">
                <input
                  type="checkbox"
                  className="h-3.5 w-3.5 cursor-pointer accent-accent"
                  aria-label="选择全部回收站条目"
                  checked={allVisibleSelected}
                  onChange={() => selection.toggleVisible(items)}
                  ref={(element) => {
                    if (element) element.indeterminate = someVisibleSelected;
                  }}
                />
                <span>全选</span>
              </div>
              {items.map((item) => (
                <article key={item.trash_id} className="space-y-2 px-4 py-3">
                  <div className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-1 h-3.5 w-3.5 cursor-pointer accent-accent"
                      aria-label={`选择回收站条目 ${item.label}`}
                      checked={selection.isSelected(item)}
                      onChange={() => selection.toggle(item.trash_id)}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone="neutral" dot={false}>
                          {KIND_LABELS[item.kind]}
                        </Badge>
                        <p className="min-w-0 truncate font-medium text-ink">
                          {item.label}
                        </p>
                        <Badge
                          tone={item.status === "READY" ? "info" : "warning"}
                          dot={false}
                        >
                          {STATUS_LABELS[item.status] ?? item.status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-[11px] leading-5 text-ink-3">
                        删除 {formatTime(item.created_at)} · 保留至{" "}
                        {formatTime(item.expires_at)}
                      </p>
                      <p className="text-[11px] leading-5 text-ink-3">
                        占用 {formatBytes(item.bytes)}
                        {item.process_bytes
                          ? ` · 已释放过程数据 ${formatBytes(item.process_bytes)}`
                          : ""}
                      </p>
                      {item.error ? (
                        <p className="mt-1 text-[11px] leading-5 text-danger">
                          {item.error}
                        </p>
                      ) : null}
                    </div>
                  </div>
                  <div className="flex justify-end gap-1.5">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void restore(item)}
                      disabled={readOnly || Boolean(busy)}
                    >
                      <RotateCcw size={13} aria-hidden="true" />
                      还原
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-danger hover:bg-danger-soft hover:text-danger"
                      onClick={() => setPurgeTarget(item)}
                      disabled={readOnly || Boolean(busy)}
                    >
                      彻底删除
                    </Button>
                  </div>
                </article>
              ))}
            </div>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[820px] text-sm">
                <thead className="bg-surface-muted text-left text-[11px] text-ink-3">
                  <tr>
                    <th className="w-10 px-3 py-2">
                      <input
                        type="checkbox"
                        className="h-3.5 w-3.5 cursor-pointer accent-accent"
                        aria-label="选择全部回收站条目"
                        checked={allVisibleSelected}
                        onChange={() => selection.toggleVisible(items)}
                        ref={(element) => {
                          if (element) element.indeterminate = someVisibleSelected;
                        }}
                      />
                    </th>
                    <th className="px-3 py-2 font-medium">类型</th>
                    <th className="px-3 py-2 font-medium">名称</th>
                    <th className="px-3 py-2 font-medium">删除时间</th>
                    <th className="px-3 py-2 font-medium">保留至</th>
                    <th className="px-3 py-2 font-medium">占用</th>
                    <th className="px-3 py-2 font-medium">状态</th>
                    <th className="px-3 py-2 text-right font-medium">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {items.map((item) => (
                    <tr key={item.trash_id} className="align-top">
                      <td className="px-3 py-2.5">
                        <input
                          type="checkbox"
                          className="h-3.5 w-3.5 cursor-pointer accent-accent"
                          aria-label={`选择回收站条目 ${item.label}`}
                          checked={selection.isSelected(item)}
                          onChange={() => selection.toggle(item.trash_id)}
                        />
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge tone="neutral" dot={false}>
                          {KIND_LABELS[item.kind]}
                        </Badge>
                      </td>
                      <td className="px-3 py-2.5">
                        <p className="font-medium text-ink">{item.label}</p>
                        {item.summary.rule_version ? (
                          <p className="mt-0.5 font-mono text-[11px] text-ink-3">
                            {item.summary.rule_id}@{item.summary.rule_version}
                          </p>
                        ) : null}
                        {item.summary.runs ? (
                          <p className="mt-0.5 text-[11px] text-ink-3">
                            {formatNumber(item.summary.runs)} 个运行
                          </p>
                        ) : null}
                      </td>
                      <td className="px-3 py-2.5 text-xs text-ink-2">
                        {formatTime(item.created_at)}
                      </td>
                      <td className="px-3 py-2.5 text-xs text-ink-2">
                        {formatTime(item.expires_at)}
                      </td>
                      <td className="px-3 py-2.5 text-xs text-ink-2 tabular">
                        {formatBytes(item.bytes)}
                        {item.process_bytes ? (
                          <span className="mt-0.5 block text-[11px] text-ink-3">
                            已释放过程数据 {formatBytes(item.process_bytes)}
                          </span>
                        ) : null}
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge
                          tone={item.status === "READY" ? "info" : "warning"}
                          dot={false}
                        >
                          {STATUS_LABELS[item.status] ?? item.status}
                        </Badge>
                        {item.error ? (
                          <p className="mt-1 max-w-[180px] text-[11px] leading-5 text-danger">
                            {item.error}
                          </p>
                        ) : null}
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="flex justify-end gap-1.5">
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => void restore(item)}
                            disabled={readOnly || Boolean(busy)}
                          >
                            <RotateCcw size={13} aria-hidden="true" />
                            还原
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="text-danger hover:bg-danger-soft hover:text-danger"
                            onClick={() => setPurgeTarget(item)}
                            disabled={readOnly || Boolean(busy)}
                          >
                            彻底删除
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="rounded-panel border border-line bg-surface">
        <header className="border-b border-line px-4 py-3">
          <h2 className="text-sm font-semibold text-ink">保留与容量</h2>
          <p className="mt-1 text-xs leading-5 text-ink-3">
            到期条目由服务自动清除；容量阈值只提示，不自动删除。
          </p>
        </header>
        <div className="grid gap-4 px-4 py-4 sm:grid-cols-2">
          <label
            htmlFor="trash-retention-days"
            className="space-y-1.5 text-xs text-ink-2"
          >
            <span>保留天数（1–90）</span>
            <Input
              id="trash-retention-days"
              type="number"
              min={1}
              max={90}
              value={retentionDays}
              onChange={(event) => setRetentionDraft(event.target.value)}
              disabled={readOnly || busy === "settings"}
            />
          </label>
          <label htmlFor="trash-quota-gb" className="space-y-1.5 text-xs text-ink-2">
            <span>容量提示（GB，0 表示关闭）</span>
            <Input
              id="trash-quota-gb"
              type="number"
              min={0}
              step={0.5}
              value={quotaGb}
              onChange={(event) => setQuotaDraft(event.target.value)}
              disabled={readOnly || busy === "settings"}
            />
          </label>
        </div>
        <footer className="flex justify-end border-t border-line px-4 py-3">
          <Button
            type="button"
            onClick={() => void saveSettings()}
            disabled={readOnly || busy === "settings"}
          >
            {busy === "settings" ? "保存中…" : "保存设置"}
          </Button>
        </footer>
      </section>

      <BulkActionBar
        count={selection.selectedCount}
        noun="个回收站条目"
        actions={[
          {
            key: "restore",
            label: "还原所选",
            icon: <RotateCcw size={13} />,
            onClick: () => void restoreSelected(),
            disabled: readOnly,
          },
          {
            key: "purge",
            label: "彻底删除所选",
            danger: true,
            onClick: () => setBulkPurge(true),
            disabled: readOnly,
          },
        ]}
        onClear={selection.clear}
        busy={Boolean(busy)}
        busyAction={busy}
      />

      <TrashConfirmDialog
        key={purgeTarget?.trash_id ?? "purge-none"}
        open={Boolean(purgeTarget)}
        title="彻底删除回收站条目？"
        description={
          purgeTarget ? `「${purgeTarget.label}」及其文件将从磁盘删除，不能还原。` : ""
        }
        confirmLabel="彻底删除"
        phrase="彻底删除"
        busy={busy === `purge:${purgeTarget?.trash_id ?? ""}`}
        onOpenChange={(open) => {
          if (!open) setPurgeTarget(null);
        }}
        onConfirm={() => {
          if (purgeTarget) void purge(purgeTarget);
        }}
      />
      <TrashConfirmDialog
        key={`bulk-${bulkPurge}`}
        open={bulkPurge}
        title="彻底删除所选条目？"
        description={`将删除 ${selection.selectedCount} 个回收站条目及其文件，不能还原。`}
        confirmLabel="彻底删除所选"
        phrase="彻底删除"
        busy={busy === "purge:bulk"}
        onOpenChange={setBulkPurge}
        onConfirm={() => void purgeSelected()}
      />
      <TrashConfirmDialog
        key={`empty-${emptyOpen}`}
        open={emptyOpen}
        title="清空回收站？"
        description={`将删除 ${formatNumber(items.length)} 个条目及其文件，不能还原。`}
        confirmLabel="清空回收站"
        phrase="清空回收站"
        busy={busy === "empty"}
        onOpenChange={setEmptyOpen}
        onConfirm={() => void emptyAll()}
      />
    </div>
  );
}
