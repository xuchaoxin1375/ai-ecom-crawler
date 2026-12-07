import { screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { RuleSourceResponse } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { RuleSourceDialog } from "./RuleSourceDialog";
import { RuleSourceViewer } from "./RuleSourceViewer";

const source: RuleSourceResponse = {
  rule_id: "fixture-local",
  rule_version: "2026.11.21-1",
  sha256: "a".repeat(64),
  actual_sha256: "a".repeat(64),
  sha256_matches: true,
  status: "active",
  path: "fixture.yaml",
  content:
    'rule_id: "fixture-local"\nrule_version: "2026.11.21-1"\nsite:\n  market: "FR"\n',
  format: "yaml",
  kind: "current",
  empty: false,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

it("renders the current rule YAML with the shared code viewer", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json(source, { headers: { "Content-Type": "application/json" } }),
    ),
  );
  renderPage(
    "/",
    { pathname: "/" },
    <RuleSourceViewer nodeId="n-1" title="当前规则源码" />,
  );

  expect(await screen.findByText("当前规则")).toBeVisible();
  expect(screen.getByText("fixture-local@2026.11.21-1")).toBeVisible();
  const region = screen.getByRole("region", { name: "当前规则源码 YAML" });
  expect(region).toHaveTextContent('rule_id: "fixture-local"');
  expect(region).toHaveTextContent("market");
});

it("renders an empty template with an explicit notice", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json(
        {
          ...source,
          rule_id: "",
          rule_version: "",
          sha256: null,
          actual_sha256: null,
          sha256_matches: null,
          status: "draft",
          path: null,
          content: "# 空采集任务模板\ndiscovery: []\n",
          kind: "template",
          empty: true,
        },
        { headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
  renderPage(
    "/",
    { pathname: "/" },
    <RuleSourceViewer nodeId="n-1" title="空采集任务模板" />,
  );

  expect(await screen.findByText("空模板")).toBeVisible();
  expect(
    await screen.findByText(
      "这是任务定义占位，不是可执行规则。接入构建后由 Agent 分析站点并填写。",
    ),
  ).toBeVisible();
});

it("shows a readable error when the rule file is missing", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json(
        {
          error: {
            code: "RULE_SOURCE_MISSING",
            message: "规则文件不存在或已被清理，无法显示源码",
          },
        },
        { status: 404, headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
  renderPage(
    "/",
    { pathname: "/" },
    <RuleSourceViewer nodeId="n-1" title="当前规则源码" />,
  );

  expect(await screen.findByText("读取规则源码失败")).toBeVisible();
  expect(screen.getByText("规则文件不存在或已被清理，无法显示源码")).toBeVisible();
});

it("keeps the dialog shell fixed while the source and editor load", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json(source, { headers: { "Content-Type": "application/json" } }),
    ),
  );
  renderPage(
    "/",
    { pathname: "/" },
    <RuleSourceDialog
      open
      onOpenChange={() => undefined}
      nodeId="n-1"
      title="当前规则源码"
    />,
  );

  const dialog = await screen.findByRole("dialog");
  // A content-sized shell used to grow from a one-line loading state to the
  // editor after the lazy chunks resolved. The fixed height is the guarantee
  // that the open animation no longer moves the box.
  expect(dialog.className).toContain("h-[min(92dvh,880px)]");
  expect(dialog.className).not.toContain("max-h-[92vh]");
  // The dialog title is the only heading; the viewer must not repeat it.
  expect(await screen.findByRole("heading", { name: "当前规则源码" })).toBeVisible();
  expect(screen.getAllByRole("heading", { name: "当前规则源码" })).toHaveLength(1);
});
