import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useQuery } from "@tanstack/react-query";
import {
  getWorkbenchProgress,
  type WorkbenchProgressResult,
  type WorkbenchRecentPage,
  type WorkbenchTreePayload,
} from "../../lib/api";
import {
  mergeWorkbenchProgressBatches,
  observeRecentProgress,
  observeTreeProgress,
  type WorkbenchProgressEntries,
} from "./workbenchLive";

export interface WorkbenchProgressCalibration {
  reason: "error" | "partial" | "missing" | "conflict" | "timeout";
  taskIds: string[];
  timedOut: boolean;
  message?: string;
}

interface ProgressQueryPayload {
  result: WorkbenchProgressResult;
  requestSeq: number;
  requestedIds: string[];
}

export interface UseWorkbenchProgressOptions {
  taskIds: string[];
  nextRequestSeq: () => number;
  recentPage?: WorkbenchRecentPage | null;
  recentRequestSeq?: number;
  treePage?: WorkbenchTreePayload | null;
  treeRequestSeq?: number;
  onCalibration?: (information: WorkbenchProgressCalibration) => void;
  refetchIntervalMs?: number;
}

export function useWorkbenchProgress({
  taskIds,
  nextRequestSeq,
  recentPage,
  recentRequestSeq = 0,
  treePage,
  treeRequestSeq = 0,
  onCalibration,
  refetchIntervalMs = 10_000,
}: UseWorkbenchProgressOptions) {
  const uniqueIds = useMemo(() => {
    const ids = new Set<string>();
    for (const id of taskIds) if (id) ids.add(id);
    return [...ids].sort();
  }, [taskIds]);
  const idsKey = uniqueIds.join("\u0000");
  const [entries, setEntries] = useState<WorkbenchProgressEntries>({});
  const entriesRef = useRef(entries);
  const requestedIdsRef = useRef<string[]>([]);
  const onCalibrationRef = useRef(onCalibration);
  const lastErrorAtRef = useRef(0);

  useLayoutEffect(() => {
    requestedIdsRef.current = uniqueIds;
  }, [idsKey, uniqueIds]);

  useLayoutEffect(() => {
    onCalibrationRef.current = onCalibration;
  }, [onCalibration]);

  const commitEntries = useCallback(
    (updater: (current: WorkbenchProgressEntries) => WorkbenchProgressEntries) => {
      const next = updater(entriesRef.current);
      if (next === entriesRef.current) return;
      entriesRef.current = next;
      setEntries(next);
    },
    [],
  );

  const query = useQuery<ProgressQueryPayload>({
    queryKey: ["workbench-progress", uniqueIds],
    queryFn: async ({ signal }) => {
      const requestSeq = nextRequestSeq();
      const result = await getWorkbenchProgress(uniqueIds, signal);
      return { result, requestSeq, requestedIds: uniqueIds };
    },
    enabled: uniqueIds.length > 0,
    refetchInterval: refetchIntervalMs,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    retry: false,
  });

  useLayoutEffect(() => {
    const active = new Set(uniqueIds);
    commitEntries((current) => {
      let changed = false;
      const next: WorkbenchProgressEntries = {};
      for (const [taskId, entry] of Object.entries(current)) {
        if (active.has(taskId)) next[taskId] = entry;
        else changed = true;
      }
      return changed ? next : current;
    });
  }, [idsKey, uniqueIds, commitEntries]);

  useLayoutEffect(() => {
    if (!recentPage || recentRequestSeq <= 0) return;
    const active = new Set(requestedIdsRef.current);
    if (!active.size) return;
    commitEntries((current) => {
      const observed = observeRecentProgress(current, recentPage, recentRequestSeq);
      let changed = false;
      const next: WorkbenchProgressEntries = {};
      for (const [taskId, entry] of Object.entries(observed.entries)) {
        if (active.has(taskId)) next[taskId] = entry;
        else changed = true;
      }
      if (!changed && observed.entries !== current) return observed.entries;
      return changed ? next : current;
    });
  }, [recentPage, recentRequestSeq, commitEntries]);

  useLayoutEffect(() => {
    if (!treePage || treeRequestSeq <= 0) return;
    const active = new Set(requestedIdsRef.current);
    if (!active.size) return;
    commitEntries((current) => {
      const observed = observeTreeProgress(current, treePage, treeRequestSeq);
      let changed = false;
      const next: WorkbenchProgressEntries = {};
      for (const [taskId, entry] of Object.entries(observed.entries)) {
        if (active.has(taskId)) next[taskId] = entry;
        else changed = true;
      }
      if (!changed && observed.entries !== current) return observed.entries;
      return changed ? next : current;
    });
  }, [treePage, treeRequestSeq, commitEntries]);

  useLayoutEffect(() => {
    const payload = query.data;
    if (!payload) return;
    const active = new Set(requestedIdsRef.current);
    if (!active.size) return;
    const merged = mergeWorkbenchProgressBatches(
      entriesRef.current,
      payload.result.batches,
      payload.requestSeq,
    );
    commitEntries((current) => {
      let changed = false;
      const next: WorkbenchProgressEntries = {};
      for (const [taskId, entry] of Object.entries(merged.entries)) {
        if (active.has(taskId)) next[taskId] = entry;
        else changed = true;
      }
      if (!changed && merged.entries !== current) return merged.entries;
      return changed ? next : current;
    });
    const conflicts = merged.conflicts.filter((taskId) => active.has(taskId));
    const failed = payload.result.failed_task_ids.filter((taskId) =>
      active.has(taskId),
    );
    const returned = new Set<string>();
    let sampledPositive = false;
    for (const batch of payload.result.batches) {
      if (!(Number(batch.sampled_at_ms) > 0)) continue;
      sampledPositive = true;
      for (const item of batch.items) returned.add(item.task_id);
    }
    const missing = sampledPositive
      ? payload.requestedIds.filter(
          (taskId) => active.has(taskId) && !returned.has(taskId),
        )
      : [];
    if (!failed.length && !missing.length && !conflicts.length) return;
    const reason: WorkbenchProgressCalibration["reason"] =
      failed.length > 0
        ? payload.result.timed_out
          ? "timeout"
          : "partial"
        : missing.length > 0
          ? "missing"
          : "conflict";
    onCalibrationRef.current?.({
      reason,
      taskIds: [...new Set([...failed, ...missing, ...conflicts])],
      timedOut: payload.result.timed_out,
      message: payload.result.failures[0]?.message,
    });
  }, [query.data, commitEntries]);

  useEffect(() => {
    const errorAt = query.errorUpdatedAt ?? 0;
    if (!query.isError || !errorAt || errorAt === lastErrorAtRef.current) return;
    lastErrorAtRef.current = errorAt;
    if (!requestedIdsRef.current.length) return;
    onCalibrationRef.current?.({
      reason: "error",
      taskIds: [...requestedIdsRef.current],
      timedOut: false,
      message: query.error instanceof Error ? query.error.message : String(query.error),
    });
  }, [query.errorUpdatedAt, query.error, query.isError]);

  return {
    entries,
    requestedIds: uniqueIds,
    isFetching: query.isFetching,
    error: query.error,
  };
}
