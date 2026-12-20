import * as Dialog from "@radix-ui/react-dialog";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { taskStatusLabel } from "../../lib/format";
import type { BatchReceipt } from "./useWorkbenchControl";

function outcome(row: BatchReceipt) {
  if (!row.opSeq) return "正在提交其他操作，本批跳过";
  const result = row.result;
  if (!result) return "提交中…";
  if (result.status === "rejected") return `未受理：${result.error.message}`;
  if (result.status === "unconfirmed") return `结果未确认：${result.reason}`;
  return `已受理 · ${taskStatusLabel(result.receipt.state, null)}`;
}

const columns: DataTableColumn<BatchReceipt>[] = [
  {
    key: "id",
    header: "运行编号",
    width: 310,
    cell: (row) => <span className="font-mono text-xs break-all">{row.taskId}</span>,
  },
  {
    key: "outcome",
    header: "请求回执",
    width: 320,
    cell: (row) => (
      <span className="break-words" data-p1-notice-item={row.taskId}>
        {outcome(row)}
      </span>
    ),
  },
];

export function WorkbenchControlResults({
  rows,
  open,
  onOpenChange,
}: {
  rows: BatchReceipt[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const done = rows.filter((row) => !row.opSeq || row.result).length;
  const count = (status: string) =>
    rows.filter((row) => row.result?.status === status).length;
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Trigger asChild>
        <Button size="sm" variant="secondary">
          查看暂停回执（{done}/{rows.length}）
        </Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed top-1/2 left-1/2 z-50 flex max-h-[92vh] w-[min(720px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay">
          <header className="space-y-1 border-b border-line px-4 py-3">
            <Dialog.Title className="text-sm font-semibold text-ink">
              批量暂停回执
            </Dialog.Title>
            <Dialog.Description className="text-xs text-ink-2">
              这里记录提交时的结果。请在最近运行中确认是否已暂停。
            </Dialog.Description>
          </header>
          <div className="min-h-0 overflow-y-auto p-4">
            <p role="status" className="mb-3 text-xs text-ink-2">
              已处理 {done}/{rows.length} · 已受理 {count("accepted")} · 未受理{" "}
              {count("rejected")} · 待确认 {count("unconfirmed")} · 跳过{" "}
              {rows.filter((row) => !row.opSeq).length}
            </p>
            <DataTable
              caption="批量暂停结果"
              columns={columns}
              rows={rows}
              rowKey={(row) => row.taskId}
              mobileCards
              mobileCardsBreakpoint={660}
              cardTitleKey="id"
              headerTopClassName="top-0"
              scrollerClassName="max-h-[46vh] overflow-y-auto"
            />
          </div>
          <footer className="flex justify-end border-t border-line px-4 py-3">
            <Dialog.Close asChild>
              <Button variant="secondary">关闭回执</Button>
            </Dialog.Close>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
