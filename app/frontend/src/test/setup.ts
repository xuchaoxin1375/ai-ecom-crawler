import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";
import { afterEach } from "vitest";

// 默认并行下重型页面的 findBy/waitFor 偶发超时（既有 ProxiesPage 现象）：
// 放宽异步等待上限，而非靠限 worker 数硬扛。
configure({ asyncUtilTimeout: 5000 });

// vmThreads 池每文件独立环境，但同一文件内用例间共享状态：每例后清掉持久化与 document 状态。
afterEach(() => {
  try {
    localStorage.clear();
  } catch {
    // jsdom localStorage 不可用时无可清。
  }
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-motion");
});

// jsdom does not implement canvas rendering. Components that use charts render
// a placeholder in test mode; other canvas callers only need a harmless stub so
// jsdom does not log "Not implemented" noise for every test file.
Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
  configurable: true,
  value: () => null,
});

// Download helpers append a temporary <a download href="blob:..."> and click
// it. jsdom treats that as a real navigation and logs "Not implemented"; the
// test only needs the click to happen, not the navigation.
document.addEventListener(
  "click",
  (event) => {
    const target = event.target;
    if (
      target instanceof HTMLAnchorElement &&
      (target.hasAttribute("download") || target.href.startsWith("blob:"))
    ) {
      event.preventDefault();
    }
  },
  true,
);
