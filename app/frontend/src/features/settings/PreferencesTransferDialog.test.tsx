import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  BuildConfig,
  PreferencesBundle,
  PreferencesImportResult,
  PreferencesValidation,
} from "../../lib/api";
import { PreferencesTransferDialog } from "./PreferencesTransferDialog";

const config: BuildConfig = {
  available: true,
  reasoning_capture_enabled: false,
  max_repair_rounds: 1,
  models: [],
  default_model: null,
  model_pool_source: "settings",
  model_pool_editable: true,
  model_pool_override: true,
};

const bundle: PreferencesBundle = {
  schema: "ai-ecom-crawler.preferences",
  version: 1,
  exported_at: "2026-12-04T10:30:00Z",
  app_version: "0.1.0",
  sections: {
    model_pool: {
      refs: ["test/model#high"],
      default_ref: "test/model#high",
    },
    build_budget: {
      max_seconds: 1200,
      max_input_tokens: 400000,
      max_output_tokens: 80000,
    },
    collection_policy: {
      formal_unlimited: true,
      formal_max_products: 50,
      formal_max_seconds: 600,
      default_per_domain_rps: 0.5,
      default_concurrency: 2,
    },
  },
};

function renderDialog(
  props: Partial<React.ComponentProps<typeof PreferencesTransferDialog>> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <PreferencesTransferDialog
        open
        onOpenChange={() => {}}
        buildConfig={config}
        {...props}
      />
    </QueryClientProvider>,
  );
}

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("preferences transfer", () => {
  it("downloads the selected portable sections", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      expect(String(url)).toContain("/api/system/preferences/export");
      expect(String(url)).toContain("model_pool");
      return new Response(JSON.stringify(bundle), {
        status: 200,
        headers: {
          "Content-Type": "application/json",
          "Content-Disposition": 'attachment; filename="prefs.json"',
        },
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const createObjectURL = vi.fn(() => "blob:prefs");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: createObjectURL,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: revokeObjectURL,
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    renderDialog({ initialSections: ["model_pool", "build_budget"] });
    fireEvent.click(screen.getByRole("button", { name: /导出 JSON/ }));

    await screen.findByText(/已下载 prefs\.json/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:prefs");
  });

  it("validates and imports a selected bundle", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const path = String(url).split("?")[0];
      if (path === "/api/system/preferences/validate") {
        const body = JSON.parse(String(init?.body)) as {
          bundle: PreferencesBundle;
          sections: string[];
        };
        const result: PreferencesValidation = {
          valid: true,
          sections: body.bundle.sections,
          warnings: [],
          errors: [],
        };
        return jsonResponse(result);
      }
      if (path === "/api/system/preferences/import") {
        const body = JSON.parse(String(init?.body)) as {
          bundle: PreferencesBundle;
          sections: string[];
        };
        const result: PreferencesImportResult = {
          applied: body.sections as PreferencesImportResult["applied"],
          warnings: [],
          backup: "C:\\data\\backups\\preferences-1.json",
          settings: body.bundle,
        };
        return jsonResponse(result);
      }
      throw new Error(`unexpected request: ${path}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    renderDialog({ initialTab: "import" });
    const file = new File([JSON.stringify(bundle)], "prefs.json", {
      type: "application/json",
    });
    fireEvent.change(screen.getByLabelText("选择偏好文件"), {
      target: { files: [file] },
    });

    await screen.findByText(/1 个模型/);
    fireEvent.click(screen.getByRole("button", { name: "校验并预览" }));
    await screen.findByText(/校验通过/);
    fireEvent.click(screen.getByRole("button", { name: /导入选中分区/ }));

    await screen.findByText(/导入完成/);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[1][0]).toContain("/api/system/preferences/import");
  });

  it("disables import in read-only mode", () => {
    renderDialog({ initialTab: "import", canImport: false });
    expect(screen.getByRole("tab", { name: "导入" })).toBeDisabled();
    expect(screen.getByText(/当前服务为只读/)).toBeInTheDocument();
  });

  it("shows a warning when the model pool comes from the environment", () => {
    renderDialog({
      buildConfig: { ...config, model_pool_source: "env" },
      initialSections: ["model_pool"],
    });
    expect(screen.getByText(/当前模型池来自环境变量/)).toBeInTheDocument();
  });
});
