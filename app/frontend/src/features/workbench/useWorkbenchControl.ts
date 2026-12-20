import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  getTask,
  requestTaskControl,
  type TaskControlResult,
  type WorkbenchRecentPage,
  type WorkbenchStatePayload,
  type WorkbenchTreePayload,
} from "../../lib/api";
import {
  controlAcknowledgementMessage,
  controlActionLabel,
  isTerminalTaskState,
  type WorkbenchControlEntry,
  type WorkbenchTaskControlAction,
} from "./workbenchLive";
import { WORKBENCH_STATE_KEY } from "./useWorkbenchState";
import { controlTargetReached, extendFastConfirmDeadline } from "./workbenchPolling";

export async function collectRunningTaskIds(
  fetchPage: (params: {
    scope: "running";
    limit: number;
    offset: number;
  }) => Promise<WorkbenchRecentPage>,
): Promise<string[]> {
  const taskIds: string[] = [];
  const seen = new Set<string>();
  let offset = 0;
  const limit = 200;
  while (true) {
    const page = await fetchPage({ scope: "running", limit, offset });
    let added = 0;
    for (const item of page.items) {
      if (seen.has(item.task_id)) continue;
      seen.add(item.task_id);
      taskIds.push(item.task_id);
      added += 1;
    }
    const total = Number(page.total ?? page.counts?.running ?? taskIds.length);
    offset += page.items.length;
    if (!page.items.length || added === 0 || offset >= total) break;
  }
  return taskIds;
}

export interface WorkbenchControlOptions {
  readOnly: boolean;
  showToast: (tone: "success" | "error" | "info", text: string) => void;
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  const text = String(error);
  return text || "请求被拒绝";
}

interface TaskStateLookup {
  current_run?: { task_id: string; state: string } | null;
  latest_sample_run?: { task_id: string; state: string } | null;
}

function stateFromLookup(
  lookup: TaskStateLookup | null | undefined,
  taskId: string,
): string | null {
  if (!lookup) return null;
  if (lookup.current_run?.task_id === taskId) return lookup.current_run.state;
  if (lookup.latest_sample_run?.task_id === taskId) {
    return lookup.latest_sample_run.state;
  }
  return null;
}

function treeTaskState(
  payload: WorkbenchTreePayload | null | undefined,
  taskId: string,
): string | null {
  if (!payload) return null;
  for (const node of payload.nodes) {
    if (node.node_type !== "task") continue;
    const state = stateFromLookup(node, taskId);
    if (state) return state;
  }
  return null;
}

function statePayloadTaskState(
  payload: WorkbenchStatePayload | null | undefined,
  taskId: string,
): string | null {
  if (!payload) return null;
  for (const node of payload.nodes) {
    const state = stateFromLookup(node, taskId);
    if (state) return state;
  }
  return null;
}

export function useWorkbenchControl({ readOnly, showToast }: WorkbenchControlOptions) {
  const queryClient = useQueryClient();
  const [entries, setEntries] = useState<Record<string, WorkbenchControlEntry>>({});
  const entriesRef = useRef(entries);
  const opSeqRef = useRef(0);
  const fetchSeqRef = useRef(0);
  const lastStateUpdatedAtRef = useRef(
    queryClient.getQueryState(WORKBENCH_STATE_KEY)?.dataUpdatedAt ?? 0,
  );

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVisibilityChange = () => {
      if (document.visibilityState !== "hidden") return;
      const current = entriesRef.current;
      let changed = false;
      const next: Record<string, WorkbenchControlEntry> = {};
      for (const [taskId, entry] of Object.entries(current)) {
        if (entry.fastConfirmUntil) {
          next[taskId] = { ...entry, fastConfirmUntil: 0 };
          changed = true;
        } else {
          next[taskId] = entry;
        }
      }
      if (!changed) return;
      entriesRef.current = next;
      setEntries(next);
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => document.removeEventListener("visibilitychange", onVisibilityChange);
  }, []);

  function commitEntries(
    updater: (
      current: Record<string, WorkbenchControlEntry>,
    ) => Record<string, WorkbenchControlEntry>,
  ): void {
    const next = updater(entriesRef.current);
    if (next === entriesRef.current) return;
    entriesRef.current = next;
    setEntries(next);
  }

  function patchEntry(
    taskId: string,
    patch: Partial<WorkbenchControlEntry>,
    expectedOpSeq?: number,
  ): void {
    commitEntries((current) => {
      const existing = current[taskId];
      if (!existing) return current;
      if (expectedOpSeq !== undefined && existing.opSeq !== expectedOpSeq) {
        return current;
      }
      return { ...current, [taskId]: { ...existing, ...patch } };
    });
  }

  function removeEntry(taskId: string, expectedOpSeq?: number): void {
    commitEntries((current) => {
      const existing = current[taskId];
      if (!existing) return current;
      if (expectedOpSeq !== undefined && existing.opSeq !== expectedOpSeq) {
        return current;
      }
      const next = { ...current };
      delete next[taskId];
      return next;
    });
  }

  function setAllEntries(entriesToSet: Record<string, WorkbenchControlEntry>): void {
    entriesRef.current = entriesToSet;
    setEntries(entriesToSet);
  }

  function beginQueryFetch(): number {
    fetchSeqRef.current += 1;
    return fetchSeqRef.current;
  }

  function cacheKnownState(taskId: string): string | null {
    const override = entriesRef.current[taskId]?.receiptState;
    if (override) return override;
    const tree = queryClient.getQueryData<WorkbenchTreePayload>(["workbench-tree"]);
    const treeState = treeTaskState(tree, taskId);
    if (treeState) return treeState;
    const recentPages = queryClient.getQueriesData<WorkbenchRecentPage>({
      queryKey: ["workbench-recent"],
    });
    for (const [, page] of recentPages) {
      const item = page?.items.find((candidate) => candidate.task_id === taskId);
      if (item) return item.state;
    }
    return statePayloadTaskState(
      queryClient.getQueryData<WorkbenchStatePayload>(WORKBENCH_STATE_KEY),
      taskId,
    );
  }

  function calibrateQueries(mode: "full" | "accepted" = "full"): Promise<void> {
    const keys: ReadonlyArray<readonly unknown[]> = [
      ["workbench-tree"],
      ["workbench-recent"],
      ["workbench-progress"],
      ["workbench-task-runs"],
      WORKBENCH_STATE_KEY,
    ];
    // Cancel synchronously, then start the refetches in the same tick so their
    // request sequence predates any failure notice from the detail readback.
    for (const queryKey of keys) {
      void queryClient.cancelQueries({ queryKey });
    }
    const refetchKeys =
      mode === "accepted" ? [["workbench-progress"], WORKBENCH_STATE_KEY] : keys;
    return Promise.all(
      refetchKeys.map((queryKey) =>
        queryClient.invalidateQueries({ queryKey, refetchType: "active" }),
      ),
    ).then(() => undefined);
  }

  async function backgroundReadback(
    taskId: string,
    action: WorkbenchTaskControlAction,
    opSeq: number,
    wasUnconfirmed: boolean,
  ): Promise<void> {
    const readbackSeq = beginQueryFetch();
    try {
      const summary = await getTask(taskId);
      if (!summary || summary.task_id !== taskId) {
        throw new Error("回执运行 ID 不符");
      }
      const existing = entriesRef.current[taskId];
      if (!existing || existing.opSeq !== opSeq) return;
      if (readbackSeq < existing.stateSeq) return;
      patchEntry(
        taskId,
        {
          phase: "accepted",
          action,
          receiptState: summary.state,
          notice: null,
          noticeSeq: 0,
          stateSeq: readbackSeq,
          fastConfirmUntil: controlTargetReached(action, summary.state)
            ? 0
            : (existing?.fastConfirmUntil ?? 0),
        },
        opSeq,
      );
    } catch {
      const existing = entriesRef.current[taskId];
      if (!existing || existing.opSeq !== opSeq) return;
      const noticeSeq = beginQueryFetch();
      patchEntry(
        taskId,
        {
          notice: {
            tone: "warning",
            text: wasUnconfirmed ? "结果未确认，状态待确认" : "已受理，状态待确认",
            dismissible: false,
          },
          noticeSeq,
        },
        opSeq,
      );
      if (!wasUnconfirmed) {
        showToast("info", "已受理，状态待确认。");
      }
    }
  }

  function acceptReceipt(
    taskId: string,
    action: WorkbenchTaskControlAction,
    receiptState: string,
    opSeq: number,
  ): "accepted" | "stale" {
    const known = cacheKnownState(taskId);
    if (isTerminalTaskState(known) && !isTerminalTaskState(receiptState)) {
      removeEntry(taskId, opSeq);
      showToast(
        "info",
        `${controlActionLabel(action)}请求已受理；运行已进入终态，以最新状态为准。`,
      );
      return "stale";
    }
    const acceptSeq = beginQueryFetch();
    const stateUpdatedAt =
      queryClient.getQueryState(WORKBENCH_STATE_KEY)?.dataUpdatedAt ?? 0;
    lastStateUpdatedAtRef.current = Math.max(
      lastStateUpdatedAtRef.current,
      stateUpdatedAt,
    );
    const existing = entriesRef.current[taskId];
    patchEntry(
      taskId,
      {
        phase: "accepted",
        action,
        receiptState,
        notice: null,
        stateSeq: acceptSeq,
        noticeSeq: 0,
        stateBaselineUpdatedAt: stateUpdatedAt,
        fastConfirmUntil: controlTargetReached(action, receiptState)
          ? 0
          : extendFastConfirmDeadline(Date.now(), existing?.fastConfirmUntil ?? 0),
      },
      opSeq,
    );
    return "accepted";
  }

  function markRejected(
    taskId: string,
    action: WorkbenchTaskControlAction,
    message: string,
    opSeq: number,
  ): void {
    patchEntry(
      taskId,
      {
        phase: "rejected",
        action,
        receiptState: null,
        notice: {
          tone: "danger",
          text: `未受理：${message}`,
          dismissible: true,
        },
        noticeSeq: beginQueryFetch(),
        stateSeq: 0,
        fastConfirmUntil: 0,
      },
      opSeq,
    );
  }

  function markUnconfirmed(
    taskId: string,
    action: WorkbenchTaskControlAction,
    opSeq: number,
  ): void {
    const existing = entriesRef.current[taskId];
    patchEntry(
      taskId,
      {
        phase: "unconfirmed",
        action,
        receiptState: null,
        notice: {
          tone: "warning",
          text: "结果未确认，正在核对运行状态",
          dismissible: false,
        },
        noticeSeq: Number.MAX_SAFE_INTEGER,
        stateSeq: 0,
        fastConfirmUntil: extendFastConfirmDeadline(
          Date.now(),
          existing?.fastConfirmUntil ?? 0,
        ),
      },
      opSeq,
    );
  }

  async function controlTask(
    task: { task_id: string },
    action: WorkbenchTaskControlAction,
  ): Promise<TaskControlResult | null> {
    if (readOnly) {
      showToast("error", "只读预览不能控制运行。");
      return null;
    }
    const taskId = task.task_id;
    if (entriesRef.current[taskId]?.phase === "submitting") return null;
    const opSeq = ++opSeqRef.current;
    const stateBaseline =
      queryClient.getQueryState(WORKBENCH_STATE_KEY)?.dataUpdatedAt ?? 0;
    setAllEntries({
      ...entriesRef.current,
      [taskId]: {
        taskId,
        action,
        opSeq,
        phase: "submitting",
        receiptState: null,
        notice: null,
        stateSeq: 0,
        noticeSeq: 0,
        stateBaselineUpdatedAt: stateBaseline,
        fastConfirmUntil: 0,
      },
    });

    const outcome = await requestTaskControl(taskId, action);
    const current = entriesRef.current[taskId];
    if (!current || current.opSeq !== opSeq) return outcome;
    if (outcome.status === "rejected") {
      const message = errorMessage(outcome.error);
      markRejected(taskId, action, message, opSeq);
      showToast("error", `${controlActionLabel(action)}未受理：${message}`);
      void calibrateQueries();
      return outcome;
    }
    if (outcome.status === "unconfirmed") {
      markUnconfirmed(taskId, action, opSeq);
      showToast("info", `${controlActionLabel(action)}结果未确认，正在核对运行状态。`);
      void calibrateQueries();
      void backgroundReadback(taskId, action, opSeq, true);
      return outcome;
    }
    const receiptState = outcome.receipt.state;
    const accepted = acceptReceipt(taskId, action, receiptState, opSeq);
    if (accepted === "accepted") {
      showToast("success", controlAcknowledgementMessage(action, receiptState));
      void calibrateQueries(
        controlTargetReached(action, receiptState) ? "full" : "accepted",
      );
      void backgroundReadback(taskId, action, opSeq, false);
    } else {
      void calibrateQueries("full");
    }
    return outcome;
  }

  async function controlTasks(
    taskIds: string[],
    action: WorkbenchTaskControlAction,
  ): Promise<void> {
    if (readOnly) {
      showToast("error", "只读预览不能控制运行。");
      return;
    }
    const unique = [...new Set(taskIds.filter(Boolean))];
    const runnable = unique.filter(
      (taskId) => entriesRef.current[taskId]?.phase !== "submitting",
    );
    if (!runnable.length) return;
    const stateBaseline =
      queryClient.getQueryState(WORKBENCH_STATE_KEY)?.dataUpdatedAt ?? 0;
    const nextEntries = { ...entriesRef.current };
    const opSeqs = new Map<string, number>();
    for (const taskId of runnable) {
      const opSeq = ++opSeqRef.current;
      opSeqs.set(taskId, opSeq);
      nextEntries[taskId] = {
        taskId,
        action,
        opSeq,
        phase: "submitting",
        receiptState: null,
        notice: null,
        stateSeq: 0,
        noticeSeq: 0,
        stateBaselineUpdatedAt: stateBaseline,
        fastConfirmUntil: 0,
      };
    }
    setAllEntries(nextEntries);

    let calibrationStarted = false;
    function startCalibration(): void {
      if (calibrationStarted) return;
      calibrationStarted = true;
      void calibrateQueries();
    }

    const settled = await Promise.all(
      runnable.map(async (taskId) => {
        const opSeq = opSeqs.get(taskId) ?? 0;
        const outcome = await requestTaskControl(taskId, action);
        const current = entriesRef.current[taskId];
        if (!current || current.opSeq !== opSeq) return { taskId, outcome };
        if (outcome.status === "rejected") {
          markRejected(taskId, action, errorMessage(outcome.error), opSeq);
          startCalibration();
          return { taskId, outcome };
        }
        if (outcome.status === "unconfirmed") {
          markUnconfirmed(taskId, action, opSeq);
          startCalibration();
          void backgroundReadback(taskId, action, opSeq, true);
          return { taskId, outcome };
        }
        const accepted = acceptReceipt(taskId, action, outcome.receipt.state, opSeq);
        if (accepted === "accepted") {
          void backgroundReadback(taskId, action, opSeq, false);
        }
        startCalibration();
        return { taskId, outcome };
      }),
    );

    const accepted = settled.filter((item) => item.outcome.status === "accepted");
    const rejected = settled
      .filter(
        (
          item,
        ): item is {
          taskId: string;
          outcome: Extract<TaskControlResult, { status: "rejected" }>;
        } => item.outcome.status === "rejected",
      )
      .map((item) => ({
        taskId: item.taskId,
        message: errorMessage(item.outcome.error),
      }));
    const unconfirmed = settled
      .filter(
        (
          item,
        ): item is {
          taskId: string;
          outcome: Extract<TaskControlResult, { status: "unconfirmed" }>;
        } => item.outcome.status === "unconfirmed",
      )
      .map((item) => ({ taskId: item.taskId, reason: item.outcome.reason }));
    const skipped = unique.length - runnable.length;
    const label = controlActionLabel(action);
    const parts: string[] = [];
    if (accepted.length) parts.push(`已受理${label} ${accepted.length} 个运行`);
    if (rejected.length) {
      parts.push(
        `未受理 ${rejected.length} 个（${rejected
          .map((item) => `${item.taskId}：${item.message}`)
          .join("；")}）`,
      );
    }
    if (unconfirmed.length) {
      parts.push(
        `结果未确认 ${unconfirmed.length} 个（${unconfirmed
          .map((item) => `${item.taskId}：${item.reason}`)
          .join("；")}）`,
      );
    }
    if (skipped) parts.push(`另有 ${skipped} 个正在提交，未重复发起`);
    if (!parts.length) return;
    const tone =
      accepted.length === runnable.length && !rejected.length && !unconfirmed.length
        ? "success"
        : accepted.length === 0 && rejected.length > 0 && !unconfirmed.length
          ? "error"
          : "info";
    showToast(tone, `${parts.join("；")}。`);
  }

  function dismissNotice(taskId: string): void {
    const entry = entriesRef.current[taskId];
    if (!entry || !entry.notice?.dismissible) return;
    if (entry.phase === "rejected") {
      removeEntry(taskId, entry.opSeq);
      return;
    }
    patchEntry(taskId, { notice: null, noticeSeq: 0 }, entry.opSeq);
  }

  function applySourceUpdate(
    taskIdToState: Map<string, string>,
    seq: number,
    source: "tree" | "recent" | "state",
  ): void {
    if (!seq || !taskIdToState.size) return;
    const currentEntries = entriesRef.current;
    if (!Object.keys(currentEntries).length) return;
    const updates: Array<{
      taskId: string;
      opSeq: number;
      patch: Partial<WorkbenchControlEntry>;
      remove?: boolean;
    }> = [];
    for (const entry of Object.values(currentEntries)) {
      if (entry.phase === "rejected") continue;
      const state = taskIdToState.get(entry.taskId);
      if (!state) continue;
      if (entry.phase === "submitting") {
        if (isTerminalTaskState(state)) {
          updates.push({
            taskId: entry.taskId,
            opSeq: entry.opSeq,
            patch: {},
            remove: true,
          });
        }
        continue;
      }
      const patch: Partial<WorkbenchControlEntry> = {};
      if (seq > entry.stateSeq) {
        patch.phase = "accepted";
        patch.receiptState = state;
        patch.stateSeq = seq;
        if (entry.action && controlTargetReached(entry.action, state)) {
          patch.fastConfirmUntil = 0;
        }
      }
      if (
        entry.notice &&
        (entry.noticeSeq === 0 || seq > entry.noticeSeq) &&
        (source !== "state" || state !== entry.receiptState)
      ) {
        patch.notice = null;
        patch.noticeSeq = 0;
      }
      if (Object.keys(patch).length) {
        updates.push({ taskId: entry.taskId, opSeq: entry.opSeq, patch });
      }
    }
    if (!updates.length) return;
    let completed = false;
    commitEntries((current) => {
      let changed = false;
      const next = { ...current };
      for (const update of updates) {
        const existing = next[update.taskId];
        if (!existing || existing.opSeq !== update.opSeq) continue;
        if (update.remove) {
          delete next[update.taskId];
        } else {
          next[update.taskId] = { ...existing, ...update.patch };
        }
        changed = true;
        if (update.remove) completed = true;
      }
      return changed ? next : current;
    });
    if (completed) {
      showToast("info", "运行已进入终态，以最新状态为准。");
    }
  }

  function reconcileTreeData(
    payload: WorkbenchTreePayload | null | undefined,
    seq: number,
  ): void {
    if (!payload) return;
    const states = new Map<string, string>();
    for (const node of payload.nodes) {
      if (node.node_type !== "task") continue;
      for (const run of [node.current_run, node.latest_sample_run]) {
        if (run) states.set(run.task_id, run.state);
      }
    }
    applySourceUpdate(states, seq, "tree");
  }

  function reconcileRecentData(
    payload: WorkbenchRecentPage | null | undefined,
    seq: number,
  ): void {
    if (!payload) return;
    const states = new Map<string, string>();
    for (const item of payload.items) states.set(item.task_id, item.state);
    applySourceUpdate(states, seq, "recent");
  }

  function reconcileStateData(
    payload: WorkbenchStatePayload | null | undefined,
    seq: number,
  ): void {
    if (!payload) return;
    const states = new Map<string, string>();
    for (const node of payload.nodes) {
      for (const run of [node.current_run, node.latest_sample_run]) {
        if (run) states.set(run.task_id, run.state);
      }
    }
    applySourceUpdate(states, seq, "state");
  }

  return {
    entries,
    isBusy: (taskId: string) => entriesRef.current[taskId]?.phase === "submitting",
    controlTask,
    controlTasks,
    dismissNotice,
    reconcileTreeData,
    reconcileRecentData,
    reconcileStateData,
    beginQueryFetch,
  };
}
