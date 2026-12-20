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
import { workbenchProgressPollMs } from "./workbenchPolling";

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
  selectedTaskId?: string | null;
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
  selectedTaskId,
  nextRequestSeq,
  recentPage,
  recentRequestSeq = 0,
  treePage,
  treeRequestSeq = 0,
  onCalibration,
  refetchIntervalMs,
}: UseWorkbenchProgressOptions) {
  const idsKey = useMemo(() => {
    const ids = new Set<string>();
    for (const id of taskIds) if (id) ids.add(id);
    return [...ids].sort().join("\u0000");
  }, [taskIds]);
  const uniqueIds = useMemo(() => (idsKey ? idsKey.split("\u0000") : []), [idsKey]);
  const selectedIds = useMemo(
    () =>
      selectedTaskId && uniqueIds.includes(selectedTaskId) ? [selectedTaskId] : [],
    [selectedTaskId, uniqueIds],
  );
  const selectedKey = selectedIds.join("\u0000");
  const visibleIds = useMemo(
    () =>
      selectedIds.length
        ? uniqueIds.filter((taskId) => taskId !== selectedTaskId)
        : uniqueIds,
    [selectedIds, selectedTaskId, uniqueIds],
  );
  const visibleKey = visibleIds.join("\u0000");

  const [entries, setEntries] = useState<WorkbenchProgressEntries>({});
  const entriesRef = useRef(entries);
  const requestedIdsRef = useRef<string[]>([]);
  const onCalibrationRef = useRef(onCalibration);
  const selectedErrorAtRef = useRef(0);
  const visibleErrorAtRef = useRef(0);
  const selectedFailuresRef = useRef(0);
  const visibleFailuresRef = useRef(0);
  const lastMissingCalibrationRef = useRef<{ key: string; at: number }>({
    key: "",
    at: 0,
  });

  useLayoutEffect(() => {
    requestedIdsRef.current = uniqueIds;
    selectedFailuresRef.current = 0;
    visibleFailuresRef.current = 0;
  }, [idsKey, selectedKey, visibleKey, uniqueIds]);

  useEffect(() => {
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

  const fetchProgress = useCallback(
    async (
      ids: string[],
      signal: AbortSignal,
      failuresRef: { current: number },
    ): Promise<ProgressQueryPayload> => {
      const requestSeq = nextRequestSeq();
      try {
        const result = await getWorkbenchProgress(ids, signal);
        if (!signal.aborted) failuresRef.current = 0;
        return { result, requestSeq, requestedIds: ids };
      } catch (error) {
        if (!signal.aborted) failuresRef.current += 1;
        throw error;
      }
    },
    [nextRequestSeq],
  );

  const selectedQuery = useQuery<ProgressQueryPayload>({
    queryKey: ["workbench-progress", "selected", selectedIds],
    queryFn: ({ signal }) => fetchProgress(selectedIds, signal, selectedFailuresRef),
    enabled: selectedIds.length > 0,
    refetchInterval: () => {
      if (!selectedIds.length) return false;
      if (refetchIntervalMs !== undefined) return refetchIntervalMs;
      return workbenchProgressPollMs({
        failures: selectedFailuresRef.current,
        tier: "selected",
      });
    },
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
    retry: false,
  });

  const visibleQuery = useQuery<ProgressQueryPayload>({
    queryKey: ["workbench-progress", "visible", visibleIds],
    queryFn: ({ signal }) => fetchProgress(visibleIds, signal, visibleFailuresRef),
    enabled: visibleIds.length > 0,
    refetchInterval: () => {
      if (!visibleIds.length) return false;
      if (refetchIntervalMs !== undefined) return refetchIntervalMs;
      return workbenchProgressPollMs({
        failures: visibleFailuresRef.current,
        tier: "visible",
      });
    },
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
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

  const ingestPayload = useCallback(
    (payload: ProgressQueryPayload | undefined) => {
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
      let shouldCalibrateMissing = false;
      if (missing.length) {
        const missingKey = [...missing].sort().join("\u0000");
        const now = Date.now();
        shouldCalibrateMissing =
          missingKey !== lastMissingCalibrationRef.current.key ||
          now - lastMissingCalibrationRef.current.at >= 10_000;
        if (shouldCalibrateMissing) {
          lastMissingCalibrationRef.current = { key: missingKey, at: now };
        }
      }
      if (!failed.length && !conflicts.length && !shouldCalibrateMissing) {
        return;
      }
      const reason: WorkbenchProgressCalibration["reason"] =
        failed.length > 0
          ? payload.result.timed_out
            ? "timeout"
            : "partial"
          : conflicts.length > 0
            ? "conflict"
            : "missing";
      onCalibrationRef.current?.({
        reason,
        taskIds: [
          ...new Set([
            ...failed,
            ...conflicts,
            ...(shouldCalibrateMissing ? missing : []),
          ]),
        ],
        timedOut: payload.result.timed_out,
        message: payload.result.failures[0]?.message,
      });
    },
    [commitEntries],
  );

  useLayoutEffect(() => {
    ingestPayload(selectedQuery.data);
  }, [ingestPayload, selectedQuery.data]);

  useLayoutEffect(() => {
    ingestPayload(visibleQuery.data);
  }, [ingestPayload, visibleQuery.data]);

  useEffect(() => {
    const errorAt = selectedQuery.errorUpdatedAt ?? 0;
    if (
      !selectedQuery.isError ||
      !errorAt ||
      errorAt === selectedErrorAtRef.current ||
      !selectedIds.length
    ) {
      return;
    }
    selectedErrorAtRef.current = errorAt;
    onCalibrationRef.current?.({
      reason: "error",
      taskIds: selectedIds,
      timedOut: false,
      message:
        selectedQuery.error instanceof Error
          ? selectedQuery.error.message
          : String(selectedQuery.error),
    });
  }, [
    selectedIds,
    selectedQuery.error,
    selectedQuery.errorUpdatedAt,
    selectedQuery.isError,
  ]);

  useEffect(() => {
    const errorAt = visibleQuery.errorUpdatedAt ?? 0;
    if (
      !visibleQuery.isError ||
      !errorAt ||
      errorAt === visibleErrorAtRef.current ||
      !visibleIds.length
    ) {
      return;
    }
    visibleErrorAtRef.current = errorAt;
    onCalibrationRef.current?.({
      reason: "error",
      taskIds: visibleIds,
      timedOut: false,
      message:
        visibleQuery.error instanceof Error
          ? visibleQuery.error.message
          : String(visibleQuery.error),
    });
  }, [
    visibleIds,
    visibleQuery.error,
    visibleQuery.errorUpdatedAt,
    visibleQuery.isError,
  ]);

  return {
    entries,
    requestedIds: uniqueIds,
    isFetching: selectedQuery.isFetching || visibleQuery.isFetching,
    error: selectedQuery.error ?? visibleQuery.error,
  };
}
