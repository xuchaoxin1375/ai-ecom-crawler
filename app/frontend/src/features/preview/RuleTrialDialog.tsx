/* eslint-disable jsx-a11y/no-noninteractive-tabindex -- The scrollable report needs a keyboard tab stop. */
import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";

import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { LoadingState } from "../../components/ui/LoadingState";
import { Tabs } from "../../components/ui/Tabs";
import {
  ApiError,
  testTaskRule,
  type RuleTrialCandidate,
  type RuleTrialResult,
  type RuleTrialScope,
} from "../../lib/api";
import { formatTime } from "../../lib/format";

const fields: Record<string, string> = {
  name: "商品名称",
  "price.amount": "价格",
  "price.currency": "币种",
  primary_image_url: "主图",
  source_url: "来源地址",
  description_html: "描述",
  brand: "品牌",
  category: "分类",
  options: "选项",
  id: "行编号",
};

const states: Record<string, string> = {
  selected: "已采用",
  selected_without_currency: "已采用，缺少对应币种",
  no_match: "未命中",
  no_value: "没有有效值",
  transform_rejected: "清洗拒绝",
  index_out_of_range: "脚本块序号超出范围",
  not_script_node: "目标不是脚本节点",
  payload_too_large: "内嵌 JSON 超过大小上限",
  invalid_json: "内嵌 JSON 无法解析",
  missing_path: "JSON 路径不存在",
  wrong_type: "字段类型不符",
  invalid_value: "取值不符合字段类型",
  json_ld_subject_unresolved: "无法确定商品主体",
  ambiguous_offer_currency: "报价币种有歧义",
  offer_currency_mismatch: "报价币种不符",
  unbound_offer_currency: "无法绑定报价币种",
  incomparable_offer_units: "计价单位不可比",
  no_eligible_offer: "没有适用报价",
  no_positive_offer: "没有正价报价",
  no_compatible_currency: "未找到匹配的币种",
  not_selected: "未采用",
};

const validationLabels: Record<string, string> = {
  challenge_page: "归档内容是访问验证页",
  zero_or_missing_price: "价格为空或不是正数",
  invalid_currency: "币种代码无效",
  no_rows_matched: "未匹配到任何行",
  no_row_candidates: "没有可用的商品候选",
};

const rowStates: Record<string, string> = {
  candidate: "候选",
  duplicate_link: "重复链接",
  missing_link: "缺少链接",
  out_of_scope_link: "链接超出范围",
  invalid_link: "链接无效",
};

const scopeItems = [
  { key: "product", label: "商品页字段" },
  { key: "rows", label: "列表行" },
] as const;

function validationLabel(code: string): string {
  const field = Object.keys(fields).find(
    (key) =>
      key.replace(".", "_") === code.replace(/^(missing_|assertion_failed_)/, ""),
  );
  if (field && code.startsWith("missing_")) return `缺少${fields[field]}`;
  if (field && code.startsWith("assertion_failed_"))
    return `${fields[field]}未通过规则断言`;
  return validationLabels[code] ?? code;
}

interface ArchiveSample {
  taskId: string;
  url: string;
  fetchedAt: string;
  archiveSha256: string;
}

interface CandidateRow {
  id: string;
  rowLabel?: string;
  rowStatus?: string;
  field: string;
  candidate?: RuleTrialCandidate;
  quotePath?: string;
  value?: string | number | null;
}

const fieldColumn: DataTableColumn<CandidateRow> = {
  key: "field",
  header: "字段",
  width: 115,
  cell: (row) => fields[row.field] ?? row.field,
};

const sourceColumn: DataTableColumn<CandidateRow> = {
  key: "source",
  header: "候选来源",
  width: 225,
  cell: (row) => (
    <span className="break-all">
      {row.candidate?.source ?? row.candidate?.extractor ?? "无候选"}
      {row.quotePath ? (
        <span className="block font-mono text-xs text-ink-2">{row.quotePath}</span>
      ) : null}
    </span>
  ),
};

const matchesColumn: DataTableColumn<CandidateRow> = {
  key: "matches",
  header: "命中数",
  width: 75,
  cell: (row) => row.candidate?.matches ?? "—",
};

const statusColumn: DataTableColumn<CandidateRow> = {
  key: "status",
  header: "结果",
  width: 155,
  cell: (row) =>
    row.candidate ? (states[row.candidate.status] ?? row.candidate.status) : "无取值",
};

const productColumns: DataTableColumn<CandidateRow>[] = [
  fieldColumn,
  sourceColumn,
  matchesColumn,
  statusColumn,
];

const rowColumns: DataTableColumn<CandidateRow>[] = [
  {
    key: "row",
    header: "行",
    width: 70,
    cell: (row) => row.rowLabel ?? "—",
  },
  {
    key: "rowStatus",
    header: "行状态",
    width: 100,
    cell: (row) => row.rowStatus ?? "—",
  },
  fieldColumn,
  sourceColumn,
  matchesColumn,
  statusColumn,
];

const previewColumn: DataTableColumn<CandidateRow> = {
  key: "values",
  header: "取值预览",
  width: 220,
  cell: ({ candidate, value }) => {
    const { before, after } = candidate ?? {};
    return (
      <div className="space-y-1 break-words">
        {before != null && before !== after && <div>处理前 {before}</div>}
        {after != null && after !== value && <div>处理后 {after}</div>}
        {value != null && <div>最终值 {value}</div>}
      </div>
    );
  },
};

function productRowsFrom(data: RuleTrialResult | undefined): CandidateRow[] {
  return Object.entries(data?.fields ?? {}).flatMap(
    ([field, report]): CandidateRow[] =>
      report.candidates.length > 0
        ? report.candidates.map((candidate, index) => {
            const selected = ["selected", "selected_without_currency"].includes(
              candidate.status,
            );
            return {
              id: `${field}-${index}`,
              field,
              candidate,
              quotePath: selected ? report.quote_path?.join(".") : undefined,
              value: selected ? report.value : undefined,
            };
          })
        : [{ id: field, field }],
  );
}

function rowRowsFrom(data: RuleTrialResult | undefined): CandidateRow[] {
  return (data?.rows?.items ?? []).flatMap((item): CandidateRow[] => {
    const rowLabel = `#${item.row_index + 1}`;
    const rowStatus = rowStates[item.status] ?? item.status;
    const reports = Object.entries(item.fields);
    if (reports.length === 0) {
      return [
        {
          id: `row-${item.row_index}`,
          rowLabel,
          rowStatus,
          field: "—",
        },
      ];
    }
    return reports.flatMap(([field, report]) =>
      report.candidates.length > 0
        ? report.candidates.map((candidate, index) => {
            const selected = ["selected", "selected_without_currency"].includes(
              candidate.status,
            );
            return {
              id: `${item.row_index}-${field}-${index}`,
              rowLabel,
              rowStatus,
              field,
              candidate,
              quotePath: selected ? report.quote_path?.join(".") : undefined,
              value: selected ? report.value : undefined,
            };
          })
        : [
            {
              id: `${item.row_index}-${field}`,
              rowLabel,
              rowStatus,
              field,
            },
          ],
    );
  });
}

function rowSummary(data: RuleTrialResult): string | null {
  const rows = data.rows;
  if (!rows) return null;
  const parts = [`匹配 ${rows.matched} 行，候选 ${rows.candidates} 个`];
  for (const [key, value] of Object.entries(rows.stats)) {
    if (key === "candidates" || !value) continue;
    parts.push(`${rowStates[key] ?? key} ${value}`);
  }
  if (rows.truncated) parts.push(`仅显示前 ${rows.shown} 行`);
  return parts.join("；");
}

function RuleTrialReport({
  sample,
  scope,
  onScopeChange,
}: {
  sample: ArchiveSample;
  scope: RuleTrialScope;
  onScopeChange: (scope: RuleTrialScope) => void;
}) {
  const [showValues, setShowValues] = useState(false);
  const result = useQuery({
    queryKey: [
      "task-rule-test",
      sample.taskId,
      sample.url,
      sample.archiveSha256,
      sample.fetchedAt,
      showValues,
      scope,
    ],
    queryFn: () => testTaskRule({ ...sample, showValues, scope }),
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    gcTime: 0,
    placeholderData: (previousData, previousQuery) =>
      previousQuery?.queryKey.at(-1) === scope ? previousData : undefined,
  });
  const isRows = scope === "rows";
  const data = result.data;
  const rows = isRows ? rowRowsFrom(data) : productRowsFrom(data);
  const summary = isRows && data ? rowSummary(data) : null;
  const tableColumns = isRows ? rowColumns : productColumns;

  return (
    <div className="space-y-3" aria-busy={result.isFetching}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Tabs
          items={scopeItems}
          value={scope}
          onChange={onScopeChange}
          ariaLabel="试跑范围"
          size="sm"
        />
        {data && rows.length > 0 && (
          <Button
            variant="secondary"
            size="sm"
            disabled={result.isFetching}
            onClick={() => setShowValues(!showValues)}
          >
            {showValues ? "隐藏取值" : "显示取值预览"}
          </Button>
        )}
      </div>
      {result.isPending ? (
        <LoadingState label="正在试跑归档页面…" />
      ) : result.isError ? (
        <div className="space-y-2">
          <p role="alert">
            {result.error instanceof ApiError
              ? result.error.message
              : "暂时无法试跑该归档。"}
          </p>
          <Button variant="secondary" size="sm" onClick={() => void result.refetch()}>
            重试
          </Button>
        </div>
      ) : data ? (
        <>
          <p role="status">
            <strong>
              {isRows
                ? data.ok
                  ? "行提取通过"
                  : "行提取未通过"
                : data.ok
                  ? "校验通过"
                  : "校验未通过"}
            </strong>
            <span className="ml-2 break-all text-ink-2">
              {data.rule_id}@{data.rule_version}
            </span>
            <span className="ml-2 whitespace-nowrap text-ink-2">
              {formatTime(data.fetched_at)}
            </span>
          </p>
          {summary ? <p className="text-xs text-ink-2">{summary}</p> : null}
          {data.validation_reasons.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-5 text-danger">
              {data.validation_reasons.map((reason) => (
                <li key={reason}>{validationLabel(reason)}</li>
              ))}
            </ul>
          )}
          {rows.length > 0 && (
            <DataTable
              caption={isRows ? "规则试跑列表行明细" : "规则试跑字段明细"}
              rows={rows}
              columns={showValues ? [...tableColumns, previewColumn] : tableColumns}
              rowKey={(row) => row.id}
              mobileCards
              cardTitleKey={isRows ? "rowLabel" : "field"}
              headerTopClassName="top-0"
            />
          )}
        </>
      ) : null}
    </div>
  );
}

export function RuleTrialDialog({
  sample,
  loading,
}: {
  sample: ArchiveSample | null;
  loading: boolean;
}) {
  const [scope, setScope] = useState<RuleTrialScope>("product");
  return (
    <Dialog.Root>
      <Dialog.Trigger asChild>
        <Button variant="secondary" size="sm">
          规则试跑
        </Button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed top-1/2 left-1/2 z-50 flex max-h-[92vh] w-[min(860px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay">
          <header className="space-y-1 border-b border-line px-4 py-3">
            <Dialog.Title className="text-sm font-semibold text-ink">
              规则试跑
            </Dialog.Title>
            <Dialog.Description className="text-xs text-ink-2">
              使用当前运行的网页归档和绑定的规则版本。
            </Dialog.Description>
          </header>
          <div
            role="region"
            aria-label="试跑结果"
            tabIndex={0}
            className="min-h-0 overflow-y-auto p-4 text-sm focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
          >
            {loading ? (
              <LoadingState label="正在读取原页归档信息…" />
            ) : sample ? (
              <RuleTrialReport
                key={`${sample.archiveSha256}:${sample.fetchedAt}`}
                sample={sample}
                scope={scope}
                onScopeChange={setScope}
              />
            ) : (
              <p>
                当前运行没有可用的网页归档。需要新样本时，可开启原页归档后重新试采。
              </p>
            )}
          </div>
          <footer className="flex justify-end border-t border-line px-4 py-3">
            <Dialog.Close asChild>
              <Button variant="secondary">关闭试跑</Button>
            </Dialog.Close>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
