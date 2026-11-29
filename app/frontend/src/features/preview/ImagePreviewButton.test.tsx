import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PreviewSettingsContext } from "../../lib/previewSettings";
import { ImagePreviewButton, PagePreviewProvider } from "./PagePreviewProvider";

function renderImage(mode: "window" | "tab" = "window", onOpenInternal = vi.fn()) {
  render(
    <PreviewSettingsContext.Provider
      value={{
        thumbnailsEnabled: true,
        realtimeLimit: 5,
        realtimeBatchSize: 50,
        sourceLinkMode: mode,
        ready: true,
      }}
    >
      <PagePreviewProvider>
        <ImagePreviewButton
          imageUrl="https://images.example.test/a.jpg"
          aria-label="预览图片"
          onOpenInternal={onOpenInternal}
        >
          图片
        </ImagePreviewButton>
      </PagePreviewProvider>
    </PreviewSettingsContext.Provider>,
  );
  return { onOpenInternal };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ImagePreviewButton", () => {
  it("opens the internal image dialog by default and offers the original in a tab", async () => {
    const { onOpenInternal } = renderImage("window");
    const button = screen.getByRole("button", { name: "预览图片" });
    fireEvent.click(button);
    expect(onOpenInternal).toHaveBeenCalledTimes(1);

    fireEvent.mouseOver(button);
    const menu = await screen.findByRole("menu");
    expect(
      within(menu).getByRole("menuitem", { name: /弹窗内预览/ }),
    ).toHaveTextContent("默认");
    expect(
      within(menu).getByRole("menuitem", { name: /新标签页打开原图/ }),
    ).not.toHaveTextContent("默认");

    const openMock = vi.fn();
    vi.stubGlobal("open", openMock);
    fireEvent.click(within(menu).getByRole("menuitem", { name: /新标签页打开原图/ }));
    expect(openMock).toHaveBeenCalledWith(
      "https://images.example.test/a.jpg",
      "_blank",
      "noopener,noreferrer",
    );
  });

  it("uses the configured tab default and still offers the internal dialog", async () => {
    const openMock = vi.fn();
    vi.stubGlobal("open", openMock);
    const { onOpenInternal } = renderImage("tab");
    const button = screen.getByRole("button", { name: "预览图片" });
    fireEvent.click(button);
    expect(openMock).toHaveBeenCalledWith(
      "https://images.example.test/a.jpg",
      "_blank",
      "noopener,noreferrer",
    );
    expect(onOpenInternal).not.toHaveBeenCalled();

    fireEvent.mouseOver(button);
    const menu = await screen.findByRole("menu");
    expect(
      within(menu).getByRole("menuitem", { name: /新标签页打开原图/ }),
    ).toHaveTextContent("默认");
    fireEvent.click(within(menu).getByRole("menuitem", { name: /弹窗内预览/ }));
    expect(onOpenInternal).toHaveBeenCalledTimes(1);
  });

  it("opens the image menu from the keyboard", async () => {
    const { onOpenInternal } = renderImage("window");
    const button = screen.getByRole("button", { name: "预览图片" });
    button.focus();
    fireEvent.keyDown(button, { key: "ArrowDown" });
    const menu = await screen.findByRole("menu");
    expect(within(menu).getByRole("menuitem", { name: /弹窗内预览/ })).toHaveFocus();
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(button).toHaveFocus();
    expect(onOpenInternal).not.toHaveBeenCalled();
  });
});
