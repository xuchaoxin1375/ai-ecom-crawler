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
import { LIVE_RUN_STATES } from "./workbenchPageModel";
import { failureBackoffMs, workbenchProgressPollMs } from "./workbenchPolling";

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
  retainUntilCalibrated?: boolean;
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
  retainUntilCalibrated,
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
  const retryById = useRef(new Map<string, { failures: number; retryAt: number }>());
  const missingCalibration = useRef(new Map<string, number>());
  // Keep the last accepted counts while the underlying full reads still show
  // an active run. This does not add any IDs to either polling tier.
  const retainedIds = useMemo(() => {
    const keep = new Set(uniqueIds);
    if (retainUntilCalibrated) {
      for (const node of treePage?.nodes ?? []) {
        for (const run of [node.current_run, node.latest_sample_run]) {
          if (run && LIVE_RUN_STATES.has(run.state)) keep.add(run.task_id);
        }
      }
      for (const run of recentPage?.items ?? []) {
        if (LIVE_RUN_STATES.has(run.state)) keep.add(run.task_id);
      }
    }
    return keep;
  }, [uniqueIds, treePage, recentPage, retainUntilCalibrated]);

  useLayoutEffect(() => {
    requestedIdsRef.current = uniqueIds;
    const active = new Set(uniqueIds);
    for (const map of [retryById.current, missingCalibration.current]) {
      for (const id of map.keys()) if (!active.has(id)) map.delete(id);
    }
  }, [uniqueIds]);
  useLayoutEffect(() => {
    selectedFailuresRef.current = 0;
  }, [selectedKey]);
  useLayoutEffect(() => {
    visibleFailuresRef.current = 0;
  }, [visibleKey]);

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
        const now = Date.now();
        const due = ids.filter(
          (id) => (retryById.current.get(id)?.retryAt ?? 0) <= now,
        );
        const result = await getWorkbenchProgress(due, signal);
        if (!signal.aborted) {
          const failed = new Set(result.failed_task_ids);
          for (const id of due) {
            if (!failed.has(id)) {
              retryById.current.delete(id);
              continue;
            }
            const failures = (retryById.current.get(id)?.failures ?? 0) + 1;
            retryById.current.set(id, {
              failures,
              retryAt: Date.now() + (failureBackoffMs(failures) ?? 0),
            });
          }
          failuresRef.current = 0;
        }
        return { result, requestSeq, requestedIds: due };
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
    commitEntries((current) => {
      let next = current;
      if (recentPage)
        next = observeRecentProgress(next, recentPage, recentRequestSeq).entries;
      if (treePage) next = observeTreeProgress(next, treePage, treeRequestSeq).entries;
      const stale = Object.keys(next).filter((id) => !retainedIds.has(id));
      if (!stale.length) return next;
      const kept = { ...next };
      for (const id of stale) delete kept[id];
      return kept;
    });
  }, [
    recentPage,
    recentRequestSeq,
    treePage,
    treeRequestSeq,
    retainedIds,
    commitEntries,
  ]);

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
      // Only consume data for the current tier. Late payloads cannot remove
      // snapshots retained for another run awaiting its final read.
      commitEntries((current) => {
        let next = current;
        for (const id of payload.requestedIds) {
          if (
            !active.has(id) ||
            !merged.entries[id] ||
            current[id] === merged.entries[id]
          )
            continue;
          if (next === current) next = { ...current };
          next[id] = merged.entries[id];
        }
        return next;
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
      const now = Date.now();
      for (const id of returned) missingCalibration.current.delete(id);
      const missingDue = missing.filter(
        (id) =>
          !failed.includes(id) && (missingCalibration.current.get(id) ?? 0) <= now,
      );
      for (const id of missingDue) missingCalibration.current.set(id, now + 10_000);
      if (!failed.length && !conflicts.length && !missingDue.length) {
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
        taskIds: [...new Set([...failed, ...conflicts, ...missingDue])],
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
