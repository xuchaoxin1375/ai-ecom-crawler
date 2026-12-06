import "@testing-library/jest-dom/vitest";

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
