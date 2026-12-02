import { fireEvent, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { WorkbenchNode } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchBulkImportDialog } from "./WorkbenchBulkImportDialog";

const nodes: WorkbenchNode[] = [
  {
    node_id: "g-1",
    node_type: "group",
    parent_id: null,
    name: "法国",
    sort_order: 0,
    created_at: "2026-12-02T00:00:00Z",
    updated_at: "2026-12-02T00:00:00Z",
  },
];

function renderDialog(onSubmit = vi.fn()) {
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchBulkImportDialog
      open
      nodes={nodes}
      onSubmit={onSubmit}
      onOpenChange={() => undefined}
    />,
  );
  return onSubmit;
}

it("submits only valid unique URLs to the directory import", async () => {
  const onSubmit = renderDialog();
  const dialog = await screen.findByRole("dialog", { name: "批量创建同类任务" });

  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "202612 法国纺织" },
  });
  fireEvent.change(within(dialog).getByLabelText(/目标父目录/), {
    target: { value: "g-1" },
  });
  fireEvent.change(within(dialog).getByLabelText(/采集模式/), {
    target: { value: "formal" },
  });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: {
      value:
        "one.example\ntwo.example\nnot a url\none.example\nhttps://three.example/path",
    },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录并创建任务" }));

  expect(onSubmit).toHaveBeenCalledWith({
    directory_name: "202612 法国纺织",
    parent_id: "g-1",
    collection_mode: "formal",
    country: "FR",
    language: "fr",
    market: "FR",
    category: "纺织",
    urls: [
      "https://one.example/",
      "https://two.example/",
      "https://three.example/path",
    ],
    skipped_invalid: 1,
    skipped_duplicate: 1,
  });
});

it("requires at least one valid site URL", async () => {
  const onSubmit = renderDialog();
  const dialog = await screen.findByRole("dialog", { name: "批量创建同类任务" });

  fireEvent.change(within(dialog).getByLabelText(/目录名称/), {
    target: { value: "空目录" },
  });
  fireEvent.change(within(dialog).getByLabelText(/站点 URL/), {
    target: { value: "not a url" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "创建目录并创建任务" }));

  expect(onSubmit).not.toHaveBeenCalled();
  expect(within(dialog).getByText("请至少填写一个有效站点 URL。")).toBeInTheDocument();
});
