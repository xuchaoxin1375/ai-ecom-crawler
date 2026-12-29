import { afterEach, describe, expect, it, vi } from "vitest";
import { PICKER_CHANNEL, buildPreviewSrcDoc, isPickerMessage } from "./manualPicker";

type FrameWindow = Window & typeof globalThis;

const cleanups: Array<() => void> = [];

afterEach(() => {
  for (const cleanup of cleanups.splice(0)) cleanup();
  vi.restoreAllMocks();
});

function pickerScript(): string {
  const result = buildPreviewSrcDoc(
    '<!doctype html><html><body><div id="fixture"></div></body></html>',
  );
  const match = /<script nonce="ecom-manual-picker">([\s\S]*?)<\/script>/.exec(result);
  expect(match).not.toBeNull();
  return match?.[1] ?? "";
}

function loadPicker(bodyHtml: string) {
  const iframe = document.createElement("iframe");
  document.body.appendChild(iframe);
  const win = iframe.contentWindow as FrameWindow | null;
  expect(win).toBeTruthy();
  if (!win) throw new Error("iframe window missing");
  win.document.open();
  win.document.write(`<!doctype html><html><body>${bodyHtml}</body></html>`);
  win.document.close();
  const messages: Array<Record<string, unknown>> = [];
  win.requestAnimationFrame = (() => 0) as typeof win.requestAnimationFrame;
  const postSpy = vi.spyOn(window, "postMessage").mockImplementation(((
    payload: unknown,
  ) => {
    messages.push(payload as Record<string, unknown>);
  }) as typeof window.postMessage);
  win.eval(pickerScript());
  cleanups.push(() => {
    postSpy.mockRestore();
    iframe.remove();
  });
  return { win, doc: win.document, messages };
}

function configure(
  win: FrameWindow,
  mode: "idle" | "row" | "field" | "advance",
  rowSelector: string | { xpath: string } | null = null,
) {
  win.dispatchEvent(
    new win.MessageEvent("message", {
      data: {
        channel: "ecom-manual-editor",
        type: "configure",
        mode,
        rowSelector,
        fieldSelector: null,
      },
      source: window,
    }),
  );
}

function click(win: FrameWindow, element: Element) {
  element.dispatchEvent(
    new win.MouseEvent("click", { bubbles: true, cancelable: true }),
  );
}

describe("manual preview picker", () => {
  it("injects the picker script with a CSP nonce instead of script-src none", () => {
    const html =
      '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'none\'; img-src http: https: data:;"></head><body><ul><li class="card">A</li></ul></body></html>';
    const result = buildPreviewSrcDoc(html);
    expect(result).toContain("script-src 'nonce-ecom-manual-picker'");
    expect(result).not.toContain("script-src 'none'");
    expect(result).toContain('<script nonce="ecom-manual-picker">');
    expect(result).toContain("row-picked");
    expect(result).toContain("field-picked");
    expect(result).toContain("window.parent.postMessage");
    expect(result.indexOf("ecom-manual-picker")).toBeGreaterThan(0);
    expect(result.endsWith("</body></html>")).toBe(true);
  });

  it("recognises picker messages only for the picker channel", () => {
    expect(isPickerMessage({ channel: PICKER_CHANNEL, type: "ready" })).toBe(true);
    expect(isPickerMessage({ channel: "other", type: "ready" })).toBe(false);
    expect(isPickerMessage(null)).toBe(false);
  });

  it("suggests the repeated row container when picking an inner image", () => {
    const card = (index: number) => `
      <div>
        <div class="inner_image">
          <a class="image_link" href="/sofas/${index}.html">
            <img id="image_${index}" src="/user/products/${index}.jpg" alt="Sofa ${index}">
          </a>
        </div>
        <span class="inner_title"><a href="/sofas/${index}.html"><b>Sofa ${index}</b></a></span>
        <div class="inner_price">
          <span class="selling_price"><b>£1,232.00</b></span>
          <span class="list_price"><s>£1,449.00</s></span>
        </div>
      </div>`;
    const { win, doc, messages } = loadPicker(
      `<div class="products columns_4">${card(1)}${card(2)}</div>`,
    );
    configure(win, "row");
    const image = doc.querySelector("#image_1") as Element;
    click(win, image);
    const picked = messages.find((message) => message.type === "row-picked");
    expect(picked).toBeTruthy();
    expect(picked?.selector).toBe("div.products > div");
    const rows = doc.querySelectorAll(String(picked?.selector));
    expect(rows).toHaveLength(2);
    expect(rows[0]).toBe(image.closest(".products > div"));
    expect(String(picked?.text)).toContain("Sofa 1");
  });

  it("climbs from a table cell to the repeated table row", () => {
    const { win, doc, messages } = loadPicker(`
      <table><tbody>
        <tr><td><a href="/p/1">Alpha</a></td><td>10</td></tr>
        <tr><td><a href="/p/2">Beta</a></td><td>20</td></tr>
      </tbody></table>`);
    configure(win, "row");
    const link = doc.querySelector("tbody tr td a") as Element;
    click(win, link);
    const picked = messages.find((message) => message.type === "row-picked");
    expect(picked).toBeTruthy();
    const rows = doc.querySelectorAll(String(picked?.selector));
    expect(rows).toHaveLength(2);
    expect(Array.from(rows).every((row) => row.tagName === "TR")).toBe(true);
  });

  it("hides fixed cookie and modal overlays while keeping page content", () => {
    const { win, doc } = loadPicker(`
      <div id="cookie_banner" style="position:fixed;z-index:110">Cookies</div>
      <div class="content">Product</div>`);
    configure(win, "row");
    const banner = doc.querySelector("#cookie_banner") as HTMLElement;
    const content = doc.querySelector(".content") as HTMLElement;
    expect(banner.style.display).toBe("none");
    expect(content.style.display).not.toBe("none");
  });

  it("suggests a next-link attribute selector even when responsive duplicates share the href", () => {
    const { win, doc, messages } = loadPicker(`
      <div class="pagination">
        <a href="/sofas/page/2/">2</a>
        <a href="/sofas/page/3/">3</a>
        <a href="/sofas/page/2/" title="Next page"><span class="icon"></span></a>
      </div>
      <div class="pagination mobile">
        <a href="/sofas/page/2/" title="Next page"><span class="icon"></span></a>
      </div>`);
    configure(win, "advance");
    const icon = doc.querySelector(
      ".pagination:not(.mobile) a[title='Next page'] span",
    ) as Element;
    click(win, icon);
    const picked = messages.find((message) => message.type === "advance-picked");
    expect(picked).toBeTruthy();
    expect(picked?.selector).toBe('a[title="Next page"]');
    const links = doc.querySelectorAll(String(picked?.selector));
    expect(links).toHaveLength(2);
    expect(
      Array.from(links).every((link) => link.getAttribute("href") === "/sofas/page/2/"),
    ).toBe(true);
  });
});
