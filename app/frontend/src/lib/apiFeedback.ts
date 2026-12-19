import { getJson, query, sendJson } from "./apiCore";

import type {
  FeedbackBundleResponse,
  FeedbackCreateRequest,
  FeedbackCreateResponse,
  FeedbackListResponse,
  FeedbackRecord,
  FeedbackRepairRequest,
  FeedbackRepairResponse,
  FeedbackRerunRequest,
  FeedbackRerunResponse,
  FeedbackTriageRequest,
  FeedbackTriageResponse,
  TaskEventHistoryOptions,
  TaskEventHistoryPage,
} from "./apiTypes";

export function getTaskEventsHistory(
  taskId: string,
  options: TaskEventHistoryOptions = {},
): Promise<TaskEventHistoryPage> {
  return getJson<TaskEventHistoryPage>(
    `/api/tasks/${encodeURIComponent(taskId)}/events/history${query({
      limit: options.limit,
      before: options.before,
      after: options.after,
      tail: options.tail,
    })}`,
    options.signal,
  );
}

export function getTaskFeedback(
  taskId: string,
  status?: string,
  signal?: AbortSignal,
): Promise<FeedbackListResponse> {
  return getJson<FeedbackListResponse>(
    `/api/tasks/${encodeURIComponent(taskId)}/feedback${query({ status })}`,
    signal,
  );
}

export function getFeedbackList(
  filters: {
    task_id?: string;
    site_key?: string;
    status?: string;
    limit?: number;
    offset?: number;
  },
  signal?: AbortSignal,
): Promise<FeedbackListResponse> {
  return getJson<FeedbackListResponse>(`/api/feedback${query(filters)}`, signal);
}

export function createTaskFeedback(
  taskId: string,
  body: FeedbackCreateRequest,
): Promise<FeedbackCreateResponse> {
  return sendJson<FeedbackCreateResponse>(
    `/api/tasks/${encodeURIComponent(taskId)}/feedback`,
    "POST",
    body,
  );
}

export function triageFeedback(
  feedbackId: string,
  body: FeedbackTriageRequest,
): Promise<FeedbackTriageResponse> {
  return sendJson<FeedbackTriageResponse>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/triage`,
    "POST",
    body,
  );
}

export function repairFeedback(
  feedbackId: string,
  body: FeedbackRepairRequest,
): Promise<FeedbackRepairResponse> {
  return sendJson<FeedbackRepairResponse>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/repair`,
    "POST",
    body,
  );
}

export function getFeedbackBundle(
  feedbackIds: string[],
): Promise<FeedbackBundleResponse> {
  return sendJson<FeedbackBundleResponse>("/api/feedback/bundle", "POST", {
    feedback_ids: feedbackIds,
  });
}

export function rerunFeedback(
  feedbackId: string,
  body: FeedbackRerunRequest,
): Promise<FeedbackRerunResponse> {
  return sendJson<FeedbackRerunResponse>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/rerun`,
    "POST",
    body,
  );
}

export function resolveFeedback(
  feedbackId: string,
  body: { request_id: string; resolution: "RESOLVED" | "WONTFIX"; note?: string },
): Promise<{ feedback: FeedbackRecord }> {
  return sendJson<{ feedback: FeedbackRecord }>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/resolve`,
    "POST",
    body,
  );
}
