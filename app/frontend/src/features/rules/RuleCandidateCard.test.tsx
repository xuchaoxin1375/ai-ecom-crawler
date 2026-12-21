import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import type {
  RuleCleanupResult,
  RuleValidation,
  RuleVersionCleanupPreview,
  RuleVersionRecord,
  SiteRuleResponse,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { RuleCandidateCard } from "./RuleCandidateCard";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const RULE_ID = "familidoo-fr-d03";
const SITE_KEY = "familidoo.fr";

function siteRule(overrides: Partial<SiteRuleResponse> = {}): SiteRuleResponse {
  return {
    site_key: SITE_KEY,
    rule_id: RULE_ID,
    active: {
      rule_version: "2026.11.21-1",
      sha256: "sha-active",
      path: "familidoo.yaml",
      activated_at: "2026-11-21T00:00:00Z",
    },
    candidates: [],
    stale_tasks: 0,
    open_feedback: 0,
    retired_at: null,
    retired_by: null,
    ...overrides,
  };
}

function version(
  ruleVersion: string,
  status: RuleVersionRecord["status"],
): RuleVersionRecord {
  return {
    rule_id: RULE_ID,
    rule_version: ruleVersion,
    sha256: `sha-${ruleVersion}`,
    parent_version: null,
    status,
    source_build_id: null,
    source_feedback_id: null,
    path: `familidoo-${ruleVersion}.yaml`,
    created_at: "2026-11-21T00:00:00Z",
    activated_at: null,
    activated_by: null,
    reviewed_by: null,
    reviewed_at: null,
    notes: null,
  };
}

function validValidation(): RuleValidation {
  return {
    status: "PASSED",
    issue_checks: [],
    regression: {
      checked: 0,
      regressions: [],
      executed: false,
      required: false,
    },
    content_audit: { products_checked: 0, description_gaps: 0 },
    diff: { changed_fields: [], discovery_changed: false },
    evidence_sha256: "evidence",
    candidate_smoke: {
      executed: true,
      valid_products: 1,
      failed_products: 0,
      excluded_products: 0,
      currencies: { EUR: 1 },
      product_samples: [{}],
    },
  };
}

function cleanupPreview(
  overrides: Partial<RuleVersionCleanupPreview> = {},
): RuleVersionCleanupPreview {
  return {
    rule_id: RULE_ID,
    rule_version: "2026.11.24-2",
    sha256: "sha-2026.11.24-2",
    status: "rejected",
    path: "familidoo-2026.11.24-2.yaml",
    file_exists: true,
    bytes: 2048,
    references: {
      tasks: 0,
      builds: 1,
      builds_active: 0,
      feedback: 0,
      site_rules: 0,
      workbench_defs: 0,
      activations: 0,
      child_versions: 0,
      samples: {},
    },
    blockers: [],
    warnings: ["1 个已结束构建保留版本号和哈希；构建详情会显示规则版本已清理"],
    can_purge: true,
    can_trash: true,
    ...overrides,
  };
}

function cleanupResult(): RuleCleanupResult {
  return {
    purged: true,
    moved_to_trash: false,
    disposition: "purge",
    trash_id: null,
    cleanup_id: "rc-1",
    rule_id: RULE_ID,
    rule_version: "2026.11.24-2",
    sha256: "sha-2026.11.24-2",
    path: "familidoo-2026.11.24-2.yaml",
    bytes: 2048,
    file_removed: true,
    residual_path: null,
    references: cleanupPreview().references,
  };
}

it("explains that activation does not update task binding", async () => {
  const fetchMock = vi.fn(async (url: string) => {
    const path = url.split("?")[0];
    if (path === `/api/sites/${SITE_KEY}/rule`) {
      return Response.json(
        siteRule({
          candidates: [
            {
              rule_version: "2026.11.24-2",
              sha256: "sha-2026.11.24-2",
              build_id: "build-1",
              validation_status: "PASSED",
              validation: validValidation(),
              created_at: "2026-11-24T00:00:00Z",
            },
          ],
        }),
      );
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2`) {
      return Response.json(version("2026.11.24-2", "candidate"));
    }
    throw new Error(`Unexpected request: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.24-2"
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "激活规则" }));
  expect(await screen.findByText(/任务绑定不会自动更新/)).toBeVisible();
});

it("retires the active site rule after confirmation", async () => {
  const onChanged = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === `/api/sites/${SITE_KEY}/rule`) {
      return Response.json(siteRule());
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.21-1`) {
      return Response.json(version("2026.11.21-1", "active"));
    }
    if (path === `/api/sites/${SITE_KEY}/rule/retire` && init?.method === "POST") {
      return Response.json({
        retired: true,
        site: siteRule({ retired_at: "2026-11-28T00:00:00Z" }),
        previous: { rule_version: "2026.11.21-1", sha256: "sha-active" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.21-1"
      onChanged={onChanged}
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "停用站点规则" }));
  fireEvent.click(await screen.findByRole("button", { name: "停用规则" }));

  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === `/api/sites/${SITE_KEY}/rule/retire` && init?.method === "POST",
  );
  const body = JSON.parse(String(post?.[1]?.body));
  expect(body.expected_active_version).toBe("2026.11.21-1");
  expect(body.expected_active_sha256).toBe("sha-active");
});

it("restores a retired site rule without requiring another version", async () => {
  const onChanged = vi.fn();
  const retiredRule = siteRule({
    retired_at: "2026-11-28T00:00:00Z",
    retired_by: "local-user",
  });
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === `/api/sites/${SITE_KEY}/rule`) {
      return Response.json(retiredRule);
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.21-1`) {
      return Response.json(version("2026.11.21-1", "retired"));
    }
    if (path === `/api/sites/${SITE_KEY}/rule/restore` && init?.method === "POST") {
      return Response.json({
        restored: true,
        site: siteRule(),
        previous: { rule_version: "2026.11.21-1", sha256: "sha-active" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.21-1"
      onChanged={onChanged}
    />,
  );

  expect(await screen.findByText("已停用")).toBeVisible();
  expect(screen.queryByRole("button", { name: "回滚到上一版本" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "恢复站点规则" }));
  fireEvent.click(screen.getByRole("button", { name: "恢复规则" }));

  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === `/api/sites/${SITE_KEY}/rule/restore` && init?.method === "POST",
  );
  const body = JSON.parse(String(post?.[1]?.body));
  expect(body.expected_active_version).toBe("2026.11.21-1");
  expect(body.expected_active_sha256).toBe("sha-active");
});

it("cleans up an unreferenced rejected version", async () => {
  const onChanged = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === `/api/sites/${SITE_KEY}/rule`) {
      return Response.json(siteRule());
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2`) {
      return Response.json(version("2026.11.24-2", "rejected"));
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup-preview`) {
      return Response.json(cleanupPreview());
    }
    if (
      path === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup` &&
      init?.method === "POST"
    ) {
      return Response.json(cleanupResult());
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.24-2"
      onChanged={onChanged}
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "清理版本…" }));
  await screen.findByText(/已结束构建保留版本号和哈希/);
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  fireEvent.click(screen.getByRole("button", { name: "彻底删除" }));
  const warning = await screen.findByRole("dialog", {
    name: "彻底删除规则版本？",
  });
  expect(within(warning).getByText(/不会进入回收站/)).toBeVisible();
  fireEvent.click(within(warning).getByRole("button", { name: "彻底删除" }));

  await screen.findByText("规则版本已彻底删除；构建记录保留版本号和哈希。");
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup` &&
      init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body)).request_id).toBeTruthy();
  expect(JSON.parse(String(post?.[1]?.body)).disposition).toBe("purge");
});

it("skips the rule purge warning when the irreversible action is acknowledged", async () => {
  const onChanged = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === `/api/sites/${SITE_KEY}/rule`) {
      return Response.json(siteRule());
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2`) {
      return Response.json(version("2026.11.24-2", "rejected"));
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup-preview`) {
      return Response.json(cleanupPreview());
    }
    if (
      path === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup` &&
      init?.method === "POST"
    ) {
      return Response.json(cleanupResult());
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.24-2"
      onChanged={onChanged}
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "清理版本…" }));
  await screen.findByText(/已结束构建保留版本号和哈希/);
  fireEvent.click(screen.getByRole("radio", { name: "彻底删除" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "我已了解彻底删除不可恢复" }));
  fireEvent.click(screen.getByRole("button", { name: "彻底删除" }));

  await screen.findByText("规则版本已彻底删除；构建记录保留版本号和哈希。");
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  expect(
    screen.queryByRole("dialog", { name: "彻底删除规则版本？" }),
  ).not.toBeInTheDocument();
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup` &&
      init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body)).disposition).toBe("purge");
});

it("moves an unreferenced rejected version to trash in one click", async () => {
  const onChanged = vi.fn();
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === `/api/sites/${SITE_KEY}/rule`) {
      return Response.json(siteRule());
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2`) {
      return Response.json(version("2026.11.24-2", "rejected"));
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup-preview`) {
      return Response.json(cleanupPreview());
    }
    if (
      path === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup` &&
      init?.method === "POST"
    ) {
      return Response.json({
        ...cleanupResult(),
        purged: false,
        moved_to_trash: true,
        disposition: "trash",
        trash_id: "tr-1",
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.24-2"
      onChanged={onChanged}
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "清理版本…" }));
  await screen.findByText(/已结束构建保留版本号和哈希/);
  expect(
    screen.queryByRole("checkbox", { name: /我已知晓这个规则版本会移入回收站/ }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "移入回收站" }));

  await screen.findByText("规则版本已移入回收站；构建记录保留版本号和哈希。");
  await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  const post = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup` &&
      init?.method === "POST",
  );
  expect(JSON.parse(String(post?.[1]?.body))).toMatchObject({
    disposition: "trash",
    accept_trash: true,
  });
});

it("blocks cleanup when the version is still referenced", async () => {
  const fetchMock = vi.fn(async (url: string) => {
    const path = url.split("?")[0];
    if (path === `/api/sites/${SITE_KEY}/rule`) {
      return Response.json(siteRule());
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2`) {
      return Response.json(version("2026.11.24-2", "rejected"));
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2/cleanup-preview`) {
      return Response.json(
        cleanupPreview({
          can_purge: false,
          can_trash: false,
          blockers: ["仍有 2 个任务引用"],
        }),
      );
    }
    throw new Error(`Unexpected request: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.24-2"
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "清理版本…" }));
  expect(await screen.findByText("仍有 2 个任务引用")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "移入回收站" })).toBeDisabled();
});

it("invalidates feedback caches after updating a task rule", async () => {
  const taskNode = "n-task";
  const createdAt = "2026-11-21T00:00:00Z";
  const candidate = {
    ...version("2026.11.24-2", "candidate"),
    parent_version: "2026.11.21-1",
    source_build_id: "build-1",
    source_feedback_id: "fb-1",
    validation: validValidation(),
    is_current: false,
    validation_status: "PASSED",
    origin_task_id: taskNode,
  };
  const current = {
    ...version("2026.11.21-1", "active"),
    activated_at: createdAt,
    is_current: true,
    validation_status: "PASSED",
    origin_task_id: taskNode,
  };
  const rulesPayload = {
    node_id: taskNode,
    rule_id: RULE_ID,
    current: {
      rule_id: RULE_ID,
      rule_version: "2026.11.21-1",
      sha256: "sha-2026.11.21-1",
      path: "familidoo-2026.11.21-1.yaml",
      activated_at: createdAt,
      created_at: createdAt,
      source_build_id: null,
    },
    pending_update: candidate,
    latest_candidate: candidate,
    previous: null,
    can_restore: false,
    versions: [current, candidate],
    version_total: 2,
    candidates: [candidate],
    activations: [],
    needs_update: true,
    result_stale: false,
  };
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === `/api/workbench/tasks/${taskNode}/rules`) {
      return Response.json(rulesPayload);
    }
    if (path === `/api/rules/${RULE_ID}/versions/2026.11.24-2`) {
      return Response.json({
        ...candidate,
        change_summary: null,
        validation: validValidation(),
      });
    }
    if (
      path === `/api/workbench/tasks/${taskNode}/rule/activate` &&
      init?.method === "POST"
    ) {
      return Response.json({ activated: true });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  const invalidate = vi.spyOn(QueryClient.prototype, "invalidateQueries");

  renderPage(
    "*",
    "/",
    <RuleCandidateCard
      siteKey={SITE_KEY}
      ruleId={RULE_ID}
      ruleVersion="2026.11.24-2"
      originTaskId={taskNode}
      originTaskName="Example"
      validation={validValidation()}
      feedbackId="fb-1"
    />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "更新任务规则" }));
  const dialog = await screen.findByRole("dialog", { name: "更新任务规则？" });
  fireEvent.click(within(dialog).getByRole("button", { name: "更新任务规则" }));
  await waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining(`/api/workbench/tasks/${taskNode}/rule/activate`),
      expect.objectContaining({ method: "POST" }),
    );
  });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["task-feedback"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["site-feedback"] });
});
