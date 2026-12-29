import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Route } from "react-router-dom";
import type {
  ManualDocument,
  ManualDraft,
  ManualSample,
  ManualSamplePreview,
  ManualSelectorCheckResult,
  ManualTrial,
  WorkbenchTaskDetail,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { ManualEditorPage } from "./ManualEditorPage";

const date = "2026-12-29T08:00:00Z";

function sample(overrides: Partial<ManualSample> = {}): ManualSample {
  return {
    sample_id: "ms-1",
    draft_id: "md-1",
    node_id: "n-1",
    requested_url: "https://shop.example/catalog",
    final_url: "https://shop.example/catalog",
    status: 200,
    engine: "static",
    content_type: "text/html",
    byte_size: 1200,
    sha256: "s".repeat(64),
    target_fingerprint: "f".repeat(16),
    fetched_at: date,
    created_at: date,
    stale: false,
    ...overrides,
  };
}

const PREVIEW_HTML = `<!doctype html><html><head><title>Shop</title><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'none'; img-src http: https: data:;"></head><body><ul class="products"><li class="card"><h2 class="title">Alpha</h2><a class="link" href="/p/alpha">Voir</a></li><li class="card"><h2 class="title">Beta</h2><a class="link" href="/p/beta">Voir</a></li></ul></body></html>`;

function samplePreview(
  sampleOverrides: Partial<ManualSample> = {},
): ManualSamplePreview {
  const item = sample(sampleOverrides);
  return {
    sample: item,
    preview_html: PREVIEW_HTML,
    preview_title: "Shop",
    preview: {
      base_url: item.final_url,
      viewport_width: 1280,
    },
  };
}

function emptyDocument(): ManualDocument {
  return {
    schema_version: "manual-v1",
    kind: "manual-experiment",
    rule_id: "task-n-1",
    fetch: { engine: "static" },
    record: { mode: "rows" },
    fields: {},
    advance: { type: "none" },
    output: { format: "csv" },
  };
}

function configuredDocument(): ManualDocument {
  return {
    schema_version: "manual-v1",
    kind: "manual-experiment",
    rule_id: "task-n-1",
    fetch: { engine: "static" },
    record: { mode: "rows", selector: "li.card", key_fields: ["name"] },
    fields: {
      name: {
        label: "名称",
        type: "text",
        required: true,
        output: "名称",
        sources: [{ type: "css_text", selector: ".title" }],
        transforms: [{ op: "trim" }],
      },
      link: {
        label: "链接",
        type: "url",
        required: false,
        output: "链接",
        sources: [{ type: "css_attr", selector: "a.link", attr: "href" }],
        transforms: [],
      },
    },
    advance: { type: "none" },
    output: { format: "csv" },
  };
}

function draft(overrides: Partial<ManualDraft> = {}): ManualDraft {
  return {
    draft_id: "md-1",
    node_id: "n-1",
    rule_id: "task-n-1",
    base_version: "2026.12.20-1",
    revision: 1,
    created_at: date,
    updated_at: date,
    schema_version: "manual-v1",
    legacy: false,
    read_only: false,
    document: configuredDocument(),
    samples: [sample()],
    ...overrides,
  };
}

function selectorResult(
  overrides: Partial<ManualSelectorCheckResult> = {},
): ManualSelectorCheckResult {
  return {
    scope: "row",
    selector: "li.card",
    row_selector: null,
    attr: null,
    valid: true,
    matched: 2,
    match_count: 2,
    row_count: 2,
    matched_rows: 2,
    rows: [
      {
        row_index: 1,
        matched: 1,
        matches: 1,
        value: "Alpha",
        issue_codes: [],
        status: "ok",
      },
      {
        row_index: 2,
        matched: 1,
        matches: 1,
        value: "Beta",
        issue_codes: [],
        status: "ok",
      },
    ],
    rows_truncated: false,
    truncated: false,
    issues: [],
    sample_id: "ms-1",
    sample_stale: false,
    ...overrides,
  };
}

function trialResult(overrides: Partial<ManualTrial> = {}): ManualTrial {
  const rows: ManualTrial["rows"] = [
    {
      row_index: 0,
      page_index: 1,
      page_url: "https://shop.example/catalog",
      values: { name: "Alpha", link: "https://shop.example/p/alpha" },
      cells: {
        name: {
          field: "name",
          value: "Alpha",
          raw_value: "Alpha",
          status: "ok",
          source_index: 0,
          source_type: "css_text",
          matches: 1,
          issue_codes: [],
        },
        link: {
          field: "link",
          value: "https://shop.example/p/alpha",
          raw_value: "/p/alpha",
          status: "ok",
          source_index: 0,
          source_type: "css_attr",
          matches: 1,
          issue_codes: [],
        },
      },
      key: { name: "Alpha" },
      key_complete: true,
      issue_codes: [],
    },
  ];
  return {
    trial_id: "mt-1",
    draft_id: "md-1",
    node_id: "n-1",
    rule_id: "task-n-1",
    revision: 1,
    document_sha256: "d".repeat(64),
    compiler_version: "manual-v1-compiler-1",
    target_fingerprint: "f".repeat(16),
    sample_id: "ms-1",
    sample_sha256: "s".repeat(64),
    engine: "static",
    verify_advance: false,
    passed: true,
    created_at: date,
    published_rule_version: null,
    published_rule_sha256: null,
    stale: false,
    columns: ["名称", "链接"],
    fields: [
      { key: "name", label: "名称", type: "text", required: true, output: "名称" },
      { key: "link", label: "链接", type: "url", required: false, output: "链接" },
    ],
    key_fields: ["name"],
    rows,
    row_count: 1,
    matched: 2,
    duplicates: 0,
    conflicts: 0,
    rows_truncated: false,
    row_limit: 100,
    pages: [
      {
        page_index: 1,
        url: "https://shop.example/catalog",
        matched: 2,
        evaluated_rows: 2,
        added: 1,
        duplicates: 0,
        conflicts: 0,
        truncated: false,
        issues_count: 0,
        next_url: null,
        next_reason: "advance_none",
      },
    ],
    advance: {
      type: "none",
      verify_requested: false,
      verified: true,
      natural_end: true,
      limited: false,
      stop_reason: "advance_none",
      stop_detail: null,
      pages_scanned: 1,
      page_limit: 3,
      row_limit: 100,
      time_limit_seconds: 30,
      elapsed_ms: 12,
      transitions: [],
    },
    issues: [],
    blockers: [],
    warnings: [],
    checks: { blockers: [], warnings: [], passed: true, matched: 2, row_count: 1 },
    ...overrides,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function errorResponse(
  status: number,
  code: string,
  message: string,
  details: Record<string, unknown> = {},
): Response {
  return json({ detail: { code, message, details } }, status);
}

interface FetchOptions {
  draft?: ManualDraft | (() => Response);
  readOnly?: boolean;
  samplePreview?: ManualSamplePreview;
  sampleCreate?: (body: Record<string, unknown>) => Response;
  rowCheck?: (body: Record<string, unknown>) => Response;
  fieldCheck?: (body: Record<string, unknown>) => Response;
  updateDraft?: (body: Record<string, unknown>, draftId: string) => Response;
  trial?: (body: Record<string, unknown>) => Response;
  publish?: (body: Record<string, unknown>) => Response;
  createDraft?: () => Response;
  getDraft?: (draftId: string) => Response | undefined;
}

function stubFetch(options: FetchOptions = {}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = init?.method ?? "GET";
    const body = init?.body
      ? (JSON.parse(String(init.body)) as Record<string, unknown>)
      : {};
    if (url.startsWith("/api/system") && method === "GET") {
      return json({
        status: "ok",
        runtime: { read_only: Boolean(options.readOnly) },
      });
    }
    if (url.startsWith("/api/workbench/tasks/n-1?") && method === "GET") {
      const detail = {
        node: {
          node_id: "n-1",
          name: "fixture.example",
          parent_id: null,
          path: "法国 / fixture.example",
          created_at: date,
          updated_at: date,
        },
        definition: {
          input_url: "https://shop.example/catalog",
          domain: "shop.example",
          site_key: "shop.example",
          country: "FR",
          language: "fr-FR",
          market: "FR",
          category: "toy",
          task_type: "product",
          collection_mode: "formal",
          rule_id: "task-n-1",
          rule_version: "2026.12.20-1",
          limits: {},
          proxy: null,
          note: null,
        },
      } as unknown as WorkbenchTaskDetail;
      return json(detail);
    }
    const createTarget = "/api/tasks/n-1/manual-drafts";
    if (url === createTarget && method === "POST") {
      if (options.createDraft) return options.createDraft();
      return json(
        draft({
          draft_id: "md-new",
          revision: 1,
          document: emptyDocument(),
          samples: [],
        }),
        201,
      );
    }
    if (
      url.startsWith("/api/manual-drafts/") &&
      url.endsWith("/samples") &&
      method === "POST"
    ) {
      if (options.sampleCreate) return options.sampleCreate(body);
      return json(samplePreview(), 201);
    }
    const sampleMatch = /^\/api\/manual-drafts\/[^/]+\/samples\/([^/?]+)$/.exec(url);
    if (sampleMatch && method === "GET") {
      return json(options.samplePreview ?? samplePreview());
    }
    const checkMatch = /^\/api\/manual-drafts\/([^/]+)\/selector-check$/.exec(url);
    if (checkMatch && method === "POST") {
      if (body.scope === "row") {
        if (options.rowCheck) return options.rowCheck(body);
        return json(selectorResult());
      }
      if (options.fieldCheck) return options.fieldCheck(body);
      return json(
        selectorResult({
          scope: "field",
          selector: String(body.selector),
          row_selector: body.row_selector as string,
          attr: (body.attr as string | undefined) ?? null,
        }),
      );
    }
    const trialMatch = /^\/api\/manual-drafts\/([^/]+)\/trials$/.exec(url);
    if (trialMatch && method === "POST") {
      if (options.trial) return options.trial(body);
      return json(
        trialResult({
          draft_id: trialMatch[1] ?? "md-1",
          revision: Number(body.revision ?? 1),
          verify_advance: Boolean(body.verify_advance),
        }),
        201,
      );
    }
    const publishMatch = /^\/api\/manual-drafts\/([^/]+)\/publish$/.exec(url);
    if (publishMatch && method === "POST") {
      if (options.publish) return options.publish(body);
      return json({
        rule_version: "2026.12.29-1",
        sha256: "b".repeat(64),
        deduped: false,
        warnings: [],
        trial_id: "mt-1",
      });
    }
    const draftMatch = /^\/api\/manual-drafts\/([^/?]+)$/.exec(url);
    if (draftMatch) {
      const draftId = draftMatch[1] ?? "md-1";
      if (method === "PUT") {
        if (options.updateDraft) return options.updateDraft(body, draftId);
        const base =
          typeof options.draft === "object" && options.draft ? options.draft : draft();
        return json({
          ...base,
          draft_id: draftId,
          revision: Number(body.revision ?? 1) + 1,
          document: body.document,
          updated_at: date,
        });
      }
      if (method === "GET") {
        const custom = options.getDraft?.(draftId);
        if (custom) return custom;
        if (typeof options.draft === "function") return options.draft();
        if (draftId === "md-new") {
          return json(
            draft({ draft_id: "md-new", revision: 2, document: configuredDocument() }),
          );
        }
        return json(options.draft ?? draft());
      }
    }
    throw new Error(`unexpected fetch: ${method} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function stubWide() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width: 1280px"),
    media: query,
    onchange: null,
    addListener: () => undefined,
    removeListener: () => undefined,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    dispatchEvent: () => false,
  }));
}

function openEditor() {
  return renderPage(
    "/tasks/:nodeId/manual/:draftId",
    { pathname: "/tasks/n-1/manual/md-1" },
    <ManualEditorPage />,
    <Route path="/workbench/tasks/:nodeId" element={<div>任务详情页</div>} />,
  );
}

function requestBody(call: unknown[]): Record<string, unknown> {
  const init = call[1] as RequestInit | undefined;
  return init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ManualEditorPage", () => {
  it("shows a disabled state when the manual collector switch is off", async () => {
    stubWide();
    stubFetch({
      draft: () => errorResponse(404, "MANUAL_DISABLED", "通用人工采集未启用"),
    });
    openEditor();
    expect(await screen.findByRole("heading", { name: "功能未启用" })).toBeVisible();
    expect(screen.getByRole("link", { name: "返回任务规则" })).toHaveAttribute(
      "href",
      "/workbench/tasks/n-1?view=rules",
    );
  });

  it("renders a blank draft and fetches a sample into the sandboxed preview", async () => {
    stubWide();
    const fetchMock = stubFetch({
      draft: () => json(draft({ document: emptyDocument(), samples: [], revision: 1 })),
    });
    openEditor();
    expect(await screen.findByRole("heading", { name: "通用采集" })).toBeVisible();
    const urlInput = screen.getByLabelText("样本地址");
    expect(urlInput).toHaveValue("https://shop.example/catalog");
    expect(screen.getByText("还没有样本预览")).toBeVisible();
    expect(screen.getAllByText("还没有字段").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: /抓取样本/ }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/manual-drafts/md-1/samples",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url) === "/api/manual-drafts/md-1/samples" &&
        (init as RequestInit | undefined)?.method === "POST",
    );
    expect(requestBody(call ?? [])).toEqual({
      url: "https://shop.example/catalog",
      engine: "static",
    });
    const iframe = (await screen.findByTitle("静态样本预览")) as HTMLIFrameElement;
    expect(iframe).toHaveAttribute("sandbox", "allow-scripts");
    expect(iframe.getAttribute("srcDoc")).toContain("ecom-manual-picker");
  });

  it("picks a row and field from the preview, creates a field and saves a draft", async () => {
    stubWide();
    const fetchMock = stubFetch({
      draft: () => json(draft({ document: emptyDocument(), samples: [] })),
      rowCheck: () => json(selectorResult()),
      fieldCheck: () =>
        json(
          selectorResult({
            scope: "field",
            selector: ".title",
            row_selector: "li.card",
            matched: 2,
            match_count: 2,
            matched_rows: 2,
          }),
        ),
    });
    openEditor();
    expect(await screen.findByRole("heading", { name: "通用采集" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /抓取样本/ }));
    const iframe = (await screen.findByTitle("静态样本预览")) as HTMLIFrameElement;
    const source = iframe.contentWindow;
    expect(source).toBeTruthy();
    // Let the preview's message listener attach before dispatching picker events.
    await act(async () => {});

    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            channel: "ecom-manual-picker",
            type: "row-picked",
            selector: "li.card",
            text: "Alpha",
          },
          source,
        }),
      );
    });
    const checkCall = await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url) === "/api/manual-drafts/md-1/selector-check" &&
          requestBody([url, init]).scope === "row",
      );
      expect(call).toBeTruthy();
      return call!;
    });
    expect(requestBody(checkCall)).toMatchObject({
      sample_id: "ms-1",
      scope: "row",
      selector: "li.card",
    });
    expect(await screen.findByText(/命中 2 行，确认后作为行边界/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /采用为行选择器/ }));
    expect(screen.getByLabelText("行选择器")).toHaveValue("li.card");

    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            channel: "ecom-manual-picker",
            type: "field-picked",
            selector: ".title",
            rowIndex: 1,
            tag: "h2",
            text: "Alpha",
            html: "Alpha",
            link: null,
            image: null,
            attrs: [{ name: "class", value: "title" }],
          },
          source,
        }),
      );
    });
    expect(await screen.findByText("当前没有选中字段：新建字段")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "新建字段：文本" }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/manual-drafts/md-1/selector-check",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const fieldCheckCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url) === "/api/manual-drafts/md-1/selector-check" &&
        requestBody([url, init]).scope === "field",
    );
    expect(requestBody(fieldCheckCall ?? [])).toMatchObject({
      sample_id: "ms-1",
      scope: "field",
      selector: ".title",
      row_selector: "li.card",
    });
    expect(screen.getByDisplayValue(".title")).toBeVisible();
    expect(screen.getByText(/去除首尾空白/)).toBeVisible();
    expect(screen.getByLabelText("显示名")).toHaveValue("字段 1");

    fireEvent.click(screen.getByRole("button", { name: /保存草稿/ }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/manual-drafts/md-1",
        expect.objectContaining({ method: "PUT" }),
      ),
    );
    const saveCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url) === "/api/manual-drafts/md-1" &&
        (init as RequestInit | undefined)?.method === "PUT",
    );
    const saved = requestBody(saveCall ?? []) as {
      revision: number;
      document: ManualDocument;
    };
    expect(saved.revision).toBe(1);
    expect(saved.document.record.selector).toBe("li.card");
    expect(saved.document.fields.field_1?.sources).toEqual([
      { type: "css_text", selector: ".title" },
    ]);
    expect(saved.document.fields.field_1?.transforms).toEqual([{ op: "trim" }]);
    expect(await screen.findByText(/^修订 r2 · 基线/)).toBeVisible();
  }, 15_000);

  it("trial saves a dirty draft with revision check and evaluates the returned revision", async () => {
    stubWide();
    const fetchMock = stubFetch({
      draft: () => json(draft({ revision: 1, samples: [sample()] })),
      updateDraft: (body) =>
        json(
          draft({
            revision: 2,
            document: body.document as ManualDocument,
            updated_at: date,
          }),
        ),
      trial: (body) =>
        json(
          trialResult({
            revision: Number(body.revision),
            document_sha256: "e".repeat(64),
          }),
          201,
        ),
    });
    openEditor();
    const nameInput = await screen.findByLabelText("显示名");
    fireEvent.change(nameInput, { target: { value: "新名称" } });
    expect(screen.getByText("有未保存更改")).toBeVisible();
    const trialButton = screen.getByRole("button", { name: "试跑当前页" });
    expect(trialButton).toBeEnabled();
    fireEvent.click(trialButton);
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/manual-drafts/md-1/trials",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const putCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url) === "/api/manual-drafts/md-1" &&
        (init as RequestInit | undefined)?.method === "PUT",
    );
    expect(requestBody(putCall ?? [])).toMatchObject({ revision: 1 });
    const trialCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/trials"),
    );
    expect(requestBody(trialCall ?? [])).toMatchObject({
      revision: 2,
      sample_id: "ms-1",
      verify_advance: false,
    });
    expect(await screen.findByText("试跑 r2 · 通过")).toBeVisible();
    expect(screen.getByText(/^修订 r2 · 基线/)).toBeVisible();
  }, 15_000);

  it("opens conflict handling when trial save hits a revision conflict", async () => {
    stubWide();
    let latest = draft({ revision: 5, document: configuredDocument() });
    latest = {
      ...latest,
      document: {
        ...latest.document,
        fields: {
          ...latest.document.fields,
          name: { ...latest.document.fields.name!, label: "服务器名称" },
        },
      },
    };
    const fetchMock = stubFetch({
      draft: () => json(draft({ revision: 1, samples: [sample()] })),
      updateDraft: () =>
        errorResponse(409, "REVISION_CONFLICT", "草稿已在其他窗口更新", {
          revision: 5,
        }),
      getDraft: () => json(latest),
    });
    openEditor();
    const nameInput = await screen.findByLabelText("显示名");
    fireEvent.change(nameInput, { target: { value: "冲突名称" } });
    fireEvent.click(screen.getByRole("button", { name: "试跑当前页" }));
    const dialog = await screen.findByRole("dialog", {
      name: "草稿已在其他窗口更新",
    });
    expect(within(dialog).getByText(/服务端当前修订为 r5/)).toBeVisible();
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/trials"))).toBe(
      false,
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "重新载入最新修订" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "草稿已在其他窗口更新" })).toBeNull(),
    );
    expect(await screen.findByText(/^修订 r5 · 基线/)).toBeVisible();
    expect(screen.getByLabelText("显示名")).toHaveValue("服务器名称");
  });

  it("saves the current edits as a new draft after a conflict", async () => {
    stubWide();
    const fetchMock = stubFetch({
      draft: () => json(draft({ revision: 1, samples: [sample()] })),
      updateDraft: (body, draftId) => {
        if (draftId === "md-1") {
          return errorResponse(409, "REVISION_CONFLICT", "草稿已在其他窗口更新", {
            revision: 4,
          });
        }
        return json(
          draft({
            draft_id: draftId,
            revision: 2,
            document: body.document as ManualDocument,
          }),
        );
      },
      getDraft: (draftId) =>
        draftId === "md-new"
          ? json(
              draft({
                draft_id: "md-new",
                revision: 2,
                document: {
                  ...configuredDocument(),
                  fields: {
                    ...configuredDocument().fields,
                    name: {
                      ...configuredDocument().fields.name!,
                      label: "另存名称",
                    },
                  },
                },
              }),
            )
          : undefined,
    });
    openEditor();
    const nameInput = await screen.findByLabelText("显示名");
    fireEvent.change(nameInput, { target: { value: "另存名称" } });
    fireEvent.click(screen.getByRole("button", { name: /保存草稿/ }));
    const dialog = await screen.findByRole("dialog", {
      name: "草稿已在其他窗口更新",
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "另存为新草稿" }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/tasks/n-1/manual-drafts",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    const putNew = await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url) === "/api/manual-drafts/md-new" &&
          (init as RequestInit | undefined)?.method === "PUT",
      );
      expect(call).toBeTruthy();
      return call!;
    });
    const body = requestBody(putNew);
    expect(body).toMatchObject({ revision: 1 });
    expect((body.document as ManualDocument).fields.name?.label).toBe("另存名称");
    expect(await screen.findByText("md-new")).toBeVisible();
  }, 15_000);

  it("marks trial results stale after edits and blocks publish with reasons", async () => {
    stubWide();
    const fetchMock = stubFetch({
      draft: () => json(draft({ revision: 2, samples: [sample()] })),
      trial: () => json(trialResult({ revision: 2 })),
    });
    openEditor();
    expect(await screen.findByTitle("静态样本预览")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "试跑当前页" }));
    expect(await screen.findByText("试跑 r2 · 通过")).toBeVisible();
    expect(screen.getByText("Alpha")).toBeVisible();

    fireEvent.change(screen.getByLabelText("显示名"), {
      target: { value: "改过的名称" },
    });
    expect(screen.getAllByText("旧结果 · 需要重新试跑").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "保存候选版本" }));
    const dialog = await screen.findByRole("dialog", { name: "保存候选版本" });
    expect(
      within(dialog).getByText(
        "草稿有未保存更改：保存候选版本不会静默保存，请先「保存草稿」并重新试跑后再发布。",
      ),
    ).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "保存候选版本" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/publish"))).toBe(
      false,
    );
  }, 15_000);

  it("publishes a candidate and offers an activation deep link without activating", async () => {
    stubWide();
    const fetchMock = stubFetch({
      draft: () => json(draft({ revision: 2, samples: [sample()] })),
      trial: () => json(trialResult({ revision: 2 })),
      publish: () =>
        json({
          rule_version: "2026.12.29-1",
          sha256: "b".repeat(64),
          deduped: false,
          warnings: [],
          trial_id: "mt-1",
        }),
    });
    openEditor();
    expect(await screen.findByTitle("静态样本预览")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "试跑当前页" }));
    expect(await screen.findByText("试跑 r2 · 通过")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "保存候选版本" }));
    const dialog = await screen.findByRole("dialog", { name: "保存候选版本" });
    expect(within(dialog).getByText("名称、链接")).toBeVisible();
    const confirm = within(dialog).getByRole("button", { name: "保存候选版本" });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);
    expect(await within(dialog).findByText("候选版本已生成")).toBeVisible();
    expect(within(dialog).getByText("2026.12.29-1")).toBeVisible();
    const link = within(dialog).getByRole("link", { name: "去规则版本页激活" });
    expect(link).toHaveAttribute(
      "href",
      "/workbench/tasks/n-1?view=rules&rule_version=2026.12.29-1",
    );
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("/rule/activate")),
    ).toBe(false);
  }, 15_000);

  it("keeps the previous sample marked stale when sample fetch fails", async () => {
    stubWide();
    stubFetch({
      draft: () => json(draft({ samples: [sample()] })),
      sampleCreate: () =>
        errorResponse(409, "SAMPLE_BLOCKED", "遇到挑战页", {
          previous_sample: sample({ stale: true }),
        }),
    });
    openEditor();
    expect(await screen.findByTitle("静态样本预览")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /抓取样本/ }));
    expect(await screen.findByText("样本抓取失败")).toBeVisible();
    expect(screen.getByText(/遇到挑战页（SAMPLE_BLOCKED）.*旧样本/)).toBeVisible();
    expect(screen.getAllByText("旧样本").length).toBeGreaterThan(0);
    expect(screen.getByTitle("静态样本预览")).toBeVisible();
  });

  it("renders read-only clients without write controls", async () => {
    stubWide();
    stubFetch({
      readOnly: true,
      draft: () => json(draft({ samples: [sample()] })),
    });
    openEditor();
    expect(await screen.findByText(/只读服务/)).toBeVisible();
    expect(screen.getByRole("button", { name: /保存草稿/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "保存候选版本" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /抓取样本/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "试跑当前页" })).toBeDisabled();
    expect(screen.getByLabelText("样本地址")).toBeDisabled();
    expect(screen.getByLabelText("样本地址")).toHaveValue(
      "https://shop.example/catalog",
    );
  });

  it("switches panes with in-page tabs on narrow screens", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }));
    stubFetch({ draft: () => json(draft({ samples: [] })) });
    openEditor();
    expect(await screen.findByRole("tablist", { name: "编辑器面板" })).toBeVisible();
    expect(screen.getByRole("tab", { name: "样本预览" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByText("还没有样本预览")).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "字段蓝图" }));
    expect(screen.getByRole("heading", { name: "行边界" })).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "当前字段" }));
    expect(screen.getByLabelText("显示名")).toBeVisible();
  });

  it("renders legacy drafts as read-only", async () => {
    stubWide();
    stubFetch({
      draft: () =>
        json(
          draft({
            legacy: true,
            read_only: true,
            schema_version: "manual-v0",
            document: {} as ManualDocument,
          }),
        ),
    });
    openEditor();
    expect(
      await screen.findByRole("heading", { name: "旧版草稿（只读）" }),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: /保存草稿/ })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "保存候选版本" }),
    ).not.toBeInTheDocument();
  });

  it("reorders fields with the accessible move buttons", async () => {
    stubWide();
    stubFetch({ draft: () => json(draft({ samples: [] })) });
    openEditor();
    expect(await screen.findByRole("button", { name: "选择字段 名称" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "选择字段 名称" }));
    fireEvent.click(screen.getByRole("button", { name: "下移字段" }));
    const list = screen.getByRole("list", {
      name: "字段列表（顺序即输出列顺序）",
    });
    const buttons = within(list).getAllByRole("button");
    expect(buttons[0]).toHaveAccessibleName("选择字段 链接");
    expect(buttons[1]).toHaveAccessibleName("选择字段 名称");
  });

  it("configures page_param pagination and shows local validation errors", async () => {
    stubWide();
    stubFetch({ draft: () => json(draft({ samples: [] })) });
    openEditor();
    expect(await screen.findByRole("heading", { name: "通用采集" })).toBeVisible();
    fireEvent.change(screen.getByLabelText("推进方式"), {
      target: { value: "page_param" },
    });
    expect(screen.getByLabelText("参数名")).toHaveValue("page");
    expect(screen.getByLabelText("起始页")).toHaveValue("1");
    expect(
      within(screen.getByRole("region", { name: "翻页" })).getByRole("button", {
        name: "验证翻页",
      }),
    ).toBeEnabled();
    fireEvent.change(screen.getByLabelText("参数名"), {
      target: { value: "bad param" },
    });
    expect(
      await screen.findByText("参数名不能含空白或 &=#? 且最长 100 字符"),
    ).toBeVisible();
    fireEvent.change(screen.getByLabelText("起始页"), {
      target: { value: "-1" },
    });
    expect(await screen.findByText("起始页必须是非负整数")).toBeVisible();
  });

  it("hydrates saved trial evidence on reopen and allows publishing without another trial", async () => {
    stubWide();
    const fetchMock = stubFetch({
      draft: () =>
        json(
          draft({
            revision: 2,
            samples: [sample()],
            latest_trial: trialResult({ revision: 2 }),
          }),
        ),
    });
    openEditor();
    expect(await screen.findByText("试跑 r2 · 通过")).toBeVisible();
    expect(screen.getByText("Alpha")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "保存候选版本" }));
    const dialog = await screen.findByRole("dialog", { name: "保存候选版本" });
    expect(within(dialog).getByText("试跑修订 r2")).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "保存候选版本" })).toBeEnabled();
    expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith("/trials"))).toBe(
      false,
    );
  }, 15_000);

  it("marks a hydrated stale trial as old evidence and blocks publishing", async () => {
    stubWide();
    stubFetch({
      draft: () =>
        json(
          draft({
            revision: 2,
            samples: [sample()],
            latest_trial: trialResult({
              revision: 2,
              stale: true,
              stale_reasons: [{ code: "TARGET_CHANGED", message: "任务目标已变化" }],
            }),
          }),
        ),
    });
    openEditor();
    expect(await screen.findAllByText("旧结果 · 需要重新试跑")).not.toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "保存候选版本" }));
    const dialog = await screen.findByRole("dialog", { name: "保存候选版本" });
    expect(within(dialog).getByText("TRIAL_STALE")).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "保存候选版本" })).toBeDisabled();
  }, 15_000);

  it("toggles preview zoom between fit width and 100%", async () => {
    stubWide();
    stubFetch({ draft: () => json(draft({ samples: [sample()] })) });
    openEditor();
    expect(await screen.findByTitle("静态样本预览")).toBeVisible();
    const fit = screen.getByRole("button", { name: "适应宽度" });
    const actual = screen.getByRole("button", { name: "100%" });
    expect(fit).toHaveAttribute("aria-pressed", "true");
    expect(actual).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(actual);
    expect(actual).toHaveAttribute("aria-pressed", "true");
    expect(fit).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(fit);
    expect(fit).toHaveAttribute("aria-pressed", "true");
  });

  it("warns when the sample URL differs from the task formal-run entry", async () => {
    stubWide();
    stubFetch({
      draft: () =>
        json(
          draft({
            samples: [
              sample({
                requested_url: "https://shop.example/other",
                final_url: "https://shop.example/other",
              }),
            ],
          }),
        ),
      samplePreview: samplePreview({
        requested_url: "https://shop.example/other",
        final_url: "https://shop.example/other",
      }),
    });
    openEditor();
    expect(
      await screen.findByText(
        "当前样本地址与正式运行入口不同；正式运行仍从任务入口开始，请确认入口页也是同一类列表页。",
      ),
    ).toBeVisible();
    expect(screen.getByText(/正式运行入口：/)).toHaveTextContent(
      "https://shop.example/catalog",
    );
  });

  it("lets next_link selectors be picked from the preview", async () => {
    stubWide();
    const document = configuredDocument();
    document.advance = { type: "next_link", selector: "a.next" };
    stubFetch({ draft: () => json(draft({ samples: [sample()], document })) });
    openEditor();
    const iframe = (await screen.findByTitle("静态样本预览")) as HTMLIFrameElement;
    const source = iframe.contentWindow;
    expect(source).toBeTruthy();
    await act(async () => {});
    const pick = screen.getByRole("button", { name: "在页面选择下一页链接" });
    fireEvent.click(pick);
    expect(
      await screen.findByRole("button", { name: "正在选择下一页…" }),
    ).toBeVisible();
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            channel: "ecom-manual-picker",
            type: "advance-picked",
            selector: 'a[title="Next page"]',
          },
          source,
        }),
      );
    });
    expect(await screen.findByLabelText("下一页选择器")).toHaveValue(
      'a[title="Next page"]',
    );
    expect(screen.getByRole("button", { name: "在页面选择下一页链接" })).toBeVisible();
  });

  it("closes the pick menu on Escape and returns focus to the pick trigger", async () => {
    stubWide();
    stubFetch({ draft: () => json(draft()) });
    openEditor();
    const iframe = (await screen.findByTitle("静态样本预览")) as HTMLIFrameElement;
    const source = iframe.contentWindow;
    expect(source).toBeTruthy();
    await act(async () => {});
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: {
            channel: "ecom-manual-picker",
            type: "field-picked",
            selector: ".title",
            rowIndex: 0,
            tag: "h2",
            text: "Alpha",
            html: "Alpha",
            link: null,
            image: null,
            attrs: [],
          },
          source,
        }),
      );
    });
    expect(await screen.findByRole("group", { name: "点选菜单" })).toBeVisible();
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("group", { name: "点选菜单" })).not.toBeInTheDocument(),
    );
    await waitFor(() =>
      expect(document.getElementById("manual-pick-field-button")).toHaveFocus(),
    );
  });
});
