import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  TaskRuleActivationRecord,
  WorkbenchTaskRuleRecord,
  WorkbenchTaskRulesResponse,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchTaskRulesTab } from "../workbench/WorkbenchTaskRulesTab";

const date = "2026-12-29T08:00:00Z";

function ruleVersion(
  overrides: Partial<WorkbenchTaskRuleRecord> = {},
): WorkbenchTaskRuleRecord {
  return {
    rule_id: "task-n-1",
    rule_version: "2026.12.20-1",
    sha256: "a".repeat(64),
    parent_version: null,
    status: "active",
    source_build_id: "build-1",
    source_feedback_id: null,
    path: "task-n-1-2026.12.20-1.yaml",
    created_at: date,
    activated_at: date,
    activated_by: "test",
    reviewed_by: null,
    reviewed_at: null,
    notes: null,
    is_current: true,
    validation_status: "PASSED",
    origin_task_id: "n-1",
    ...overrides,
  };
}

function rulesPayload(
  currentVersion: string,
  candidateActive: boolean,
): WorkbenchTaskRulesResponse {
  const active = ruleVersion({
    rule_version: "2026.12.20-1",
    is_current: currentVersion === "2026.12.20-1",
    status: currentVersion === "2026.12.20-1" ? "active" : "superseded",
  });
  const manualCandidate = ruleVersion({
    rule_version: "2026.12.29-1",
    sha256: "b".repeat(64),
    path: "task-n-1-2026.12.29-1.yaml",
    status: candidateActive ? "active" : "candidate",
    source_build_id: null,
    notes: "manual draft md-1 revision 2 trial mt-1",
    is_current: candidateActive,
    validation_status: null,
    activated_at: candidateActive ? date : null,
  });
  const versions = candidateActive
    ? [manualCandidate, { ...active, is_current: false, status: "superseded" as const }]
    : [active, manualCandidate];
  return {
    node_id: "n-1",
    rule_id: "task-n-1",
    current: {
      rule_id: "task-n-1",
      rule_version: currentVersion,
      sha256: "b".repeat(64),
      path: "task-n-1.yaml",
      activated_at: date,
      created_at: date,
      source_build_id: null,
    },
    pending_update: null,
    latest_candidate: candidateActive ? null : manualCandidate,
    previous: null,
    can_restore: false,
    versions,
    version_total: versions.length,
    candidates: candidateActive ? [] : [manualCandidate],
    activations: [],
    needs_update: false,
    result_stale: false,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("manual candidate activation from rules tab", () => {
  it("shows manual candidates in the pending card and offers the start return link after activation", async () => {
    let currentVersion = "2026.12.20-1";
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/workbench/tasks/n-1/rules" && method === "GET") {
        return json(rulesPayload(currentVersion, currentVersion === "2026.12.29-1"));
      }
      if (url === "/api/system/manual-settings") {
        return json({ enabled: false });
      }
      if (url === "/api/workbench/tasks/n-1/rule/activate" && method === "POST") {
        currentVersion = "2026.12.29-1";
        const activation = {
          activation_id: "act-1",
          request_id: "req-1",
          node_id: "n-1",
          rule_id: "task-n-1",
          action: "activate",
          from_version: "2026.12.20-1",
          from_sha256: "a".repeat(64),
          to_version: "2026.12.29-1",
          to_sha256: "b".repeat(64),
          reason: "从任务详情规则页签更新任务规则",
          actor: "local-user",
          created_at: date,
        } satisfies TaskRuleActivationRecord;
        return json({
          activated: true,
          task: rulesPayload(currentVersion, true),
          activation,
        });
      }
      throw new Error(`unexpected fetch: ${method} ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderPage(
      "/workbench/tasks/:nodeId",
      {
        pathname: "/workbench/tasks/n-1",
        search: "?view=rules&rule_version=2026.12.29-1",
      },
      <WorkbenchTaskRulesTab
        nodeId="n-1"
        readOnly={false}
        focusVersion="2026.12.29-1"
        onChanged={() => undefined}
        onRunVersion={() => undefined}
      />,
    );

    expect(await screen.findByText("通用采集候选")).toBeVisible();
    expect(screen.getByText(/已从发布页定位候选版本/)).toBeVisible();
    const activate = screen.getByRole("button", { name: "更新任务规则" });
    expect(activate).toBeEnabled();
    fireEvent.click(activate);
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/workbench/tasks/n-1/rule/activate",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith("/rule/activate") &&
        (init as RequestInit | undefined)?.method === "POST",
    );
    const body = JSON.parse(String((call?.[1] as RequestInit | undefined)?.body));
    expect(body).toMatchObject({
      rule_version: "2026.12.29-1",
      expected_current_version: "2026.12.20-1",
    });
    expect(await screen.findByText(/通用采集候选 2026.12.29-1 已激活/)).toBeVisible();
    expect(screen.getByRole("link", { name: "返回任务启动" })).toHaveAttribute(
      "href",
      "/workbench/tasks/n-1?start=1",
    );
  });

  it("labels manual candidates with trial evidence and activates a task without a current rule", async () => {
    const manualCandidate = ruleVersion({
      rule_version: "2026.12.29-1",
      sha256: "b".repeat(64),
      path: "task-n-1-2026.12.29-1.yaml",
      status: "candidate",
      source_build_id: null,
      notes: "manual draft md-1 revision 2 trial mt-1",
      is_current: false,
      validation_status: null,
    });
    const payload: WorkbenchTaskRulesResponse = {
      node_id: "n-1",
      rule_id: "task-n-1",
      current: null,
      pending_update: manualCandidate,
      latest_candidate: manualCandidate,
      previous: null,
      can_restore: false,
      versions: [manualCandidate],
      version_total: 1,
      candidates: [manualCandidate],
      activations: [],
      needs_update: true,
      result_stale: false,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url === "/api/workbench/tasks/n-1/rules") return json(payload);
        if (url === "/api/system/manual-settings") return json({ enabled: true });
        throw new Error(`unexpected fetch: ${url}`);
      }),
    );
    renderPage(
      "/workbench/tasks/:nodeId",
      { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
      <WorkbenchTaskRulesTab
        nodeId="n-1"
        readOnly={false}
        onChanged={() => undefined}
        onRunVersion={() => undefined}
      />,
    );
    expect(
      await screen.findByText(
        "任务还没有当前规则。可完成接入构建，或发布并激活通用采集候选版本；激活后会在这里出现。",
      ),
    ).toBeVisible();
    expect(screen.getAllByText("试跑证据").length).toBeGreaterThan(0);
    expect(screen.queryByText("未验证")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "激活规则" })).toBeEnabled();
  });
});
