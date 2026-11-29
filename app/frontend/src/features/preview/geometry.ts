export interface PreviewRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PreviewViewport {
  width: number;
  height: number;
}

export const PREVIEW_MIN_WIDTH = 420;
export const PREVIEW_MIN_HEIGHT = 320;
export const PREVIEW_TOP_OFFSET = 72;
export const PREVIEW_GUTTER = 24;
export const PREVIEW_HEADER_KEEP = 160;
const NARROW_WIDTH = 768;

export function isNarrowViewport(viewport: PreviewViewport): boolean {
  return viewport.width < NARROW_WIDTH;
}

export function defaultPreviewRect(viewport: PreviewViewport): PreviewRect {
  if (isNarrowViewport(viewport)) {
    return { x: 0, y: 0, width: viewport.width, height: viewport.height };
  }
  const width = Math.min(920, Math.max(560, Math.floor(viewport.width * 0.52)));
  const height = Math.min(820, Math.max(420, Math.floor(viewport.height * 0.78)));
  return {
    x: Math.max(8, viewport.width - width - PREVIEW_GUTTER),
    y: PREVIEW_TOP_OFFSET,
    width,
    height,
  };
}

export function clampPreviewRect(
  rect: PreviewRect,
  viewport: PreviewViewport,
): PreviewRect {
  if (isNarrowViewport(viewport)) {
    return { x: 0, y: 0, width: viewport.width, height: viewport.height };
  }
  const width = Math.min(
    Math.max(rect.width, PREVIEW_MIN_WIDTH),
    Math.max(PREVIEW_MIN_WIDTH, viewport.width - 16),
  );
  const height = Math.min(
    Math.max(rect.height, PREVIEW_MIN_HEIGHT),
    Math.max(PREVIEW_MIN_HEIGHT, viewport.height - 16),
  );
  const minX = 8 - width + PREVIEW_HEADER_KEEP;
  const maxX = viewport.width - PREVIEW_HEADER_KEEP;
  const x = Math.min(Math.max(rect.x, minX), maxX);
  const y = Math.min(Math.max(rect.y, 0), Math.max(0, viewport.height - 48));
  return { x, y, width, height };
}

export function browserViewport(): PreviewViewport {
  if (typeof window === "undefined") return { width: 1280, height: 800 };
  return { width: window.innerWidth, height: window.innerHeight };
}
